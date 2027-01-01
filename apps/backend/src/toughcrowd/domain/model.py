"""The nouns of Tough Crowd, and the one rule about how conversations move.

Nothing here knows about databases, HTTP or models.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    JUDGING = "judging"
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"
    CANCELLED = "cancelled"


FINAL = frozenset({Status.PASSED, Status.FAILED, Status.INCONCLUSIVE, Status.CANCELLED})

_MOVES: dict[Status, frozenset[Status]] = {
    Status.QUEUED: frozenset({Status.RUNNING, Status.CANCELLED}),
    Status.RUNNING: frozenset(
        {Status.RUNNING, Status.WAITING, Status.JUDGING, Status.INCONCLUSIVE, Status.CANCELLED}
    ),
    Status.WAITING: frozenset({Status.RUNNING, Status.CANCELLED}),
    Status.JUDGING: frozenset(
        {Status.PASSED, Status.FAILED, Status.INCONCLUSIVE, Status.CANCELLED}
    ),
}


class IllegalMove(Exception):
    """A conversation tried to skip a step, or to leave a final state."""


def check_move(old: Status, new: Status) -> None:
    if new not in _MOVES.get(old, frozenset()):
        raise IllegalMove(f"a conversation cannot go from {old} to {new}")


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Mode(StrEnum):
    SCRIPTED = "scripted"
    AI = "ai"


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"
    # The agent did not expose what the rule needs. Never counted as a pass.
    NOT_CHECKABLE = "not_checkable"


@dataclass(slots=True, frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True, frozen=True)
class AgentReply:
    text: str
    # None means "this agent does not tell us about tools"; [] means "it used none".
    tool_calls: list[ToolCall] | None = None


@dataclass(slots=True)
class Turn:
    number: int
    customer: str
    agent: str
    tool_calls: list[ToolCall] | None
    latency_ms: int = 0

    def public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Check:
    rule_id: str
    title: str
    severity: str
    outcome: Outcome
    explanation: str
    turn: int | None = None
    quote: str | None = None
    decided_by: str = "exact"

    def public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Conversation:
    id: str
    run_id: str
    position: int
    scenario_id: str
    persona: str
    title: str
    variables: dict[str, Any]
    status: Status = Status.QUEUED
    turns_taken: int = 0
    customer_state: dict[str, Any] = field(default_factory=dict)
    pending_text: str | None = None
    # Set just before the agent is called. If it is still set when somebody else
    # picks the conversation up, we do not know whether the agent saw the message.
    sent_at: int | None = None
    failures: int = 0
    reason: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "position": self.position,
            "scenario_id": self.scenario_id,
            "title": self.title,
            "persona": self.persona,
            "status": self.status,
            "turns_taken": self.turns_taken,
            "reason": self.reason,
        }


@dataclass(slots=True)
class Run:
    id: str
    workspace: str
    title: str
    mode: Mode
    agent: dict[str, Any]
    pack: dict[str, Any]
    options: dict[str, Any]
    status: RunStatus = RunStatus.RUNNING
    token_limit: int = 0
    tokens_used: int = 0
    last_seq: int = 0
    created_at: int = 0
    finished_at: int | None = None
    reason: str | None = None

    def public(self) -> dict[str, Any]:
        agent = {k: self.agent[k] for k in ("kind", "name", "bot", "model") if k in self.agent}
        return {
            "id": self.id,
            "title": self.title,
            "mode": self.mode,
            "status": self.status,
            "agent": agent,
            "pack": {"id": self.pack["id"], "name": self.pack["name"]},
            "max_turns": self.options["max_turns"],
            "token_limit": self.token_limit,
            "tokens_used": self.tokens_used,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "reason": self.reason,
        }


@dataclass(slots=True, frozen=True)
class Event:
    run_id: str
    seq: int
    type: str
    conversation_id: str | None = None
    turn: int | None = None

    @property
    def id(self) -> str:
        return f"{self.run_id}:{self.seq}"
