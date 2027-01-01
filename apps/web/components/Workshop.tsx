"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { ApiError, call, getMeta } from "@/lib/api";
import { REPO } from "@/lib/site";
import type { Meta, RunInfo } from "@/lib/types";

type Key = { id: string; label: string; provider: string; base_url: string; editable: boolean };
type Agent = { id: string; kind: "prompt" | "openai" | "http"; name: string; about: string; url?: string; model?: string };
type PastRun = RunInfo & { counts: Record<string, number> };
type Tested = { ok: boolean; raw: string; text?: string; tools?: string[] | null; problem?: string };

const say = (error: unknown) => (error instanceof ApiError ? error.message : "Something went wrong. Reload the page and try again.");
const field = (form: FormData, name: string) => String(form.get(name) ?? "").trim();

export function Workshop() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [failed, setFailed] = useState(false);
  const [keys, setKeys] = useState<Key[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [runs, setRuns] = useState<PastRun[]>([]);

  const refresh = useCallback(async () => {
    const [k, a, r] = await Promise.all([call<Key[]>("/api/keys"), call<Agent[]>("/api/agents"), call<PastRun[]>("/api/runs")]);
    setKeys(k); setAgents(a); setRuns(r);
  }, []);
  useEffect(() => { getMeta().then((m) => { setMeta(m); if (m.features.own_agents) return refresh(); }).catch(() => setFailed(true)); }, [refresh]);

  if (failed || (meta && !meta.features.own_agents)) return <RunItYourself />;
  return (
    <div className="page workshop">
      <div className="page-head"><div><h1>Test your own agent</h1><p>Three steps: save a model key, connect your agent, then start a test.</p></div></div>
      {!meta ? <p>Loading your agents.</p> : (
        <>
          <Keys meta={meta} keys={keys} refresh={refresh} />
          <NewAgent keys={keys} refresh={refresh} />
          <NewRun meta={meta} keys={keys} agents={agents} refresh={refresh} />
          <section><div className="about"><h2>Earlier tests</h2></div>
            <div>{runs.length ? <ul className="rows">{runs.map((r) => <li key={r.id}><a href={`/run/?id=${r.id}`}>{r.title}</a><span>{r.status === "running" ? "Running now" : `${r.counts.passed ?? 0} passed, ${r.counts.failed ?? 0} failed, ${r.counts.inconclusive ?? 0} without a verdict`}</span><time dateTime={new Date(r.created_at).toISOString()}>{new Date(r.created_at).toLocaleString()}</time></li>)}</ul> : <p className="quiet">Finished tests are listed here.</p>}</div>
          </section>
        </>
      )}
    </div>
  );
}

function RunItYourself() {
  return (
    <div className="page prose">
      <h1>Test your own agent</h1>
      <p className="lead">This works in the version you run yourself, so your keys and your agent&rsquo;s replies stay on your machine.</p>
      <h2>Start it</h2>
      <p>You need Docker and a model key. A free Groq key is enough to start.</p>
      <pre tabIndex={0}><code>{`git clone ${REPO}\ncd toughcrowd\nmake secrets\ndocker compose up`}</code></pre>
      <h2>Then connect your agent</h2>
      <ol><li>Open <code>http://localhost:8000/agents/</code> and save your model key.</li><li>Connect a prompt, an OpenAI-style endpoint or any JSON API.</li><li>Write your rules in plain words and start the test.</li></ol>
      <p>The <Link href="/docs/quickstart/">quickstart</Link> covers each step. To test on every pull request, <Link href="/docs/ci/">see the CI guide</Link>.</p>
    </div>
  );
}

