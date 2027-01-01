from typing import Any

from ..domain.packs import Pack, load_pack
from .generated import PACKS as _GENERATED

RAW_PACKS: dict[str, dict[str, Any]] = _GENERATED  # type: ignore[assignment]

PACKS: dict[str, Pack] = {pack_id: load_pack(raw) for pack_id, raw in RAW_PACKS.items()}

__all__ = ["PACKS", "RAW_PACKS"]
