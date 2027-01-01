"""Start, stop and look at runs."""
from __future__ import annotations

import secrets
from typing import Any

from ..bots import SAMPLE_BOTS
from ..domain.model import FINAL, Conversation, Mode, Run
from ..domain.packs import Pack, load_pack
from ..domain.script import fill
from ..packs import RAW_PACKS
from .ports import Clock, RunStore

DEMO_CONVERSATIONS = 20
DEMO_TURNS = 8


class BadRequest(ValueError):
    """Something the person can fix. The message is shown to them."""


def cast(run_id: str, pack: Pack, count: int) -> list[Conversation]:
    """Fill the seats: every scenario once, then round again with new details."""
    seats = []
    for position in range(count):
        scenario = pack.scenarios[position % len(pack.scenarios)]
        variables = scenario.variants[(position // len(pack.scenarios)) % len(scenario.variants)]
        seats.append(
            Conversation(
                id=secrets.token_urlsafe(12),
                run_id=run_id,
                position=position,
                scenario_id=scenario.id,
                persona=scenario.persona,
                title=scenario.title,
                variables=dict(variables, goal=fill(scenario.goal, variables)),
            )
        )
    return seats


def demo_run(bot_id: str, now: int, workspace: str = "visitor") -> tuple[Run, list[Conversation]]:
    bot = SAMPLE_BOTS.get(bot_id)
    if bot is None:
        raise BadRequest("There is no sample bot with that name.")
    run = Run(
        id=secrets.token_urlsafe(16),
        workspace=workspace,
        title=f"{bot.name}, sample run",
        mode=Mode.SCRIPTED,
        agent={"kind": "sample", "bot": bot.id, "name": bot.name},
        pack=RAW_PACKS[bot.pack],
        options={"max_turns": DEMO_TURNS, "concurrency": 6},
        created_at=now,
    )
    return run, cast(run.id, load_pack(run.pack), DEMO_CONVERSATIONS)


class RunService:
    def __init__(self, store: RunStore, clock: Clock) -> None:
        self.store = store
        self.clock = clock

    async def start_demo(self, bot_id: str, workspace: str, key: str | None = None) -> Run:
        run, seats = demo_run(bot_id, self.clock(), workspace)
        return await self.store.create_run(run, seats, key)

    async def start(
        self, *, workspace: str, title: str, mode: Mode, agent: dict[str, Any], pack: dict[str, Any],
        conversations: int, options: dict[str, Any], token_limit: int, key: str | None = None,
    ) -> Run:
        loaded = load_pack(pack)
        run = Run(
            id=secrets.token_urlsafe(16), workspace=workspace, title=title, mode=mode, agent=agent,
            pack=pack, options=options, token_limit=token_limit, created_at=self.clock(),
        )
        return await self.store.create_run(run, cast(run.id, loaded, conversations), key)

    async def snapshot(self, run_id: str) -> dict[str, Any] | None:
        """Everything the page needs to draw a run from nothing."""
        run = await self.store.run(run_id)
        if run is None:
            return None
        seats = []
        for conversation in await self.store.conversations(run_id):
            seats.append(
                {
                    **conversation.public(),
                    "turns": [turn.public() for turn in await self.store.turns(conversation.id)],
                    "checks": [c.public() for c in await self.store.checks(conversation.id)]
                    if conversation.status in FINAL
                    else [],
                }
            )
        return {"run": run.public(), "seq": run.last_seq, "conversations": seats}

    async def updates(self, run_id: str, after: int, limit: int = 200) -> list[dict[str, Any]]:
        """What changed since `after`. Safe to ask twice, so a reconnect loses nothing."""
        changes = []
        for event in await self.store.events_after(run_id, after, limit):
            change: dict[str, Any] = {"seq": event.seq, "type": event.type}
            if event.conversation_id:
                conversation = await self.store.conversation(event.conversation_id)
                if conversation is None:
                    continue
                change["conversation"] = conversation.public()
                if event.type == "turn.completed":
                    turns = await self.store.turns(conversation.id)
                    change["turn"] = turns[(event.turn or 1) - 1].public()
                if event.type == "conversation.closed":
                    change["checks"] = [c.public() for c in await self.store.checks(conversation.id)]
            if event.type.startswith("run."):
                run = await self.store.run(run_id)
                change["run"] = run.public() if run else None
            changes.append(change)
        return changes
