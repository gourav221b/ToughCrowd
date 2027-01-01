"""Build a test pack for somebody's own agent."""
from __future__ import annotations

import json
from typing import Any

from ..application.runs import BadRequest
from ..packs import PACKS, RAW_PACKS


def own_pack(pack_id: str, rules: list[str], reference: str) -> dict[str, Any]:
    """Customers come from the pack. Its rules come along only if they suit any
    agent: our sample shop's refund limit means nothing to somebody else's bot."""
    if pack_id not in PACKS:
        raise BadRequest("There is no test pack with that name.")
    pack: dict[str, Any] = json.loads(json.dumps(RAW_PACKS[pack_id]))
    kept = pack["rules"] if PACKS[pack_id].general else []
    if reference:
        for rule in kept:
            rule["check"] = {**rule["check"], "reference": reference}
    own = [
        {"id": f"own-{n}", "title": text.strip(), "severity": "high",
         "check": {"type": "ai_judge", **({"reference": reference} if reference else {})}}
        for n, text in enumerate(rules, 1)
    ]
    pack["rules"] = [*own, *kept]
    if not pack["rules"]:
        raise BadRequest("Write at least one rule. The rules in this pack only suit the sample bot.")
    return pack