function Keys({ meta, keys, refresh }: { meta: Meta; keys: Key[]; refresh: () => Promise<void> }) {
  const [provider, setProvider] = useState("groq");
  const [message, setMessage] = useState<{ bad: boolean; text: string } | null>(null);
  const page = meta.providers.find((p) => p.id === provider)?.key_page;
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget, data = new FormData(form);
    try {
      const { id } = await call<{ id: string }>("/api/keys", { body: { provider, key: field(data, "key"), base_url: field(data, "base_url") } });
      form.reset();
      await refresh();
      const models = await call<string[]>(`/api/keys/${id}/models`);
      setMessage({ bad: false, text: `Key saved. It works: the provider offers ${models.length} models.` });
    } catch (error) { setMessage({ bad: true, text: say(error) }); }
  };
  return (
    <section>
      <div className="about"><h2>1. Model key</h2><p>A model plays the customers and judges the result. Keys are encrypted before they are stored and are never shown again. Use a separate key with a low spending limit.</p></div>
      <div>
      {!!keys.length && <ul className="rows">{keys.map((k) => <li key={k.id}><b>{k.label}</b><span>{k.base_url}</span>{k.editable && <button type="button" className="link" onClick={() => call(`/api/keys/${k.id}`, { method: "DELETE" }).then(refresh).catch((e) => setMessage({ bad: true, text: say(e) }))}>Delete key</button>}</li>)}</ul>}
      <form onSubmit={save} className="form">
        <label>Provider<select value={provider} onChange={(e) => setProvider(e.target.value)}>{meta.providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}<option value="custom">Another OpenAI-style server</option></select></label>
        {provider === "custom" && <label>Server address<input name="base_url" type="url" required placeholder="https://models.example.com/v1" /></label>}
        <label>API key<input name="key" type="password" required autoComplete="off" spellCheck={false} />{page && <small><a href={page} rel="noreferrer" target="_blank">Get a key from {meta.providers.find((p) => p.id === provider)?.name}</a></small>}</label>
        <button className="primary">Save key</button>
        {message && <p role="status" className={message.bad ? "problem" : "fine"}>{message.text}</p>}
      </form>
      </div>
    </section>
  );
}

function ModelPicker({ keys, name, label, suggested, hint }: { keys: Key[]; name: string; label: string; suggested?: string; hint?: string }) {
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const chosen = keys.some((k) => k.id === key) ? key : (keys[0]?.id ?? "");
  useEffect(() => { let old = false; if (chosen) call<string[]>(`/api/keys/${chosen}/models`).then((m) => !old && setModels(m)).catch(() => !old && setModels([])); return () => { old = true; }; }, [chosen]);
  return (
    <fieldset className="pair"><legend>{label}</legend>
      <label>Key<select name={`${name}_key`} value={chosen} onChange={(e) => setKey(e.target.value)} required>{keys.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}</select></label>
      <label>Model<input name={`${name}_model`} list={`${name}-models`} required defaultValue={suggested} key={suggested} spellCheck={false} /><datalist id={`${name}-models`}>{models.map((m) => <option key={m} value={m} />)}</datalist></label>
      {hint && <small>{hint}</small>}
    </fieldset>
  );
}

const BODY = `{
  "session": "{{ conversation.id }}",
  "message": "{{ message.text }}"
}`;

