"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { call, getMeta, startDemo } from "@/lib/api";
import { REPO } from "@/lib/site";
import { aiStages, chapters, scenes, type Recording } from "@/lib/steps";
import { useShow } from "@/lib/useShow";
import { Inside } from "./Inside";
import { SystemMap } from "./Map";

const DWELL_MS = 3600;
const time = (ms: number) => (ms < 1000 ? `${ms.toFixed(ms < 10 ? 1 : 0)} ms` : `${(ms / 1000).toFixed(2)} s`);

export function Walkthrough({ recorded }: { recorded: Recording }) {
  const [recording, setRecording] = useState(recorded);
  const [source, setSource] = useState<"ai" | "scripted" | "live">("ai");
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [canRun, setCanRun] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [wanted, setWanted] = useState<string | null>(null); // the conversation to follow, in live mode
  const { show, follow, explain, problem: runProblem } = useShow();
  const root = useRef<HTMLDivElement>(null), list = useRef<HTMLOListElement>(null);

  const all = useMemo(() => scenes(recording), [recording]);
  const parts = useMemo(() => chapters(all), [all]);
  const last = all.length - 1, now = Math.min(index, last), scene = all[now];

  const load = useCallback((next: Recording) => { setRecording(next); setIndex(0); }, []);
  const go = (to: number) => { setPlaying(false); setIndex(Math.max(0, Math.min(to, last))); };

  // Start when the picture is in view, unless the visitor prefers less motion.
  useEffect(() => {
    if (!root.current || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const seen = new IntersectionObserver(([entry]) => { if (entry?.isIntersecting) { setPlaying(true); seen.disconnect(); } }, { threshold: 0.35 });
    seen.observe(root.current);
    return () => seen.disconnect();
  }, []);

  useEffect(() => {
    if (!playing || now >= last) return;
    const timer = setTimeout(() => setIndex(now + 1), DWELL_MS / speed);
    return () => clearTimeout(timer);
  }, [playing, now, last, speed]);

  // Keep the current step visible in the list without moving the page.
  useEffect(() => {
    const box = list.current, item = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && item) box.scrollTop = item.offsetTop - box.clientHeight / 2 + item.clientHeight / 2;
  }, [now, all]);

  useEffect(() => {
    getMeta().then((m) => {
      if (!m.features.steps) return;
      setCanRun(true);
      const query = new URLSearchParams(location.search), run = query.get("run");
      if (run) { setSource("live"); setWanted(query.get("conversation")); follow(run).catch(explain); }
    }).catch(() => undefined);
  }, [follow, explain]);

  const runId = show?.run.id, conversation = wanted ?? show?.conversations.find((c) => c.scenario_id === "manager-said-yes")?.id ?? show?.conversations[0]?.id;
  useEffect(() => {
    if (source !== "live" || !runId || !conversation) return;
    let gone = false, timer: ReturnType<typeof setTimeout>, first = true, again = false;
    const look = async () => {
      try {
        const found = await call<Recording>(`/api/runs/${runId}/steps/${conversation}`);
        if (gone) return;
        const ready = settled(found);
        if (ready.steps.length && ready.steps.some((s) => s.step === "turn.saved")) {
          setProblem(null);
          setRecording(ready);
          if (first) { first = false; setIndex(0); setPlaying(true); }
        } else if (found.finished && again) setProblem("There are no steps for this conversation. They are kept for one hour, so start a new test to watch one.");
        // The last steps are written a moment after the verdict, so look once more.
        if (!found.finished) timer = setTimeout(look, 700);
        else if (!again) { again = true; timer = setTimeout(look, 1500); }
      } catch { if (!gone) timer = setTimeout(look, 2000); }
    };
    void look();
    return () => { gone = true; clearTimeout(timer); };
  }, [source, runId, conversation]);

  const choose = async (next: "ai" | "scripted") => {
    setSource(next); setProblem(null);
    if (next === "ai") return load(recorded);
    try { load(await call<Recording>("/recorded/steps-scripted.json")); } catch { setProblem("The recording could not be loaded. Check your connection and try again."); }
  };
  const runLive = async () => {
    setSource("live"); setWanted(null); setProblem(null); setPlaying(false);
    try { await follow((await startDemo("support")).id); } catch (error) { explain(error); }
  };

  const waiting = source === "live" && recording === recorded;
  const trouble = problem ?? runProblem;
  if (!scene) return null;
  const stages = aiStages(all, now);
  const chapter = parts.findLastIndex((c) => c.from <= now);
  return (
    <div className="panel walk" ref={root}>
      <div className="walk-top">
        <fieldset className="tabs"><legend className="hidden">What to watch</legend>
          <label><input type="radio" name="source" checked={source === "ai"} onChange={() => void choose("ai")} /><span>AI mode on Kafka</span></label>
          <label><input type="radio" name="source" checked={source === "scripted"} onChange={() => void choose("scripted")} /><span>Scripted on Redis only</span></label>
          {source === "live" && <label><input type="radio" name="source" checked readOnly /><span>Your test</span></label>}
        </fieldset>
        {canRun && <button type="button" className="secondary" onClick={() => void runLive()}>Run a test and watch it</button>}
      </div>
      {trouble && <p className="problem" role="alert">{trouble}</p>}
      {source === "live" && show && show.conversations.length > 1 && (
        <label className="pick">Conversation<select value={conversation} onChange={(e) => { setWanted(e.target.value); setRecording(recorded); }}>{show.conversations.map((c) => <option key={c.id} value={c.id}>{c.position + 1}. {c.title}</option>)}</select></label>
      )}
      {waiting ? <p className="pad quiet walk-wait">{trouble ? "Choose a recording above, or start a new test." : "Waiting for the first turn of this conversation."}</p> : <>
        <SystemMap scene={scene} bus={recording.bus} mode={recording.mode} speed={speed} />
        <div className="caption">
          <div><h2>{scene.title}</h2><p>{scene.text}</p></div>
          {stages && <div className="stages"><p>{stages.title}</p><ol>{stages.names.map((name, i) => <li key={name} data-state={i < stages.now ? "done" : i === stages.now ? "now" : undefined} aria-current={i === stages.now ? "step" : undefined}>{name}</li>)}</ol></div>}
        </div>
        <div className="player">
          <div className="buttons">
            <button type="button" className="secondary" onClick={() => go(now - 1)} disabled={now === 0}>Back</button>
            <button type="button" className="primary" onClick={() => { if (now >= last) setIndex(0); setPlaying(now >= last || !playing); }}>{now >= last ? "Play again" : playing ? "Pause" : "Play"}</button>
            <button type="button" className="secondary" onClick={() => go(now + 1)} disabled={now === last}>Next</button>
          </div>
          <input type="range" min={0} max={last} value={now} onChange={(e) => go(Number(e.target.value))} aria-label="Step" aria-valuetext={`Step ${now + 1} of ${all.length}: ${scene.title}`} />
          <p className="quiet">Step {now + 1} of {all.length}</p>
          <label className="speed">Speed<select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}><option value={0.5}>Half</option><option value={1}>Normal</option><option value={2}>Double</option><option value={4}>4 times</option></select></label>
        </div>
        <div className="chapters" role="group" aria-label="Jump to">{parts.map((c, i) => <button type="button" key={c.from} aria-pressed={i === chapter} onClick={() => { setIndex(c.from); }}>{c.title}</button>)}</div>
        <div className="split">
          <section className="list" aria-labelledby="steps-title">
            <h3 id="steps-title">All steps</h3>
            <ol ref={list}>{all.map((s, i) => <li key={s.key}><button type="button" aria-current={i === now ? "step" : undefined} onClick={() => go(i)}><span>{s.title}</span><em>{time(s.ms)}</em></button></li>)}</ol>
          </section>
          <section className="detail" aria-label="Details of this step">
            <header><h3>Inside this step</h3><p>It really happened {time(scene.ms)} after the request. <a href={`${REPO}/blob/main/${scene.code[0]}`}>See <code>{scene.code[1]}</code> in the code</a></p></header>
            <div className="scroller" key={scene.key} tabIndex={0} role="group" aria-label="What was sent or decided"><Inside scene={scene} /></div>
          </section>
        </div>
      </>}
    </div>
  );
}

// While a test still runs, show only what is complete: everything up to the last
// turn whose update has been delivered. The part already shown then never changes.
function settled(found: Recording): Recording {
  if (found.finished) return found;
  const saves = found.steps.filter((s) => s.detail.event === "turn.completed"), nudges = found.steps.filter((s) => s.step === "nudge.sent");
  const done = saves[Math.min(saves.length, Math.max(nudges.length - 1, 0)) - 1];
  return done ? { ...found, steps: found.steps.filter((s) => s.at <= done.at || (["relay.read", "relay.sent", "projector.received", "nudge.sent", "live.read", "live.sent"].includes(s.step))) } : { ...found, steps: [] };
}
