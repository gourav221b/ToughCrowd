"""Start many scripted runs at once against a running app and time them.

    make load RUNS=20

It uses sample bots only, so it costs no tokens. Always publish the machine
and the profile together with the numbers.
"""
import argparse
import asyncio
import os
import platform
import statistics
import time

import httpx


async def one(client: httpx.AsyncClient, number: int) -> tuple[float, int]:
    started = time.perf_counter()
    bot = ("support", "clinic", "hr")[number % 3]
    answer = await client.post("/api/demo-runs", json={"bot": bot})
    answer.raise_for_status()
    run_id = answer.json()["id"]
    while True:
        await asyncio.sleep(0.5)
        snapshot = (await client.get(f"/api/runs/{run_id}")).json()
        if snapshot["run"]["status"] != "running":
            turns = sum(len(c["turns"]) for c in snapshot["conversations"])
            unfinished = [c for c in snapshot["conversations"] if c["status"] not in ("passed", "failed")]
            if unfinished:
                raise RuntimeError(f"{len(unfinished)} conversations had no verdict")
            return time.perf_counter() - started, turns


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--url", default="http://localhost:8000")
    options = parser.parse_args()
    async with httpx.AsyncClient(base_url=options.url, timeout=30) as client:
        bus = (await client.get("/meta.json")).json().get("bus")
        started = time.perf_counter()
        results = await asyncio.gather(*(one(client, n) for n in range(options.runs)))
        total = time.perf_counter() - started
    times, turns = [r[0] for r in results], sum(r[1] for r in results)
    print(f"{options.runs} runs, {options.runs * 20} conversations, {turns} turns in {total:.1f} s")
    print(f"{turns / total:.0f} turns a second. A run took {statistics.median(times):.1f} s (median), {max(times):.1f} s (slowest)")
    print(f"bus: {bus}, machine: {os.cpu_count()} CPUs, {platform.system()} {platform.machine()}, Python {platform.python_version()}")


if __name__ == "__main__":
    asyncio.run(main())
