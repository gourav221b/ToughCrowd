// Runs the real Worker code in Pyodide, the Python that Cloudflare uses, with
// small stand-ins for the platform. It proves the code works in that Python and
// how much work a run does. It does not prove Cloudflare's own services behave:
// `make cloudflare-dev` and the smoke test after a deploy do that.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "../src");
const ORIGIN = "https://toughcrowd.example";

const WORKERS = `
import json
class DurableObject:
    def __init__(self, ctx, env):
        self.ctx, self.env = ctx, env
class WorkerEntrypoint:
    def __init__(self, ctx, env):
        self.ctx, self.env = ctx, env
class Response:
    def __init__(self, body, status=200, headers=None, web_socket=None):
        self.body, self.status, self.headers, self.web_socket = body, status, headers or {}, web_socket
class _Answer:
    def __init__(self, text): self._text = text
    async def text(self): return self._text
verify = {"success": True, "hostname": "toughcrowd.example", "action": "start-run"}
async def fetch(url, **options):
    return _Answer(json.dumps(verify))
`;

const DRIVER = `
import json, sys, time
import js, workers, worker

class Headers(dict):
    def get(self, name, default=None): return super().get(name.lower(), default)
class Request:
    def __init__(self, method, path, headers=None, body=""):
        self.method, self.url, self._body = method, "${ORIGIN}" + path, body
        self.headers = Headers({k.lower(): v for k, v in (headers or {}).items()})
        self.js_object = self
    async def text(self): return self._body

class Cursor:
    def __init__(self, cursor): self._cursor = cursor
    def toArray(self): return [dict(json.loads(js.JSON.stringify(row))) for row in self._cursor.toArray()]
    @property
    def rowsWritten(self): return self._cursor.rowsWritten
class Sql:
    """Like Cloudflare's own wrapper: rows arrive as Python lists, not as JavaScript ones."""
    def __init__(self): self._sql = js.newSql()
    def exec(self, *args): return Cursor(self._sql.exec(*args))
class Storage:
    def __init__(self): self.sql, self.alarm_at, self.deleted = Sql(), None, False
    async def setAlarm(self, at): self.alarm_at = at
    async def deleteAll(self): self.deleted = True
class Ctx:
    def __init__(self): self.storage, self.sockets = Storage(), []
    def acceptWebSocket(self, socket): self.sockets.append(socket)
    def getWebSockets(self): return list(self.sockets)
class Namespace:
    def __init__(self, kind, env): self.kind, self.env, self.objects = kind, env, {}
    def idFromName(self, name): return name
    def get(self, name):
        if name not in self.objects: self.objects[name] = self.kind(Ctx(), self.env)
        return self.objects[name]
class Env:
    ENVIRONMENT, VISITOR_RUNS = "production", "on"
    SITE_RUNS_PER_DAY, VISITOR_RUNS_PER_DAY = "4", "3"
    SIGNING_SECRET, TURNSTILE_SECRET, TURNSTILE_SITE_KEY = "s" * 32, "t", "k"
env = Env()
env.RUNS, env.QUOTA = Namespace(worker.RunObject, env), Namespace(worker.QuotaObject, env)
site = worker.Default(None, env)

async def ask(method, path, headers=None, body=""):
    answer = await site.fetch(Request(method, path, headers, body))
    return json.dumps({"status": answer.status, "body": json.loads(answer.body) if answer.body else None, "headers": answer.headers})

async def play(run_id):
    thing = env.RUNS.objects[run_id]
    slowest, beats = 0, 0
    while True:
        started = time.perf_counter()
        await thing.alarm()
        slowest, beats = max(slowest, time.perf_counter() - started), beats + 1
        snap = json.loads(await thing.snapshot())
        if snap["run"]["status"] != "running": break
        # Pretend the clock reached the alarm, without waiting for it.
        js.forward(450)
    return json.dumps({"beats": beats, "slowest_ms": slowest * 1000, "rows": thing.run.store.db.sql.rows_written, "snapshot": snap})
`;

