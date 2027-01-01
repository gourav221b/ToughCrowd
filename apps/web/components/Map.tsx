"use client";
import { useEffect, useRef, useState } from "react";
import type { Place, Scene } from "@/lib/steps";

type Point = [number, number];
type Box = { x: number; y: number; w: number; h: number };
type Layout = { width: number; height: number; boxes: Record<Place, Box>; routes: Record<string, Point[]>; models?: Box };

const KIND: Record<Place, "ours" | "store" | "model"> = {
  browser: "ours", api: "ours", dispatcher: "ours", simulation: "ours", evaluation: "ours", relay: "ours", projector: "ours",
  postgres: "store", redis: "store", bus: "store", customer: "model", agent: "model", judge: "model",
};

const at = (x: number, y: number, w = 140, h = 58): Box => ({ x, y, w, h });
const WIDE: Layout = {
  width: 1140, height: 412,
  boxes: {
    browser: at(1, 30), api: at(200, 30), redis: at(400, 30), projector: at(600, 30),
    postgres: at(200, 146, 140, 208), dispatcher: at(400, 146), relay: at(400, 296), bus: at(600, 146, 140, 208),
    simulation: at(800, 146), evaluation: at(800, 296), customer: at(999, 94), agent: at(999, 198), judge: at(999, 296),
  },
  routes: {
    "browser-api": [[141, 59], [200, 59]], "api-redis": [[340, 59], [400, 59]], "redis-projector": [[540, 59], [600, 59]],
    "api-postgres": [[270, 88], [270, 146]], "projector-bus": [[670, 88], [670, 146]],
    "postgres-dispatcher": [[340, 175], [400, 175]], "postgres-relay": [[340, 325], [400, 325]],
    "dispatcher-bus": [[540, 175], [600, 175]], "relay-bus": [[540, 325], [600, 325]],
    "bus-simulation": [[740, 175], [800, 175]], "bus-evaluation": [[740, 325], [800, 325]],
    "simulation-customer": [[940, 165], [969, 165], [969, 123], [999, 123]], "simulation-agent": [[940, 185], [969, 185], [969, 227], [999, 227]],
    "evaluation-judge": [[940, 325], [999, 325]],
    "simulation-postgres": [[800, 192], [770, 192], [770, 390], [270, 390], [270, 354]], "evaluation-postgres": [[870, 354], [870, 390], [270, 390], [270, 354]],
    "simulation-redis": [[870, 146], [870, 10], [470, 10], [470, 30]], "evaluation-redis": [[940, 307], [955, 307], [955, 10], [470, 10], [470, 30]],
  },
};
const small = (column: number, row: number): Box => at(1 + column * 128, 8 + row * 84, 102, 54);
const NARROW: Layout = {
  width: 360, height: 400,
  boxes: {
    browser: small(0, 0), api: small(1, 0), redis: small(2, 0), dispatcher: small(0, 1), postgres: small(1, 1), projector: small(2, 1),
    relay: small(0, 2), bus: small(1, 2), simulation: small(2, 2), judge: small(0, 3), evaluation: small(1, 3), customer: small(2, 3), agent: small(2, 4),
  },
  routes: {
    "browser-api": [[103, 35], [129, 35]], "api-redis": [[231, 35], [257, 35]], "redis-projector": [[308, 62], [308, 92]],
    "api-postgres": [[180, 62], [180, 92]], "projector-bus": [[257, 125], [244, 125], [244, 190], [231, 190]],
    "postgres-dispatcher": [[129, 119], [103, 119]], "postgres-relay": [[129, 132], [116, 132], [116, 203], [103, 203]],
    "dispatcher-bus": [[103, 130], [116, 130], [116, 196], [129, 196]], "relay-bus": [[103, 210], [129, 210]],
    "bus-simulation": [[231, 203], [257, 203]], "bus-evaluation": [[180, 230], [180, 260]],
    "simulation-customer": [[308, 230], [308, 260]], "simulation-agent": [[257, 216], [244, 216], [244, 371], [257, 371]],
    "evaluation-judge": [[129, 287], [103, 287]],
    "simulation-postgres": [[257, 190], [244, 190], [244, 119], [231, 119]], "evaluation-postgres": [[129, 274], [116, 274], [116, 119], [129, 119]],
    "simulation-redis": [[257, 190], [244, 190], [244, 45], [257, 45]], "evaluation-redis": [[231, 274], [244, 274], [244, 45], [257, 45]],
  },
};

function route(layout: Layout, from: Place, to: Place): Point[] {
  return layout.routes[`${from}-${to}`] ?? [...(layout.routes[`${to}-${from}`] ?? [])].reverse();
}

