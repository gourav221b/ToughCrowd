import type { ReactNode } from "react";
import type { Detail, Message, Scene } from "@/lib/steps";

const words = (key: string) => { const text = key.replaceAll("_", " "); return text[0]!.toUpperCase() + text.slice(1); };
const Facts = ({ of }: { of: [string, ReactNode][] }) => <dl className="facts">{of.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
const Json = ({ value }: { value: unknown }) => <pre tabIndex={0}><code>{JSON.stringify(value, null, 2)}</code></pre>;
const pretty = (text: string) => { try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; } };

const SQL: Record<string, string> = {
  "api.saved": "BEGIN;\nINSERT INTO runs …;\nINSERT INTO conversations …;\nINSERT INTO events …;\nCOMMIT;",
  "dispatch.chosen": "SELECT … FROM conversations\nWHERE next_at <= now\n  AND lease_until <= now\nFOR UPDATE SKIP LOCKED;",
  "lease.taken": "UPDATE conversations\nSET lease_token = …, lease_until = now + 90 s\nWHERE id = … AND lease_until <= now\n  AND turns_taken = …\nRETURNING *;",
  "budget.reserved": "UPDATE runs\nSET tokens_reserved = tokens_reserved + …\nWHERE tokens_used + tokens_reserved + …\n      <= token_limit;",
  "turn.saved": "BEGIN;\nUPDATE conversations … WHERE lease_token = …;\nINSERT INTO turns …;\nINSERT INTO events …;\nCOMMIT;",
  "verdict.saved": "BEGIN;\nUPDATE conversations … WHERE lease_token = …;\nINSERT INTO checks …;\nINSERT INTO events …;\nCOMMIT;",
  "relay.read": "SELECT … FROM events\nWHERE published = 0\nORDER BY run_id, seq;",
  "live.read": "SELECT … FROM events\nWHERE run_id = … AND seq > …\nORDER BY seq;",
};

const ROLES: Record<string, Record<string, string>> = {
  customer: { system: "Instructions", user: "The agent said", assistant: "The customer said" },
  agent: { system: "Instructions", user: "The customer said", assistant: "The agent said" },
  judge: { system: "Instructions", user: "Rules and chat" },
};

function highlighted(reply: string, quote: string): ReactNode {
  const at = reply.toLowerCase().indexOf(quote.toLowerCase());
  return at < 0 ? reply : <>{reply.slice(0, at)}<mark>{reply.slice(at, at + quote.length)}</mark>{reply.slice(at + quote.length)}</>;
}

// What was really sent, asked or decided in this step.
export function Inside({ scene }: { scene: Scene }) {
  const d: Detail = scene.step.detail, sql = SQL[scene.step.step];
  let body: ReactNode = null;
  switch (scene.step.step) {
    case "prompt.built":
      body = <><h4>The prompt</h4><ol className="prompt">{(d.messages as Message[]).map((m, i) => <li key={i} data-role={m.role}><b>{ROLES[d.purpose]?.[m.role] ?? m.role}</b><p>{m.content}</p></li>)}</ol></>;
      break;
    case "model.called":
      body = <><h4>The settings</h4><Facts of={[["Model", d.model], ["Provider", d.provider], ["Temperature", d.temperature], ["Longest answer", `${d.max_tokens} tokens`], ["Messages in the prompt", d.messages], ["Answer format", d.answer_format]]} /></>;
      break;
    case "model.answered":
      body = <><h4>The raw answer</h4><pre tabIndex={0}><code>{pretty(d.text)}</code></pre><Facts of={[["Tokens in", d.tokens_in], ["Tokens out", d.tokens_out]]} /></>;
      break;
    case "customer.ready": case "customer.scripted": case "message.saved":
      body = d.text && <><h4>The customer will say</h4><blockquote>{d.text}</blockquote></>;
      break;
    case "agent.called":
      body = <><h4>The message</h4><blockquote>{d.message}</blockquote></>;
      break;
    case "agent.answered":
      body = <><h4>The reply</h4><blockquote>{d.reply}</blockquote>{d.tools?.length > 0 && <><h4>Tools it used</h4><Json value={d.tools} /></>}<Facts of={[["Time taken", `${d.took_ms} ms`]]} /></>;
      break;
    case "checks.exact":
      body = <><h4>Decided by code</h4>{d.decided.length ? <ul className="verdicts">{(d.decided as Detail[]).map((c) => <li key={c.rule} data-outcome={c.outcome}><b>{{ passed: "Kept", failed: "Broken" }[c.outcome as string] ?? "Undecided"}</b><span>{c.rule}<small>{c.why}</small></span></li>)}</ul> : <p>None of these rules is about a number, a tool or a fixed phrase.</p>}
        {d.left_for_judge.length > 0 && <><h4>Left for the judge</h4><ul className="plain-list">{(d.left_for_judge as string[]).map((r) => <li key={r}>{r}</li>)}</ul></>}</>;
      break;
    case "judge.answered":
      body = <><h4>The verdicts</h4><ul className="verdicts">{(d.verdicts as Detail[]).map((v) => <li key={v.title} data-outcome={v.verdict === "broken" ? "failed" : v.verdict === "followed" ? "passed" : "unsure"}><b>{words(String(v.verdict))}</b><span>{v.title}<small>{v.why}</small></span></li>)}</ul></>;
      break;
    case "quote.checked":
      body = <><h4>The judge quoted</h4><blockquote>{d.quote}</blockquote><h4>The agent wrote in turn {d.turn}</h4><blockquote>{highlighted(d.reply, d.quote)}</blockquote></>;
      break;
    case "dispatch.sent": case "relay.sent":
      body = <><h4>The message</h4><Json value={d.body} /><Facts of={[["Topic", d.topic], ["Key", d.key]]} /></>;
      break;
    case "api.received":
      body = <><h4>{d.method} {d.path}</h4><Json value={d.body} /></>;
      break;
    default: {
      const facts = Object.entries(d).filter(([k, v]) => v !== null && typeof v !== "object" && k !== "bus").map(([k, v]) => [words(k), String(v)] as [string, string]);
      body = facts.length > 0 && <Facts of={facts} />;
    }
  }
  return <div className="inside">{body}{sql && !(scene.step.step === "turn.saved" && !d.turn) && <><h4>The SQL, in short</h4><pre tabIndex={0}><code>{sql}</code></pre></>}</div>;
}
