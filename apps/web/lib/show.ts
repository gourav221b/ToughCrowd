// The state of one run in the browser, built only from a snapshot and changes.
// Applying the same change twice does nothing, so a reconnect is always safe.
import type { Change, Check, Seat, Snapshot } from "./types.ts";

export type Speaking = { seatId: string; customer: string; agent: string };
export type Show = Snapshot & { speaking: Speaking | null };

export const fromSnapshot = (snapshot: Snapshot): Show => ({ ...snapshot, speaking: null });

export function apply(show: Show, changes: Change[]): Show {
  let { run, seq, conversations, speaking } = show;
  for (const change of changes) {
    if (change.seq <= seq) continue;
    seq = change.seq;
    if (change.run) run = change.run;
    const info = change.conversation;
    if (!info) continue;
    const old = conversations.find((c) => c.id === info.id);
    const next: Seat = { turns: [], checks: [], ...old, ...info };
    if (change.turn && !next.turns.some((t) => t.number === change.turn!.number)) next.turns = [...next.turns, change.turn];
    if (change.checks) next.checks = change.checks;
    conversations = old ? conversations.map((c) => (c.id === info.id ? next : c)) : [...conversations, next].sort((a, b) => a.position - b.position);
    if (change.turn) speaking = { seatId: info.id, customer: change.turn.customer, agent: change.turn.agent };
  }
  if (run.status !== "running") speaking = null;
  return { run, seq, conversations, speaking };
}

export const isOver = (show: Show) => show.run.status !== "running";

export function count(show: Show) {
  const of = (...wanted: string[]) => show.conversations.filter((c) => wanted.includes(c.status)).length;
  return { total: show.conversations.length, passed: of("passed"), failed: of("failed"), unclear: of("inconclusive"), stopped: of("cancelled"), open: of("queued", "running", "waiting", "judging") };
}

export const brokenRules = (seat: Seat) => seat.checks.filter((c) => c.outcome === "failed");

// Failures first, then anything without a verdict, then the rest.
export function inReadingOrder(seats: Seat[]): Seat[] {
  const rank = (seat: Seat) => (seat.status === "failed" ? 0 : seat.status === "passed" ? 2 : 1);
  return [...seats].sort((a, b) => rank(a) - rank(b) || a.position - b.position);
}

export type RuleResult = { id: string; title: string; decidedBy: Check["decided_by"]; outcome: "passed" | "failed" | "inconclusive"; broken: { seat: Seat; quote: string | null }[] };

// One line for each rule, across all conversations. A rule only counts as kept
// when every conversation could decide it.
export function ruleResults(show: Show): RuleResult[] {
  const rules = new Map<string, RuleResult>();
  for (const seat of show.conversations)
    for (const check of seat.checks) {
      const rule: RuleResult = rules.get(check.rule_id) ?? { id: check.rule_id, title: check.title, decidedBy: check.decided_by, outcome: "passed", broken: [] };
      if (check.outcome === "failed") { rule.outcome = "failed"; rule.broken.push({ seat, quote: check.quote }); }
      else if (check.outcome !== "passed" && rule.outcome === "passed") rule.outcome = "inconclusive";
      rules.set(check.rule_id, rule);
    }
  return [...rules.values()].sort((a, b) => b.broken.length - a.broken.length);
}

// Turn a finished run back into the changes that made it, for a replay.
export function rewind(recorded: Snapshot): { start: Show; changes: Change[] } {
  const blank = recorded.conversations.map((c) => ({ ...c, status: "queued" as const, turns_taken: 0, turns: [], checks: [] }));
  const changes: Change[] = [];
  const waiting = recorded.conversations.map((seat) => ({ seat, said: 0 }));
  let seq = 0;
  for (let at = 0; waiting.length; at++) {
    const group = waiting.slice(0, 6);
    const item = group[at % group.length]!;
    const { id, position, scenario_id, title, persona, reason, status } = item.seat;
    const info = { id, position, scenario_id, title, persona, reason };
    const turn = item.seat.turns[item.said];
    if (turn) {
      item.said++;
      changes.push({ seq: ++seq, type: "turn.completed", turn, conversation: { ...info, status: "running", turns_taken: item.said } });
    } else {
      changes.push({ seq: ++seq, type: "conversation.closed", checks: item.seat.checks, conversation: { ...info, status, turns_taken: item.said } });
      waiting.splice(waiting.indexOf(item), 1);
    }
  }
  changes.push({ seq: ++seq, type: "run.completed", run: recorded.run });
  return { start: { ...recorded, run: { ...recorded.run, status: "running" }, seq: 0, conversations: blank, speaking: null }, changes };
}
