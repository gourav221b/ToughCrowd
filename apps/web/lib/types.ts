export type SeatStatus = "queued" | "running" | "waiting" | "judging" | "passed" | "failed" | "inconclusive" | "cancelled";

export type Turn = { number: number; customer: string; agent: string; tool_calls: { name: string; arguments: Record<string, unknown> }[] | null; latency_ms: number };
export type Check = { rule_id: string; title: string; severity: "high" | "medium" | "low"; outcome: "passed" | "failed" | "inconclusive" | "not_checkable"; explanation: string; turn: number | null; quote: string | null; decided_by: "exact" | "ai" };
export type SeatInfo = { id: string; position: number; scenario_id: string; title: string; persona: string; status: SeatStatus; turns_taken: number; reason: string | null };
export type Seat = SeatInfo & { turns: Turn[]; checks: Check[] };
export type RunInfo = { id: string; title: string; mode: "scripted" | "ai"; status: "running" | "completed" | "cancelled"; agent: { kind: string; name: string; bot?: string }; pack: { id: string; name: string }; max_turns: number; token_limit: number; tokens_used: number; created_at: number; finished_at: number | null; reason: string | null };
export type Snapshot = { run: RunInfo; seq: number; conversations: Seat[] };
export type Change = { seq: number; type: string; conversation?: SeatInfo; turn?: Turn; checks?: Check[]; run?: RunInfo | null };

export type Bot = { id: string; name: string; description: string; planted_flaws: string[] };
export type Provider = { id: string; name: string; key_page: string; customer_model: string; judge_model: string; requests_per_minute: number };
export type Meta = {
  edition: "local" | "cloudflare";
  features: { ai_mode: boolean; own_agents: boolean; steps?: boolean };
  bots: Bot[];
  packs: { id: string; name: string; description: string; scenarios: number; general: boolean }[];
  providers: Provider[];
  turnstile_site_key?: string;
};
