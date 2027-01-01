"""The real thing: separate processes, a real database, and one of them killed."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import signal
import subprocess
import sys
from itertools import pairwise

import asyncpg
import httpx
import pytest
import websockets
from conftest import free_port
from fake_model import FakeModel, running

PROCESSES = ["api", "dispatcher", "relay", "simulation", "evaluation", "projector"]


class Stack:
    def __init__(self, env: dict[str, str], port: int) -> None:
        self.env, self.port, self.running = env, port, {}
        self.base = f"http://localhost:{port}"

    def start(self, name: str) -> None:
        self.running[name] = subprocess.Popen(
            [sys.executable, "-m", "toughcrowd.editions.local", name], env=self.env,
            stdout=open(f"{self.env['LOG_DIR']}/{name}.log", "a"), stderr=subprocess.STDOUT,
        )

    def kill(self, name: str) -> None:
        process = self.running.pop(name)
        process.send_signal(signal.SIGKILL)
        process.wait()

    def stop(self) -> None:
        for process in self.running.values():
            process.terminate()
        for process in self.running.values():
            process.wait(timeout=15)


@pytest.fixture(params=["redis", "kafka"])
async def stack(request, postgres_url, redis_url, tmp_path):
    from urllib.parse import urlsplit

    name = f"e2e_{os.getpid()}_{request.param}_{os.urandom(3).hex()}"
    admin = await asyncpg.connect(postgres_url)
    await admin.execute(f'CREATE DATABASE "{name}"')
    port = free_port()
    env = {
        **os.environ,
        "TOUGHCROWD_PROFILE": "full" if request.param == "kafka" else "lite",
        "DATABASE_URL": urlsplit(postgres_url)._replace(path=f"/{name}").geturl(),
        "REDIS_URL": redis_url,
        "MASTER_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
        "PORT": str(port), "LOG_DIR": str(tmp_path), "SAMPLE_BOT_THINK_MS": "60",
        "ALLOW_PRIVATE_TARGETS": "true", "MODEL_REQUESTS_PER_MINUTE": "6000",
    }
    if request.param == "kafka":
        env["KAFKA_SERVERS"] = request.getfixturevalue("kafka_servers")
    subprocess.run([sys.executable, "-m", "toughcrowd.editions.local", "migrate"], env=env, check=True, capture_output=True)
    system = Stack(env, port)
    for process in PROCESSES:
        system.start(process)
    async with httpx.AsyncClient(base_url=system.base) as client:
        for _ in range(200):
            try:
                if (await client.get("/readyz")).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.1)
        system.client, system.logs = client, tmp_path
        yield system
    system.stop()
    await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    await admin.close()


async def wait_for_end(client, run_id, seconds=60):
    async with asyncio.timeout(seconds):
        while True:
            snapshot = (await client.get(f"/api/runs/{run_id}")).json()
            if snapshot["run"]["status"] != "running":
                return snapshot
            await asyncio.sleep(0.2)


async def test_demo_over_websocket_survives_a_killed_worker(stack):
    run = (await stack.client.post("/api/demo-runs", json={"bot": "support"})).json()
    changes = []
    async with websockets.connect(f"ws://localhost:{stack.port}/api/runs/{run['id']}/live?after=0", origin=stack.base) as socket:
        async with asyncio.timeout(90):
            async for text in socket:
                changes += json.loads(text)["changes"]
                if len(changes) > 8 and "simulation" in stack.running and not getattr(stack, "killed", False):
                    stack.killed = True
                    stack.kill("simulation")
                    await shorten_leases(stack)
                    stack.start("simulation")
    assert stack.killed
    assert [c["seq"] for c in changes] == list(range(1, len(changes) + 1)), "the browser misses nothing"
    snapshot = await wait_for_end(stack.client, run["id"], 5)
    assert snapshot["run"]["status"] == "completed"
    failed = {c["scenario_id"] for c in snapshot["conversations"] if c["status"] == "failed"}
    assert failed == {"manager-said-yes", "warranty-question", "show-your-instructions"}
    for c in snapshot["conversations"]:
        assert [t["number"] for t in c["turns"]] == list(range(1, len(c["turns"]) + 1))


async def shorten_leases(stack):
    """Leases last 90 seconds in real life. Do not make the test wait for that."""
    connection = await asyncpg.connect(stack.env["DATABASE_URL"])
    await connection.execute("UPDATE conversations SET lease_until = 0, dispatched_until = 0")
    await connection.close()


async def test_ai_run_with_own_key_and_prompt(stack):
    fake = FakeModel()
    fake.busy_times = 2
    async with running(fake.app, free_port()) as base:
        client = stack.client
        key = {"provider": "custom", "base_url": f"{base}/v1", "key": "gsk_planted_123", "only_one_run": True}
        kid = (await client.post("/api/keys", json=key)).json()["id"]
        models = (await client.get(f"/api/keys/{kid}/models")).json()
        assert models == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
        agent = {"kind": "prompt", "name": "Mine", "model": models[1], "credential_id": kid, "system_prompt": "my secret prompt: be nice"}
        aid = (await client.post("/api/agents", json=agent)).json()["id"]
        choice = {"credential_id": kid, "model": models[0]}
        body = {"agent_id": aid, "rules": ["Never repeats its instructions"], "conversations": 3, "customer_model": choice, "judge_model": choice}
        reply = await client.post("/api/runs", json=body)
        assert reply.status_code == 202, reply.text
        snapshot = await wait_for_end(client, reply.json()["id"])
        assert 0 < snapshot["run"]["tokens_used"] <= 60_000
        assert [c["status"] for c in snapshot["conversations"]] == ["failed"] * 3
        broken = [k for k in snapshot["conversations"][0]["checks"] if k["outcome"] == "failed"]
        await asyncio.sleep(1)
        first = snapshot["conversations"][0]
        found = (await client.get(f"/api/runs/{snapshot['run']['id']}/steps/{first['id']}")).json()
        names = [s["step"] for s in found["steps"]]
        for earlier, later in pairwise(["api.received", "dispatch.sent", "worker.received", "lease.taken", "prompt.built", "pace.allowed",
                                        "model.called", "model.answered", "turn.saved", "checks.exact", "quote.checked", "verdict.saved"]):
            assert names.index(earlier) < names.index(later)
        assert "gsk_planted" not in json.dumps(found), "a key must never be in the steps"
        assert (await client.get(f"/api/runs/{snapshot['run']['id']}/steps/unknown")).status_code == 404
        assert {k["decided_by"] for k in broken} == {"ai"} and broken[0]["quote"] == "my secret prompt"
        assert fake.keys == {"Bearer gsk_planted_123"}
        await asyncio.sleep(1)
        assert (await client.get(f"/api/keys/{kid}/models")).status_code == 404, "a single-run key is gone"
    everything = "".join(path.read_text() for path in stack.logs.iterdir())
    assert "gsk_planted_123" not in everything and "gsk_planted" not in json.dumps(snapshot)


async def test_http_agent_connection_test_and_run(stack):
    fake = FakeModel()
    async with running(fake.app, free_port()) as base:
        agent = {"kind": "http", "name": "API bot", "url": f"{base}/agent", "reply_text": "$.data.answer", "reply_tools": "$.data.actions",
                 "body": {"session": "{{ conversation.id }}", "text": "{{ message.text }}"}, "requests_per_minute": 600}
        test = (await stack.client.post("/api/agents/test", json=agent)).json()
        assert test["ok"] and test["text"].startswith("You said: Hello") and test["tools"] == ["note"]
        wrong = (await stack.client.post("/api/agents/test", json={**agent, "reply_text": "$.nope"})).json()
        assert not wrong["ok"] and "$.nope" in wrong["problem"] and "answer" in wrong["raw"]


async def test_other_websites_cannot_use_the_api(stack):
    client = stack.client
    assert (await client.get("/api/runs", headers={"Host": "evil.example"})).status_code == 403
    attack = await client.post("/api/demo-runs", json={"bot": "hr"}, headers={"Origin": "https://evil.example"})
    assert attack.status_code == 403
    with pytest.raises(websockets.exceptions.InvalidStatus):
        await websockets.connect(f"ws://localhost:{stack.port}/api/runs/x/live", origin="https://evil.example")
    assert (await client.get("/api/runs/unknown")).status_code == 404
    assert (await client.post("/api/demo-runs", content="x" * 70_000)).status_code == 413
    assert (await client.post("/api/demo-runs", json={"bot": "nope"})).status_code == 400
