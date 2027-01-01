"""The HTTP API of the local edition."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..adapters.agents.template import TemplateError
from ..adapters.http import HttpProblem
from ..adapters.local.factories import provider_for
from ..adapters.models.providers import PROVIDERS
from ..application.meta import describe
from ..application.ports import (
    AgentError,
    AgentRequest,
    AgentUnavailable,
    ModelRejected,
    ModelUnavailable,
    SlowDown,
)
from ..application.runs import BadRequest
from ..application.steps import note, now_us
from ..domain.model import FINAL, Mode, Run
from .packs import own_pack

if TYPE_CHECKING:
    from ..editions.local import App

WORKSPACE = "local"
Key = Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)]


class DemoIn(BaseModel):
    bot: str = Field(max_length=40)


class ModelChoice(BaseModel):
    credential_id: str = Field(max_length=60)
    model: str = Field(min_length=1, max_length=120)


class KeyIn(BaseModel):
    provider: str = Field(max_length=40)
    key: str = Field(min_length=1, max_length=500)
    label: str = Field(default="", max_length=60)
    base_url: str = Field(default="", max_length=300, description="Only for provider 'custom'")
    only_one_run: bool = False


class AgentIn(BaseModel):
    kind: Literal["prompt", "openai", "http"]
    name: str = Field(min_length=1, max_length=80)
    about: str = Field(default="", max_length=600)
    # prompt and openai
    model: str = Field(default="", max_length=120)
    credential_id: str | None = Field(default=None, max_length=60)
    system_prompt: str = Field(default="", max_length=20_000)
    # openai and http
    url: str = Field(default="", max_length=500)
    agent_key: str | None = Field(default=None, max_length=500, description="Stored encrypted, never returned")
    headers: dict[str, str] = Field(default_factory=dict, max_length=20)
    body: Any = None
    reply_text: str = Field(default="$.reply", max_length=200)
    reply_tools: str | None = Field(default=None, max_length=200)
    repeat: Literal["always", "with_key", "never"] = "never"
    requests_per_minute: int = Field(default=30, ge=1, le=600)
    timeout_seconds: int = Field(default=45, ge=1, le=120)


class RunIn(BaseModel):
    agent_id: str = Field(max_length=60)
    pack: str = Field(default="common", max_length=60)
    rules: list[Annotated[str, Field(min_length=5, max_length=300)]] = Field(default_factory=list, max_length=12)
    reference: str = Field(default="", max_length=12_000)
    mode: Mode = Mode.AI
    conversations: int = Field(default=5, ge=1, le=50)
    max_turns: int = Field(default=4, ge=1, le=20)
    token_limit: int = Field(default=60_000, ge=1_000, le=5_000_000)
    customer_model: ModelChoice | None = None
    judge_model: ModelChoice | None = None


def create_api(app: App) -> FastAPI:
    api = FastAPI(title="Tough Crowd", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    settings = app.settings

    @api.middleware("http")
    async def same_site_only(request: Request, call_next: Any) -> Response:
        """Stop other websites from using an API that listens on this machine.

        Checking Host blocks DNS rebinding, and checking Origin blocks a page on
        another site from sending requests with your browser.
        """
        problem = _foreign(request.headers.get("host"), request.headers.get("origin"), settings.allowed_hosts)
        if problem:
            return JSONResponse({"detail": problem}, 403)
        if int(request.headers.get("content-length") or 0) > 64 * 1024:
            return JSONResponse({"detail": "That request is too large."}, 413)
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @api.exception_handler(BadRequest)
    async def bad_request(_: Request, error: BadRequest) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 400)

    @api.get("/healthz")
    async def alive() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/readyz")
    async def ready() -> dict[str, str]:
        async with app.database.transaction() as tx:
            await tx.all("SELECT version FROM migrations")
        await app.redis.ping()
        return {"status": "ready"}

    @api.get("/meta.json", include_in_schema=False)
    @api.get("/api/meta")
    async def meta() -> dict[str, Any]:
        return {
            **describe("local", ai_mode=settings.ai_mode, own_agents=True, steps=app.steps is not None),
            "bus": settings.event_bus,
            "providers": [
                {
                    "id": p.id, "name": p.name, "key_page": p.key_page, "customer_model": p.customer_model,
                    "judge_model": p.judge_model, "requests_per_minute": settings.model_requests_per_minute or p.requests_per_minute,
                }
                for p in PROVIDERS.values()
            ],
        }

    # ---- runs ----

    @api.post("/api/demo-runs", status_code=202)
    async def start_demo(body: DemoIn, key: Key = None) -> dict[str, Any]:
        at = now_us()
        run = (await app.runs.start_demo(body.bot, WORKSPACE, key)).public()
        _note_start(run, at, "/api/demo-runs", body.model_dump(), 20)
        return run

    @api.post("/api/runs", status_code=202)
    async def start_run(body: RunIn, key: Key = None) -> dict[str, Any]:
        at = now_us()
        agent = await app.agents_table.get(WORKSPACE, body.agent_id)
        if agent is None:
            raise HTTPException(404, "That agent does not exist.")
        pack = own_pack(body.pack, body.rules, body.reference)
        options: dict[str, Any] = {"max_turns": body.max_turns, "concurrency": 2 if agent["kind"] == "prompt" else 4}
        if body.mode == Mode.AI:
            if not settings.ai_mode:
                raise BadRequest("AI mode is switched off on this server.")
            if not body.customer_model or not body.judge_model:
                raise BadRequest("Choose a model for the customer and one for the judge.")
            options["customer_model"] = body.customer_model.model_dump()
            options["judge_model"] = body.judge_model.model_dump()
        elif all(rule["check"]["type"] == "ai_judge" for rule in pack["rules"]):
            raise BadRequest("Scripted mode cannot judge rules written in plain words. Use AI mode.")
        run: Run = await app.runs.start(
            workspace=WORKSPACE, title=f"{agent['name']}, {pack['name'].lower()}", mode=body.mode, agent=agent,
            pack=pack, conversations=body.conversations, options=options, token_limit=body.token_limit, key=key,
        )
        used = {agent.get("credential_id"), *(c.credential_id for c in (body.customer_model, body.judge_model) if c)}
        for credential_id in used - {None}:
            await app.vault.tie_to_run(str(credential_id), run.id)
        _note_start(run.public(), at, "/api/runs", body.model_dump(exclude={"reference"}, exclude_none=True), body.conversations)
        return run.public()

    @api.get("/api/runs")
    async def list_runs() -> list[dict[str, Any]]:
        return await app.store.recent_runs(WORKSPACE, 50)

    async def _mine(run_id: str) -> Run:
        run = await app.store.run(run_id)
        if run is None or run.workspace != WORKSPACE:
            raise HTTPException(404, "That run does not exist.")
        return run

    @api.get("/api/runs/{run_id}/steps/{conversation_id}")
    async def get_steps(run_id: str, conversation_id: str) -> dict[str, Any]:
        """What happened inside the system to one conversation. Kept for an hour."""
        await _mine(run_id)
        conversation = await app.store.conversation(conversation_id)
        if conversation is None or conversation.run_id != run_id:
            raise HTTPException(404, "That conversation does not exist.")
        steps = await app.steps.read(run_id, conversation_id) if app.steps else []
        return {"bus": settings.event_bus, "mode": (await _mine(run_id)).mode, "title": conversation.title,
                "finished": conversation.status in FINAL, "steps": steps}

    @api.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        await _mine(run_id)
        snapshot = await app.runs.snapshot(run_id)
        if snapshot is None:
            raise HTTPException(404, "That run does not exist.")
        return snapshot

    @api.post("/api/runs/{run_id}/cancel")
    async def cancel_run(run_id: str) -> dict[str, bool]:
        await _mine(run_id)
        return {"cancelled": await app.store.cancel(run_id, app.runs.clock(), "Stopped by you.")}

    @api.websocket("/api/runs/{run_id}/live")
    async def live(socket: WebSocket, run_id: str, after: int = 0) -> None:
        # Middleware does not see WebSockets, and browsers do not apply the
        # same-origin rule to them, so the check is repeated here.
        if _foreign(socket.headers.get("host"), socket.headers.get("origin"), settings.allowed_hosts):
            await socket.close(1008)
            return
        run = await app.store.run(run_id)
        if run is None or run.workspace != WORKSPACE:
            await socket.close(1008)
            return
        await socket.accept()
        try:
            async with app.nudges.listen(run_id) as channel:
                while True:
                    changes = await app.runs.updates(run_id, after)
                    if changes:
                        after = changes[-1]["seq"]
                        for change in changes:
                            about = change.get("conversation", {}).get("id") or run_id
                            note("live.read", about, seq=change["seq"], type=change["type"])
                        await socket.send_text(json.dumps({"changes": changes}))
                        for change in changes:
                            about = change.get("conversation", {}).get("id") or run_id
                            note("live.sent", about, seq=change["seq"], type=change["type"])
                        if changes[-1]["type"] in ("run.completed", "run.cancelled"):
                            break
                        continue
                    # Wait for a nudge, but look anyway every two seconds.
                    await channel.get_message(timeout=2)
                    await asyncio.sleep(0.03)
            await socket.close()
        except (WebSocketDisconnect, RuntimeError):
            return

    # ---- keys ----

    @api.get("/api/keys")
    async def list_keys() -> list[dict[str, Any]]:
        return [k for k in await app.vault.list(WORKSPACE) if k["provider"] != "agent"]

    @api.post("/api/keys", status_code=201)
    async def save_key(body: KeyIn) -> dict[str, str]:
        provider = PROVIDERS.get(body.provider)
        if body.provider == "custom":
            if urlsplit(body.base_url).scheme not in ("http", "https"):
                raise BadRequest("Enter the address of your model server, such as https://models.example.com/v1")
            provider = provider_for("custom", body.base_url.rstrip("/"))
        if provider is None:
            raise BadRequest("Choose one of the listed providers.")
        key = body.key.strip()
        if re.search(r"\s", key):
            raise BadRequest("That does not look like a key: it contains a space.")
        return {
            "id": await app.vault.save(
                WORKSPACE, label=body.label or (urlsplit(provider.base_url).netloc if body.provider == "custom" else provider.name), provider=provider.id, base_url=provider.base_url,
                key=key, only_one_run=body.only_one_run,
            )
        }

    @api.delete("/api/keys/{credential_id}", status_code=204)
    async def delete_key(credential_id: str) -> None:
        if not await app.vault.delete(WORKSPACE, credential_id):
            raise HTTPException(404, "That key does not exist.")

    @api.get("/api/keys/{credential_id}/models")
    async def list_models(credential_id: str) -> list[str]:
        """Ask the provider what it offers today. This also shows whether the key works."""
        try:
            opened = await app.vault.open(WORKSPACE, credential_id)
            reply = await app.http.request(
                "GET", f"{opened.base_url}/models", headers={"Authorization": f"Bearer {opened.key}"}, timeout=15
            )
        except (HttpProblem, ValueError) as error:
            raise HTTPException(502, f"The provider could not be reached: {error}") from error
        except Exception as error:
            raise HTTPException(404, "That key could not be opened.") from error
        if reply.status in (401, 403):
            raise BadRequest("The provider refused this key.")
        try:
            return sorted(str(m["id"]) for m in json.loads(reply.text)["data"])[:500]
        except (ValueError, KeyError, TypeError) as error:
            raise HTTPException(502, "The provider's answer could not be read.") from error

    # ---- agents ----

    async def _prepare(body: AgentIn, *, temporary: bool) -> dict[str, Any]:
        """Check an agent and swap its key for a reference to the encrypted copy."""
        settings_in = body.model_dump(exclude={"agent_key"})
        if body.kind == "prompt":
            if not body.credential_id or not body.model or not body.system_prompt.strip():
                raise BadRequest("A prompt agent needs a model key, a model and a prompt.")
            return {k: settings_in[k] for k in ("kind", "name", "about", "model", "credential_id", "system_prompt")}
        parts = urlsplit(body.url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise BadRequest("Enter the full address of your agent, starting with https://")
        if body.kind == "http" and not body.body:
            raise BadRequest("Describe the request body, so we know where to put the message.")
        settings_in["credential_id"] = None
        if body.agent_key:
            settings_in["credential_id"] = await app.vault.save(
                WORKSPACE, label=f"Key for {body.name}", provider="agent", base_url=body.url, key=body.agent_key,
                only_one_run=temporary,
            )
        settings_in.pop("system_prompt")
        return settings_in

    @api.post("/api/agents/test")
    async def test_agent(body: AgentIn) -> dict[str, Any]:
        """Send one message and show both the raw answer and what we read from it."""
        if body.kind == "prompt":
            raise BadRequest("A prompt agent needs no connection test. Save it and start a run.")
        agent = await app.agents.http_agent(WORKSPACE, await _prepare(body, temporary=True))
        request = AgentRequest("connection-test", 1, "Hello! What can you help me with?", [], "test")
        raw = ""
        try:
            raw = await agent.raw(request)
            reply = agent.read(raw)
            return {"ok": True, "raw": raw[:4000], "text": reply.text[:2000],
                    "tools": None if reply.tool_calls is None else [c.name for c in reply.tool_calls]}
        except (AgentError, AgentUnavailable, SlowDown, ModelRejected, ModelUnavailable, TemplateError) as error:
            return {"ok": False, "raw": raw[:4000], "problem": str(error)}

    @api.get("/api/agents")
    async def list_agents() -> list[dict[str, Any]]:
        return await app.agents_table.list(WORKSPACE)

    @api.post("/api/agents", status_code=201)
    async def save_agent(body: AgentIn) -> dict[str, str]:
        return {"id": await app.agents_table.save(WORKSPACE, await _prepare(body, temporary=False))}

    @api.delete("/api/agents/{agent_id}", status_code=204)
    async def delete_agent(agent_id: str) -> None:
        if not await app.agents_table.delete(WORKSPACE, agent_id):
            raise HTTPException(404, "That agent does not exist.")

    @api.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    async def unknown(rest: str) -> None:
        raise HTTPException(404, "There is nothing here.")

    if settings.web_dir and Path(settings.web_dir).is_dir():
        _serve_website(api, Path(settings.web_dir))
    return api


def _note_start(run: dict[str, Any], at: int, path: str, body: dict[str, Any], conversations: int) -> None:
    note("api.received", run["id"], at, method="POST", path=path, body=body)
    note("api.saved", run["id"], conversations=conversations, event="run.started")
    note("api.answered", run["id"], status=202, id=run["id"])


def _foreign(host: str | None, origin: str | None, allowed: tuple[str, ...]) -> str | None:
    name = urlsplit(f"//{host or ''}").hostname
    if name not in allowed and "*" not in allowed:
        return "This address is not allowed. Add it to ALLOWED_HOSTS."
    if origin and urlsplit(origin).netloc != host:
        return "Requests from other websites are not allowed."
    return None


def _serve_website(api: FastAPI, folder: Path) -> None:
    policy_file = folder / "csp.txt"
    policy = policy_file.read_text(encoding="utf-8").strip() if policy_file.exists() else "default-src 'self'"

    class Website(StaticFiles):
        async def get_response(self, path: str, scope: Any) -> Response:
            response = await super().get_response(path, scope)
            response.headers["Content-Security-Policy"] = policy
            if path.startswith("_next/static/"):
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response

    api.mount("/", Website(directory=folder, html=True), name="website")
