"""Agents that live somewhere else: a prompt and a model, or any JSON API."""
from __future__ import annotations

import json
from typing import Any

from ...application.ports import (
    AgentError,
    AgentRequest,
    AgentUnavailable,
    ModelClient,
    ModelRequest,
    RateLimiter,
    SlowDown,
)
from ...application.steps import note
from ...domain.model import AgentReply
from ..http import HttpClient, HttpProblem, retry_after_ms
from .template import TemplateError, pick, read_tool_calls, render

MAX_REPLY = 16_000


def chat_history(request: AgentRequest) -> list[dict[str, str]]:
    messages = []
    for turn in request.history:
        messages += [{"role": "user", "content": turn.customer}, {"role": "assistant", "content": turn.agent}]
    return [*messages, {"role": "user", "content": request.message}]


class PromptAgent:
    """The agent is a system prompt and a model. It remembers nothing, so a repeat is safe."""

    repeat = "always"
    remote = True

    def __init__(self, model: ModelClient, system_prompt: str) -> None:
        self._model = model
        self._prompt = system_prompt

    async def reply(self, request: AgentRequest) -> AgentReply:
        messages = [{"role": "system", "content": self._prompt}, *chat_history(request)]
        note("prompt.built", request.conversation_id, purpose="agent", turn=request.turn, messages=messages)
        reply = await self._model.complete(ModelRequest(messages, max_tokens=500, temperature=0.3, purpose="agent"))
        if not reply.text.strip():
            raise AgentError("the model returned an empty reply")
        # We only see text here, so tool rules must say "not checkable".
        return AgentReply(reply.text.strip()[:MAX_REPLY], None)


class HttpAgent:
    """Any JSON API, described by a request template and a reply path."""

    remote = True

    def __init__(self, http: HttpClient, limiter: RateLimiter, settings: dict[str, Any], secrets: dict[str, str]) -> None:
        self.repeat = settings.get("repeat", "never")
        self._http = http
        self._limiter = limiter
        self._settings = settings
        self._secrets = {f"secret.{name}": value for name, value in secrets.items()}

    def build(self, request: AgentRequest) -> tuple[dict[str, str], Any]:
        values = {
            "message.text": request.message,
            "conversation.id": request.conversation_id,
            "turn.number": request.turn,
            "history": chat_history(request),
            **self._secrets,
        }
        headers = {name: str(value) for name, value in render(self._settings.get("headers") or {}, values).items()}
        if self.repeat == "with_key":
            headers["Idempotency-Key"] = request.idempotency_key
        return headers, render(self._settings["body"], values)

    def read(self, text: str) -> AgentReply:
        try:
            data = json.loads(text)
        except ValueError as error:
            raise AgentError("the reply was not JSON") from error
        reply = pick(self._settings["reply_text"], data)
        if not isinstance(reply, str) or not reply.strip():
            raise AgentError(f"no text at {self._settings['reply_text']}")
        tools = None
        if path := self._settings.get("reply_tools"):
            tools = read_tool_calls(pick(path, data))
        return AgentReply(reply.strip()[:MAX_REPLY], tools)

    async def raw(self, request: AgentRequest) -> str:
        per_minute = int(self._settings.get("requests_per_minute", 30))
        if wait := await self._limiter.take(f"agent:{self._settings['url']}", per_minute):
            raise SlowDown("Waiting for the agent's rate limit.", wait)
        try:
            headers, body = self.build(request)
        except TemplateError as error:
            raise AgentError(str(error)) from error
        try:
            response = await self._http.request(
                "POST", self._settings["url"], headers=headers, json=body,
                timeout=float(self._settings.get("timeout_seconds", 45)),
            )
        except HttpProblem as problem:
            raise AgentUnavailable(str(problem), delivered=problem.delivered) from problem
        if response.status == 429:
            raise SlowDown("The agent asked us to slow down.", retry_after_ms(response.headers, 5000))
        if response.status >= 500:
            raise AgentUnavailable(f"error {response.status}", delivered=True)
        if response.status >= 300:
            raise AgentError(f"it answered with status {response.status}")
        return response.text

    async def reply(self, request: AgentRequest) -> AgentReply:
        return self.read(await self.raw(request))


def openai_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """An agent with an OpenAI-style endpoint is just a pre-filled HTTP agent."""
    headers = {"Authorization": "Bearer {{ secret.key }}"} if settings.get("credential_id") else {}
    return {
        **settings,
        "url": settings["url"].rstrip("/").removesuffix("/chat/completions") + "/chat/completions",
        "headers": headers,
        "body": {"model": settings.get("model") or "default", "messages": "{{ history }}"},
        "reply_text": "$.choices[0].message.content",
        "reply_tools": "$.choices[0].message.tool_calls",
        "repeat": "always",
    }
