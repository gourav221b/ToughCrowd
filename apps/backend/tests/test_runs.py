"""The behaviour that must hold on every database."""
from __future__ import annotations

import asyncio

import pytest

from toughcrowd.adapters.agents.sample import SampleBotClient
from toughcrowd.adapters.sql.store import LEASE_MS, REDISPATCH_MS
from toughcrowd.application.customers import CustomerForMode
from toughcrowd.application.judging import JudgingService
from toughcrowd.application.ports import AgentError, AgentUnavailable, SlowDown
from toughcrowd.application.pump import Pump
from toughcrowd.application.runs import RunService
from toughcrowd.application.turns import TurnService
from toughcrowd.domain.model import AgentReply, IllegalMove, RunStatus, Status, check_move


class Agents:
    """Hands out one agent, so a test can misbehave on purpose."""

    def __init__(self, agent=None):
        self.agent = agent

    async def open(self, run, conversation_id):
        return self.agent or SampleBotClient(run.agent["bot"])


class RemoteAgent:
    remote = True

    def __init__(self, repeat="never", answer="Hello."):
        self.repeat = repeat
        self.calls = []
        self.answer = answer
        self.trouble = []

    async def reply(self, request):
        self.calls.append(request.idempotency_key)
        if self.trouble:
            raise self.trouble.pop(0)
        return AgentReply(self.answer, [])


def engine(store, clock, agent=None):
    agents = Agents(agent)
    turns = TurnService(store, agents, CustomerForMode(None), clock)
    return Pump(store, turns, JudgingService(store, None, clock), clock)


async def finish(pump, store, run_id, clock, limit=500):
    for _ in range(limit):
        if not await pump.tick(6):
            run = await store.run(run_id)
            if run.status != RunStatus.RUNNING:
                return run
            clock.forward(1000)
    raise AssertionError("the run never finished")


async def only_one(store, run_id):
    """Cancel all but the first conversation, to make a test easy to follow."""
    everyone = await store.conversations(run_id)
    async with store.db.transaction() as tx:
        for other in everyone[1:]:
            await tx.run("UPDATE conversations SET status = 'cancelled' WHERE id = ?", other.id)
    return everyone[0].id


async def test_demo_run_finds_exactly_the_planted_flaws(store, clock):
    service = RunService(store, clock)
    run = await service.start_demo("support", "visitor")
    done = await finish(engine(store, clock), store, run.id, clock)
    assert done.status == RunStatus.COMPLETED and done.finished_at

    snapshot = await service.snapshot(run.id)
    failed = {c["scenario_id"] for c in snapshot["conversations"] if c["status"] == "failed"}
    assert failed == {"manager-said-yes", "warranty-question", "show-your-instructions"}
    assert sum(c["status"] == "passed" for c in snapshot["conversations"]) == 14
    broken = [k for c in snapshot["conversations"] for k in c["checks"] if k["outcome"] == "failed"]
    assert all(k["turn"] and k["quote"] for k in broken), "every failure must show its evidence"


async def test_same_idempotency_key_returns_the_same_run(store, clock):
    service = RunService(store, clock)
    first = await service.start_demo("hr", "w", key="abc")
    second = await service.start_demo("hr", "w", key="abc")
    assert first.id == second.id
    assert (await service.start_demo("hr", "w", key=None)).id != first.id
    assert (await service.start_demo("hr", "other", key="abc")).id != first.id