async function start() {
  const py = await loadPyodide();
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
  for (const file of walk(SRC).filter((f) => f.endsWith(".py"))) {
    const target = `/app/${relative(SRC, file)}`;
    py.FS.mkdirTree(dirname(target));
    py.FS.writeFile(target, readFileSync(file));
  }
  py.FS.writeFile("/app/workers.py", WORKERS);
  globalThis.newSql = () => {
    const db = new DatabaseSync(":memory:");
    const total = () => Number(db.prepare("SELECT total_changes() AS n").get().n);
    return {
      exec(sql, ...args) {
        assert.ok(!args.includes(undefined), `an undefined value reached SQL: ${sql}`);
        const before = total();
        const rows = db.prepare(sql).all(...args);
        return { toArray: () => rows, rowsWritten: total() - before };
      },
    };
  };
  globalThis.forward = (ms) => py.runPython(`worker.now_ms.skew += ${ms}`);
  globalThis.WebSocketPair = class {
    constructor() {
      const sent = [];
      this[0] = { client: true };
      this[1] = { sent, closed: null, send: (t) => sent.push(t), close(code) { this.closed = code; } };
      globalThis.lastSocket = this[1];
    }
  };
  py.runPython(`
import sys; sys.path.insert(0, "/app")
import time, worker
def skewed(): return int(time.time() * 1000) + skewed.skew
skewed.skew = 0
worker.now_ms = skewed
`);
  py.runPython(DRIVER);
  const call = async (name, ...args) => JSON.parse(await py.globals.get(name)(...args.map((a) => py.toPy(a))));
  return { py, ask: (...a) => call("ask", ...a), play: (id) => call("play", id) };
}

const headers = { Origin: ORIGIN, "CF-Connecting-IP": "203.0.113.9" };
const body = (token, bot = "support") => JSON.stringify({ bot, token });
const site = await start();

test("a visitor's run finishes, finds the planted flaws and stays within its budget", async () => {
  const started = await site.ask("POST", "/api/demo-runs", headers, body("t1"));
  assert.equal(started.status, 202);
  const id = started.body.id;
  const live = await site.ask("GET", `/api/runs/${id}/live?after=0`, { ...headers, Upgrade: "websocket" });
  assert.equal(live.status, 101);
  const socket = globalThis.lastSocket;
  const result = await site.play(id);
  const failed = new Set(result.snapshot.conversations.filter((c) => c.status === "failed").map((c) => c.scenario_id));
  assert.deepEqual([...failed].sort(), ["manager-said-yes", "show-your-instructions", "warranty-question"]);
  const numbers = socket.sent.flatMap((t) => JSON.parse(t).changes.map((c) => c.seq));
  assert.deepEqual(numbers, numbers.map((_, i) => i + 1), "the browser misses nothing");
  assert.equal(socket.closed, 1000);
  console.log(`one run: ${result.beats} beats, ${result.rows} rows written, slowest beat ${result.slowest_ms.toFixed(0)} ms`);
  assert.ok(result.rows + result.beats < 1000, `wrote ${result.rows} rows`);
  const again = await site.ask("GET", `/api/runs/${id}`);
  assert.equal(again.body.run.status, "completed");
});

test("limits hold, and the visitor is offered a recording", async () => {
  assert.equal((await site.ask("POST", "/api/demo-runs", headers, body("t1"))).status, 429, "a used token");
  for (const token of ["t2", "t3"]) assert.equal((await site.ask("POST", "/api/demo-runs", headers, body(token))).status, 202);
  const full = await site.ask("POST", "/api/demo-runs", headers, body("t4"));
  assert.equal(full.status, 429);
  assert.equal(full.body.recorded, true);
  const neighbour = { ...headers, "CF-Connecting-IP": "2001:db8:1:2::1" };
  assert.equal((await site.ask("POST", "/api/demo-runs", neighbour, body("t5"))).status, 202);
  const last = await site.ask("POST", "/api/demo-runs", { ...headers, "CF-Connecting-IP": "198.51.100.7" }, body("t6"));
  assert.equal(last.status, 429, "the whole site is full");
});

test("attacks are refused before any storage is created", async () => {
  const before = site.py.runPython("len(env.RUNS.objects)");
  const refused = [
    ["POST", "/api/demo-runs", { ...headers, Origin: "https://evil.example" }, body("x1"), 403],
    ["POST", "/api/demo-runs", { ...headers, "Content-Length": "999999" }, body("x2"), 413],
    ["POST", "/api/demo-runs", headers, "not json", 400],
    ["POST", "/api/demo-runs", headers, body("x3", "../../etc"), 400],
    ["GET", "/api/runs/" + "a".repeat(40), headers, "", 404],
    ["GET", "/api/runs/guess", headers, "", 404],
    ["GET", "/api/agents", headers, "", 404],
  ];
  for (const [method, path, h, b, status] of refused) assert.equal((await site.ask(method, path, h, b)).status, status, path);
  for (const bad of ['"success"] = False', '"hostname"] = "evil.example"', '"action"] = "other"']) {
    site.py.runPython(`saved = dict(workers.verify); workers.verify[${bad}`);
    assert.equal((await site.ask("POST", "/api/demo-runs", headers, body("x4"))).status, 403);
    site.py.runPython("workers.verify.clear(); workers.verify.update(saved)");
  }
  site.py.runPython('env.VISITOR_RUNS = "off"');
  assert.equal((await site.ask("POST", "/api/demo-runs", headers, body("x5"))).status, 503);
  assert.equal(site.py.runPython("len(env.RUNS.objects)"), before);
});
