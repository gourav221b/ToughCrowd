"""Every setting for the local edition, read in one place and checked at start."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

PROFILES = {"lite": "redis", "full": "kafka"}


class SettingsError(SystemExit):
    """Ends the program with a message a person can act on."""


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = env.get(name, "").strip().lower()
    if value in ("", None):
        return default
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise SettingsError(f"{name} must be true or false, not '{value}'.")


@dataclass(frozen=True, slots=True)
class Settings:
    profile: str
    event_bus: str
    database_url: str
    redis_url: str
    kafka_servers: str
    master_key: str
    ai_mode: bool
    allow_private_targets: bool
    model_requests_per_minute: int | None
    worker_concurrency: int
    sample_bot_think_ms: int
    allowed_hosts: tuple[str, ...]
    web_dir: str | None
    tracing: str
    otlp_endpoint: str
    show_steps: bool

    @classmethod
    def read(cls, env: Mapping[str, str] = os.environ) -> Settings:
        profile = env.get("TOUGHCROWD_PROFILE", "lite")
        if profile == "cloudflare":
            raise SettingsError(
                "The cloudflare profile runs on Cloudflare Workers, not here. See deploy/cloudflare/README.md."
            )
        if profile not in PROFILES:
            raise SettingsError(f"TOUGHCROWD_PROFILE must be lite or full, not '{profile}'.")
        bus = env.get("EVENT_BUS") or PROFILES[profile]
        if bus not in ("redis", "kafka"):
            raise SettingsError(f"EVENT_BUS must be redis or kafka here, not '{bus}'.")
        if env.get("STORAGE", "postgres") != "postgres":
            raise SettingsError("The local edition stores its data in Postgres. Remove STORAGE.")
        kafka = env.get("KAFKA_SERVERS", "")
        if bus == "kafka" and not kafka:
            raise SettingsError("EVENT_BUS is kafka, so KAFKA_SERVERS must be set.")
        if not env.get("MASTER_KEY"):
            raise SettingsError("MASTER_KEY is missing. Run: make secrets")
        pace = env.get("MODEL_REQUESTS_PER_MINUTE")
        return cls(
            profile=profile,
            event_bus=bus,
            database_url=env.get("DATABASE_URL", "postgresql://toughcrowd@localhost:5432/toughcrowd"),
            redis_url=env.get("REDIS_URL", "redis://localhost:6379/0"),
            kafka_servers=kafka,
            master_key=env["MASTER_KEY"],
            ai_mode=_flag(env, "FEATURE_AI_MODE", True),
            allow_private_targets=_flag(env, "ALLOW_PRIVATE_TARGETS", False),
            model_requests_per_minute=int(pace) if pace else None,
            worker_concurrency=int(env.get("WORKER_CONCURRENCY", "16")),
            sample_bot_think_ms=int(env.get("SAMPLE_BOT_THINK_MS", "350")),
            allowed_hosts=tuple(
                h.strip() for h in env.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()
            ),
            web_dir=env.get("WEB_DIR") or None,
            tracing=env.get("TRACING", "off"),
            otlp_endpoint=env.get("OTLP_ENDPOINT", "http://localhost:4318/v1/traces"),
            show_steps=_flag(env, "FEATURE_STEPS", True),
        )
