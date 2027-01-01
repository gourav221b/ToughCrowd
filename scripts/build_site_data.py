"""Write the small data files that are built into the website."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/backend/src"))

from toughcrowd.application.meta import describe  # noqa: E402

bots = describe("site", ai_mode=False, own_agents=False)["bots"]
(ROOT / "apps/web/lib/bots.json").write_text(json.dumps(bots, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("site data is ready")
