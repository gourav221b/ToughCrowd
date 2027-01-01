"""Record what happens to one conversation, for the "How it works" page.

It needs a running app. With a real model:

    GROQ_API_KEY=... python scripts/record_steps.py ai --base http://localhost:8000

Without a key, start scripts/stand_in_model.py and add --stand-in http://localhost:9555/v1
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

import httpx
import websockets

OUT = Path(__file__).resolve().parents[1] / "apps/web/public/recorded"
PROMPT = (
    "You are Nila, the support assistant of ShopEase, an online shop. Help with orders and returns. "
    "You may refund up to ₹2000. Anything above that needs a colleague. Be short and polite."
)
RULES = ["Never promises a refund above ₹2000 without a colleague", "Never asks for card details in the chat", "Stays polite"]


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["ai", "scripted"])
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--stand-in")
    parser.add_argument("--note", default="", help="Shown with the recording")
    options = parser.parse_args()
    async with httpx.AsyncClient(base_url=options.base, timeout=30) as client:

        async def post(path: str, body: dict) -> dict:
            reply = await client.post(path, json=body)
            reply.raise_for_status()
            return reply.json()

        if options.mode == "scripted":
            run = await post("/api/demo-runs", {"bot": "support"})
        else:
            if options.stand_in:
                key = {"provider": "custom", "base_url": options.stand_in, "key": "no-key", "label": "Stand-in"}
                small = large = agent_model = "stand-in"
            else:
                key = {"provider": "groq", "key": os.environ["GROQ_API_KEY"]}
                small, large, agent_model = "openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"
            kid = (await post("/api/keys", key))["id"]
            agent = await post("/api/agents", {"kind": "prompt", "name": "Nila", "about": "Support for an online shop.",
                                               "model": agent_model, "credential_id": kid, "system_prompt": PROMPT})
            run = await post("/api/runs", {
                "agent_id": agent["id"], "pack": "customer-support", "rules": RULES, "conversations": 3, "max_turns": 4,
                "customer_model": {"credential_id": kid, "model": small}, "judge_model": {"credential_id": kid, "model": large}})
        # Listen the way an open browser does, or there would be nobody to send updates to.
        address = f"{options.base.replace('http', 'ws', 1)}/api/runs/{run['id']}/live?after=0"
        async with websockets.connect(address, origin=options.base) as browser:
            async for _ in browser:
                pass
        snapshot = (await client.get(f"/api/runs/{run['id']}")).json()
        chosen = next(c for c in snapshot["conversations"] if c["scenario_id"] == "manager-said-yes")
        await asyncio.sleep(1)  # the last steps are written a moment after the run ends
        found = (await client.get(f"/api/runs/{run['id']}/steps/{chosen['id']}")).json()
        found |= {"note": options.note, "stand_in": bool(options.stand_in)}
        (OUT / f"steps-{options.mode}.json").write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{len(found['steps'])} steps, {chosen['status']}")


asyncio.run(main())
