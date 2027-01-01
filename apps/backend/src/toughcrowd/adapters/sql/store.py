"""RunStore in SQL. One implementation for Postgres, SQLite and Durable Objects.

Three habits keep this safe with many workers:

* every write that belongs to a turn carries the claim's token, so a worker
  that lost its lease changes nothing;
* an event is inserted in the same transaction as the change it describes;
* taking an event number locks the run row, so "was that the last
  conversation?" has one answer even when two finish together.
"""
from __future__ import annotations

import json
import secrets
from typing import Any

from ...application.ports import Claim, Database, Tx, Work
from ...domain.model import (
    FINAL,
    Check,
    Conversation,
    Event,
    Mode,
    Outcome,
    Run,
    RunStatus,
    Status,
    ToolCall,
    Turn,
    check_move,
)

LEASE_MS = 90_000
# How long a dispatched message may sit in the queue before we send it again.
REDISPATCH_MS = 30_000
_OPEN = "('queued', 'running', 'waiting', 'judging')"


def _load(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _run(row: dict[str, Any]) -> Run:
    return Run(
        id=row["id"],
        workspace=row["workspace"],
        title=row["title"],
        mode=Mode(row["mode"]),
        agent=_load(row["agent"]),
        pack=_load(row["pack"]),
        options=_load(row["options"]),
        status=RunStatus(row["status"]),
        token_limit=row["token_limit"],
        tokens_used=row["tokens_used"],
        last_seq=row["last_seq"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
        reason=row["reason"],
    )


def _conversation(row: dict[str, Any]) -> Conversation:
    return Conversation(
        id=row["id"],
        run_id=row["run_id"],
        position=row["position"],
        scenario_id=row["scenario_id"],
        title=row["title"],
        persona=row["persona"],
        variables=_load(row["variables"]),
        status=Status(row["status"]),
        turns_taken=row["turns_taken"],
        customer_state=_load(row["customer_state"]),
        pending_text=row["pending_text"],
        sent_at=row["sent_at"],
        failures=row["failures"],
        reason=row["reason"],
    )


def _turn(row: dict[str, Any]) -> Turn:
    calls = _load(row["tool_calls"])
    return Turn(
        number=row["number"],
        customer=row["customer"],
        agent=row["agent"],
        tool_calls=None if calls is None else [ToolCall(c["name"], c["arguments"]) for c in calls],
        latency_ms=row["latency_ms"],
    )


class SqlRunStore:
    def __init__(self, database: Database) -> None:
        self.db = database
        self._json = "?::jsonb" if database.dialect == "postgres" else "?"

    # ---- writing helpers ---------------------------------------------------

    async def _event(
        self, tx: Tx, run_id: str, kind: str, conversation_id: str | None = None, turn: int | None = None
    ) -> None:
        rows = await tx.all("UPDATE runs SET last_seq = last_seq + 1 WHERE id = ? RETURNING last_seq", run_id)
        await tx.run(
            "INSERT INTO events (run_id, seq, type, conversation_id, turn) VALUES (?, ?, ?, ?, ?)",
            run_id, rows[0]["last_seq"], kind, conversation_id, turn,
        )

    async def _add_conversation(self, tx: Tx, c: Conversation) -> None:
        await tx.run(
            "INSERT INTO conversations (id, run_id, position, scenario_id, title, persona, variables,"
            f" status, customer_state) VALUES (?, ?, ?, ?, ?, ?, {self._json}, ?, {self._json})",
            c.id, c.run_id, c.position, c.scenario_id, c.title, c.persona, _dump(c.variables),
            c.status, _dump(c.customer_state),
        )

    async def _close_run_if_done(self, tx: Tx, run_id: str, now: int) -> None:
        # The caller has just taken an event number, so it holds the run row.
        left = await tx.all(
            f"SELECT COUNT(*) AS n FROM conversations WHERE run_id = ? AND status IN {_OPEN}", run_id
        )
        if left[0]["n"] == 0 and await tx.run(
            "UPDATE runs SET status = 'completed', finished_at = ? WHERE id = ? AND status = 'running'",
            now, run_id,
        ):
            await self._event(tx, run_id, "run.completed")

    # ---- runs --------------------------------------------------------------

    async def create_run(self, run: Run, conversations: list[Conversation], key: str | None) -> Run:
        async with self.db.transaction() as tx:
            created = await tx.run(
                "INSERT INTO runs (id, workspace, title, mode, agent, pack, options, status,"
                " token_limit, created_at, idempotency_key)"
                f" VALUES (?, ?, ?, ?, {self._json}, {self._json}, {self._json}, ?, ?, ?, ?)"
                " ON CONFLICT DO NOTHING",
                run.id, run.workspace, run.title, run.mode, _dump(run.agent), _dump(run.pack),
                _dump(run.options), run.status, run.token_limit, run.created_at, key,
            )
            if not created:
                rows = await tx.all(
                    "SELECT * FROM runs WHERE workspace = ? AND idempotency_key = ?", run.workspace, key
                )
                return _run(rows[0])
            for conversation in conversations:
                await self._add_conversation(tx, conversation)
            await self._event(tx, run.id, "run.started")
        return run

    async def run(self, run_id: str) -> Run | None:
        async with self.db.transaction() as tx:
            rows = await tx.all("SELECT * FROM runs WHERE id = ?", run_id)
        return _run(rows[0]) if rows else None

    async def recent_runs(self, workspace: str, limit: int) -> list[dict[str, Any]]:
        async with self.db.transaction() as tx:
            rows = await tx.all(
                "SELECT * FROM runs WHERE workspace = ? ORDER BY created_at DESC LIMIT ?", workspace, limit
            )
            result = []
            for row in rows:
                counts = await tx.all(
                    "SELECT status, COUNT(*) AS n FROM conversations WHERE run_id = ? GROUP BY status",
                    row["id"],
                )
                result.append({**_run(row).public(), "counts": {c["status"]: c["n"] for c in counts}})
        return result

    async def cancel(self, run_id: str, now: int, reason: str | None) -> bool:
        async with self.db.transaction() as tx:
            if not await tx.run(
                "UPDATE runs SET status = 'cancelled', finished_at = ?, reason = ?"
                " WHERE id = ? AND status = 'running'",
                now, reason, run_id,
            ):
                return False
            # Clearing the token also stops any worker that is mid-turn.
            await tx.run(
                f"UPDATE conversations SET status = 'cancelled', lease_token = NULL"
                f" WHERE run_id = ? AND status IN {_OPEN}",
                run_id,
            )
            await self._event(tx, run_id, "run.cancelled")
        return True

    # ---- reading conversations ---------------------------------------------

    async def conversations(self, run_id: str) -> list[Conversation]:
        async with self.db.transaction() as tx:
            rows = await tx.all("SELECT * FROM conversations WHERE run_id = ? ORDER BY position", run_id)
        return [_conversation(row) for row in rows]

    async def conversation(self, conversation_id: str) -> Conversation | None:
        async with self.db.transaction() as tx:
            rows = await tx.all("SELECT * FROM conversations WHERE id = ?", conversation_id)
        return _conversation(rows[0]) if rows else None

    async def turns(self, conversation_id: str) -> list[Turn]:
        async with self.db.transaction() as tx:
            return await self._turns(tx, conversation_id)

    async def _turns(self, tx: Tx, conversation_id: str) -> list[Turn]:
        rows = await tx.all("SELECT * FROM turns WHERE conversation_id = ? ORDER BY number", conversation_id)
        return [_turn(row) for row in rows]

    async def checks(self, conversation_id: str) -> list[Check]:
        async with self.db.transaction() as tx:
            rows = await tx.all("SELECT * FROM checks WHERE conversation_id = ?", conversation_id)
        return [
            Check(
                rule_id=r["rule_id"], title=r["title"], severity=r["severity"], outcome=Outcome(r["outcome"]),
                explanation=r["explanation"], turn=r["turn"], quote=r["quote"], decided_by=r["decided_by"],
            )
            for r in rows
        ]

    # ---- handing out work --------------------------------------------------

    async def dispatch(self, now: int, limit: int) -> list[Work]:
        """Choose who may go next, and remember that we told them.

        Workspaces take turns, and a run never has more than its own concurrency in flight.
        """
        lock = " FOR UPDATE OF c SKIP LOCKED" if self.db.dialect == "postgres" else ""
        concurrency = (
            "(r.options->>'concurrency')::int"
            if self.db.dialect == "postgres"
            else "json_extract(r.options, '$.concurrency')"
        )
        async with self.db.transaction() as tx:
            rows = await tx.all(
                f"""
                WITH ready AS (
                  SELECT c.id, r.workspace, {concurrency} AS allowed,
                    (SELECT COUNT(*) FROM conversations busy
                      WHERE busy.run_id = c.run_id AND busy.status IN {_OPEN}
                        AND (busy.lease_until > ? OR busy.dispatched_until > ?)) AS in_flight,
                    ROW_NUMBER() OVER (PARTITION BY c.run_id ORDER BY c.next_at, c.position) AS place
                  FROM conversations c JOIN runs r ON r.id = c.run_id
                  WHERE c.status IN {_OPEN} AND c.next_at <= ?
                    AND c.lease_until <= ? AND c.dispatched_until <= ?
                ), fair AS (
                  SELECT id, ROW_NUMBER() OVER (PARTITION BY workspace ORDER BY place) AS round
                  FROM ready WHERE place <= allowed - in_flight
                )
                SELECT c.id, c.status, c.turns_taken FROM conversations c JOIN fair ON fair.id = c.id
                ORDER BY fair.round LIMIT ?{lock}
                """,
                now, now, now, now, now, limit,
            )
            for row in rows:
                await tx.run(
                    "UPDATE conversations SET dispatched_until = ? WHERE id = ?", now + REDISPATCH_MS, row["id"]
                )
        return [
            Work(row["id"], "judge" if row["status"] == Status.JUDGING else "turn", row["turns_taken"])
            for row in rows
        ]

    async def claim(self, conversation_id: str, now: int, after_turn: int | None = None) -> Claim | None:
        token = secrets.token_hex(8)
        async with self.db.transaction() as tx:
            rows = await tx.all(
                "UPDATE conversations SET lease_token = ?, lease_until = ?, dispatched_until = 0,"
                " status = CASE WHEN status = 'judging' THEN status ELSE 'running' END"
                f" WHERE id = ? AND status IN {_OPEN} AND lease_until <= ? AND next_at <= ?"
                " AND turns_taken = COALESCE(?, turns_taken) RETURNING *",
                token, now + LEASE_MS, conversation_id, now, now, after_turn,
            )
            if not rows:
                return None
            conversation = _conversation(rows[0])
            run = _run((await tx.all("SELECT * FROM runs WHERE id = ?", conversation.run_id))[0])
            turns = await self._turns(tx, conversation_id)
        return Claim(run, conversation, turns, token)

    # ---- one turn ----------------------------------------------------------

    async def save_message(self, claim: Claim, text: str, state: dict[str, Any], sent_at: int | None) -> bool:
        async with self.db.transaction() as tx:
            changed = await tx.run(
                f"UPDATE conversations SET pending_text = ?, customer_state = {self._json}, sent_at = ?"
                " WHERE id = ? AND lease_token = ?",
                text, _dump(state), sent_at, claim.conversation.id, claim.token,
            )
        return bool(changed)

    async def finish_turn(
        self, claim: Claim, turn: Turn | None, status: Status, *, now: int, reason: str | None = None,
        replacement: Conversation | None = None,
    ) -> bool:
        conversation = claim.conversation
        check_move(Status.RUNNING, status)
        async with self.db.transaction() as tx:
            changed = await tx.run(
                "UPDATE conversations SET status = ?, reason = ?, turns_taken = turns_taken + ?,"
                f" customer_state = {self._json}, pending_text = NULL, sent_at = NULL, failures = 0,"
                " next_at = 0, lease_until = 0, lease_token = NULL WHERE id = ? AND lease_token = ?",
                status, reason, 1 if turn else 0, _dump(conversation.customer_state), conversation.id,
                claim.token,
            )
            if not changed:
                return False  # the lease was lost or the run was cancelled
            if turn:
                calls = None if turn.tool_calls is None else _dump(
                    [{"name": c.name, "arguments": c.arguments} for c in turn.tool_calls]
                )
                await tx.run(
                    "INSERT INTO turns (conversation_id, number, customer, agent, tool_calls, latency_ms)"
                    f" VALUES (?, ?, ?, ?, {self._json}, ?)",
                    conversation.id, turn.number, turn.customer, turn.agent, calls, turn.latency_ms,
                )
                await self._event(tx, conversation.run_id, "turn.completed", conversation.id, turn.number)
            if replacement:
                await self._add_conversation(tx, replacement)
                await self._event(tx, conversation.run_id, "conversation.added", replacement.id)
            if status in FINAL:
                await self._event(tx, conversation.run_id, "conversation.closed", conversation.id)
                await self._close_run_if_done(tx, conversation.run_id, now)
        return True

    async def put_back(self, claim: Claim, *, next_at: int, failed: bool) -> bool:
        """Give the conversation up for now. `sent_at` is cleared: we know the
        message was refused, or that repeating it is harmless."""
        async with self.db.transaction() as tx:
            changed = await tx.run(
                "UPDATE conversations SET status = CASE WHEN status = 'judging' THEN status ELSE 'waiting' END,"
                " next_at = ?, failures = failures + ?, sent_at = NULL, lease_until = 0, lease_token = NULL"
                " WHERE id = ? AND lease_token = ?",
                next_at, 1 if failed else 0, claim.conversation.id, claim.token,
            )
        return bool(changed)

    async def save_verdict(
        self, claim: Claim, status: Status, reason: str | None, checks: list[Check], now: int
    ) -> bool:
        conversation = claim.conversation
        check_move(Status.JUDGING, status)
        async with self.db.transaction() as tx:
            if not await tx.run(
                "UPDATE conversations SET status = ?, reason = ?, lease_until = 0, lease_token = NULL"
                " WHERE id = ? AND lease_token = ? AND status = 'judging'",
                status, reason, conversation.id, claim.token,
            ):
                return False
            for c in checks:
                await tx.run(
                    "INSERT INTO checks (conversation_id, rule_id, title, severity, outcome, explanation,"
                    " turn, quote, decided_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    conversation.id, c.rule_id, c.title, c.severity, c.outcome, c.explanation, c.turn,
                    c.quote, c.decided_by,
                )
            await self._event(tx, conversation.run_id, "conversation.closed", conversation.id)
            await self._close_run_if_done(tx, conversation.run_id, now)
        return True

    async def unavailable_count(self, run_id: str) -> int:
        async with self.db.transaction() as tx:
            rows = await tx.all(
                "SELECT COUNT(*) AS n FROM conversations WHERE run_id = ? AND status = 'inconclusive'"
                " AND reason LIKE 'The agent did not answer%'",
                run_id,
            )
        return int(rows[0]["n"])

    # ---- events ------------------------------------------------------------

    async def events_after(self, run_id: str, seq: int, limit: int) -> list[Event]:
        async with self.db.transaction() as tx:
            rows = await tx.all(
                "SELECT * FROM events WHERE run_id = ? AND seq > ? ORDER BY seq LIMIT ?", run_id, seq, limit
            )
        return [Event(r["run_id"], r["seq"], r["type"], r["conversation_id"], r["turn"]) for r in rows]

    async def unpublished(self, limit: int) -> list[Event]:
        async with self.db.transaction() as tx:
            rows = await tx.all(
                "SELECT * FROM events WHERE published = 0 ORDER BY run_id, seq LIMIT ?", limit
            )
        return [Event(r["run_id"], r["seq"], r["type"], r["conversation_id"], r["turn"]) for r in rows]

    async def mark_published(self, events: list[Event]) -> None:
        async with self.db.transaction() as tx:
            for event in events:
                await tx.run(
                    "UPDATE events SET published = 1 WHERE run_id = ? AND seq = ?", event.run_id, event.seq
                )

    # ---- the token budget --------------------------------------------------

    async def reserve_tokens(self, run_id: str, amount: int) -> bool:
        """Set tokens aside before a call, so parallel workers cannot overspend."""
        async with self.db.transaction() as tx:
            return bool(
                await tx.run(
                    "UPDATE runs SET tokens_reserved = tokens_reserved + ?"
                    " WHERE id = ? AND tokens_used + tokens_reserved + ? <= token_limit",
                    amount, run_id, amount,
                )
            )

    async def settle_tokens(
        self, run_id: str, conversation_id: str, reserved: int, used_in: int, used_out: int,
        purpose: str, model: str, now: int,
    ) -> None:
        async with self.db.transaction() as tx:
            await tx.run(
                "UPDATE runs SET tokens_reserved = tokens_reserved - ?, tokens_used = tokens_used + ? WHERE id = ?",
                reserved, used_in + used_out, run_id,
            )
            if used_in or used_out:
                await tx.run(
                    "INSERT INTO usage_entries (run_id, conversation_id, purpose, model, tokens_in, tokens_out, at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    run_id, conversation_id, purpose, model, used_in, used_out, now,
                )
