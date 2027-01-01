"""SQLite through Python's own driver: unit tests and the one-process CLI."""
from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from .schema import statements


class SqliteTx:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    async def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in self._connection.execute(sql, args).fetchall()]

    async def run(self, sql: str, *args: Any) -> int:
        return self._connection.execute(sql, args).rowcount


class SqliteDatabase:
    dialect = "sqlite"

    def __init__(self, path: str = ":memory:") -> None:
        self._connection = sqlite3.connect(path, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._lock = asyncio.Lock()
        for statement in statements(self.dialect):
            self._connection.execute(statement)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqliteTx]:
        async with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield SqliteTx(self._connection)
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")