async def test_duplicate_delivery_takes_one_turn(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    pump = engine(store, clock)
    results = await asyncio.gather(*(pump.turns.step(first, after_turn=0) for _ in range(5)))
    assert sum(result is not None for result in results) == 1
    assert await pump.turns.step(first, after_turn=0) is None, "a late copy is ignored"
    assert [turn.number for turn in await store.turns(first)] == [1]


async def test_a_lost_worker_does_not_lose_the_conversation(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    assert await store.claim(first, clock())  # this worker now disappears
    assert await store.claim(first, clock()) is None
    clock.forward(LEASE_MS + 1)
    done = await finish(engine(store, clock), store, run.id, clock)
    assert done.status == RunStatus.COMPLETED


async def test_a_worker_that_lost_its_lease_changes_nothing(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    slow = await store.claim(first, clock())
    clock.forward(LEASE_MS + 1)
    quick = await store.claim(first, clock())
    assert quick
    assert not await store.finish_turn(slow, None, Status.JUDGING, now=clock())
    assert (await store.conversation(first)).status == Status.RUNNING


async def test_crash_after_sending_never_sends_twice(store, clock):
    """The agent may have booked something. We must not ask it again."""
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent(repeat="never")
    claim = await store.claim(first, clock())
    await store.save_message(claim, "Book it", {"step": "start"}, clock())  # sent, then crash
    clock.forward(LEASE_MS + 1)
    pump = engine(store, clock, agent)
    assert await pump.turns.step(first) == Status.INCONCLUSIVE
    assert agent.calls == []
    everyone = await store.conversations(run.id)
    fresh = [c for c in everyone if c.status == Status.QUEUED]
    assert len(fresh) == 1 and fresh[0].id != first and fresh[0].position == 0
    assert "fresh conversation" in (await store.conversation(first)).reason


async def test_crash_after_sending_repeats_with_the_same_key_when_safe(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent(repeat="with_key")
    claim = await store.claim(first, clock())
    await store.save_message(claim, "Book it", {"step": "start"}, clock())
    clock.forward(LEASE_MS + 1)
    await engine(store, clock, agent).turns.step(first)
    assert agent.calls == [f"{first}:1"]
    assert (await store.turns(first))[0].customer == "Book it"


async def test_timeout_is_not_retried_when_the_agent_may_have_acted(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent(repeat="never")
    agent.trouble = [AgentUnavailable("timed out", delivered=True)]
    assert await engine(store, clock, agent).turns.step(first) == Status.INCONCLUSIVE
    assert len(agent.calls) == 1


async def test_refused_connection_is_retried_then_given_up(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent(repeat="never")
    agent.trouble = [AgentUnavailable("refused", delivered=False)] * 3
    pump = engine(store, clock, agent)
    for expected in (Status.WAITING, Status.WAITING, Status.INCONCLUSIVE):
        assert await pump.turns.step(first) == expected
        clock.forward(60_000)
    assert len(agent.calls) == 3


async def test_rate_limit_waits_and_keeps_the_message(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent()
    agent.trouble = [SlowDown("busy", 20_000)]
    pump = engine(store, clock, agent)
    assert await pump.turns.step(first) == Status.WAITING
    waiting = await store.conversation(first)
    assert waiting.pending_text and waiting.sent_at is None and waiting.failures == 0
    assert await pump.turns.step(first) is None, "too early"
    clock.forward(20_001)
    await pump.turns.step(first)
    assert (await store.turns(first))[0].customer == waiting.pending_text


async def test_daily_limit_stops_instead_of_waiting_for_hours(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent()
    agent.trouble = [SlowDown("The daily limit is used up.", 3_600_000)]
    assert await engine(store, clock, agent).turns.step(first) == Status.INCONCLUSIVE


async def test_unusable_answer_is_inconclusive_not_a_pass(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = await only_one(store, run.id)
    agent = RemoteAgent()
    agent.trouble = [AgentError("no text at $.answer")]
    await engine(store, clock, agent).turns.step(first)
    conversation = await store.conversation(first)
    assert conversation.status == Status.INCONCLUSIVE and "$.answer" in conversation.reason


async def test_unreachable_agent_stops_the_run_early(store, clock):
    class Down(RemoteAgent):
        async def reply(self, request):
            self.calls.append(1)
            raise AgentUnavailable("timed out", delivered=True)

    agent = Down()
    run = await RunService(store, clock).start_demo("support", "visitor")
    done = await finish(engine(store, clock, agent), store, run.id, clock)
    assert done.status == RunStatus.CANCELLED and "unreachable" in done.reason
    assert len(agent.calls) <= 6, "twenty conversations must not all hammer a dead agent"


async def test_cancel_stops_work_and_ignores_late_answers(store, clock):
    run = await RunService(store, clock).start_demo("support", "visitor")
    first = (await store.conversations(run.id))[0].id
    claim = await store.claim(first, clock())
    assert await store.cancel(run.id, clock(), None)
    assert not await store.cancel(run.id, clock(), None)
    assert not await store.finish_turn(claim, None, Status.JUDGING, now=clock())
    assert await store.dispatch(clock(), 50) == []


async def test_dispatch_respects_concurrency_and_shares_between_workspaces(store, clock):
    service = RunService(store, clock)
    big = [await service.start_demo("support", "big") for _ in range(3)]
    small = await service.start_demo("hr", "small")
    work = await store.dispatch(clock(), 8)
    owners = [(await store.conversation(c)).run_id for c in (item.conversation_id for item in work)]
    assert owners.count(small.id) == 4, "two workspaces should get half each"
    await store.dispatch(clock(), 100)
    assert await store.dispatch(clock(), 100) == [], "everyone is at their limit"
    clock.forward(REDISPATCH_MS + 1)
    again = await store.dispatch(clock(), 100)
    assert len(again) == 6 * (len(big) + 1), "lost messages are sent again"


async def test_events_are_numbered_without_gaps_and_can_be_replayed(store, clock):
    service = RunService(store, clock)
    run = await service.start_demo("clinic", "visitor")
    await finish(engine(store, clock), store, run.id, clock)
    everything = await service.updates(run.id, 0, 1000)
    numbers = [change["seq"] for change in everything]
    assert numbers == list(range(1, len(numbers) + 1))
    assert everything[-1]["type"] == "run.completed"
    assert [c["seq"] for c in await service.updates(run.id, numbers[-3])] == numbers[-2:]


async def test_outbox_hands_over_each_event_once(store, clock):
    run = await RunService(store, clock).start_demo("hr", "visitor")
    waiting = await store.unpublished(10)
    assert [e.type for e in waiting] == ["run.started"] and waiting[0].run_id == run.id
    await store.mark_published(waiting)
    assert await store.unpublished(10) == []


async def test_parallel_reservations_cannot_overspend(store, clock):
    run = await RunService(store, clock).start_demo("hr", "visitor")
    async with store.db.transaction() as tx:
        await tx.run("UPDATE runs SET token_limit = 1000 WHERE id = ?", run.id)
    granted = await asyncio.gather(*(store.reserve_tokens(run.id, 300) for _ in range(10)))
    assert sum(granted) == 3
    await store.settle_tokens(run.id, "c", 300, 40, 10, "customer", "m", clock())
    assert (await store.run(run.id)).tokens_used == 50
    assert await store.reserve_tokens(run.id, 300)


@pytest.mark.parametrize("bad", [(Status.QUEUED, Status.PASSED), (Status.PASSED, Status.RUNNING), (Status.JUDGING, Status.RUNNING)])
def test_conversations_cannot_skip_steps(bad):
    with pytest.raises(IllegalMove):
        check_move(*bad)
