"""What the use cases need from the outside world.

Each edition supplies its own implementation. Use cases import this file and
never an adapter.
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..domain.model import AgentReply, Check, Conversation, Event, Run, Status, Turn

Clock = Callable[[], int]  # milliseconds since 1970


# ---- database -------------------------------------------------------------


class Tx(Protocol):
    async def all(self, sql: str, *args: Any) -> list[dict[str, Any]]: ...
    async def run(self, sql: str, *args: Any) -> int:
        """Execute a write and return how many rows it changed."""
        ...


class Database(Protocol):
    dialect: str  # "postgres" or "sqlite"

    def transaction(self) -> AbstractAsyncContextManager[Tx]: ...


# ---- talking to agents ----------------------------------------------------


@dataclass(slots=True, frozen=True)
class AgentRequest:
    conversation_id: str
    turn: int
    message: str
    history: Sequence[Turn]
    run_id: str

    @property
    def idempotency_key(self) -> str:
        return f"{self.conversation_id}:{self.turn}"


class AgentClient(Protocol):
    # "always":  repeating a call is harmless (stateless or a sample bot)
    # "with_key": the agent honours an Idempotency-Key header
    # "never":   a repeat might act twice, so we start a fresh conversation
    repeat: str
    # True when the call leaves this process, so a crash can lose the reply.
    remote: bool

    async def reply(self, request: AgentRequest) -> AgentReply: ...


class AgentFactory(Protocol):
    def open(self, run: Run, conversation_id: str) -> Awaitable[AgentClient]: ...


class AgentError(Exception):
    """The agent answered, but with something we cannot use. Not retried."""


class AgentUnavailable(Exception):
    """No usable answer. `delivered` says whether the agent may have acted."""

    def __init__(self, message: str, *, delivered: bool) -> None:
        super().__init__(message)
        self.delivered = delivered


class SlowDown(Exception):
    """A limit was hit, ours or theirs. The message was not processed."""

    def __init__(self, message: str, retry_after_ms: int) -> None:
        super().__init__(message)
        self.retry_after_ms = retry_after_ms


class BudgetSpent(Exception):
    pass


class ModelRejected(Exception):
    """The provider refused the request itself, such as a wrong key. Trying again is pointless."""


class ModelUnavailable(Exception):
    """The model failed or answered with something unusable. Worth a few tries."""


# ---- talking to models ----------------------------------------------------


@dataclass(slots=True, frozen=True)
class ModelRequest:
    messages: list[dict[str, str]]
    max_tokens: int
    temperature: float = 0.0
    schema: dict[str, Any] | None = None
    purpose: str = "customer"


@dataclass(slots=True, frozen=True)
class ModelReply:
    text: str
    tokens_in: int
    tokens_out: int


class ModelClient(Protocol):
    model: str

    async def complete(self, request: ModelRequest) -> ModelReply: ...


class ModelFactory(Protocol):
    def open(self, run: Run, purpose: str, conversation_id: str) -> Awaitable[ModelClient]: ...


class CustomerBrain(Protocol):
    async def next_message(
        self, run: Run, conversation: Conversation, turns: list[Turn]
    ) -> tuple[str | None, dict[str, Any]]: ...


class Judge(Protocol):
    async def decide(
        self, run: Run, conversation: Conversation, turns: list[Turn], rules: list[Any]
    ) -> list[Check]: ...


class RateLimiter(Protocol):
    async def take(self, key: str, per_minute: int) -> int:
        """Use one slot. Returns 0, or how many milliseconds to wait."""
        ...


# ---- events and work ------------------------------------------------------


@dataclass(slots=True, frozen=True)
class Message:
    key: str
    body: dict[str, Any]


class EventBus(Protocol):
    async def publish(self, topic: str, messages: Sequence[Message]) -> None: ...

    def consume(self, topic: str, group: str) -> AbstractAsyncContextManager[AsyncIterator[Delivery]]: ...


@dataclass(slots=True, frozen=True)
class Delivery:
    message: Message
    acknowledge: Callable[[], Awaitable[None]]
    place: dict[str, Any] = field(default_factory=dict)  # where it lay in the topic, for people


# ---- storage --------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class Work:
    """One piece of work. It names the turn it is for, so a late copy of the
    same message cannot start the next turn by accident."""

    conversation_id: str
    kind: str  # "turn" or "judge"
    after_turn: int


@dataclass(slots=True)
class Claim:
    """Permission to work on one conversation until the lease runs out."""

    run: Run
    conversation: Conversation
    turns: list[Turn]
    token: str


class RunStore(Protocol):
    async def create_run(self, run: Run, conversations: list[Conversation], key: str | None) -> Run: ...
    async def run(self, run_id: str) -> Run | None: ...
    async def recent_runs(self, workspace: str, limit: int) -> list[dict[str, Any]]: ...
    async def conversations(self, run_id: str) -> list[Conversation]: ...
    async def conversation(self, conversation_id: str) -> Conversation | None: ...
    async def turns(self, conversation_id: str) -> list[Turn]: ...
    async def checks(self, conversation_id: str) -> list[Check]: ...
    async def dispatch(self, now: int, limit: int) -> list[Work]: ...
    async def claim(self, conversation_id: str, now: int, after_turn: int | None = None) -> Claim | None: ...
    async def save_message(self, claim: Claim, text: str, state: dict[str, Any], sent_at: int | None) -> bool: ...
    async def finish_turn(
        self, claim: Claim, turn: Turn | None, status: Status, *, now: int, reason: str | None = None,
        replacement: Conversation | None = None,
    ) -> bool: ...
    async def put_back(self, claim: Claim, *, next_at: int, failed: bool) -> bool: ...
    async def save_verdict(self, claim: Claim, status: Status, reason: str | None, checks: list[Check], now: int) -> bool: ...
    async def cancel(self, run_id: str, now: int, reason: str | None) -> bool: ...
    async def events_after(self, run_id: str, seq: int, limit: int) -> list[Event]: ...
    async def unpublished(self, limit: int) -> list[Event]: ...
    async def mark_published(self, events: list[Event]) -> None: ...
    async def reserve_tokens(self, run_id: str, amount: int) -> bool: ...
    async def settle_tokens(
        self, run_id: str, conversation_id: str, reserved: int, used_in: int, used_out: int,
        purpose: str, model: str, now: int,
    ) -> None: ...
    async def unavailable_count(self, run_id: str) -> int: ...
