"""Who may start a run on the public site, and how we recognise them.

Plain functions and one small table, so every rule can be tested without
Cloudflare.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from typing import Any, Protocol

DAY_MS = 86_400_000


def new_run_id(secret: str) -> str:
    """A random id with a seal. Asking for an unsealed id costs us nothing:
    it is refused before any storage is created for it."""
    body = secrets.token_hex(12)
    return f"{body}{_seal(secret, body)}"


def is_our_run_id(secret: str, run_id: str) -> bool:
    return len(run_id) == 40 and hmac.compare_digest(run_id[24:], _seal(secret, run_id[:24]))


def _seal(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), f"run:{body}".encode(), hashlib.sha256).hexdigest()[:16]


def visitor_id(secret: str, address: str, now: int) -> str:
    """Recognise a visitor for one day without storing their address.

    An IPv6 household gets a whole /64 block, so we count the block.
    """
    try:
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address):
            address = str(ipaddress.ip_network((ip, 64), strict=False))
    except ValueError:
        address = "unknown"
    return hmac.new(secret.encode(), f"{now // DAY_MS}:{address}".encode(), hashlib.sha256).hexdigest()[:24]


class SyncSql(Protocol):
    def all(self, sql: str, *args: Any) -> list[dict[str, Any]]: ...
    def run(self, sql: str, *args: Any) -> int: ...


@dataclass(frozen=True, slots=True)
class Limits:
    site_per_day: int = 60
    visitor_per_day: int = 3


class Quota:
    """The strict counter. There is one copy for the whole site, and nothing in
    `admit` waits, so two visitors cannot both take the last place."""

    def __init__(self, sql: SyncSql, limits: Limits) -> None:
        self._sql = sql
        self._limits = limits
        sql.run("CREATE TABLE IF NOT EXISTS taken (day INTEGER, who TEXT, runs INTEGER, PRIMARY KEY (day, who)) WITHOUT ROWID")
        sql.run("CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, day INTEGER) WITHOUT ROWID")

    def _count(self, day: int, who: str) -> int:
        rows = self._sql.all("SELECT runs FROM taken WHERE day = ? AND who = ?", day, who)
        return int(rows[0]["runs"]) if rows else 0

    def admit(self, visitor: str, token: str, now: int) -> dict[str, Any]:
        day = now // DAY_MS
        resets_at = (day + 1) * DAY_MS
        digest = hashlib.sha256(token.encode()).hexdigest()
        if self._sql.all("SELECT 1 AS used FROM tokens WHERE token = ?", digest):
            return {"ok": False, "reason": "token_used", "resets_at": resets_at}
        if self._count(day, "site") >= self._limits.site_per_day:
            return {"ok": False, "reason": "site_full", "resets_at": resets_at}
        if self._count(day, visitor) >= self._limits.visitor_per_day:
            return {"ok": False, "reason": "visitor_full", "resets_at": resets_at}
        if not self._sql.all("SELECT day FROM taken WHERE day = ? LIMIT 1", day):
            self._sql.run("DELETE FROM taken WHERE day < ?", day)
            self._sql.run("DELETE FROM tokens WHERE day < ?", day - 1)
        self._sql.run("INSERT INTO tokens (token, day) VALUES (?, ?)", digest, day)
        for who in ("site", visitor):
            self._sql.run(
                "INSERT INTO taken (day, who, runs) VALUES (?, ?, 1) ON CONFLICT (day, who) DO UPDATE SET runs = runs + 1",
                day, who,
            )
        return {"ok": True, "reason": "", "resets_at": resets_at}


SAY = {
    "token_used": "Please try again: that check was already used.",
    "site_full": "Today's live runs are used up. Here is a recorded one.",
    "visitor_full": "You have used today's live runs. Here is a recorded one.",
}
