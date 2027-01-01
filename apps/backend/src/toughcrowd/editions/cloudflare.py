"""The public edition: one Durable Object owns one run.

That object replaces the dispatcher, the workers, the message bus and the live
feed. An alarm wakes it, it takes a few turns, saves them, tells the open
browsers and sets the next alarm.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..adapters.agents.sample import SampleBotClient
from ..adapters.cloudflare.storage import ObjectDatabase, ObjectSql
from ..adapters.sql.store import SqlRunStore
from ..application.customers import CustomerForMode
from ..application.judging import JudgingService
from ..application.pump import Pump
from ..application.runs import RunService, demo_run
from ..application.turns import TurnService
from ..domain.model import Run, RunStatus

BEAT_MS = 450  # the pace of the show: fast enough to watch, slow enough to follow
AT_ONCE = 3
KEEP_MS = 24 * 3_600_000


class SampleAgents:
    async def open(self, run: Run, conversation_id: str) -> SampleBotClient:
        return SampleBotClient(run.agent["bot"])


class PublicRun:
    def __init__(self, sql: ObjectSql, clock: Callable[[], int]) -> None:
        self.clock = clock
        self.store = SqlRunStore(ObjectDatabase(sql))
        self.runs = RunService(self.store, clock)
        self.pump = Pump(
            self.store,
            TurnService(self.store, SampleAgents(), CustomerForMode(None), clock),
            JudgingService(self.store, None, clock),
            clock,
        )

    async def start(self, run_id: str, bot: str) -> dict[str, Any]:
        run, seats = demo_run(bot, self.clock())
        run.id = run_id
        for seat in seats:
            seat.run_id = run_id
        return (await self.store.create_run(run, seats, None)).public()

    async def beat(self, run_id: str) -> int | None:
        """Do a little work. Returns when to wake up next, or None to clean up."""
        run = await self.store.run(run_id)
        if run is None:
            return None
        if run.status != RunStatus.RUNNING:
            done = run.finished_at or run.created_at
            return None if self.clock() >= done + KEEP_MS else done + KEEP_MS
        await self.pump.tick(AT_ONCE)
        return self.clock() + BEAT_MS
