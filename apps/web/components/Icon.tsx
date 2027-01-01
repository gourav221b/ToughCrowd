import type { SeatStatus } from "@/lib/types";

// Status is always a shape and a word, never colour alone.
const SHAPE: Record<string, string> = {
  passed: "M4.5 8.3 7 10.8l4.6-5.3",
  failed: "m5.4 5.4 5.2 5.2m0-5.2-5.2 5.2",
  inconclusive: "M8 4.6v4.2M8 11.2v.1",
  cancelled: "M5 8h6",
};
export const STATUS: Record<SeatStatus, string> = {
  queued: "Waiting", running: "Talking", waiting: "Talking", judging: "Checking", passed: "Passed",
  failed: "Failed", inconclusive: "No verdict", cancelled: "Stopped",
};
export const isOpen = (status: SeatStatus) => status === "queued" || status === "running" || status === "waiting" || status === "judging";

export function Icon({ status }: { status: SeatStatus }) {
  const kind = status === "queued" ? "queued" : isOpen(status) ? "active" : status;
  return <svg className="icon" data-kind={kind} viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="7" />{SHAPE[kind] && <path d={SHAPE[kind]} />}</svg>;
}
