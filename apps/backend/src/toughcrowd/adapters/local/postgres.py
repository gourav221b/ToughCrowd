"""Postgres through asyncpg, including migrations."""
from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Any

import asyncpg

from ..sql.schema import statements

LOCAL_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS agents (
      id TEXT PRIMARY KEY,
      workspace TEXT NOT NULL,
      name TEXT NOT NULL,
      settings JSONB NOT NULL,
      created_at BIGINT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS agents_of_workspace ON agents (workspace, created_at)",
    """
    CREATE TABLE IF NOT EXISTS credentials (
      id TEXT PRIMARY KEY,
      workspace TEXT NOT NULL,
      label TEXT NOT NULL,
      provider TEXT NOT NULL,
      base_url TEXT NOT NULL,
      wrapped_key BYTEA NOT NULL,
      ciphertext BYTEA NOT NULL,
      run_id TEXT,
      expires_at BIGINT,
      created_at BIGINT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS credentials_of_workspace ON credentials (workspace, created_at)",
]

MIGRATIONS: list[tuple[int, list[str]]] = [(1, [*statements("postgres"), *LOCAL_TABLES])]


@lru_cache(maxsize=256)
def numbered(sql: str) -> str:
    """Our SQL uses `?` everywhere; Postgres wants $1, $2..."""
    count = 0

    def next_number(_: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return f"${count}"

    return re.sub(r"\?", next_number, sql)


class PostgresTx:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    async def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in await self._connection.fetch(numbered(sql), *args)]

    async def run(self, sql: str, *args: Any) -> int:
        status: str = await self._connection.execute(numbered(sql), *args)
        tail = status.rsplit(" ", 1)[-1]
        return int(tail) if tail.isdigit() else 0


class PostgresDatabase:
    dialect = "postgres"

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    @classmethod
    async def connect(cls, url: str, *, size: int = 10) -> PostgresDatabase:
        return cls(await asyncpg.create_pool(url, min_size=1, max_size=size, command_timeout=30))

    async def close(self) -> None:
        await self._pool.close()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[PostgresTx]:
        async with self._pool.acquire() as connection, connection.transaction():
            yield PostgresTx(connection)

    async def migrate(self) -> list[int]:
        """Apply what is missing. The lock lets several pods start together."""
        applied = []
        async with self.transaction() as tx:
            await tx.all("SELECT pg_advisory_xact_lock(7240311)")
            await tx.run("CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY)")
            done = {row["version"] for row in await tx.all("SELECT version FROM migrations")}
            for version, sql_list in MIGRATIONS:
                if version in done:
                    continue
                for sql in sql_list:
                    await tx.run(sql)
                await tx.run("INSERT INTO migrations (version) VALUES (?)", version)
                applied.append(version)
        return applied
