"""The notes that the "How it works" page is made of."""
from __future__ import annotations

import re
from pathlib import Path

from redis.asyncio import Redis

from toughcrowd.adapters.local import step_log
from toughcrowd.adapters.local.step_log import StepLog
from toughcrowd.application import steps

SRC = Path(__file__).parents[1] / "src/toughcrowd"


def test_every_noted_name_is_known_and_every_known_name_is_noted():
    used = {name for p in SRC.rglob("*.py") for name in re.findall(r"\bnote\(\s*\"([\w.]+)\"", p.read_text())}
    assert used == steps.NAMES


def test_a_note_without_a_listener_does_nothing():
    steps.listen(None)
    steps.note("lease.taken", "c1", turns_so_far=1)


async def test_steps_are_sorted_shortened_and_forgotten(redis_url, monkeypatch):
    monkeypatch.setattr(step_log, "MOST_STEPS", 3)
    redis = Redis.from_url(redis_url, decode_responses=True)
    log = StepLog(redis)
    for at in (5, 1, 3, 9):
        log.add("model.answered", "c-steps", {"text": "x" * 9000}, at)
    log.add("api.saved", "r-steps", {}, 2)
    await log.flush()
    found = await log.read("c-steps", "r-steps")
    assert [s["at"] for s in found] == [1, 2, 3, 5]
    assert len(found[0]["detail"]["text"]) < 4100
    assert 0 < await redis.ttl("steps:c-steps") <= 3600
    await redis.aclose()


async def test_a_missing_redis_only_loses_steps():
    log = StepLog(Redis(port=1))
    log.add("api.saved", "r", {}, 1)
    import asyncio

    task = asyncio.create_task(log.keep_writing())
    await asyncio.sleep(0.3)
    assert not task.done()
    task.cancel()
