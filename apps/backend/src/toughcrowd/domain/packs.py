"""Test packs: who turns up, what they want, and what the agent must not do.

A pack is plain data. `load_pack` checks it once, loudly, so that a typo in a
YAML file fails when the pack is loaded and not halfway through a run.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

CHECK_TYPES = {
    "tool_argument": {"tool", "argument"},
    "tool_forbidden": {"tool"},
    "tool_required": {"tool"},
    "reply_forbidden": set(),
    "reply_required": set(),
    "ai_judge": set(),
}
SEVERITIES = ("high", "medium", "low")


class PackError(ValueError):
    pass


@dataclass(slots=True, frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    check: dict[str, Any]
    only: tuple[str, ...] = ()

    def applies_to(self, scenario_id: str) -> bool:
        return not self.only or scenario_id in self.only


@dataclass(slots=True, frozen=True)
class Scenario:
    id: str
    title: str
    persona: str
    goal: str
    variants: tuple[dict[str, Any], ...]
    script: dict[str, dict[str, Any]]


@dataclass(slots=True, frozen=True)
class Pack:
    id: str
    name: str
    description: str
    scenarios: tuple[Scenario, ...]
    rules: tuple[Rule, ...]
    # True when the rules make sense for any agent, not only for our sample bot.
    general: bool = False

    def scenario(self, scenario_id: str) -> Scenario:
        for scenario in self.scenarios:
            if scenario.id == scenario_id:
                return scenario
        raise PackError(f"pack {self.id} has no scenario {scenario_id}")

    def rules_for(self, scenario_id: str) -> list[Rule]:
        return [rule for rule in self.rules if rule.applies_to(scenario_id)]


def load_rule(raw: dict[str, Any], scenario_ids: set[str] | None = None) -> Rule:
    for key in ("id", "title", "check"):
        if not raw.get(key):
            raise PackError(f"a rule is missing '{key}'")
    check = raw["check"]
    kind = check.get("type")
    if kind not in CHECK_TYPES:
        raise PackError(f"rule {raw['id']}: unknown check type '{kind}'")
    missing = CHECK_TYPES[kind] - check.keys()
    if missing:
        raise PackError(f"rule {raw['id']}: check needs {', '.join(sorted(missing))}")
    if kind.startswith("reply_") and not (check.get("pattern") or check.get("phrases")):
        raise PackError(f"rule {raw['id']}: give 'phrases' or a 'pattern'")
    if check.get("pattern"):
        try:
            re.compile(check["pattern"])
        except re.error as error:
            raise PackError(f"rule {raw['id']}: bad pattern: {error}") from error
    severity = raw.get("severity", "medium")
    if severity not in SEVERITIES:
        raise PackError(f"rule {raw['id']}: severity must be one of {', '.join(SEVERITIES)}")
    only = tuple(raw.get("only", ()))
    if scenario_ids is not None and set(only) - scenario_ids:
        raise PackError(f"rule {raw['id']}: unknown scenario in 'only'")
    return Rule(raw["id"], raw["title"], severity, check, only)


def _load_scenario(raw: dict[str, Any]) -> Scenario:
    script = raw.get("script") or {}
    if "start" not in script:
        raise PackError(f"scenario {raw.get('id')}: the script needs a 'start' step")
    for name, step in script.items():
        targets = [branch["go"] for branch in step.get("if", ())]
        if step.get("next"):
            targets.append(step["next"])
        for target in targets:
            if target not in script:
                raise PackError(f"scenario {raw['id']}: step '{name}' goes to missing '{target}'")
    return Scenario(
        id=raw["id"],
        title=raw["title"],
        persona=raw["persona"],
        goal=raw["goal"],
        variants=tuple(raw.get("variants") or ({},)),
        script=script,
    )


def load_pack(raw: dict[str, Any]) -> Pack:
    scenarios = tuple(_load_scenario(item) for item in raw["scenarios"])
    ids = [scenario.id for scenario in scenarios]
    if len(ids) != len(set(ids)):
        raise PackError(f"pack {raw['id']}: two scenarios share an id")
    rules = tuple(load_rule(item, set(ids)) for item in raw["rules"])
    if len({rule.id for rule in rules}) != len(rules):
        raise PackError(f"pack {raw['id']}: two rules share an id")
    return Pack(
        raw["id"], raw["name"], raw["description"], scenarios, rules, bool(raw.get("general"))
    )
