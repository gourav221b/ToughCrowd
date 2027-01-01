// Play one demo run against a running Worker and follow it to the end.
//   node smoke.mjs http://localhost:8787
const base = process.argv[2] ?? "http://localhost:8787";
const headers = { "Content-Type": "application/json", Origin: new URL(base).origin };
const fail = (why) => { console.error(`FAILED: ${why}`); process.exit(1); };

const page = await fetch(base);
if (!page.ok || !(await page.text()).includes("Tough Crowd")) fail("the home page does not load");
const started = await fetch(`${base}/api/demo-runs`, { method: "POST", headers, body: JSON.stringify({ bot: "support", token: `trial-${Date.now()}` }) });
if (started.status !== 202) fail(`starting a run gave ${started.status}: ${await started.text()}`);
const { id } = await started.json();

const begun = Date.now();
let last = 0;
await new Promise((resolve) => {
  const socket = new WebSocket(`${base.replace(/^http/, "ws")}/api/runs/${id}/live?after=0`, { headers: { Origin: headers.Origin } });
  const timer = setTimeout(() => fail(`no end after two minutes, last event ${last}`), 120_000);
  socket.onerror = () => fail("the live connection broke");
  socket.onmessage = ({ data }) => {
    for (const { seq, type } of JSON.parse(data).changes) {
      if (seq !== last + 1) fail(`event ${seq} arrived after ${last}`);
      last = seq;
      if (type === "run.completed") { clearTimeout(timer); resolve(); }
    }
  };
});
const { run, conversations } = await (await fetch(`${base}/api/runs/${id}`)).json();
const failed = conversations.filter((c) => c.status === "failed").length;
if (run.status !== "completed" || failed !== 6) fail(`expected 6 failed conversations, got ${failed}`);
if ((await fetch(`${base}/api/runs/${"a".repeat(40)}`)).status !== 404) fail("an invented run id was accepted");
console.log(`OK: ${last} events in ${((Date.now() - begun) / 1000).toFixed(1)} s, ${failed} of ${conversations.length} conversations failed`);
process.exit(0);
