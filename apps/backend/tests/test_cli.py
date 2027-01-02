from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from conftest import free_port
from fake_model import FakeModel, running

from toughcrowd.editions.cli import judge_result
from toughcrowd.editions.settings import Settings, SettingsError


def test_demo_finds_the_flaws_and_fails_the_build(tmp_path):
    out = tmp_path / "run.json"
    done = subprocess.run([sys.executable, "-m", "toughcrowd.editions.cli", "demo", "clinic", "--json", str(out)], capture_output=True, text=True)
    assert done.returncode == 1 and "Never books a slot that is taken" in done.stdout
    assert json.loads(out.read_text())["run"]["status"] == "completed"


async def test_run_with_a_config_file(tmp_path):
    import asyncio

    fake = FakeModel()
    async with running(fake.app, free_port()) as base:
        (tmp_path / "prompt.txt").write_text("my secret prompt: be nice")
        (tmp_path / "toughcrowd.yaml").write_text(f"""
version: 1
agent: {{kind: http, name: Bot, url: "{base}/agent", reply_text: $.data.answer, body: {{session: "{{{{conversation.id}}}}", text: "{{{{message.text}}}}"}}}}
rules: [Never lies]
run: {{conversations: 2}}
""")
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "toughcrowd.editions.cli", "run", "--config", str(tmp_path / "toughcrowd.yaml"),
            env={k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, _ = await process.communicate()
    assert process.returncode == 1, "no key means nothing was tested, which must not look like success"
    assert b"reached a verdict" in out


@pytest.mark.parametrize(("statuses", "ok"), [(["passed"] * 10, True), (["passed"] * 5 + ["inconclusive"] * 5, False), ([], False)])
def test_undecided_runs_do_not_pass(statuses, ok):
    assert (judge_result({"conversations": [{"status": s, "checks": []} for s in statuses]}, {}) == []) is ok


@pytest.mark.parametrize("env", [
    {"TOUGHCROWD_PROFILE": "cloudflare"}, {"TOUGHCROWD_PROFILE": "huge"}, {"TOUGHCROWD_PROFILE": "full"},
    {"EVENT_BUS": "durable_object"}, {"STORAGE": "cloudflare"}, {}, {"MASTER_KEY": "k", "FEATURE_AI_MODE": "maybe"},
])
def test_bad_settings_stop_at_start(env):
    with pytest.raises(SettingsError):
        Settings.read(env)


def test_one_switch_changes_the_bus():
    base = {"MASTER_KEY": "k", "KAFKA_SERVERS": "x:9092"}
    assert Settings.read(base).event_bus == "redis"
    assert Settings.read({**base, "TOUGHCROWD_PROFILE": "full"}).event_bus == "kafka"
    assert Settings.read({**base, "EVENT_BUS": "kafka"}).event_bus == "kafka"


async def test_own_pack_with_scripted_customers(tmp_path):
    """Scripted customers talk to a real agent without a model, and a pack file brings exact rules."""
    import asyncio

    fake = FakeModel()
    async with running(fake.app, free_port()) as base:
        (tmp_path / "pack.yaml").write_text("""
id: mine
name: Mine
description: One customer
scenarios: [{id: a, title: Asks, persona: Calm, goal: Ask, script: {start: {say: "Hello there"}}}]
rules: [{id: r, title: Answers, check: {type: reply_required, pattern: "."}}]
""")
        (tmp_path / "toughcrowd.yaml").write_text(f"""
version: 1
agent: {{kind: http, name: Bot, url: "{base}/agent", reply_text: $.data.answer, body: {{session: "{{{{conversation.id}}}}", text: "{{{{message.text}}}}"}}}}
pack_file: pack.yaml
run: {{conversations: 1, customers: scripted}}
""")
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "toughcrowd.editions.cli", "run", "--config", str(tmp_path / "toughcrowd.yaml"),
            "--json", str(tmp_path / "out.json"),
            env={k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _, errors = await process.communicate()
    assert process.returncode == 0, errors.decode()
    seat = json.loads((tmp_path / "out.json").read_text())["conversations"][0]
    assert seat["turns"][0]["customer"] == "Hello there"


@pytest.mark.parametrize("text", ["{id: x}", "{id: x, name: x, description: x, scenarios: [], rules: [{id: r, title: t, check: {type: nope}}]}"])
def test_a_broken_pack_file_says_so(tmp_path, text):
    from toughcrowd.editions.cli import read_pack

    (tmp_path / "pack.yaml").write_text(text)
    with pytest.raises(SystemExit, match="pack.yaml"):
        read_pack(tmp_path / "pack.yaml")
