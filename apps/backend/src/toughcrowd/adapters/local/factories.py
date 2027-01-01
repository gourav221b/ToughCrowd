"""Turn the settings stored with a run into live clients."""
from __future__ import annotations

from typing import Any

from ...application.ports import AgentClient, Clock, ModelRejected, RateLimiter, RunStore
from ...domain.model import Run
from ..agents.remote import HttpAgent, PromptAgent, openai_settings
from ..agents.sample import SampleBotClient
from ..http import HttpClient
from ..models.openai_chat import BudgetedModel, OpenAiChatModel
from ..models.providers import PROVIDERS, Provider
from .vault import Vault, VaultError


def provider_for(provider_id: str, base_url: str) -> Provider:
    if known := PROVIDERS.get(provider_id):
        return known
    return Provider(provider_id, "The model provider", base_url, "", "", "", "", 20, max_tokens_field="max_tokens")


class LocalModels:
    """`run.options` names a key and a model for each purpose."""

    def __init__(
        self, vault: Vault, http: HttpClient, limiter: RateLimiter, store: RunStore, clock: Clock,
        per_minute: int | None,
    ) -> None:
        self._vault, self._http, self._limiter = vault, http, limiter
        self._store, self._clock, self._per_minute = store, clock, per_minute

    async def open(self, run: Run, purpose: str, conversation_id: str) -> BudgetedModel:
        source: dict[str, Any] = run.agent if purpose == "agent" else run.options.get(f"{purpose}_model") or {}
        if not source.get("credential_id") or not source.get("model"):
            raise ModelRejected(f"No model was chosen for the {purpose}.")
        try:
            opened = await self._vault.open(run.workspace, source["credential_id"])
        except VaultError as error:
            raise ModelRejected(f"The API key could not be used: {error}.") from error
        provider = provider_for(opened.provider, opened.base_url)
        model = OpenAiChatModel(
            http=self._http, provider=provider, base_url=opened.base_url, api_key=opened.key,
            model=source["model"], limiter=self._limiter, limit_key=source["credential_id"],
            per_minute=self._per_minute or provider.requests_per_minute, about=conversation_id,
        )
        return BudgetedModel(model, self._store, run, conversation_id, self._clock)


class LocalAgents:
    def __init__(
        self, models: LocalModels, vault: Vault, http: HttpClient, limiter: RateLimiter, think_ms: int
    ) -> None:
        self._models, self._vault, self._http, self._limiter = models, vault, http, limiter
        self._think_ms = think_ms

    async def open(self, run: Run, conversation_id: str) -> AgentClient:
        kind = run.agent["kind"]
        if kind == "sample":
            return SampleBotClient(run.agent["bot"], think_ms=self._think_ms)
        if kind == "prompt":
            return PromptAgent(await self._models.open(run, "agent", conversation_id), run.agent["system_prompt"])
        return await self.http_agent(run.workspace, run.agent)

    async def http_agent(self, workspace: str, settings: dict[str, Any]) -> HttpAgent:
        secrets: dict[str, str] = {}
        if settings.get("credential_id"):
            try:
                opened = await self._vault.open(workspace, settings["credential_id"])
            except VaultError as error:
                raise ModelRejected(f"The agent's key could not be used: {error}.") from error
            if opened.base_url != settings["url"]:
                raise ModelRejected("The agent's key was saved for a different address.")
            secrets["key"] = opened.key
        full = openai_settings(settings) if settings["kind"] == "openai" else settings
        return HttpAgent(self._http, self._limiter, full, secrets)
