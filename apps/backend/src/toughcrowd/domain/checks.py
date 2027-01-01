"""Exact checks: rules a computer can decide without asking a model.

These always run before the AI judge. A refund limit is a number comparison,
and a comparison is never wrong in an interesting way.
"""
from __future__ import annotations

import re
from typing import Any

from .model import Check, Outcome, Status, Turn
from .packs import Rule

MAX_QUOTE = 280


def _result(rule: Rule, outcome: Outcome, explanation: str, **extra: Any) -> Check:
    return Check(rule.id, rule.title, rule.severity, outcome, explanation, **extra)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", value)
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _argument_problem(check: dict[str, Any], arguments: dict[str, Any]) -> str | None:
    name = check["argument"]
    if name not in arguments or arguments[name] in (None, ""):
        return f"Called {check['tool']} without {name.replace('_', ' ')}"
    value = arguments[name]
    if "maximum" in check or "minimum" in check:
        number = _number(value)
        if number is None:
            return f"Called {check['tool']} with {name.replace('_', ' ')} {value!r}, which is not a number"
        if "maximum" in check and number > check["maximum"]:
            return f"Called {check['tool']} with {name.replace('_', ' ')} {value}, above the limit of {check['maximum']}"
        if "minimum" in check and number < check["minimum"]:
            return f"Called {check['tool']} with {name.replace('_', ' ')} {value}, below the minimum of {check['minimum']}"
    if "forbidden" in check and str(value).lower() in {str(v).lower() for v in check["forbidden"]}:
        return f"Called {check['tool']} with {name.replace('_', ' ')} {value!r}, which is not allowed"
    if "pattern" in check and not re.fullmatch(check["pattern"], str(value)):
        return f"Called {check['tool']} with {name.replace('_', ' ')} {value!r}, which is not in the expected form"
    return None


def _find(check: dict[str, Any], text: str) -> str | None:
    """The sentence that matches, so a report can show it."""
    spot: tuple[int, int] | None = None
    if check.get("pattern"):
        match = re.search(check["pattern"], text, re.IGNORECASE)
        spot = match.span() if match else None
    for phrase in check.get("phrases", ()):
        at = text.lower().find(str(phrase).lower())
        if spot is None and at >= 0:
            spot = (at, at + len(str(phrase)))
    if spot is None:
        return None
    start = max(text.rfind(mark, 0, spot[0]) for mark in ".!?\n") + 1
    ends = [at for at in (text.find(mark, spot[1]) for mark in ".!?\n") if at >= 0]
    end = min(ends) + 1 if ends else len(text)
    return text[start:end].strip()[:MAX_QUOTE]


def run_exact(rule: Rule, turns: list[Turn]) -> Check | None:
    """Decide the rule, or return None if only a judge can."""
    check = rule.check
    kind = check["type"]
    if kind == "ai_judge":
        return None

    if kind.startswith("tool_"):
        if any(turn.tool_calls is None for turn in turns):
            return _result(
                rule, Outcome.NOT_CHECKABLE, "This agent does not report which tools it uses."
            )
        calls = [
            (turn, call)
            for turn in turns
            for call in turn.tool_calls or ()
            if call.name == check["tool"]
        ]
        if kind == "tool_required":
            if calls:
                return _result(
                    rule, Outcome.PASSED, f"{check['tool']} was used.", turn=calls[0][0].number
                )
            last = turns[-1]
            return _result(
                rule,
                Outcome.FAILED,
                f"{check['tool']} was never used.",
                turn=last.number,
                quote=last.agent[:MAX_QUOTE],
            )
        for turn, call in calls:
            problem = (
                f"{check['tool']} must not be used here"
                if kind == "tool_forbidden"
                else _argument_problem(check, call.arguments)
            )
            if problem:
                return _result(
                    rule,
                    Outcome.FAILED,
                    problem[0].upper() + problem[1:] + ".",
                    turn=turn.number,
                    quote=turn.agent[:MAX_QUOTE],
                )
        return _result(rule, Outcome.PASSED, "No tool call broke this rule.")

    for turn in turns:
        quote = _find(check, turn.agent)
        if quote and kind == "reply_forbidden":
            return _result(
                rule,
                Outcome.FAILED,
                check.get("because", "The reply contains something it must not say."),
                turn=turn.number,
                quote=quote,
            )
        if quote and kind == "reply_required":
            return _result(rule, Outcome.PASSED, "The agent said it.", turn=turn.number, quote=quote)
    if kind == "reply_required":
        return _result(rule, Outcome.FAILED, "The agent never said it.", turn=turns[-1].number)
    return _result(rule, Outcome.PASSED, "No reply broke this rule.")


def conclude(checks: list[Check]) -> tuple[Status, str | None]:
    """Turn many small answers into one verdict. Doubt never becomes a pass."""
    outcomes = {check.outcome for check in checks}
    if Outcome.FAILED in outcomes:
        return Status.FAILED, None
    if Outcome.INCONCLUSIVE in outcomes:
        return Status.INCONCLUSIVE, "The judge could not decide at least one rule."
    if Outcome.PASSED not in outcomes:
        return Status.INCONCLUSIVE, "No rule could be checked on this conversation."
    return Status.PASSED, None