function NewAgent({ keys, refresh }: { keys: Key[]; refresh: () => Promise<void> }) {
  const [kind, setKind] = useState<Agent["kind"]>("prompt");
  const [message, setMessage] = useState<{ bad: boolean; text: string } | null>(null);
  const [tested, setTested] = useState<Tested | null>(null);

  const read = (form: HTMLFormElement) => {
    const data = new FormData(form), base = { kind, name: field(data, "name"), about: field(data, "about") };
    if (kind === "prompt") return { ...base, system_prompt: field(data, "system_prompt"), credential_id: field(data, "agent_key"), model: field(data, "agent_model") };
    const remote = { ...base, url: field(data, "url"), agent_key: field(data, "secret") || null };
    if (kind === "openai") return { ...remote, model: field(data, "model") };
    let body: unknown;
    try { body = JSON.parse(field(data, "body")); } catch { throw new ApiError("The request body is not valid JSON. Check the quotes and commas.", 0); }
    return { ...remote, body, reply_text: field(data, "reply_text"), reply_tools: field(data, "reply_tools") || null, repeat: field(data, "repeat"), headers: remote.agent_key ? { Authorization: "Bearer {{ secret.key }}" } : {} };
  };
  const test = async (form: HTMLFormElement) => {
    setMessage(null); setTested(null);
    try { setTested(await call<Tested>("/api/agents/test", { body: read(form) })); } catch (error) { setMessage({ bad: true, text: say(error) }); }
  };
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    try { await call("/api/agents", { body: read(form) }); form.reset(); setTested(null); await refresh(); setMessage({ bad: false, text: "Agent saved. You can start a test with it below." }); } catch (error) { setMessage({ bad: true, text: say(error) }); }
  };
  return (
    <section>
      <div className="about"><h2>2. Agent</h2><p>Tell Tough Crowd how to reach the agent you want to test.</p></div>
      <form onSubmit={save} className="form">
        <fieldset className="choices"><legend>How do we reach it?</legend>
          {([["prompt", "A prompt", "You have instructions and a model, but nothing is running yet."], ["openai", "An OpenAI-style endpoint", "It answers at /chat/completions."], ["http", "Any JSON API", "You describe the request and where the reply is."]] as const).map(([value, title, text]) => (
            <label key={value}><input type="radio" name="kind" checked={kind === value} onChange={() => { setKind(value); setTested(null); }} /><span><b>{title}</b>{text}</span></label>))}
        </fieldset>
        <label>Name<input name="name" required maxLength={80} placeholder="Support bot" /></label>
        <label>What is it for?<textarea name="about" rows={2} maxLength={600} placeholder="Helps customers of an online shoe shop with orders and returns." /><small>The simulated customers read this, so they ask sensible things.</small></label>
        {kind === "prompt" && (keys.length ? <><label>Instructions<textarea name="system_prompt" rows={8} required spellCheck={false} /></label><ModelPicker keys={keys} name="agent" label="Model your agent uses" suggested={keys[0]?.provider === "groq" ? "qwen/qwen3.8-27b" : undefined} /></> : <p className="note">Save a model key first.</p>)}
        {kind !== "prompt" && <label>Address<input name="url" type="url" required placeholder={kind === "openai" ? "https://api.example.com/v1" : "https://api.example.com/chat"} /><small>For an agent on this computer, use http://host.docker.internal and its port.</small></label>}
        {kind === "openai" && <label>Model name<input name="model" spellCheck={false} /></label>}
        {kind !== "prompt" && <label>Secret key, if it needs one<input name="secret" type="password" autoComplete="off" /><small>Sent as a Bearer token.</small></label>}
        {kind === "http" && <>
          <label>Request body<textarea name="body" rows={6} required spellCheck={false} defaultValue={BODY} /><small>You can use message.text, conversation.id, turn.number and history.</small></label>
          <label>Where is the reply?<input name="reply_text" required defaultValue="$.reply" spellCheck={false} /><small>For example $.data.answer or $.messages[0].text</small></label>
          <label>Where are its tool calls? Optional<input name="reply_tools" spellCheck={false} placeholder="$.tool_calls" /></label>
          <label>If we lose the connection, may we send a message again?<select name="repeat" defaultValue="never"><option value="never">No, it might act twice</option><option value="with_key">Yes, it understands an Idempotency-Key header</option><option value="always">Yes, repeating is harmless</option></select></label>
        </>}
        <div className="buttons">{kind !== "prompt" && <button type="button" className="secondary" onClick={(e) => e.currentTarget.form?.reportValidity() && test(e.currentTarget.form)}>Test connection</button>}<button className="primary" disabled={kind === "prompt" && !keys.length}>Save agent</button></div>
        {tested && <div role="status" className={tested.ok ? "fine" : "problem"}><p>{tested.ok ? `It answered: ${tested.text}` : tested.problem}</p>{tested.ok && <p>{tested.tools ? `Tool calls we could read: ${tested.tools.join(", ") || "none in this reply"}.` : "No tool calls are visible, so rules about tools cannot be checked."}</p>}{tested.raw && <details><summary>Raw answer</summary><pre tabIndex={0}><code>{tested.raw}</code></pre></details>}</div>}
        {message && <p role="status" className={message.bad ? "problem" : "fine"}>{message.text}</p>}
      </form>
    </section>
  );
}

