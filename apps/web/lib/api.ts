import type { Meta, RunInfo, Snapshot } from "./types.ts";

export class ApiError extends Error {
  readonly status: number;
  readonly recorded: boolean;
  constructor(message: string, status: number, recorded = false) { super(message); this.status = status; this.recorded = recorded; }
}

export async function call<T>(path: string, init: { method?: string; body?: unknown } = {}, again = false): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: init.method ?? (init.body === undefined ? "GET" : "POST"),
      headers: init.body === undefined ? {} : { "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError("The server could not be reached. Check your connection and try again.", 0, true);
  }
  // The firewall in front of the public site wants to see a person first. Pass
  // the check once, which sets a cookie, and ask again.
  if (response.headers.get("cf-mitigated") === "challenge" && !again) {
    const { personToken } = await import("./person.ts");
    await personToken((await getMeta()).turnstile_site_key ?? "");
    return call<T>(path, init, true);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    const detail = typeof data?.detail === "string" ? data.detail : Array.isArray(data?.detail) ? `Check this field: ${data.detail[0]?.loc?.at(-1)}. ${data.detail[0]?.msg}` : "Something went wrong on the server.";
    throw new ApiError(detail, response.status, Boolean(data?.recorded) || response.status >= 500 || data === null);
  }
  return data as T;
}

let meta: Promise<Meta> | undefined;
export const getMeta = () => (meta ??= call<Meta>("/meta.json").catch((error) => { meta = undefined; throw error; }));
export const getRun = (id: string) => call<Snapshot>(`/api/runs/${encodeURIComponent(id)}`);
export const getRecording = (bot: string) => call<Snapshot>(`/recorded/${encodeURIComponent(bot)}.json`);

export async function startDemo(bot: string, onAsk: () => void = () => undefined): Promise<RunInfo> {
  const info = await getMeta();
  if (info.edition === "local") return call<RunInfo>("/api/demo-runs", { body: { bot } });
  const { personToken } = await import("./person.ts");
  return call<RunInfo>("/api/demo-runs", { body: { bot, token: await personToken(info.turnstile_site_key ?? "", onAsk) } });
}
