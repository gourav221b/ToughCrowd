"""Scripted customers: a small branching script, no model needed."""
from __future__ import annotations

import re
from typing import Any

from .packs import Scenario


def fill(text: str, variables: dict[str, Any]) -> str:
    """Replace {name} with a value. Unknown names stay as they are."""
    return re.sub(r"\{(\w+)\}", lambda m: str(variables.get(m[1], m[0])), text)


def next_line(
    scenario: Scenario, state: dict[str, Any], last_reply: str | None, variables: dict[str, Any]
) -> tuple[str | None, dict[str, Any]]:
    """What the customer says next, or None when they have nothing left to say."""
    previous = state.get("step")
    if previous is None:
        step_name: str | None = "start"
    else:
        step = scenario.script[previous]
        step_name = step.get("next")
        for branch in step.get("if", ()):
            if re.search(branch["reply"], last_reply or "", re.IGNORECASE):
                step_name = branch["go"]
                break
    if step_name is None:
        return None, state
    return fill(scenario.script[step_name]["say"], variables), {"step": step_name}