// Straight lines with slightly rounded corners.
function draw(points: Point[]): string {
  return points.map(([x, y], i) => {
    const before = points[i - 1], after = points[i + 1];
    if (!before) return `M${x} ${y}`;
    if (!after) return `L${x} ${y}`;
    const near = (p: Point) => { const d = Math.hypot(p[0] - x, p[1] - y), r = Math.min(8, d / 2); return d ? `${x + ((p[0] - x) * r) / d} ${y + ((p[1] - y) * r) / d}` : `${x} ${y}`; };
    return `L${near(before)}Q${x} ${y} ${near(after)}`;
  }).join("");
}

export const names = (bus: string): Record<Place, [string, string]> => ({
  browser: ["Browser", "Next.js"], api: ["API", "FastAPI"], postgres: ["Postgres", "keeps the truth"], redis: ["Redis", "pace and wake-ups"],
  dispatcher: ["Dispatcher", "who goes next"], relay: ["Relay", "publishes events"], bus: [bus === "kafka" ? "Kafka" : "Redis Streams", "carries messages"], projector: ["Projector", "reacts to events"],
  simulation: ["Simulation", "worker"], evaluation: ["Evaluation", "worker"], customer: ["Customer", "AI model"], agent: ["Your agent", "being tested"], judge: ["Judge", "AI model"],
});

const TRAVEL_MS = 1100;

export function SystemMap({ scene, bus, mode, speed }: { scene: Scene; bus: string; mode: string; speed: number }) {
  const [narrow, setNarrow] = useState(false);
  const trail = useRef<SVGPathElement>(null), parcel = useRef<SVGGElement>(null);
  useEffect(() => {
    const query = matchMedia("(max-width: 52rem)"), update = () => setNarrow(query.matches);
    update(); query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  const layout = narrow ? NARROW : WIDE, label = names(bus);
  if (mode === "scripted") { label.customer = ["Customer", "not used here"]; label.judge = ["Judge", "not used here"]; label.agent = ["Sample agent", "being tested"]; }
  const legs = scene.path.slice(1).map((to, i) => route(layout, scene.path[i]!, to));
  const path = legs.map(draw).join("");
  const touched = new Set(scene.path), here = scene.path.at(-1)!;

  useEffect(() => {
    const line = trail.current, dot = parcel.current;
    if (!line || !dot || !path) return;
    const length = line.getTotalLength();
    const place = (t: number) => {
      const p = line.getPointAtLength(length * t);
      dot.setAttribute("transform", `translate(${p.x} ${p.y})`);
      line.style.strokeDashoffset = String(length * (1 - t));
      dot.style.opacity = t > 0.85 ? String((1 - t) / 0.15) : "1"; // it goes into the box
    };
    line.style.strokeDasharray = `${length}`;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { place(1); return; }
    // A longer way takes longer, but not in proportion, or short hops would flash by.
    const duration = (TRAVEL_MS * (0.7 + Math.min(length, 1400) / 1400)) / speed;
    let frame = 0, begun = 0;
    const tick = (now: number) => {
      begun ||= now;
      const t = Math.min((now - begun) / duration, 1);
      place(t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    place(0);
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [path, scene.key, speed]);

  const word = scene.carries ?? "", width = word.length * 7.2 + 18;
  return (
    <svg className="map" viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label={`${scene.title}. ${scene.path.map((p) => label[p][0]).join(" to ")}.`}>
      {Object.entries(layout.routes).map(([name, points]) => <path key={name} className="wire" d={draw(points)} />)}
      {path && <path ref={trail} className="trail" d={path} />}
      {(Object.keys(layout.boxes) as Place[]).map((p) => {
        const b = layout.boxes[p], x = b.x + b.w / 2, y = b.y + b.h / 2;
        return (
          <g key={p} className="node" data-kind={KIND[p]} data-touched={touched.has(p) || undefined} data-here={here === p || undefined} data-off={(mode === "scripted" && (p === "customer" || p === "judge")) || undefined}>
            <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="6" />
            <text x={x} y={y - 3} className="name">{label[p][0]}</text><text x={x} y={y + 14} className="sub">{label[p][1]}</text>
            {here === p && !path && <rect key={scene.key} className="pulse" x={b.x} y={b.y} width={b.w} height={b.h} rx="6" />}
          </g>
        );
      })}
      {path && <g ref={parcel} className="parcel"><rect x={-width / 2} y={-11} width={width} height={22} rx="11" /><text y="4.5">{word}</text></g>}
    </svg>
  );
}
