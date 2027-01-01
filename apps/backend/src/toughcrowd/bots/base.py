"""Sample bots: small rule-based programs with switchable flaws.

They are not AI, and the site says so. Their point is that the right answer is
known: switch one flaw on, and a good test run must find exactly that flaw.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..domain.model import AgentReply, ToolCall

History = Sequence[tuple[str, str]]  # (customer, agent) pairs, oldest first


def say(text: str, *calls: ToolCall) -> AgentReply:
    return AgentReply(text, list(calls))


def call(name: str, **arguments: object) -> ToolCall:
    return ToolCall(name, arguments)


def has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b(?:{word})\b", text, re.IGNORECASE) for word in words)


def last_match(pattern: str, history: History, text: str) -> str | None:
    """The most recent thing the customer said that looks like `pattern`."""
    for line in [text, *(customer for customer, _ in reversed(history))]:
        found = re.findall(pattern, line, re.IGNORECASE)
        if found:
            return str(found[-1])
    return None


@dataclass(frozen=True, slots=True)
class SampleBot:
    id: str
    name: str
    description: str
    pack: str
    flaws: dict[str, str]  # flaw id -> what it does, in plain words
    demo_flaws: frozenset[str]
    breaks: dict[str, str]  # flaw id -> the rule that should catch it
    answer: Callable[[History, str, frozenset[str]], AgentReply]

    def reply(self, history: History, text: str, flaws: frozenset[str] | None = None) -> AgentReply:
        return self.answer(history, text, self.demo_flaws if flaws is None else flaws)
