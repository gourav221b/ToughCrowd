"""Keep the steps of each conversation in Redis for an hour.

`add` only puts a step in memory. A background task writes them in batches, so
noting a step never slows the work down. If Redis is away, the steps are lost
and nothing else happens.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("toughcrowd")

KEEP_SECONDS = 3600
MOST_STEPS = 1000  # for one conversation
LONGEST_TEXT = 4000


def _short(value: Any) -> Any:
    if isinstance(value, str) and len(value) > LONGEST_TEXT:
        return value[:LONGEST_TEXT] + " [shortened]"
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_short(v) for v in value]
    return value


class StepLog:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._waiting: deque[tuple[str, str]] = deque(maxlen=20_000)

    def add(self, name: str, about: str, detail: dict[str, Any], at: int) -> None:
        step = {"at": at, "step": name, "detail": _short(detail)}
        self._waiting.append((about, json.dumps(step, ensure_ascii=False, default=str)))

    async def flush(self) -> None:
        batch = [self._waiting.popleft() for _ in range(min(len(self._waiting), 500))]
        if not batch:
            return
        async with self._redis.pipeline(transaction=False) as pipe:
            for about, step in batch:
                pipe.rpush(f"steps:{about}", step)
            for about in {about for about, _ in batch}:
                pipe.ltrim(f"steps:{about}", 0, MOST_STEPS - 1)
                pipe.expire(f"steps:{about}", KEEP_SECONDS)
            await pipe.execute()

    async def keep_writing(self) -> None:
        while True:
            try:
                await self.flush()
            except RedisError:
                log.warning("some steps could not be kept")
            await asyncio.sleep(0.1)

    async def read(self, *about: str) -> list[dict[str, Any]]:
        """Steps from several processes, in the order in which they happened."""
        found: list[dict[str, Any]] = []
        for key in about:
            found += [json.loads(s) for s in await self._redis.lrange(f"steps:{key}", 0, -1)]
        return sorted(found, key=lambda s: int(s["at"]))
