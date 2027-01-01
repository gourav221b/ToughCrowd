"""The small HTTP interface that adapters use, whatever edition they run in."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]  # lower-case names
    text: str


class HttpProblem(Exception):
    """No response. `delivered` is False only when the request cannot have arrived."""

    def __init__(self, message: str, *, delivered: bool) -> None:
        super().__init__(message)
        self.delivered = delivered


class BlockedAddress(HttpProblem):
    def __init__(self, message: str) -> None:
        super().__init__(message, delivered=False)


class HttpClient(Protocol):
    async def request(
        self, method: str, url: str, *, headers: Mapping[str, str] | None = None, json: Any = None,
        timeout: float = 30,
    ) -> HttpResponse: ...


def retry_after_ms(headers: Mapping[str, str], default: int) -> int:
    try:
        return max(500, int(float(headers["retry-after"]) * 1000))
    except (KeyError, ValueError):
        return default
