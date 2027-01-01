"""The open-source edition: builds the adapters and starts each process.

    python -m toughcrowd.editions.local all          everything in one process
    python -m toughcrowd.editions.local dispatcher   one process type

This is the only module that knows which infrastructure is in use.
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass

from redis.asyncio import Redis

from ..adapters.local import tracing
from ..adapters.local.agents_table import AgentsTable
from ..adapters.local.factories import LocalAgents, LocalModels
from ..adapters.local.kafka_bus import KafkaBus
from ..adapters.local.postgres import PostgresDatabase
from ..adapters.local.redis_tools import RedisBus, RedisNudges, RedisRateLimiter
from ..adapters.local.safe_http import SafeHttp
from ..adapters.local.step_log import StepLog
from ..adapters.local.vault import Vault
from ..adapters.sql.store import SqlRunStore
from ..application.ai_judge import AiJudge
from ..application.customers import CustomerForMode
from ..application.judging import JudgingService
from ..application.ports import Delivery, EventBus, Message
from ..application.runs import RunService
from ..application.steps import listen, note, now_us
from ..application.turns import TurnService
from .settings import Settings

log = logging.getLogger("toughcrowd")

TURNS, JUDGEMENTS, EVENTS = "tc.turns", "tc.judgements", "tc.events"
TOPIC_FOR = {"turn": TURNS, "judge": JUDGEMENTS}


def now_ms() -> int:
    return time.time_ns() // 1_000_000


@dataclass(slots=True)
class App:
    settings: Settings
    database: PostgresDatabase
    redis: Redis
    bus: EventBus
    store: SqlRunStore
    vault: Vault
    agents_table: AgentsTable
    agents: LocalAgents
    models: LocalModels
    limiter: RedisRateLimiter
    nudges: RedisNudges
    steps: StepLog | None
    http: SafeHttp
    runs: RunService
    turns: TurnService
    judging: JudgingService

    async def close(self) -> None:
        if isinstance(self.bus, KafkaBus):
            await self.bus.close()
        await self.http.close()
        await self.redis.aclose()
        await self.database.close()


async def build(settings: Settings) -> App:
    database = await PostgresDatabase.connect(settings.database_url)
    redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)
    bus: EventBus
    if settings.event_bus == "kafka":
        kafka = KafkaBus(settings.kafka_servers)
        await kafka.start()
        bus = kafka
    else:
        bus = RedisBus(redis)
    store = SqlRunStore(database)
    limiter = RedisRateLimiter(redis)
    http = SafeHttp(allow_private=settings.allow_private_targets)
    vault = Vault(database, settings.master_key, now_ms, dict(os.environ))
    models = LocalModels(vault, http, limiter, store, now_ms, settings.model_requests_per_minute)
    agents = LocalAgents(models, vault, http, limiter, settings.sample_bot_think_ms)
    with_ai = models if settings.ai_mode else None
    return App(
        settings=settings, database=database, redis=redis, bus=bus, store=store, vault=vault,
        agents_table=AgentsTable(database, now_ms), agents=agents, models=models, limiter=limiter,
        nudges=RedisNudges(redis), steps=StepLog(redis) if settings.show_steps else None, http=http, runs=RunService(store, now_ms),
        turns=TurnService(store, agents, CustomerForMode(with_ai), now_ms),
        judging=JudgingService(store, AiJudge(with_ai) if with_ai else None, now_ms),
    )


# ---- processes -------------------------------------------------------------


async def dispatcher(app: App) -> None:
    """Decide who may go next. Several copies can run: rows are locked and skipped."""
    while True:
        work = await app.store.dispatch(now_ms(), 100)
        for w in work:
            note("dispatch.chosen", w.conversation_id, work=w.kind, after_turn=w.after_turn)
        for topic in (TURNS, JUDGEMENTS):
            with tracing.start("dispatch", topic=topic):
                messages = [
                    Message(
                        w.conversation_id,
                        {"conversation_id": w.conversation_id, "after_turn": w.after_turn, "trace": tracing.carry()},
                    )
                    for w in work
                    if TOPIC_FOR[w.kind] == topic
                ]
                at = now_us()
                if messages:
                    await app.bus.publish(topic, messages)
                for message in messages:
                    note(
                        "dispatch.sent", message.key, at, bus=app.settings.event_bus, topic=topic, key=message.key,
                        body={k: v for k, v in message.body.items() if k != "trace"},
                    )
        await asyncio.sleep(0.05 if work else 0.25)


async def relay(app: App) -> None:
    """Publish saved events. A crash here repeats an event; readers expect that."""
    while True:
        events = await app.store.unpublished(200)
        if events:
            for e in events:
                note("relay.read", e.conversation_id or e.run_id, seq=e.seq, type=e.type)
            at = now_us()
            await app.bus.publish(
                EVENTS,
                [Message(e.conversation_id or e.run_id, {"run_id": e.run_id, "seq": e.seq, "type": e.type}) for e in events],
            )
            await app.store.mark_published(events)
            for e in events:
                note(
                    "relay.sent", e.conversation_id or e.run_id, at, bus=app.settings.event_bus, topic=EVENTS,
                    key=e.conversation_id or e.run_id, body={"run_id": e.run_id, "seq": e.seq, "type": e.type},
                )
        await asyncio.sleep(0.05 if events else 0.2)


async def _work(app: App, topic: str, group: str, handle: Callable[[Delivery], Awaitable[None]]) -> None:
    """Read messages and work on a limited number at once.

    We acknowledge on receipt. The message is only a hint: the lease in Postgres
    is what protects the work, and the dispatcher repeats a hint that got lost.
    """
    room = asyncio.Semaphore(app.settings.worker_concurrency)
    async with app.bus.consume(topic, group) as deliveries, asyncio.TaskGroup() as tasks:
        async for delivery in deliveries:
            await room.acquire()
            await delivery.acknowledge()
            note("worker.received", delivery.message.key, bus=app.settings.event_bus, topic=topic, group=group, **delivery.place)

            async def run_one(item: Delivery = delivery) -> None:
                try:
                    with tracing.start(group, item.message.body.get("trace"), conversation=item.message.key):
                        await handle(item)
                except Exception:
                    # The lease will expire and the work will be handed out again.
                    log.exception("work failed", extra={"conversation_id": item.message.key, "process_name": group})
                finally:
                    room.release()

            tasks.create_task(run_one())


async def simulation(app: App) -> None:
    async def handle(delivery: Delivery) -> None:
        body = delivery.message.body
        await app.turns.step(body["conversation_id"], body["after_turn"])

    await _work(app, TURNS, "simulation", handle)


async def evaluation(app: App) -> None:
    async def handle(delivery: Delivery) -> None:
        await app.judging.decide(delivery.message.body["conversation_id"])

    await _work(app, JUDGEMENTS, "evaluation", handle)


async def projector(app: App) -> None:
    """React to events: wake open browsers, and delete single-run keys at the end."""
    async with app.bus.consume(EVENTS, "projector") as deliveries:
        async for delivery in deliveries:
            body = delivery.message.body
            about = delivery.message.key
            note("projector.received", about, bus=app.settings.event_bus, topic=EVENTS, seq=body["seq"], type=body["type"], **delivery.place)
            at = now_us()
            await app.nudges.send(body["run_id"], body["seq"])
            note("nudge.sent", about, at, channel=f"live:{body['run_id']}", message=body["seq"])
            if body["type"] in ("run.completed", "run.cancelled"):
                await app.vault.forget_run_keys(body["run_id"])
            await delivery.acknowledge()


async def serve_api(app: App) -> None:
    import uvicorn

    from ..api.local import create_api

    host = os.environ.get("HOST", "127.0.0.1")
    config = uvicorn.Config(
        create_api(app), host=host, port=int(os.environ.get("PORT", "8000")), log_config=None, access_log=False,
        server_header=False,
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[attr-defined, method-assign, unused-ignore]
    await server.serve()


PROCESSES: dict[str, Callable[[App], Awaitable[None]]] = {
    "api": serve_api,
    "dispatcher": dispatcher,
    "relay": relay,
    "simulation": simulation,
    "evaluation": evaluation,
    "projector": projector,
}


async def _keep_going(name: str, process: Callable[[App], Awaitable[None]], app: App) -> None:
    """Restart a loop after a passing problem, such as Redis restarting."""
    pause = 1.0
    while True:
        started = time.monotonic()
        try:
            await process(app)
            return
        except Exception:
            log.exception("process stopped, starting it again", extra={"process_name": name})
        if time.monotonic() - started > 60:
            pause = 1.0
        await asyncio.sleep(pause)
        pause = min(pause * 2, 30)


async def main(name: str) -> None:
    settings = Settings.read()
    tracing.log_as_json()
    if name == "migrate":
        database = await PostgresDatabase.connect(settings.database_url, size=1)
        applied = await database.migrate()
        log.info("migrations applied", extra={"count": len(applied)})
        await database.close()
        return
    if name != "all" and name not in PROCESSES:
        raise SystemExit(f"Unknown process '{name}'. Choose: all, migrate, {', '.join(PROCESSES)}")
    tracing.set_up(settings.tracing, settings.otlp_endpoint, name)
    app = await build(settings)
    if name == "all":
        await app.database.migrate()
    chosen = PROCESSES if name == "all" else {name: PROCESSES[name]}
    tasks = [asyncio.create_task(_keep_going(n, p, app), name=n) for n, p in chosen.items()]
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    if app.steps:
        listen(app.steps.add)
        tasks.append(asyncio.create_task(app.steps.keep_writing(), name="steps"))
    log.info("started", extra={"process_name": name})
    await stop.wait()
    for task in tasks:
        task.cancel()
    with suppress(asyncio.CancelledError):
        await asyncio.gather(*tasks, return_exceptions=True)
    await app.close()
    log.info("stopped", extra={"process_name": name})


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "all"))
