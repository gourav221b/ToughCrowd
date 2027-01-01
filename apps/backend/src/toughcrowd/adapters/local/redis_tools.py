"""Three small jobs for Redis: pacing, live nudges and the lite message bus."""
from __future__ import annotations

import json
import socket
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from ...application.ports import Delivery, Message

# GCRA: keeps one number per key, the time at which the next request is due.
# It paces requests evenly and lets a few through at once after a quiet spell.
_TAKE = """
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
local gap = 60000 / tonumber(ARGV[1])
local burst = gap * tonumber(ARGV[2])
local due = math.max(tonumber(redis.call('GET', KEYS[1]) or now), now)
if due - now > burst then return math.ceil(due - now - burst) end
redis.call('SET', KEYS[1], due + gap, 'PX', math.ceil(due - now + gap + burst) + 1000)
return 0
"""


class RedisRateLimiter:
    def __init__(self, redis: Redis, burst: int = 2) -> None:
        self._take = redis.register_script(_TAKE)
        self._burst = burst

    async def take(self, key: str, per_minute: int) -> int:
        return int(await self._take(keys=[f"pace:{key}"], args=[per_minute, self._burst]))


class RedisNudges:
    """Tells open browsers that something changed. The data itself comes from
    the database, so a lost nudge costs a moment and never an update."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def send(self, run_id: str, seq: int) -> None:
        await self._redis.publish(f"live:{run_id}", seq)

    @asynccontextmanager
    async def listen(self, run_id: str) -> AsyncIterator[Any]:
        channel = self._redis.pubsub(ignore_subscribe_messages=True)
        await channel.subscribe(f"live:{run_id}")
        try:
            yield channel
        finally:
            await channel.aclose()


class RedisBus:
    """Redis Streams with consumer groups: the bus for the lite profile."""

    def __init__(self, redis: Redis, *, stale_ms: int = 60_000) -> None:
        self._redis = redis
        self._stale_ms = stale_ms

    async def publish(self, topic: str, messages: Sequence[Message]) -> None:
        async with self._redis.pipeline(transaction=False) as pipe:
            for m in messages:
                pipe.xadd(topic, {"key": m.key, "body": json.dumps(m.body)}, maxlen=100_000, approximate=True)
            await pipe.execute()

    @asynccontextmanager
    async def consume(self, topic: str, group: str) -> AsyncIterator[AsyncIterator[Delivery]]:
        try:
            await self._redis.xgroup_create(topic, group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise
        yield self._read(topic, group, f"{socket.gethostname()}-{id(self)}")

    async def _read(self, topic: str, group: str, name: str) -> AsyncIterator[Delivery]:
        while True:
            # First pick up what a dead consumer left behind, then wait for news.
            claimed = await self._redis.xautoclaim(topic, group, name, self._stale_ms, count=10)
            entries = list(claimed[1])
            if not entries:
                fresh: Any = await self._redis.xreadgroup(group, name, {topic: ">"}, count=10, block=1000)
                entries = [entry for _, batch in fresh or [] for entry in batch]
            for entry_id, fields in entries:
                if not fields:
                    continue

                async def acknowledge(entry: Any = entry_id) -> None:
                    await self._redis.xack(topic, group, entry)

                yield Delivery(Message(fields["key"], json.loads(fields["body"])), acknowledge, {"entry": entry_id})
