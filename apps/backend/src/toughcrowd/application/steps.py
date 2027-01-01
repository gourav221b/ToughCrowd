"""Note what happens to a conversation, so that people can watch it.

The code calls `note` at the moment something happens. By default nobody is
listening and the call does nothing. The local edition listens and keeps the
steps for an hour; the "How it works" page draws them.

A note is never needed for the work itself. It must not wait, and it must not
contain a key.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

Listener = Callable[[str, str, dict[str, Any], int], None]

# The website has an explanation for each of these. A test compares both lists.
NAMES = frozenset({
    "api.received", "api.saved", "api.answered",
    "dispatch.chosen", "dispatch.sent",
    "worker.received", "lease.taken", "lease.refused",
    "customer.scripted", "prompt.built", "budget.reserved", "budget.refused", "pace.allowed", "pace.wait",
    "model.called", "model.answered", "customer.ready",
    "message.saved", "agent.called", "agent.answered", "turn.saved", "work.put_back",
    "checks.exact", "judge.answered", "quote.checked", "verdict.saved",
    "relay.read", "relay.sent", "projector.received", "nudge.sent",
    "live.read", "live.sent",
})

_listener: Listener | None = None


def listen(listener: Listener | None) -> None:
    global _listener
    _listener = listener


def now_us() -> int:
    return time.time_ns() // 1000


def note(name: str, about: str, at: int | None = None, **detail: Any) -> None:
    """`about` is a conversation's id, or a run's id for steps that concern all of it.

    `at` is for work that others can react to before we get to note it, such as
    publishing a message: take `now_us()` first, and note it once it worked.
    """
    if _listener is not None:
        _listener(name, about, detail, at or now_us())
