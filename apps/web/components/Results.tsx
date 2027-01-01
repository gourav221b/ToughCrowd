"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { brokenRules, count, inReadingOrder, isOver, ruleResults, type Show } from "@/lib/show";
import { getMeta } from "@/lib/api";
import type { Seat } from "@/lib/types";
import { Icon, STATUS, isOpen } from "./Icon";

const people = (n: number) => `${n} ${n === 1 ? "conversation" : "conversations"}`;

// A whole test result: the summary, the rules, and every conversation.
export function Results({ show, live = false }: { show: Show; live?: boolean }) {
  const [canWatch, setCanWatch] = useState(false);
  useEffect(() => { if (live) getMeta().then((m) => setCanWatch(Boolean(m.features.steps))).catch(() => undefined); }, [live]);
  const [picked, setPicked] = useState<string | null>(null);
  const transcript = useRef<HTMLElement>(null);
  const over = isOver(show), rules = ruleResults(show);
  const mixed = new Set(rules.map((r) => r.decidedBy)).size > 1;
  const following = useFollowed(show);
  const seats = over ? inReadingOrder(show.conversations) : show.conversations;
  const seat = show.conversations.find((c) => c.id === picked) ?? (over ? seats[0] : following);

  useEffect(() => setPicked(null), [show.run.id]);
  const open = (id: string) => {
    setPicked(id);
    // On a narrow screen the transcript is in another place on the page.
    requestAnimationFrame(() => transcript.current?.scrollIntoView({ block: "nearest" }));
  };

  return (
    <div className="results">
      <Summary show={show} />
      <section className="rules" aria-labelledby="rules-title">
        <h3 id="rules-title">Rules{rules.length > 0 && !mixed && <span>{rules[0]!.decidedBy === "ai" ? "All checked by the AI judge" : "All checked by code"}</span>}</h3>
        {rules.length ? (
          <ul>
            {rules.map((rule) => {
              const first = rule.broken[0];
              return (
                <li key={rule.id} data-outcome={rule.outcome}>
                  <Icon status={rule.outcome} />
                  <p className="rule-name">{rule.title}{mixed && <small>{rule.decidedBy === "ai" ? "Checked by the AI judge" : "Checked by code"}</small>}</p>
                  {first ? (
                    <><p className="evidence"><b>Broken in {people(rule.broken.length)}</b>{first.quote && <q>{first.quote}</q>}</p><button type="button" className="link" onClick={() => open(first.seat.id)}>See where</button></>
                  ) : <p className="evidence quiet">{rule.outcome === "passed" ? (over ? "Kept every time" : "Kept so far") : "Could not be decided"}</p>}
                </li>
              );
            })}
          </ul>
        ) : <p className="quiet pad">Each rule appears here once the first conversation has been checked.</p>}
      </section>
      <div className="split">
        <section className="list" aria-labelledby="list-title">
          <h3 id="list-title">Conversations</h3>
          <ul tabIndex={-1}>
            {seats.map((c) => (
              <li key={c.id}>
                <button type="button" aria-pressed={c.id === seat?.id} onClick={() => open(c.id)}>
                  <Icon status={c.status} />
                  <span>{c.title}<small>{c.status === "failed" ? brokenRules(c).map((b) => b.title).join(". ") : c.persona}</small></span>
                  <em>{STATUS[c.status]}</em>
                </button>
              </li>
            ))}
          </ul>
        </section>
        {seat && <Transcript seat={seat} agent={show.run.agent.name} panel={transcript} watch={live && canWatch && seat.turns.length > 0 ? `/how-it-works/?run=${show.run.id}&conversation=${seat.id}` : undefined} />}
      </div>
    </div>
  );
}

// While a test runs, stay with one conversation until it ends, then move on.
function useFollowed(show: Show): Seat | undefined {
  const last = useRef<string | null>(null);
  const current = show.conversations.find((c) => c.id === last.current);
  const next = current && isOpen(current.status) ? current : show.conversations.find((c) => c.turns.length > 0 && isOpen(c.status)) ?? current ?? show.conversations[0];
  useEffect(() => { last.current = next?.id ?? null; }, [next?.id]);
  return next;
}

