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
