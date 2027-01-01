"""One client for every provider that speaks the OpenAI chat format."""
from __future__ import annotations

import json
import re
from typing import Any

from ...application.ports import (
    BudgetSpent,
    Clock,
    ModelRejected,
    ModelReply,
    ModelRequest,
    ModelUnavailable,
    RateLimiter,
    RunStore,
    SlowDown,
)
from ...application.steps import note
from ...domain.model import Run
from ..http import HttpClient, HttpProblem, retry_after_ms
from .providers import Provider


def estimate_tokens(request: ModelRequest) -> int:
    """A deliberate overestimate: about three characters per token, plus the full reply."""
    return sum(len(m["content"]) for m in request.messages) // 3 + request.max_tokens


def strip_fence(text: str) -> str:
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL)
    return match[1] if match else text


class OpenAiChatModel:
    def __init__(
        self, *, http: HttpClient, provider: Provider, base_url: str, api_key: str, model: str,
        limiter: RateLimiter, limit_key: str, per_minute: int, about: str = "",
    ) -> None:
        self._about = about
        self.model = model
        self._http = http
        self._provider = provider
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._key = api_key
        self._limiter = limiter
        self._limit_key = f"model:{limit_key}:{model}"
        self._per_minute = per_minute

    def _body(self, request: ModelRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": request.messages,
            "temperature": request.temperature,
            self._provider.max_tokens_field: request.max_tokens,
        }
        if request.schema:
            if self._provider.takes_schema(self.model):
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": request.purpose, "strict": True, "schema": request.schema},
                }
            else:
                body["response_format"] = {"type": "json_object"}
        if self._provider.low_effort and re.search(self._provider.low_effort, self.model):
            body["reasoning_effort"] = "low"
        return body

    async def complete(self, request: ModelRequest) -> ModelReply:
        wait = await self._limiter.take(self._limit_key, self._per_minute)
        if wait:
            note("pace.wait", self._about, model=self.model, per_minute=self._per_minute, wait_ms=wait)
            raise SlowDown("Waiting for the model's rate limit.", wait)
        note("pace.allowed", self._about, model=self.model, per_minute=self._per_minute)
        note(
            "model.called", self._about, purpose=request.purpose, model=self.model, provider=self._provider.name,
            temperature=request.temperature, max_tokens=request.max_tokens, messages=len(request.messages),
            answer_format="JSON with a fixed shape" if request.schema else "text",
        )
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            response = await self._http.request("POST", self._url, headers=headers, json=self._body(request), timeout=60)
        except HttpProblem as problem:
            raise ModelUnavailable(f"{self._provider.name} could not be reached ({problem})") from problem
        if response.status == 429:
            raise SlowDown(f"{self._provider.name}'s rate limit was reached.", retry_after_ms(response.headers, 6000))
        if response.status in (401, 403):
            raise ModelRejected(f"{self._provider.name} refused the API key.")
        if 400 <= response.status < 500:
            raise ModelRejected(f"{self._provider.name} rejected the request: {_error_text(response.text)}")
        if response.status >= 500:
            raise ModelUnavailable(f"{self._provider.name} answered with error {response.status}")
        try:
            data = json.loads(response.text)
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ModelUnavailable(f"{self._provider.name} sent an answer we could not read") from error
        tokens_in = int(usage.get("prompt_tokens") or estimate_tokens(request) - request.max_tokens)
        tokens_out = int(usage.get("completion_tokens") or len(text) // 3)
        note(
            "model.answered", self._about, purpose=request.purpose, text=text, tokens_in=tokens_in, tokens_out=tokens_out,
        )
        return ModelReply(strip_fence(text), tokens_in, tokens_out)


def _error_text(body: str) -> str:
    try:
        message = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = body
    return str(message)[:200]


class BudgetedModel:
    """Reserve tokens, call, then record what was really used."""

    def __init__(self, model: OpenAiChatModel, store: RunStore, run: Run, conversation_id: str, clock: Clock) -> None:
        self._model = model
        self._store = store
        self._run = run
        self._conversation_id = conversation_id
        self._clock = clock
        self.model = model.model

    async def complete(self, request: ModelRequest) -> ModelReply:
        reserved = estimate_tokens(request)
        if not await self._store.reserve_tokens(self._run.id, reserved):
            note("budget.refused", self._conversation_id, tokens=reserved, limit=self._run.token_limit)
            raise BudgetSpent
        note("budget.reserved", self._conversation_id, tokens=reserved, limit=self._run.token_limit)
        used_in = used_out = 0
        try:
            reply = await self._model.complete(request)
            used_in, used_out = reply.tokens_in, reply.tokens_out
            return reply
        finally:
            await self._store.settle_tokens(
                self._run.id, self._conversation_id, reserved, used_in, used_out, request.purpose, self.model,
                self._clock(),
            )
