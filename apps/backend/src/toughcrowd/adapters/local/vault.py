"""Where users' API keys live.

Each key is encrypted with its own random data key, and that data key is
encrypted with the master key. The provider and address are bound into the
encryption: if a row is edited to point somewhere else, the key no longer
opens, so it can never be sent to the new address.
"""
from __future__ import annotations

import base64
import os
import secrets
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ...application.ports import Clock, Database
from ..models.providers import PROVIDERS


class Secret(str):
    """A string that will not print itself by accident."""

    def __repr__(self) -> str:
        return "'***'"


class VaultError(Exception):
    pass


@dataclass(slots=True, frozen=True)
class Opened:
    key: Secret
    provider: str
    base_url: str


def _seal(key: bytes, text: bytes, bound_to: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, text, bound_to)


def _open(key: bytes, box: bytes, bound_to: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(box[:12], box[12:], bound_to)
    except InvalidTag as error:
        raise VaultError("this key cannot be opened for that address") from error


class Vault:
    def __init__(self, database: Database, master_key: str, clock: Clock, environment: dict[str, str]) -> None:
        raw = base64.urlsafe_b64decode(master_key)
        if len(raw) != 32:
            raise VaultError("MASTER_KEY must be 32 bytes in base64. Run: make secrets")
        self._master = raw
        self._db = database
        self._clock = clock
        # Keys from .env show up as ready-made entries that cannot be edited.
        self._from_env = {
            f"env:{p.id}": Opened(Secret(environment[p.key_env]), p.id, p.base_url)
            for p in PROVIDERS.values()
            if environment.get(p.key_env)
        }

    @staticmethod
    def _bound(workspace: str, credential_id: str, provider: str, base_url: str) -> bytes:
        return "\x1f".join((workspace, credential_id, provider, base_url)).encode()

    async def save(
        self, workspace: str, *, label: str, provider: str, base_url: str, key: str, only_one_run: bool = False
    ) -> str:
        credential_id = secrets.token_urlsafe(9)
        bound = self._bound(workspace, credential_id, provider, base_url)
        data_key = os.urandom(32)
        now = self._clock()
        async with self._db.transaction() as tx:
            await tx.run(
                "INSERT INTO credentials (id, workspace, label, provider, base_url, wrapped_key, ciphertext,"
                " expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                credential_id, workspace, label, provider, base_url, _seal(self._master, data_key, bound),
                _seal(data_key, key.encode(), bound), now + 6 * 3_600_000 if only_one_run else None, now,
            )
        return credential_id

    async def list(self, workspace: str) -> list[dict[str, Any]]:
        ready = [
            {"id": cid, "label": f"{PROVIDERS[o.provider].name} key from .env", "provider": o.provider,
             "base_url": o.base_url, "editable": False}
            for cid, o in self._from_env.items()
        ]
        async with self._db.transaction() as tx:
            rows = await tx.all(
                "SELECT id, label, provider, base_url FROM credentials WHERE workspace = ?"
                " AND expires_at IS NULL ORDER BY created_at",
                workspace,
            )
        return ready + [{**row, "editable": True} for row in rows]

    async def open(self, workspace: str, credential_id: str) -> Opened:
        if credential_id in self._from_env:
            return self._from_env[credential_id]
        async with self._db.transaction() as tx:
            rows = await tx.all(
                "SELECT * FROM credentials WHERE id = ? AND workspace = ? AND (expires_at IS NULL OR expires_at > ?)",
                credential_id, workspace, self._clock(),
            )
        if not rows:
            raise VaultError("that key does not exist any more")
        row = rows[0]
        bound = self._bound(workspace, row["id"], row["provider"], row["base_url"])
        data_key = _open(self._master, bytes(row["wrapped_key"]), bound)
        return Opened(Secret(_open(data_key, bytes(row["ciphertext"]), bound).decode()), row["provider"], row["base_url"])

    async def tie_to_run(self, credential_id: str, run_id: str) -> None:
        async with self._db.transaction() as tx:
            await tx.run(
                "UPDATE credentials SET run_id = ? WHERE id = ? AND expires_at IS NOT NULL", run_id, credential_id
            )

    async def forget_run_keys(self, run_id: str) -> None:
        async with self._db.transaction() as tx:
            await tx.run(
                "DELETE FROM credentials WHERE expires_at IS NOT NULL AND (run_id = ? OR expires_at < ?)",
                run_id, self._clock(),
            )

    async def delete(self, workspace: str, credential_id: str) -> bool:
        async with self._db.transaction() as tx:
            return bool(
                await tx.run("DELETE FROM credentials WHERE id = ? AND workspace = ?", credential_id, workspace)
            )
