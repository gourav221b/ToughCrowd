"""Take one turn of one conversation.

The order of steps is the whole point of this file:

    claim -> write the customer's message -> note that it is being sent
          -> call the agent -> save the reply and its event together

If the process dies, the next worker can tell how far we got from the row.
"""
from __future__ import annotations

import secrets
import time

from ..domain.model import Conversation, Status, Turn
from .ports import (
    AgentClient,
    AgentError,
    AgentFactory,
    AgentRequest,
    AgentUnavailable,
    BudgetSpent,
    Claim,
    Clock,
    CustomerBrain,
    ModelRejected,
    ModelUnavailable,
    RunStore,
    SlowDown,
)
from .steps import note, now_us

MAX_TRIES = 3
LONGEST_WAIT_MS = 5 * 60_000  # a longer wait means a daily limit, not a busy minute
STOP_RUN_AFTER = 5  # conversations lost to an unreachable agent


def backoff_ms(failures: int) -> int:
    """1s, 2s, 4s..., plus up to a second so that retries do not march in step."""
    return min(30_000, 1000 * 2**failures) + secrets.randbelow(1000)


class TurnService:
    def __init__(self, store: RunStore, agents: AgentFactory, customer: CustomerBrain, clock: Clock) -> None:
        self.store = store
        self.agents = agents
        self.customer = customer
        self.clock = clock

    async def step(self, conversation_id: str, after_turn: int | None = None) -> Status | None:
        claim = await self.store.claim(conversation_id, self.clock(), after_turn)
        if claim is None:
            note("lease.refused", conversation_id, after_turn=after_turn)
            return None  # a duplicate message, or somebody else has it
        note("lease.taken", conversation_id, turns_so_far=len(claim.turns), status=str(claim.conversation.status))
        if claim.conversation.status == Status.JUDGING:
            await self.store.put_back(claim, next_at=0, failed=False)
            return Status.JUDGING
        try:
            return await self._take(claim)
        except SlowDown as limit:
            if limit.retry_after_ms > LONGEST_WAIT_MS:
                return await self._give_up(claim, f"{limit} Try again later.")
            await self.store.put_back(claim, next_at=self.clock() + limit.retry_after_ms, failed=False)
            note("work.put_back", conversation_id, why=str(limit), wait_ms=limit.retry_after_ms)
            return Status.WAITING
        except BudgetSpent:
            return await self._give_up(claim, "The run reached its token limit.")
        except ModelRejected as error:
            return await self._give_up(claim, str(error))
        except ModelUnavailable as error:
            if claim.conversation.failures + 1 >= MAX_TRIES:
                return await self._give_up(claim, f"The model kept failing: {error}.")
            wait = backoff_ms(claim.conversation.failures)
            await self.store.put_back(claim, next_at=self.clock() + wait, failed=True)
            note("work.put_back", conversation_id, why=str(error), wait_ms=wait)
            return Status.WAITING

    async def _take(self, claim: Claim) -> Status:
        run, conversation = claim.run, claim.conversation
        agent = await self.agents.open(run, conversation.id)

        if conversation.sent_at is not None and agent.repeat == "never":
            # An earlier worker called the agent and vanished. The agent may have
            # acted on the message, so sending it again could do it twice.
            return await self._start_over(claim)

        text = conversation.pending_text
        if text is None:
            if len(claim.turns) >= run.options["max_turns"]:
                return await self._finish(claim, None, Status.JUDGING)
            text, state = await self.customer.next_message(run, conversation, claim.turns)
            if text is None:
                if not claim.turns:
                    return await self._give_up(claim, "The customer had nothing to say.")
                return await self._finish(claim, None, Status.JUDGING)
            conversation.customer_state = state

        if agent.remote:
            # Save the words first: if a limit stops us now, we do not pay twice
            # for the same customer message.
            await self.store.save_message(claim, text, conversation.customer_state, None)
        return await self._ask(claim, agent, text)

    async def _ask(self, claim: Claim, agent: AgentClient, text: str) -> Status:
        conversation = claim.conversation
        number = len(claim.turns) + 1
        request = AgentRequest(conversation.id, number, text, claim.turns, claim.run.id)
        if agent.remote and not await self.store.save_message(
            claim, text, conversation.customer_state, self.clock()
        ):
            return Status.CANCELLED
        if agent.remote:
            note("message.saved", conversation.id, turn=number, text=text)
        note("agent.called", conversation.id, turn=number, message=text, kind=claim.run.agent["kind"])
        started = time.perf_counter()
        try:
            reply = await agent.reply(request)
        except AgentError as error:
            return await self._give_up(claim, f"The agent's answer could not be used: {error}")
        except AgentUnavailable as error:
            return await self._retry_or_give_up(claim, agent, error)
        turn = Turn(number, text, reply.text, reply.tool_calls, int((time.perf_counter() - started) * 1000))
        note("agent.answered", conversation.id, turn=number, reply=turn.agent, tools=turn.public()["tool_calls"], took_ms=turn.latency_ms)
        last = number >= claim.run.options["max_turns"]
        return await self._finish(claim, turn, Status.JUDGING if last else Status.RUNNING)

    async def _retry_or_give_up(self, claim: Claim, agent: AgentClient, error: AgentUnavailable) -> Status:
        safe = agent.repeat != "never" or not error.delivered
        if safe and claim.conversation.failures + 1 < MAX_TRIES:
            wait = backoff_ms(claim.conversation.failures)
            await self.store.put_back(claim, next_at=self.clock() + wait, failed=True)
            note("work.put_back", claim.conversation.id, why=f"The agent did not answer: {error}", wait_ms=wait)
            return Status.WAITING
        status = await self._give_up(claim, f"The agent did not answer: {error}")
        if await self.store.unavailable_count(claim.run.id) >= STOP_RUN_AFTER:
            await self.store.cancel(
                claim.run.id, self.clock(), "Stopped early: the agent was unreachable too many times."
            )
        return status

    async def _start_over(self, claim: Claim) -> Status:
        old = claim.conversation
        if old.customer_state.get("restarted"):
            return await self._give_up(claim, "Interrupted twice, so it was not tried again.")
        fresh = Conversation(
            id=secrets.token_urlsafe(12),
            run_id=old.run_id,
            position=old.position,
            scenario_id=old.scenario_id,
            persona=old.persona,
            title=old.title,
            variables=old.variables,
            customer_state={"restarted": True},
        )
        await self.store.finish_turn(
            claim, None, Status.INCONCLUSIVE, now=self.clock(), replacement=fresh,
            reason="Interrupted while the agent was answering. A fresh conversation replaced it.",
        )
        return Status.INCONCLUSIVE

    async def _finish(self, claim: Claim, turn: Turn | None, status: Status) -> Status:
        at = now_us()
        saved = await self.store.finish_turn(claim, turn, status, now=self.clock())
        if saved:
            note(
                "turn.saved", claim.conversation.id, at, turn=turn.number if turn else None, status=str(status),
                event="turn.completed" if turn else None,
            )
        return status if saved else Status.CANCELLED

    async def _give_up(self, claim: Claim, reason: str) -> Status:
        # With nothing said there is nothing to judge; otherwise we still do not
        # judge half a conversation, because silence could look like good behaviour.
        await self.store.finish_turn(claim, None, Status.INCONCLUSIVE, now=self.clock(), reason=reason)
        return Status.INCONCLUSIVE
