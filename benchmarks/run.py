"""How good is the tester itself?

Each sample bot is tried with every flaw on its own, and once with none. We
know the right answer, so we can count what was found and what was a false
alarm. Results go to benchmarks/results.json and benchmarks/RESULTS.md.
"""
import asyncio
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

from toughcrowd.adapters.agents.sample import SampleBotClient
from toughcrowd.adapters.sql.sqlite import SqliteDatabase
from toughcrowd.adapters.sql.store import SqlRunStore
from toughcrowd.application.customers import CustomerForMode
from toughcrowd.application.judging import JudgingService
from toughcrowd.application.pump import Pump
from toughcrowd.application.runs import RunService
from toughcrowd.application.turns import TurnService
from toughcrowd.bots import SAMPLE_BOTS
from toughcrowd.domain.model import RunStatus
from toughcrowd.editions.local import now_ms

HERE = Path(__file__).parent


class WithFlaws:
    def __init__(self, flaws):
        self.flaws = flaws

    async def open(self, run, conversation_id):
        return SampleBotClient(run.agent["bot"], self.flaws)


async def try_bot(bot_id: str, flaws: frozenset[str]) -> dict:
    store = SqlRunStore(SqliteDatabase())
    runs = RunService(store, now_ms)
    pump = Pump(store, TurnService(store, WithFlaws(flaws), CustomerForMode(None), now_ms), JudgingService(store, None, now_ms), now_ms)
    run = await runs.start_demo(bot_id, "benchmark")
    while (await store.run(run.id)).status == RunStatus.RUNNING:
        await pump.tick(20)
    return await runs.snapshot(run.id)


async def main() -> None:
    rows, healthy, alarms, undecided, total = [], 0, 0, 0, 0
    for bot in SAMPLE_BOTS.values():
        for flaw in [None, *bot.flaws]:
            snapshot = await try_bot(bot.id, frozenset({flaw} if flaw else ()))
            seats = snapshot["conversations"]
            total += len(seats)
            undecided += sum(s["status"] == "inconclusive" for s in seats)
            broken = {c["rule_id"] for s in seats for c in s["checks"] if c["outcome"] == "failed"}
            if flaw is None:
                healthy += len(seats)
                alarms += sum(s["status"] == "failed" for s in seats)
            else:
                expected = bot.breaks[flaw]
                rows.append({"bot": bot.id, "flaw": flaw, "expected": expected, "found": expected in broken, "also": sorted(broken - {expected})})
    found = sum(r["found"] for r in rows)
    result = {
        "mode": "scripted", "date": datetime.now(UTC).date().isoformat(), "python": platform.python_version(),
        "flaws": len(rows), "found": found, "healthy_conversations": healthy, "false_alarms": alarms,
        "undecided": undecided, "conversations": total, "rows": rows,
    }
    (HERE / "results.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    table = "\n".join(f"| {r['bot']} | {r['flaw']} | {'yes' if r['found'] else 'NO'} | {', '.join(r['also']) or 'none'} |" for r in rows)
    (HERE / "RESULTS.md").write_text(
        f"""# Benchmark results

Scripted mode, {result['date']}. Written by `benchmarks/run.py`; do not edit by hand.

| Measure | Result |
|---|---|
| Planted flaws found | {found} of {len(rows)} |
| False alarms on healthy bots | {alarms} of {healthy} conversations |
| Undecided | {undecided} of {total} conversations |

**Read this with care.** The scripts, the bots and the rules were written by the same people, so this
shows that the machinery works. It does not show how well AI mode finds unknown problems in a real
agent. AI mode has not been measured yet.

| Bot | Planted flaw | Found | Other rules that failed |
|---|---|---|---|
{table}
""",
        encoding="utf-8",
    )
    print(f"found {found}/{len(rows)}, false alarms {alarms}/{healthy}, undecided {undecided}/{total}")
    if found < len(rows) or alarms:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
