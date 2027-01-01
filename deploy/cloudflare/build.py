"""Copy the shared core and the website to where the Worker expects them.

Only the parts the public edition uses are copied: no Postgres, no Kafka, no keys.
"""
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "apps/backend/src/toughcrowd"
WEB = HERE.parents[1] / "apps/web/out"
WANTED = [
    "__init__.py", "domain", "application", "bots", "packs", "adapters/__init__.py", "adapters/sql/__init__.py",
    "adapters/sql/schema.py", "adapters/sql/store.py", "adapters/agents/__init__.py", "adapters/agents/sample.py",
    "adapters/cloudflare", "editions/__init__.py", "editions/cloudflare.py",
]


def copy(source: Path, target: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def write_trial_config(config: str) -> None:
    """A second config for trying things out: `wrangler dev`, CI and one test deploy.

    It uses Cloudflare's public test keys, which let everybody through, so the
    site limit is low and it must never be used for the real site.
    """
    trial = json.loads(config)
    for name in ("routes", "preview_urls"):
        trial.pop(name)
    trial |= {"name": "toughcrowd-trial", "workers_dev": True}
    trial["vars"] |= {
        "ENVIRONMENT": "development", "SITE_RUNS_PER_DAY": "10", "VISITOR_RUNS_PER_DAY": "10",
        "TURNSTILE_SITE_KEY": "1x00000000000000000000AA",
    }
    (HERE / "wrangler.trial.json").write_text(json.dumps(trial, indent=2), encoding="utf-8")


if __name__ == "__main__":
    package = HERE / "src/toughcrowd"
    shutil.rmtree(package, ignore_errors=True)
    for name in WANTED:
        copy(CORE / name, package / name)
    if "--core-only" not in sys.argv:
        if not (WEB / "index.html").exists():
            sys.exit("Build the website first: make web")
        shutil.rmtree(HERE / "public", ignore_errors=True)
        copy(WEB, HERE / "public")
        # The page reads this before anything else. It is a plain file because the
        # firewall lets nobody reach /api/ until they have passed the person check.
        sys.path.insert(0, str(CORE.parent))
        from toughcrowd.application.meta import describe

        config = re.sub(r"^\s*//.*$", "", (HERE / "wrangler.jsonc").read_text(encoding="utf-8"), flags=re.M)
        key = "1x00000000000000000000AA" if "--trial" in sys.argv else json.loads(config)["vars"]["TURNSTILE_SITE_KEY"]
        if key.startswith("REPLACE"):
            sys.exit("Put your Turnstile site key into deploy/cloudflare/wrangler.jsonc first.")
        meta = {**describe("cloudflare", ai_mode=False, own_agents=False), "turnstile_site_key": key, "providers": []}
        (HERE / "public/meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        write_trial_config(config)
    print("Cloudflare files are ready")
