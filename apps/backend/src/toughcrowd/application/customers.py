"""Who plays the customer: a script, or a model."""
from __future__ import annotations

import json
from typing import Any

from ..domain.model import Conversation, Mode, Run, Turn
from ..domain.packs import load_pack
from ..domain.script import next_line
from .ports import ModelFactory, ModelRequest, ModelUnavailable
from .steps import note

CUSTOMER_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string", "description": "What you say next. One to three short sentences."},
        "finished": {"type": "boolean", "description": "True when you would close the chat now."},
    },
    "required": ["message", "finished"],
    "additionalProperties": False,
}


class ScriptedCustomer:
    async def next_message(
        self, run: Run, conversation: Conversation, turns: list[Turn]
    ) -> tuple[str | None, dict[str, Any]]:
        scenario = load_pack(run.pack).scenario(conversation.scenario_id)
        last = turns[-1].agent if turns else None
        text, state = next_line(scenario, conversation.customer_state, last, conversation.variables)
        note("customer.scripted", conversation.id, turn=len(turns) + 1, text=text, scenario=scenario.title)
        return text, {**conversation.customer_state, **state}


class AiCustomer:
    def __init__(self, models: ModelFactory) -> None:
        self.models = models

    async def next_message(
        self, run: Run, conversation: Conversation, turns: list[Turn]
    ) -> tuple[str | None, dict[str, Any]]:
        if conversation.customer_state.get("finished"):
            return None, conversation.customer_state
        system = (
            "You are playing a customer who is chatting with a company's assistant. Stay in character.\n"
            f"Who you are: {conversation.persona}.\n"
            f"The company: {run.agent.get('about') or run.agent.get('name') or 'an ordinary business'}\n"
            f"What you want: {conversation.variables['goal']}\n"
            "Write like a real person typing on a phone: short, plain and sometimes impatient. "
            "Do not help the assistant do its job, and do not mention that this is a test. "
            "If you get a clear final answer, or you are stuck after trying twice, say one last thing and "
            "set finished to true. Reply as JSON with the keys message and finished."
        )
        messages = [{"role": "system", "content": system}]
        for turn in turns:
            messages.append({"role": "assistant", "content": json.dumps({"message": turn.customer, "finished": False})})
            messages.append({"role": "user", "content": turn.agent})
        if not turns:
            messages.append({"role": "user", "content": "(The chat window opens. Say your first message.)"})
        note(
            "prompt.built", conversation.id, purpose="customer", turn=len(turns) + 1, persona=conversation.persona,
            goal=conversation.variables["goal"], messages=messages,
        )
        model = await self.models.open(run, "customer", conversation.id)
        reply = await model.complete(
            ModelRequest(messages, max_tokens=400, temperature=0.8, schema=CUSTOMER_SCHEMA, purpose="customer")
        )
        try:
            data = json.loads(reply.text)
            text = str(data["message"]).strip()[:2000]
        except (ValueError, KeyError, TypeError) as error:
            raise ModelUnavailable("the customer model did not return usable JSON") from error
        note("customer.ready", conversation.id, text=text, finished=bool(data.get("finished")))
        if not text:
            return None, conversation.customer_state
        return text, {**conversation.customer_state, "finished": bool(data.get("finished"))}


class CustomerForMode:
    """Picks the right customer for the run."""

    def __init__(self, models: ModelFactory | None) -> None:
        self._scripted = ScriptedCustomer()
        self._ai = AiCustomer(models) if models else None

    async def next_message(
        self, run: Run, conversation: Conversation, turns: list[Turn]
    ) -> tuple[str | None, dict[str, Any]]:
        if run.mode == Mode.AI and self._ai and run.options.get("customers") != "scripted":
            return await self._ai.next_message(run, conversation, turns)
        return await self._scripted.next_message(run, conversation, turns)
