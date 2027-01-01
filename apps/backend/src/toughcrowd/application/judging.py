"""Decide whether a finished conversation followed the rules."""
from __future__ import annotations

from ..domain.checks import conclude, run_exact
from ..domain.model import Check, Mode, Outcome, Status
from ..domain.packs import Rule, load_pack
from .ports import BudgetSpent, Clock, Judge, ModelRejected, ModelUnavailable, RunStore, SlowDown
from .steps import note, now_us
from .turns import LONGEST_WAIT_MS, MAX_TRIES, backoff_ms


def undecided(rule: Rule, outcome: Outcome, why: str) -> Check:
    return Check(rule.id, rule.title, rule.severity, outcome, why, decided_by="ai")


class JudgingService:
    def __init__(self, store: RunStore, judge: Judge | None, clock: Clock) -> None:
        self.store = store
        self.judge = judge
        self.clock = clock

    async def decide(self, conversation_id: str) -> Status | None:
        claim = await self.store.claim(conversation_id, self.clock())
        if claim is None:
            note("lease.refused", conversation_id)
            return None
        if claim.conversation.status != Status.JUDGING:
            await self.store.put_back(claim, next_at=0, failed=False)
            return None
        note("lease.taken", conversation_id, turns_so_far=len(claim.turns), status=str(claim.conversation.status))
        pack = load_pack(claim.run.pack)
        checks: list[Check] = []
        for_judge: list[Rule] = []
        for rule in pack.rules_for(claim.conversation.scenario_id):
            check = run_exact(rule, claim.turns)
            if check is None:
                for_judge.append(rule)
            else:
                checks.append(check)

        note(
            "checks.exact", conversation_id,
            decided=[{"rule": c.title, "outcome": str(c.outcome), "why": c.explanation} for c in checks],
            left_for_judge=[r.title for r in for_judge],
        )
        if for_judge and (claim.run.mode != Mode.AI or self.judge is None):
            checks += [
                undecided(rule, Outcome.NOT_CHECKABLE, "This rule needs AI mode.") for rule in for_judge
            ]
        elif for_judge and self.judge is not None:
            try:
                checks += await self.judge.decide(claim.run, claim.conversation, claim.turns, for_judge)
            except (SlowDown, ModelRejected, ModelUnavailable, BudgetSpent) as problem:
                wait = self._wait(problem, claim.conversation.failures)
                if wait is not None:
                    failed = isinstance(problem, ModelUnavailable)
                    await self.store.put_back(claim, next_at=self.clock() + wait, failed=failed)
                    note("work.put_back", conversation_id, why=str(problem), wait_ms=wait)
                    return Status.JUDGING
                why = str(problem) or "The run reached its token limit."
                checks += [undecided(rule, Outcome.INCONCLUSIVE, f"Not judged: {why}") for rule in for_judge]
        status, reason = conclude(checks)
        at = now_us()
        if await self.store.save_verdict(claim, status, reason, checks, self.clock()):
            note(
                "verdict.saved", conversation_id, at, status=str(status), event="conversation.closed",
                broken=[c.title for c in checks if c.outcome == Outcome.FAILED],
            )
        return status

    @staticmethod
    def _wait(problem: Exception, failures: int) -> int | None:
        """How long until another try is worthwhile, or None to stop trying."""
        if isinstance(problem, SlowDown) and problem.retry_after_ms <= LONGEST_WAIT_MS:
            return problem.retry_after_ms
        if isinstance(problem, ModelUnavailable) and failures + 1 < MAX_TRIES:
            return backoff_ms(failures)
        return None
