from __future__ import annotations

import json
import secrets
from typing import Any

from ...application.ports import Clock, Database


class AgentsTable:
    def __init__(self, database: Database, clock: Clock) -> None:
        self._db = database
        self._clock = clock

    async def save(self, workspace: str, settings: dict[str, Any]) -> str:
        agent_id = secrets.token_urlsafe(9)
        async with self._db.transaction() as tx:
            await tx.run(
                "INSERT INTO agents (id, workspace, name, settings, created_at) VALUES (?, ?, ?, ?::jsonb, ?)",
                agent_id, workspace, settings["name"], json.dumps(settings), self._clock(),
            )
        return agent_id

    async def list(self, workspace: str) -> list[dict[str, Any]]:
        async with self._db.transaction() as tx:
            rows = await tx.all("SELECT id, settings FROM agents WHERE workspace = ? ORDER BY created_at", workspace)
        return [{"id": row["id"], **json.loads(row["settings"])} for row in rows]

    async def get(self, workspace: str, agent_id: str) -> dict[str, Any] | None:
        async with self._db.transaction() as tx:
            rows = await tx.all("SELECT settings FROM agents WHERE workspace = ? AND id = ?", workspace, agent_id)
        return json.loads(rows[0]["settings"]) if rows else None

    async def delete(self, workspace: str, agent_id: str) -> bool:
        async with self._db.transaction() as tx:
            return bool(await tx.run("DELETE FROM agents WHERE workspace = ? AND id = ?", workspace, agent_id))
