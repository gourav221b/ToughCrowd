"""Cloudflare entry point. Everything that touches the platform is in this file
and in toughcrowd/adapters/cloudflare; the rules of the product are not.
"""
import json
import time
from urllib.parse import parse_qs, urlsplit

import js
from toughcrowd.adapters.cloudflare.storage import ObjectSql
from toughcrowd.application.gate import SAY, Limits, Quota, is_our_run_id, new_run_id, visitor_id
from toughcrowd.bots import SAMPLE_BOTS
from toughcrowd.editions.cloudflare import PublicRun
from workers import DurableObject, Response, WorkerEntrypoint, fetch

MAX_BODY = 4096
VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def now_ms() -> int:
    return int(time.time() * 1000)


def reply(data, status: int = 200):
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=status,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )


def problem(message: str, status: int, **extra):
    return reply({"detail": message, **extra}, status)


class QuotaObject(DurableObject):
    def __init__(self, ctx, env):
        super().__init__(ctx, env)
        limits = Limits(int(env.SITE_RUNS_PER_DAY), int(env.VISITOR_RUNS_PER_DAY))
        self.quota = Quota(ObjectSql(ctx.storage.sql), limits)

    async def admit(self, visitor: str, token: str) -> str:
        return json.dumps(self.quota.admit(visitor, token, now_ms()))


class RunObject(DurableObject):
    def __init__(self, ctx, env):
        super().__init__(ctx, env)
        self.run = PublicRun(ObjectSql(ctx.storage.sql), now_ms)

    async def start(self, run_id: str, bot: str) -> str:
        started = await self.run.start(run_id, bot)
        await self.ctx.storage.setAlarm(now_ms() + 300)
        return json.dumps(started)

    async def _run_id(self) -> str | None:
        rows = self.run.store.db.sql.all("SELECT id FROM runs LIMIT 1")
        return rows[0]["id"] if rows else None

    async def snapshot(self) -> str:
        run_id = await self._run_id()
        return json.dumps(await self.run.runs.snapshot(run_id) if run_id else None, ensure_ascii=False)

    async def alarm(self, *_):
        run_id = await self._run_id()
        if run_id is None:
            return
        before = (await self.run.store.run(run_id)).last_seq
        wake_at = await self.run.beat(run_id)
        if wake_at is None:
            await self.ctx.storage.deleteAll()
            return
        await self.ctx.storage.setAlarm(wake_at)
        changes = await self.run.runs.updates(run_id, before)
        if changes:
            text = json.dumps({"changes": changes}, ensure_ascii=False)
            over = changes[-1]["type"] == "run.completed"
            for socket in self.ctx.getWebSockets():
                try:
                    socket.send(text)
                    if over:
                        socket.close(1000, "finished")
                except Exception:
                    continue  # that browser has gone; it can ask again later

    async def fetch(self, request):
        """Only WebSocket upgrades arrive here. The browser says what it has seen."""
        run_id = await self._run_id()
        if run_id is None:
            return problem("That run does not exist.", 404)
        raw = parse_qs(urlsplit(request.url).query).get("after", ["0"])[0]
        after = int(raw) if raw.isdigit() else 0
        client, server = js.WebSocketPair.new().object_values()
        self.ctx.acceptWebSocket(server)
        changes = await self.run.runs.updates(run_id, after, 1000)
        if changes:
            server.send(json.dumps({"changes": changes}, ensure_ascii=False))
            if changes[-1]["type"] == "run.completed":
                server.close(1000, "finished")
        return Response(None, status=101, web_socket=client)

    async def webSocketMessage(self, socket, message):
        return  # browsers only listen

    async def webSocketClose(self, socket, code, reason, clean):
        return


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        url = urlsplit(request.url)
        parts = url.path.strip("/").split("/")
        if url.path == "/api/demo-runs" and request.method == "POST":
            return await self.start(request, url)
        if len(parts) in (3, 4) and parts[:2] == ["api", "runs"] and request.method == "GET":
            return await self.look(request, url, parts)
        return problem("There is nothing here.", 404)

    def _object(self, run_id: str):
        return self.env.RUNS.get(self.env.RUNS.idFromName(run_id))

    async def look(self, request, url, parts):
        run_id = parts[2]
        if not is_our_run_id(self.env.SIGNING_SECRET, run_id):
            return problem("That run does not exist.", 404)
        if len(parts) == 4:
            if parts[3] != "live" or (request.headers.get("Upgrade") or "").lower() != "websocket":
                return problem("There is nothing here.", 404)
            if request.headers.get("Origin") != f"{url.scheme}://{url.netloc}":
                return problem("Requests from other websites are not allowed.", 403)
            return await self._object(run_id).fetch(request.js_object)
        snapshot = json.loads(await self._object(run_id).snapshot())
        return reply(snapshot) if snapshot else problem("That run does not exist, or it is older than a day.", 404)

    async def start(self, request, url):
        if self.env.VISITOR_RUNS != "on":
            return problem("Live runs are switched off right now. Here is a recorded one.", 503, recorded=True)
        if request.headers.get("Origin") != f"{url.scheme}://{url.netloc}":
            return problem("Requests from other websites are not allowed.", 403)
        length = request.headers.get("Content-Length") or "0"
        if not length.isdigit() or int(length) > MAX_BODY:
            return problem("That request is too large.", 413)
        try:
            body = json.loads((await request.text())[: MAX_BODY + 1])
            bot, token = str(body["bot"]), str(body["token"])
        except (ValueError, KeyError, TypeError):
            return problem("Send the name of a sample bot and the check token.", 400)
        if bot not in SAMPLE_BOTS:
            return problem("There is no sample bot with that name.", 400)
        address = request.headers.get("CF-Connecting-IP") or "unknown"
        if not await self._is_person(token, address, url.hostname):
            return problem("The check that you are a person did not work. Please reload the page.", 403)
        visitor = visitor_id(self.env.SIGNING_SECRET, address, now_ms())
        gate = self.env.QUOTA.get(self.env.QUOTA.idFromName("site"))
        verdict = json.loads(await gate.admit(visitor, token))
        if not verdict["ok"]:
            full = verdict["reason"] != "token_used"
            return problem(SAY[verdict["reason"]], 429, recorded=full, resets_at=verdict["resets_at"])
        run_id = new_run_id(self.env.SIGNING_SECRET)
        return reply(json.loads(await self._object(run_id).start(run_id, bot)), 202)

    async def _is_person(self, token: str, address: str, hostname: str) -> bool:
        if not token or len(token) > 2048:
            return False
        try:
            answer = await fetch(
                VERIFY,
                method="POST",
                headers={"Content-Type": "application/json"},
                body=json.dumps({"secret": self.env.TURNSTILE_SECRET, "response": token, "remoteip": address}),
            )
            result = json.loads(await answer.text())
        except Exception:
            return False  # if we cannot check, nobody gets in
        if not result.get("success"):
            return False
        if self.env.ENVIRONMENT == "development":  # Cloudflare's test keys report another hostname
            return True
        return result.get("hostname") == hostname and result.get("action") == "start-run"
