"""Run everything in one process: for tests, the CLI and Durable Objects.

It uses the same dispatch, claim and judge steps as the distributed edition.
Only the delivery in the middle is a loop instead of a message bus.
"""
from __future__ import annotations

from .judging import JudgingService
from .ports import Clock, RunStore
from .turns import TurnService


class Pump:
    def __init__(self, store: RunStore, turns: TurnService, judging: JudgingService, clock: Clock) -> None:
        self.store = store
        self.turns = turns
        self.judging = judging
        self.clock = clock

    async def tick(self, limit: int) -> int:
        """Do up to `limit` pieces of work. Returns how many were done."""
        work = await self.store.dispatch(self.clock(), limit)
        for item in work:
            if item.kind == "judge":
                await self.judging.decide(item.conversation_id)
            else:
                await self.turns.step(item.conversation_id, item.after_turn)
        return len(work)
