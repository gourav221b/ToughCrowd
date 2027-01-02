"""Run a test from the command line or CI, in one process and with no servers.

    toughcrowd run --config toughcrowd.yaml
    toughcrowd demo support

Keys come from environment variables and are never written anywhere.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from ..adapters.local.factories import LocalAgents, LocalModels
from ..adapters.local.safe_http import SafeHttp
from ..adapters.local.vault import Opened, Secret, VaultError
from ..adapters.models.providers import PROVIDERS
from ..adapters.sql.sqlite import SqliteDatabase
from ..adapters.sql.store import SqlRunStore
from ..application.ai_judge import AiJudge
from ..application.customers import CustomerForMode
from ..application.judging import JudgingService
from ..application.pump import Pump
from ..application.runs import RunService
from ..application.turns import TurnService
from ..domain.model import Mode, Run, RunStatus
from ..domain.packs import PackError, load_pack


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class EnvironmentKeys:
    """Stands in for the vault: `env:groq` reads GROQ_API_KEY, `env:NAME@url` any other."""

    async def open(self, workspace: str, credential_id: str) -> Opened:
        name = credential_id.removeprefix("env:")
        if provider := PROVIDERS.get(name):
            variable, base_url, provider_id = provider.key_env, provider.base_url, provider.id
        else:
            variable, _, base_url = name.partition("@")
            provider_id = "agent"
        key = os.environ.get(variable)
        if not key:
            raise VaultError(f"set {variable} first")
        return Opened(Secret(key), provider_id, base_url)


class InProcessPace:
    """The same idea as the Redis limiter, for one process."""

    def __init__(self) -> None:
        self._due: dict[str, float] = {}

    async def take(self, key: str, per_minute: int) -> int:
        gap, now = 60_000 / per_minute, now_ms()
        due = max(self._due.get(key, now), now)
        if due - now > gap * 2:
            return int(due - now - gap * 2) + 1
        self._due[key] = due + gap
        return 0


def _build(http: SafeHttp) -> tuple[SqlRunStore, RunService, Pump]:
    store = SqlRunStore(SqliteDatabase())
    keys: Any = EnvironmentKeys()
    pace = InProcessPace()
    models = LocalModels(keys, http, pace, store, now_ms, None)
    agents = LocalAgents(models, keys, http, pace, think_ms=0)
    turns = TurnService(store, agents, CustomerForMode(models), now_ms)
    return store, RunService(store, now_ms), Pump(store, turns, JudgingService(store, AiJudge(models), now_ms), now_ms)


async def _play(store: SqlRunStore, runs: RunService, pump: Pump, run: Run, quiet: bool) -> dict[str, Any]:
    seen = 0
    while True:
        busy = await pump.tick(8)
        for change in await runs.updates(run.id, seen, 1000):
            seen = change["seq"]
            if change["type"] == "conversation.closed" and not quiet:
                seat = change["conversation"]
                print(f"  {seat['status']:<12} {seat['title']}", file=sys.stderr)
        current = await store.run(run.id)
        if current and current.status != RunStatus.RUNNING:
            break
        if not busy:
            await asyncio.sleep(0.2)
    snapshot = await runs.snapshot(run.id)
    if snapshot is None:
        raise RuntimeError("the run disappeared")
    return snapshot


def _credential(config: dict[str, Any], default: str) -> str:
    return str(config.get("credential", default))


def read_config(path: Path) -> dict[str, Any]:
    import yaml

    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("version") != 1 or "agent" not in config:
        raise SystemExit(f"{path}: this needs 'version: 1' and an 'agent'.")
    return config


def read_pack(path: Path) -> dict[str, Any]:
    """Your own customers and rules, in the same format as the files in `packs/`."""
    import yaml

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        load_pack(raw)
    except (PackError, KeyError, TypeError) as problem:
        raise SystemExit(f"{path}: {problem}") from problem
    return dict(raw)


def customers_from(options: dict[str, Any]) -> str:
    """`scripted` customers follow the pack's scripts and cost no model requests."""
    kind = str(options.get("customers", "ai"))
    if kind not in ("ai", "scripted"):
        raise SystemExit("run.customers must be 'ai' or 'scripted'.")
    return kind


