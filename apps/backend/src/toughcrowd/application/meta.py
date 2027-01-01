"""What the website needs to know before it can draw anything."""
from __future__ import annotations

from typing import Any

from ..bots import SAMPLE_BOTS
from ..packs import PACKS


def describe(edition: str, *, ai_mode: bool, own_agents: bool, steps: bool = False) -> dict[str, Any]:
    return {
        "edition": edition,
        "features": {"ai_mode": ai_mode, "own_agents": own_agents, "steps": steps},
        "bots": [
            {
                "id": bot.id,
                "name": bot.name,
                "description": bot.description,
                "planted_flaws": [bot.flaws[flaw] for flaw in sorted(bot.demo_flaws)],
            }
            for bot in SAMPLE_BOTS.values()
        ],
        "packs": [
            {
                "id": pack.id,
                "name": pack.name,
                "description": pack.description,
                "scenarios": len(pack.scenarios),
                "general": pack.general,
            }
            for pack in PACKS.values()
        ],
    }
