import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { aiStages, chapters, EXPLAIN, scenes, type Recording } from "./steps.ts";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
const recordings = ["ai", "scripted"].map((m) => JSON.parse(read(`../public/recorded/steps-${m}.json`)) as Recording);

test("every step the backend can note has an explanation, and no other", () => {
  const source = read("../../backend/src/toughcrowd/application/steps.py").split("frozenset({")[1]!.split("})")[0]!;
  assert.deepEqual(Object.keys(EXPLAIN).sort(), [...source.matchAll(/"([\w.]+)"/g)].map((m) => m[1]).sort());
});

test("an update is shown right after the save that caused it", () => {
  for (const recording of recordings) {
    const list = scenes(recording).map((s) => s.step);
    list.forEach((s, i) => { if (s.detail.event === "turn.completed" || s.step === "verdict.saved") assert.deepEqual(list.slice(i + 1, i + 7).map((x) => x.step), ["relay.read", "relay.sent", "projector.received", "nudge.sent", "live.read", "live.sent"]); });
  }
});

test("the chapters follow the conversation", () => {
  assert.deepEqual(chapters(scenes(recordings[0]!)).map((c) => c.title), ["Start", "Turn 1", "Turn 2", "Verdict"]);
  assert.deepEqual(chapters(scenes(recordings[1]!)).map((c) => c.title), ["Start", "Turn 1", "Turn 2", "Turn 3", "Verdict"]);
});

test("everything that travels has a way to go and a name", () => {
  const map = read("../components/Map.tsx");
  for (const recording of recordings) for (const s of scenes(recording)) s.path.slice(1).forEach((to, i) => {
    const from = s.path[i]!;
    assert.ok(s.carries);
    assert.equal(map.split(`"${from}-${to}":`).length + map.split(`"${to}-${from}":`).length - 2, 2, `${from} to ${to} in both layouts`);
  });
});

test("the stages of an AI call are shown only during that call", () => {
  const list = scenes(recordings[0]!), stage = (step: string) => aiStages(list, list.findLastIndex((s) => s.step.step === step));
  assert.equal(stage("quote.checked")!.names[stage("quote.checked")!.now], "Check the quotes");
  assert.equal(stage("model.called")!.title, "Inside the AI judge");
  assert.equal(stage("relay.read"), null);
  assert.equal(aiStages(list, 0), null);
});