def judge_result(snapshot: dict[str, Any], limits: dict[str, Any]) -> list[str]:
    """Compare a finished run with pass_when. Silence never counts as success."""
    seats = snapshot["conversations"]
    failed = [c for s in seats for c in s["checks"] if c["outcome"] == "failed"]
    decided = sum(s["status"] in ("passed", "failed") for s in seats)
    problems = []
    high = sum(c["severity"] == "high" for c in failed)
    if high > limits.get("high_severity_failures", 0):
        problems.append(f"{high} high-severity failures, allowed {limits.get('high_severity_failures', 0)}")
    allowed = limits.get("failures")
    if allowed is not None and len(failed) > allowed:
        problems.append(f"{len(failed)} failures, allowed {allowed}")
    rate = decided / len(seats) if seats else 0
    wanted = limits.get("completed_rate", 0.9)
    if rate < wanted:
        problems.append(f"only {rate:.0%} of conversations reached a verdict, needed {wanted:.0%}")
    return problems


def summary(snapshot: dict[str, Any], problems: list[str]) -> str:
    counts = Counter(seat["status"] for seat in snapshot["conversations"])
    lines = [
        f"## Tough Crowd: {'failed' if problems else 'passed'}", "",
        ", ".join(f"{counts[s]} {s}" for s in ("passed", "failed", "inconclusive", "cancelled") if counts[s]),
    ]
    lines += [f"- {problem}" for problem in problems]
    for seat in snapshot["conversations"]:
        for check in seat["checks"]:
            if check["outcome"] == "failed":
                lines += ["", f"**{check['title']}** ({check['severity']}), in \"{seat['title']}\", turn {check['turn']}",
                          f"> {(check['quote'] or '').strip()}", "", check["explanation"]]
    return "\n".join(lines) + "\n"


async def _run(arguments: argparse.Namespace) -> int:
    from ..api.packs import own_pack

    http = SafeHttp(allow_private=True)
    store, runs, pump = _build(http)
    limits: dict[str, Any] = {}
    try:
        if arguments.command == "demo":
            run = await runs.start_demo(arguments.bot, "cli")
        else:
            config = read_config(arguments.config)
            limits = config.get("pass_when") or {}
            agent, options = dict(config["agent"]), config.get("run") or {}
            agent.setdefault("name", "Your agent")
            agent["credential_id"] = _credential(agent, "env:groq") if agent["kind"] == "prompt" else agent.get("credential")
            if prompt_file := agent.pop("system_prompt_file", None):
                agent["system_prompt"] = (arguments.config.parent / prompt_file).read_text(encoding="utf-8")
            reference = config.get("reference_file")
            text = (arguments.config.parent / reference).read_text(encoding="utf-8") if reference else ""
            if pack_file := config.get("pack_file"):
                pack = read_pack(arguments.config.parent / pack_file)
            else:
                pack = own_pack(config.get("pack", "common"), config.get("rules") or [], text)
            models = str(options.get("model_credential", "env:groq"))
            groq = PROVIDERS["groq"]
            run = await runs.start(
                workspace="cli", title=agent["name"], mode=Mode.AI, agent=agent,
                pack=pack,
                conversations=int(options.get("conversations", 5)), token_limit=int(options.get("token_limit", 60_000)),
                options={
                    "max_turns": int(options.get("max_turns", 4)), "concurrency": 4,
                    "customers": customers_from(options),
                    "customer_model": {"credential_id": models, "model": options.get("customer_model", groq.customer_model)},
                    "judge_model": {"credential_id": models, "model": options.get("judge_model", groq.judge_model)},
                },
            )
        snapshot = await _play(store, runs, pump, run, arguments.quiet)
    finally:
        await http.close()
    problems = judge_result(snapshot, limits)
    if arguments.json:
        arguments.json.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
    _report(summary(snapshot, problems))
    return 1 if problems else 0


def _report(text: str) -> None:
    print(text)
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf-8") as file:
            file.write(text)


def main() -> None:
    parser = argparse.ArgumentParser(prog="toughcrowd", description="Simulated customers that test your AI agent.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="test your own agent")
    run.add_argument("--config", type=Path, default=Path("toughcrowd.yaml"))
    demo = commands.add_parser("demo", help="test a sample bot, no key needed")
    demo.add_argument("bot", choices=["support", "clinic", "hr"])
    for command in (run, demo):
        command.add_argument("--json", type=Path, help="also write the full result to this file")
        command.add_argument("--quiet", action="store_true")
    sys.exit(asyncio.run(_run(parser.parse_args())))


if __name__ == "__main__":
    main()
