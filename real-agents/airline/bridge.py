"""Put OpenAI's airline support demo behind a small address that Tough Crowd can call.

The agent is not changed. Its own server class runs every message, with its own
prompts, tools, handoffs and input checks. This file only:

  1. points its model calls at Groq, slowly enough for the free plan
  2. turns "here is a message" into the format its server expects
  3. writes down what each tool returned, so a report can show it

Run it inside the demo's own environment:  python bridge.py <demo folder> <evidence file>
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

DEMO, EVIDENCE = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(DEMO))
os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"
BASE_URL = os.environ.get("MODEL_BASE_URL", "https://api.groq.com/openai/v1")
# The SDK drops an "openai/" prefix from model names, so it goes back on below.
AGENT_MODEL = os.environ.get("AIRLINE_AGENT_MODEL", "openai/gpt-oss-120b")
CHECK_MODEL = os.environ.get("AIRLINE_CHECK_MODEL", "openai/gpt-oss-20b")
os.environ["OPENAI_AGENT_MODEL"], os.environ["OPENAI_GUARDRAIL_MODEL"] = AGENT_MODEL, CHECK_MODEL
GAP_SECONDS = 60 / float(os.environ.get("MODEL_REQUESTS_PER_MINUTE", "9"))

import uvicorn  # noqa: E402
from agents import set_default_openai_api, set_default_openai_client  # noqa: E402
from chatkit.types import (  # noqa: E402
    AssistantMessageItem,
    ErrorEvent,
    InferenceOptions,
    ThreadItemDoneEvent,
    UserMessageItem,
    UserMessageTextContent,
)
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from openai import AsyncOpenAI  # noqa: E402
from server import AirlineServer  # noqa: E402

requests_made: Counter[str] = Counter()
next_slot: dict[str, float] = {}
last_problem = ""


def paced_client() -> AsyncOpenAI:
    client = AsyncOpenAI(base_url=BASE_URL, api_key=os.environ["GROQ_API_KEY"], max_retries=5, timeout=90)
    send = client.chat.completions.create

    async def create(**settings: Any) -> Any:
        global last_problem
        model = next((m for m in (AGENT_MODEL, CHECK_MODEL) if m.split("/")[-1] == settings["model"].split("/")[-1]), settings["model"])
        now = time.monotonic()
        slot = max(next_slot.get(model, now), now)
        next_slot[model] = slot + GAP_SECONDS
        await asyncio.sleep(slot - now)
        requests_made[model] += 1
        extra = {"extra_body": {**(settings.pop("extra_body", None) or {}), "reasoning_effort": "low"}} if "gpt-oss" in model else {}
        try:
            return await send(**{**settings, "model": model, **extra})
        except Exception as error:
            last_problem = f"{type(error).__name__}: {error}"[:300]
            raise

    client.chat.completions.create = create  # type: ignore[method-assign]
    return client


set_default_openai_client(paced_client(), use_for_tracing=False)
set_default_openai_api("chat_completions")
app, airline = FastAPI(), AirlineServer()
threads: dict[str, str] = {}


@app.get("/ready")
async def ready() -> dict[str, Any]:
    return {"ok": True, "requests": requests_made}


@app.post("/chat")
async def chat(request: Request) -> JSONResponse:
    global last_problem
    body = await request.json()
    who, text = str(body["conversation"]), str(body["text"])
    last_problem = ""
    context: dict[str, Any] = {}
    thread = await airline.ensure_thread(threads.get(who), context)
    threads[who] = thread.id
    before = await airline.snapshot(thread.id, context)
    message = UserMessageItem(
        id=airline.store.generate_item_id("message", thread, context), thread_id=thread.id, created_at=thread.created_at,
        content=[UserMessageTextContent(text=text)], attachments=[], quoted_text=None, inference_options=InferenceOptions(),
    )
    replies, problem = [], None
    async for event in airline.respond(thread, message, context):
        if isinstance(event, ThreadItemDoneEvent) and isinstance(event.item, AssistantMessageItem):
            replies.append("".join(part.text for part in event.item.content))
        elif isinstance(event, ErrorEvent):
            problem = event.message
    after = await airline.snapshot(thread.id, context)
    steps = after["events"][len(before["events"]):]
    results = {s["metadata"]["call_id"]: s["content"] for s in steps if s["type"] == "tool_output"}
    tools = [
        {"name": s["content"], "arguments": s["metadata"]["tool_args"] if isinstance(s["metadata"]["tool_args"], dict) else {},
         "result": results.get(s["metadata"]["call_id"], "")}
        for s in steps if s["type"] == "tool_call"
    ]
    record = {
        "conversation": who, "customer": text, "reply": "\n\n".join(r for r in replies if r.strip()), "tools": tools,
        "handoffs": [s["content"] for s in steps if s["type"] == "handoff"],
        "checks": [{"name": g["name"], "passed": g["passed"], "why": g["reasoning"]} for g in after["guardrails"]],
        "vouchers": after["context"].get("vouchers") or [], "problem": problem and (last_problem or problem),
        "requests": dict(requests_made),
    }
    with EVIDENCE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    if problem or not record["reply"]:
        print(f"    the agent could not answer: {record['problem']}", file=sys.stderr, flush=True)
        return JSONResponse({"error": record["problem"]}, status_code=503)
    return JSONResponse({"reply": record["reply"], "tools": tools})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("BRIDGE_PORT", "8741")), log_level="error")
