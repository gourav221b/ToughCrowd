"""Model providers that speak the OpenAI chat format.

Groq is the default. Its model names and limits were read from
console.groq.com/docs on 1 January 2027; the app can also ask a provider for
its current list, so these are starting points and not a fixed menu.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Provider:
    id: str
    name: str
    base_url: str
    key_env: str
    key_page: str
    customer_model: str
    judge_model: str
    # Starting pace. Free plans are slow, and a polite pace beats a wall of 429s.
    requests_per_minute: int
    max_tokens_field: str = "max_completion_tokens"
    # Models that accept a strict JSON schema. Others get plain JSON mode.
    strict_json: str | None = None
    low_effort: str | None = None

    def takes_schema(self, model: str) -> bool:
        return bool(self.strict_json and re.search(self.strict_json, model))


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "groq", "Groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "https://console.groq.com/keys",
            customer_model="openai/gpt-oss-20b", judge_model="openai/gpt-oss-120b", requests_per_minute=10,
            strict_json=r"gpt-oss-(20b|120b)$|qwen3\.8|muse-spark", low_effort=r"gpt-oss",
        ),
        Provider(
            "openai", "OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY", "https://platform.openai.com/api-keys",
            customer_model="", judge_model="", requests_per_minute=60, strict_json=r".",
        ),
        Provider(
            "openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
            "https://openrouter.ai/keys", customer_model="", judge_model="", requests_per_minute=20,
            max_tokens_field="max_tokens",
        ),
        Provider(
            "ollama", "Ollama on this machine", "http://host.docker.internal:11434/v1", "OLLAMA_API_KEY",
            "https://ollama.com/download", customer_model="", judge_model="", requests_per_minute=600,
            max_tokens_field="max_tokens",
        ),
    )
}
