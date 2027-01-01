import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { apply, count, fromSnapshot, inReadingOrder, rewind, ruleResults } from "./show.ts";
import type { Snapshot } from "./types.ts";

const recorded: Snapshot = JSON.parse(readFileSync(new URL("../public/recorded/support.json", import.meta.url), "utf8"));

test("a replay ends exactly where the recording did", () => {
  const { start, changes } = rewind(recorded);
  assert.equal(count(start).open, recorded.conversations.length);
  const end = apply(start, changes);
  assert.deepEqual(end.conversations, recorded.conversations);
  assert.equal(end.run.status, "completed");
});

test("repeated and overlapping changes do nothing", () => {
  const { start, changes } = rewind(recorded);
  const once = apply(start, changes);
  const clumsy = apply(apply(apply(start, changes.slice(0, 20)), changes.slice(5, 40)), changes);
  assert.deepEqual(clumsy.conversations, once.conversations);
});

test("a replacement conversation joins the list", () => {
  const show = fromSnapshot(recorded);
  const info = { ...recorded.conversations[0]!, id: "new", status: "queued" as const };
  const next = apply({ ...show, run: { ...show.run, status: "running" } }, [{ seq: show.seq + 1, type: "conversation.added", conversation: info }]);
  assert.equal(next.conversations.length, recorded.conversations.length + 1);
});

test("each broken rule is listed once, with every conversation that broke it", () => {
  const rules = ruleResults(fromSnapshot(recorded));
  const broken = rules.filter((r) => r.outcome === "failed");
  assert.equal(broken.length, 3);
  assert.ok(broken.every((r) => r.broken.length === 2 && r.broken[0]!.quote));
  assert.deepEqual(rules.slice(0, 3), broken);
});

test("a rule that one conversation could not decide is not shown as kept", () => {
  const show = fromSnapshot(recorded);
  const kept = ruleResults(show).find((r) => r.outcome === "passed")!;
  const seats = show.conversations.map((seat, i) => i ? seat : { ...seat, checks: seat.checks.map((c) => c.rule_id === kept.id ? { ...c, outcome: "inconclusive" as const } : c) });
  assert.equal(ruleResults({ ...show, conversations: seats }).find((r) => r.id === kept.id)!.outcome, "inconclusive");
});

test("failed conversations are read first", () => {
  const order = inReadingOrder(recorded.conversations).map((c) => c.status);
  assert.deepEqual(order, [...order].sort((a, b) => Number(b === "failed") - Number(a === "failed")));
});
