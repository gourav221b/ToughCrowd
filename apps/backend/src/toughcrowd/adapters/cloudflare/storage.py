"""A Durable Object's SQLite database behind our Database interface."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from ..sql.schema import statements


class ObjectSql:
    """`ctx.storage.sql` is a JavaScript API.

    Cloudflare's Python kit wraps it and returns plain Python rows. Without that
    wrapper the rows are JavaScript objects, and we take them as JSON text, where
    a missing value cannot turn into something odd.
    """

    def __init__(self, sql: Any) -> None:
        import js

        self._sql = sql
        self._stringify = js.JSON.stringify
        self._null = js.JSON.parse("null")
        self.rows_written = 0

    def _exec(self, sql: str, args: tuple[Any, ...]) -> tuple[list[dict[str, Any]], int]:
        cursor = self._sql.exec(sql, *(self._null if a is None else str(a) if isinstance(a, str) else a for a in args))
        found = cursor.toArray()
        rows = [dict(row) for row in found] if isinstance(found, list) else json.loads(self._stringify(found))
        written = int(cursor.rowsWritten)
        self.rows_written += written
        return rows, written

    def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return self._exec(sql, args)[0]

    def run(self, sql: str, *args: Any) -> int:
        return self._exec(sql, args)[1]


class ObjectTx:
    def __init__(self, sql: ObjectSql) -> None:
        self._sql = sql

    async def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return self._sql.all(sql, *args)

    async def run(self, sql: str, *args: Any) -> int:
        return self._sql.run(sql, *args)


class ObjectDatabase:
    """There is no BEGIN here. Cloudflare saves all writes together as long as
    nothing waits in between, and nothing in our store waits: these methods are
    async in name only. That is also why the store never calls out to a network
    inside a transaction."""

    dialect = "sqlite"

    def __init__(self, sql: ObjectSql) -> None:
        self.sql = sql
        for statement in statements("sqlite", indexes=False):
            sql.run(statement)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[ObjectTx]:
        yield ObjectTx(self.sql)
