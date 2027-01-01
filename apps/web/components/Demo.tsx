"use client";
import { useEffect, useRef, useState } from "react";
import { ApiError, getMeta, getRecording, startDemo } from "@/lib/api";
import { fromSnapshot, isOver } from "@/lib/show";
import type { Bot, Snapshot } from "@/lib/types";
import { useShow } from "@/lib/useShow";
import { Results } from "./Results";

// The home page's working demo. It opens with a finished example, so a visitor
// sees what a result looks like before pressing anything.
export function Demo({ bots, example }: { bots: Bot[]; example: Snapshot }) {
  const [bot, setBot] = useState(bots[0]!);
  const [busy, setBusy] = useState(false);
  const [asked, setAsked] = useState(false); // the visitor has a box to tick
  const wanted = useRef(bot.id);
  const { show, source, problem, follow, replay, display, explain } = useShow(example);

  useEffect(() => { getMeta().catch(() => undefined); }, []);

  const choose = async (next: Bot) => {
    setBot(next); wanted.current = next.id;
    try {
      const recording = await getRecording(next.id);
      if (wanted.current === next.id) display(recording);
    } catch (error) { explain(error); }
  };
  const start = async () => {
    setBusy(true); wanted.current = "";
    try {
      await follow((await startDemo(bot.id, () => setAsked(true))).id);
    } catch (error) {
      explain(error);
      if (!(error instanceof ApiError) || error.recorded) await replay(bot.id).catch(explain);
    } finally {
      setBusy(false); setAsked(false);
    }
  };

  const shown = show ?? fromSnapshot(example);
  const playing = !isOver(shown);
  return (
    <div className="panel">
      <div className="toolbar">
        <fieldset disabled={busy || playing}>
          <legend>Choose a sample agent</legend>
          {bots.map((b) => <label key={b.id}><input type="radio" name="bot" checked={b.id === bot.id} onChange={() => void choose(b)} /><span>{b.name}<small>{b.description}</small></span></label>)}
        </fieldset>
        <div className="run">
          <button type="button" className="primary" onClick={start} disabled={busy || playing}>{asked ? "Waiting for you" : busy ? "Starting the test" : playing ? "Test is running" : source === "example" ? "Run this test live" : "Run it again"}</button>
          <p className="quiet">Free, with no sign-up or API key.</p>
        </div>
        {asked && <p role="status" className="ask">Tick the box to show that you are a person. Then the test starts.</p>}
        <div id="person-check" />
      </div>
      {problem && <p className="problem" role="alert">{problem}</p>}
      <p className="source">
        {source === "example" && "You are looking at a saved example. Run the test to watch it happen."}
        {source === "replay" && "This is a replay of a saved test, not a live one."}
        {source === "live" && (playing ? "Live test in progress." : <>Live result. <a href={`/run/?id=${shown.run.id}`}>Open it on its own page</a> to share it.</>)}
      </p>
      <Results show={shown} live={source === "live"} />
    </div>
  );
}