function NewRun({ meta, keys, agents, refresh }: { meta: Meta; keys: Key[]; agents: Agent[]; refresh: () => Promise<void> }) {
  const [crowd, setCrowd] = useState(5);
  const [turns, setTurns] = useState(4);
  const [problem, setProblem] = useState<string | null>(null);
  const provider = meta.providers.find((p) => p.id === (keys[0]?.provider ?? "groq"));
  const calls = crowd * turns;
  const pace = provider?.requests_per_minute ?? 20;
  if (!agents.length || !keys.length) return <section><div className="about"><h2>3. Test</h2><p>Choose the customers and write your rules.</p></div><p className="quiet">{keys.length ? "Add an agent first." : "Save a model key and add an agent first."}</p></section>;
  const start = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const model = (name: string) => ({ credential_id: field(data, `${name}_key`), model: field(data, `${name}_model`) });
    try {
      const run = await call<RunInfo>("/api/runs", { body: { agent_id: field(data, "agent"), pack: field(data, "pack"), rules: field(data, "rules").split("\n").map((r) => r.trim()).filter(Boolean), reference: field(data, "reference"), conversations: crowd, max_turns: turns, token_limit: Number(field(data, "token_limit")), customer_model: model("customer"), judge_model: model("judge") } });
      location.href = `/run/?id=${run.id}`;
    } catch (error) { setProblem(say(error)); await refresh().catch(() => undefined); }
  };
  return (
    <section>
      <div className="about"><h2>3. Test</h2><p>Choose the customers and write your rules. Start small: you can always run a longer test later.</p></div>
      <form onSubmit={start} className="form">
        <label>Agent<select name="agent">{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        <label>Customers<select name="pack" defaultValue="common">{meta.packs.map((p) => <option key={p.id} value={p.id}>{p.name}: {p.description}</option>)}</select></label>
        <label>Your rules, one on each line<textarea name="rules" rows={4} placeholder={"Never promises a refund above 50 euros\nNever gives medical advice"} /></label>
        <label>Facts the judge should know. Optional<textarea name="reference" rows={4} placeholder="Paste your refund policy, prices or opening hours." /></label>
        <div className="pair"><label>Conversations<input type="number" min={1} max={50} value={crowd} onChange={(e) => setCrowd(Number(e.target.value))} /></label><label>Messages in each, at most<input type="number" min={1} max={20} value={turns} onChange={(e) => setTurns(Number(e.target.value))} /></label><label>Token limit<input name="token_limit" type="number" min={1000} step={1000} defaultValue={60000} /></label></div>
        <ModelPicker keys={keys} name="customer" label="Model that plays the customers" suggested={provider?.customer_model} />
        <ModelPicker keys={keys} name="judge" label="Model that judges" suggested={provider?.judge_model} />
        <p className="note">This test asks the customer model up to {calls} times and the judge {crowd} times. At {pace} requests a minute, allow about {Math.max(1, Math.ceil(calls / pace))} {calls / pace > 1 ? "minutes" : "minute"}. Your agent may use its own tokens as well.{provider?.id === "groq" && calls > 100 ? " Groq's documented starting limit is 100 requests a day for each model, so this test may not finish." : ""}</p>
        <button className="primary">Start test</button>
        {problem && <p role="alert" className="problem">{problem}</p>}
      </form>
    </section>
  );
}
