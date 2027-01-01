"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getRecording, getRun } from "./api";
import { apply, fromSnapshot, isOver, rewind, type Show } from "./show";
import type { Change, Snapshot } from "./types";

// Show a saved example, follow a live run, or replay a recorded one. All three
// end up in the same state.
export function useShow(example?: Snapshot) {
  const [show, setShow] = useState<Show | null>(() => (example ? fromSnapshot(example) : null));
  const [source, setSource] = useState<"example" | "live" | "replay">("example");
  const [problem, setProblem] = useState<string | null>(null);
  const stop = useRef<() => void>(() => {});

  useEffect(() => () => stop.current(), []);

  const follow = useCallback(async (id: string) => {
    stop.current();
    let gone = false, socket: WebSocket | undefined, timer: ReturnType<typeof setTimeout> | undefined, tries = 0;
    stop.current = () => { gone = true; clearTimeout(timer); socket?.close(); };
    setProblem(null);
    let current = fromSnapshot(await getRun(id));
    if (gone) return;
    setSource("live");
    setShow(current);
    const connect = () => {
      if (gone || isOver(current)) return;
      socket = new WebSocket(`${location.origin.replace(/^http/, "ws")}/api/runs/${id}/live?after=${current.seq}`);
      socket.onmessage = (event) => {
        tries = 0;
        setProblem(null);
        current = apply(current, (JSON.parse(event.data) as { changes: Change[] }).changes);
        setShow(current);
      };
      socket.onclose = () => {
        if (gone || isOver(current)) return;
        if (++tries > 2) setProblem("The live view lost its connection. Trying again. The run itself is not affected.");
        timer = setTimeout(connect, Math.min(1000 * 2 ** tries, 15_000));
      };
    };
    connect();
  }, []);

  const replay = useCallback(async (bot: string) => {
    stop.current();
    let gone = false, timer: ReturnType<typeof setTimeout> | undefined;
    stop.current = () => { gone = true; clearTimeout(timer); };
    const { start, changes } = rewind(await getRecording(bot));
    if (gone) return;
    setSource("replay");
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setShow(apply(start, changes)); return; }
    let current = start, at = 0;
    setShow(current);
    const tick = () => {
      if (gone) return;
      current = apply(current, changes.slice(at, at + 1));
      at++;
      setShow(current);
      if (at < changes.length) timer = setTimeout(tick, 170);
    };
    timer = setTimeout(tick, 500);
  }, []);

  const display = useCallback((snapshot: Snapshot) => {
    stop.current();
    setSource("example"); setProblem(null); setShow(fromSnapshot(snapshot));
  }, []);

  const explain = useCallback((error: unknown) => setProblem(error instanceof ApiError ? error.message : "Something went wrong. Reload the page and try again."), []);
  return { show, source, problem, follow, replay, display, explain };
}