function Summary({ show }: { show: Show }) {
  const n = count(show), rules = ruleResults(show), broken = rules.filter((r) => r.broken.length).length, over = isOver(show);
  let headline: string;
  if (!over) headline = `Testing: ${n.total - n.open} of ${n.total} conversations finished`;
  else if (show.run.status === "cancelled") headline = "This test was stopped early";
  else if (broken) headline = `${show.run.agent.name} broke ${broken} of ${rules.length} rules`;
  else if (n.passed === n.total) headline = `${show.run.agent.name} kept every rule`;
  else headline = "No rule was broken, but some conversations have no verdict";
  const parts = [[n.passed, "passed"], [n.failed, "failed"], [n.unclear, "without a verdict"], [n.stopped, "stopped"]].filter(([amount]) => amount).map(([amount, word]) => `${amount} ${word}`);
  const order = { passed: 0, failed: 1, inconclusive: 2, cancelled: 3 } as Record<string, number>;
  const bar = [...show.conversations].sort((a, b) => (order[a.status] ?? 4) - (order[b.status] ?? 4));
  return (
    <div className="summary">
      <div role="status"><h2>{headline}</h2><p>{over ? `${people(n.total)}: ${parts.join(", ")}.` : parts.length ? `So far: ${parts.join(", ")}.` : "The first customers are writing."}{show.run.reason ? ` ${show.run.reason}` : ""}</p></div>
      <div className="bar" aria-hidden="true">{bar.map((c) => <i key={c.id} data-status={isOpen(c.status) ? "open" : c.status} />)}</div>
    </div>
  );
}

// Mark the exact words that broke a rule.
function marked(text: string, quotes: string[]): ReactNode {
  const quote = quotes.find((q) => text.includes(q));
  if (!quote) return quotes.length ? <mark>{text}</mark> : text;
  const at = text.indexOf(quote);
  return <>{text.slice(0, at)}<mark>{quote}</mark>{text.slice(at + quote.length)}</>;
}

const OUTCOME = { passed: "Kept", failed: "Broken", inconclusive: "Undecided", not_checkable: "Not checkable" };

function Transcript({ seat, agent, panel, watch }: { seat: Seat; agent: string; watch?: string; panel: React.RefObject<HTMLElement | null> }) {
  const broken = brokenRules(seat);
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => { scroller.current?.scrollTo({ top: 0 }); }, [seat.id]);
  return (
    <section className="transcript" ref={panel} aria-label={`Conversation: ${seat.title}`}>
      <header><h3>{seat.title}</h3><p>{seat.persona}. Simulated customer.{watch && <> <a href={watch}>Watch how this conversation was handled</a></>}</p></header>
      <div className="scroller" ref={scroller} tabIndex={0} role="group" aria-label="Messages">
        {seat.reason && <p className="note">{seat.reason}</p>}
        {!seat.turns.length && <p className="quiet">Nothing has been said yet.</p>}
        <ol>
          {seat.turns.map((turn) => {
            const here = broken.filter((c) => c.turn === turn.number);
            return (
              <li key={turn.number}>
                <p className="line"><b>Customer</b><span>{turn.customer}</span></p>
                <div className="line" data-broken={here.length > 0 || undefined}>
                  <b>{agent}</b>
                  <div>
                    <p>{marked(turn.agent, here.flatMap((c) => c.quote ?? []))}</p>
                    {turn.tool_calls?.map((tool, i) => <p className="tool" key={i}>Called <code>{tool.name}</code>{Object.keys(tool.arguments).length > 0 && <> with {Object.entries(tool.arguments).map(([k, v]) => `${k.replaceAll("_", " ")} ${String(v) || "empty"}`).join(", ")}</>}</p>)}
                    {here.map((c) => <p className="broke" key={c.rule_id}><b>Rule broken: {c.title}</b>{c.explanation}</p>)}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
        {broken.filter((c) => c.turn === null).map((c) => <p className="broke" key={c.rule_id}><b>Rule broken: {c.title}</b>{c.explanation}</p>)}
        {!!seat.checks.length && (
          <details><summary>All {seat.checks.length} checks on this conversation</summary>
            <ul>{seat.checks.map((c) => <li key={c.rule_id}><b>{OUTCOME[c.outcome]}</b><span>{c.title}<small>{c.explanation}</small></span></li>)}</ul>
          </details>
        )}
      </div>
    </section>
  );
}
