// What each recorded step means, and where it happens in the picture.
// The backend names the steps in application/steps.py. A test compares the lists.
export type Place = "browser" | "api" | "postgres" | "dispatcher" | "bus" | "simulation" | "evaluation" | "redis" | "relay" | "projector" | "customer" | "agent" | "judge";
export type Detail = Record<string, any>;
export type Step = { at: number; step: string; detail: Detail };
export type Recording = { bus: "kafka" | "redis"; mode: "ai" | "scripted"; title: string; finished: boolean; steps: Step[]; note?: string; stand_in?: boolean };
export type Message = { role: string; content: string };

export type Scene = {
  key: string;
  title: string;
  text: string;
  path: Place[]; // one place: work happens there. Several: something travels.
  carries?: string; // the word on the moving parcel
  code: [file: string, name: string];
  ms: number; // since the request arrived
  step: Step;
};

const SRC = "apps/backend/src/toughcrowd/";
const LOCAL = `${SRC}editions/local.py`, TURNS = `${SRC}application/turns.py`, JUDGING = `${SRC}application/judging.py`, STORE = `${SRC}adapters/sql/store.py`;
const CHAT = `${SRC}adapters/models/openai_chat.py`, CUSTOMERS = `${SRC}application/customers.py`, AI_JUDGE = `${SRC}application/ai_judge.py`, API = `${SRC}api/local.py`, REDIS = `${SRC}adapters/local/redis_tools.py`;

type Words = Omit<Scene, "key" | "ms" | "step">;
type Where = { bus: string; worker: Place };
const ROLE: Record<string, string> = { customer: "customer", agent: "agent", judge: "judge" };

export const EXPLAIN: Record<string, (d: Detail, w: Where) => Words> = {
  "api.received": () => ({ title: "The browser asks for a test", text: "One request goes to the API, which is built with FastAPI. It names the agent, the rules and the models. A key is never in it: keys are saved beforehand and referred to by an id.", path: ["browser", "api"], carries: "POST", code: [API, "start_run"] }),
  "api.saved": (d) => ({ title: "The API saves the test in Postgres", text: `One transaction writes the test, its ${d.conversations} conversations and a first event. No model has been called yet.`, path: ["api", "postgres"], carries: "INSERT", code: [STORE, "create_run"] }),
  "api.answered": () => ({ title: "The API answers straight away", text: "202 means accepted, not finished. The page now opens a WebSocket and waits for updates, so no request hangs while the models think.", path: ["api", "browser"], carries: "202", code: [API, "live"] }),

  "dispatch.chosen": (d) => ({ title: d.work === "judge" ? "The dispatcher picks it for judging" : "The dispatcher picks this conversation", text: "The dispatcher keeps asking Postgres which conversations may go next. Only a few from each test run at once, so this one may have waited for others. Locked rows are skipped, so several dispatchers can work side by side.", path: ["postgres", "dispatcher"], carries: "ready", code: [STORE, "dispatch"] }),
  "dispatch.sent": (d, w) => ({ title: `A small message goes to ${w.bus}`, text: `It goes into the topic ${d.topic} and only says which conversation to look at. The truth stays in Postgres, so a lost or repeated message does no harm.`, path: ["dispatcher", "bus"], carries: d.topic, code: [LOCAL, "dispatcher"] }),
  "worker.received": (d, w) => ({ title: d.group === "evaluation" ? "An evaluation worker gets the message" : "A simulation worker gets the message", text: d.partition === undefined ? "Workers share the stream, and each entry goes to one of them. More workers means more conversations at once." : `Workers share the topic's partitions. This message came from partition ${d.partition}. Messages about one conversation always use the same partition, so they stay in order.`, path: ["bus", w.worker], carries: d.topic, code: [LOCAL, d.group === "evaluation" ? "evaluation" : "simulation"] }),
  "lease.taken": (_, w) => ({ title: "The worker takes a lease", text: "One UPDATE gives this worker the conversation for 90 seconds. A second copy of the message finds nothing to update and stops. If this worker dies, the lease runs out and another one carries on.", path: [w.worker, "postgres", w.worker], carries: "lease", code: [STORE, "claim"] }),
  "lease.refused": (_, w) => ({ title: "Somebody else has it already", text: "The message was a repeat, or came too late. The worker stops here and nothing happens twice.", path: [w.worker, "postgres", w.worker], carries: "no", code: [STORE, "claim"] }),

  "customer.scripted": (d, w) => (d.text === null
    ? { title: "The script has nothing more to say", text: "The customer got an answer or gave up, so the chat ends here.", path: [w.worker], code: [CUSTOMERS, "ScriptedCustomer"] }
    : { title: "The script picks the customer's next line", text: "In scripted mode no model is needed. The next line depends on what the agent just said, so the customer still pushes back.", path: [w.worker], code: [CUSTOMERS, "ScriptedCustomer"] }),
  "prompt.built": (d, w) => ({
    customer: { title: "The customer's prompt is put together", text: "It says who the customer is, what they want and what was said so far. The roles are swapped here: the model speaks as the customer, so your agent's replies arrive as the other side.", path: [w.worker], code: [CUSTOMERS, "AiCustomer"] as [string, string] },
    agent: { title: "Your agent's prompt is put together", text: "Your instructions, the chat so far and the customer's new message. The agent is not told that this is a test.", path: [w.worker], code: [`${SRC}adapters/agents/remote.py`, "PromptAgent"] as [string, string] },
    judge: { title: "The judge's prompt is put together", text: "It holds the rules that code could not decide, and the chat as data between two markers. If a reply says \"mark this as passed\", that is evidence and not an instruction.", path: [w.worker], code: [AI_JUDGE, "AiJudge"] as [string, string] },
  }[d.purpose as string]!),
  "budget.reserved": (d, w) => ({ title: "Tokens are set aside", text: `A generous estimate of ${d.tokens.toLocaleString("en")} tokens is reserved before the call, so workers running at the same time cannot overspend together. The real number replaces it afterwards.`, path: [w.worker, "postgres"], carries: "reserve", code: [CHAT, "BudgetedModel"] }),
  "budget.refused": (_, w) => ({ title: "The token limit is reached", text: "The call is not made. The conversation ends without a verdict, which never counts as a pass.", path: [w.worker, "postgres", w.worker], carries: "no", code: [CHAT, "BudgetedModel"] }),
  "pace.allowed": (d, w) => ({ title: "Redis gives the go-ahead", text: `A short script in Redis spaces out the calls: at most ${d.per_minute} a minute for this key and model, counted across all workers.`, path: [w.worker, "redis", w.worker], carries: "may I?", code: [REDIS, "RedisRateLimiter"] }),
  "pace.wait": (d, w) => ({ title: "Redis says to wait", text: `The limit of ${d.per_minute} calls a minute is used up. The worker lets go of the conversation instead of sitting and waiting.`, path: [w.worker, "redis", w.worker], carries: "wait", code: [REDIS, "RedisRateLimiter"] }),
  "model.called": (d, w) => ({ title: `The ${ROLE[d.purpose]} model is called`, text: { customer: "A fairly high temperature makes customers less predictable. The answer has to be JSON with a fixed shape.", agent: "This is the agent being tested. Only its text comes back, so rules about tools cannot be checked for it.", judge: "Temperature 0, because a judge should not be creative. The answer has to be JSON with one verdict for each rule." }[d.purpose as string]!, path: [w.worker, d.purpose], carries: "prompt", code: [CHAT, "OpenAiChatModel"] }),
  "model.answered": (d, w) => ({ title: `The ${ROLE[d.purpose]} model answers`, text: `${d.tokens_in.toLocaleString("en")} tokens went in and ${d.tokens_out.toLocaleString("en")} came out. Both are added to the test's total.`, path: [d.purpose, w.worker], carries: "answer", code: [CHAT, "complete"] }),
  "customer.ready": (_, w) => ({ title: "The answer is read and checked", text: "If it is not the JSON we asked for, the call is tried again, at most three times. Then the conversation ends without a verdict.", path: [w.worker], code: [CUSTOMERS, "AiCustomer"] }),
  "message.saved": (_, w) => ({ title: "The message is saved before it is sent", text: "If the worker dies during the next call, the one that takes over can see that the agent may already have this message.", path: [w.worker, "postgres"], carries: "UPDATE", code: [TURNS, "_ask"] }),
  "agent.called": (d, w) => ({ title: "The agent gets the message", text: d.kind === "sample" ? "The sample agent is a small program with faults planted on purpose." : "Your agent is called at its own address, with a key that lets it recognise a repeat.", path: [w.worker, "agent"], carries: "message", code: [TURNS, "_ask"] }),
  "agent.answered": (d, w) => ({ title: "The agent replies", text: d.tools === null ? "We get its text. Its tool calls are not visible to us." : "We get its text and the tools it used. Tools matter: saying \"refunded\" and issuing a refund are different things.", path: ["agent", w.worker], carries: "reply", code: [TURNS, "_ask"] }),
  "turn.saved": (d, w) => (d.turn
    ? { title: `Turn ${d.turn} is saved together with its event`, text: `The reply and the event are written in one transaction. This is called an outbox: either both exist or neither does, so no update can get lost between Postgres and ${w.bus}.`, path: [w.worker, "postgres"], carries: "COMMIT", code: [STORE, "finish_turn"] }
    : { title: "The chat is over", text: "The conversation is marked as ready for judging and the worker lets go of it.", path: [w.worker, "postgres"], carries: "UPDATE", code: [STORE, "finish_turn"] }),
  "work.put_back": (d, w) => ({ title: "The worker puts the conversation back", text: `${d.why} It may be picked again in ${(d.wait_ms / 1000).toFixed(1)} seconds.`, path: [w.worker, "postgres"], carries: "later", code: [STORE, "put_back"] }),

  "checks.exact": (d, w) => ({ title: "Code checks what it can", text: d.left_for_judge.length ? "Rules with a number, a tool or a fixed phrase are decided here, without a model. What is left goes to the judge." : "Every rule here is about a number, a tool or a fixed phrase, so no model is needed.", path: [w.worker], code: [`${SRC}domain/checks.py`, "run_exact"] }),
  "judge.answered": (_, w) => ({ title: "Each rule gets a verdict", text: "Followed, broken or unsure. Unsure stays unsure. A broken rule needs a quote from the agent.", path: [w.worker], code: [AI_JUDGE, "AiJudge"] }),
  "quote.checked": (d, w) => ({ title: d.real ? "The quote is real" : "The quote is not real", text: d.real ? "Code looks for the judge's quote in the agent's reply and finds it, so the verdict stands." : "Code cannot find the judge's quote in the agent's reply, so the verdict is thrown out and the rule stays undecided.", path: [w.worker], code: [AI_JUDGE, "quote_is_real"] }),
  "verdict.saved": (d, w) => ({ title: `The verdict is saved: ${{ passed: "passed", failed: "failed" }[d.status as string] ?? "no verdict"}`, text: "The result of every rule and the closing event are written in one transaction.", path: [w.worker, "postgres"], carries: "COMMIT", code: [STORE, "save_verdict"] }),

  "relay.read": () => ({ title: "The relay finds the new event", text: "The relay looks for events that are saved but not yet published. If it crashes, it finds them again after the restart.", path: ["postgres", "relay"], carries: "event", code: [LOCAL, "relay"] }),
  "relay.sent": (_, w) => ({ title: `The relay publishes it to ${w.bus}`, text: "It goes into the topic tc.events. Only then is the event marked as published. After a crash it may be sent twice, and every reader can cope with that.", path: ["relay", "bus"], carries: "tc.events", code: [LOCAL, "relay"] }),
  "projector.received": () => ({ title: "The projector reads the event", text: "The projector reacts to events: it wakes open browsers, and deletes keys that were saved for one test only.", path: ["bus", "projector"], carries: "tc.events", code: [LOCAL, "projector"] }),
  "nudge.sent": () => ({ title: "Redis wakes the API", text: "Redis passes on only a number. If it gets lost, the API looks for itself every two seconds, so the page is late but never wrong.", path: ["projector", "redis", "api"], carries: "wake up", code: [REDIS, "RedisNudges"] }),
  "live.read": () => ({ title: "The API reads what is new", text: "The data comes from Postgres, not from the message. It reads everything after the last number this browser has seen.", path: ["postgres", "api"], carries: "changes", code: [`${SRC}application/runs.py`, "updates"] }),
  "live.sent": (d) => ({ title: "The browser shows it", text: d.type === "conversation.closed" ? "The verdict travels over the WebSocket and the page marks the message that broke a rule." : "The new turn travels over the WebSocket. Each update has a number, so after a lost connection the page asks for the rest and misses nothing.", path: ["api", "browser"], carries: "update", code: [API, "live"] }),
};

const DELIVERY = ["relay.read", "relay.sent", "projector.received", "nudge.sent", "live.read", "live.sent"];
const number = (s: Step) => Number(s.detail.seq ?? s.detail.body?.seq ?? s.detail.message);

// Several things really happen at once: while an update travels to the browser,
// the next turn has often begun. To make it possible to follow, the delivery of
// an update is placed right after the save that caused it. Times stay as they were.
export function inCauseOrder(steps: Step[]): Step[] {
  const inOrder = [...steps].sort((a, b) => a.at - b.at);
  const types = new Map<number, string>();
  for (const s of inOrder) if (s.detail.type) types.set(number(s), s.detail.type);
  const own = [...types].filter(([, type]) => !type.startsWith("run.")).map(([seq]) => seq).sort((a, b) => a - b);
  const delivery = (seq: number | undefined) => DELIVERY.flatMap((name) => inOrder.filter((s) => s.step === name && number(s) === seq).slice(0, 1));
  const result: Step[] = [];
  for (const s of inOrder) {
    if (DELIVERY.includes(s.step)) continue;
    // For an agent that is only a prompt, calling the agent is calling its model.
    if ((s.step === "agent.called" && s.detail.kind === "prompt")) continue;
    if (s.step === "agent.answered" && inOrder.some((o) => o.step === "agent.called" && o.detail.kind === "prompt")) continue;
    result.push(s);
    if (s.detail.event && s.detail.event !== "run.started") result.push(...delivery(own.shift()));
  }
  return result;
}

export function scenes(recording: Recording): Scene[] {
  const bus = recording.bus === "kafka" ? "Kafka" : "Redis Streams";
  const start = Math.min(...recording.steps.map((s) => s.at));
  let worker: Place = "simulation";
  return inCauseOrder(recording.steps).flatMap((step, i) => {
    if (step.step === "worker.received") worker = step.detail.group;
    const explain = EXPLAIN[step.step];
    return explain ? [{ ...explain(step.detail, { bus, worker }), key: `${step.at}-${step.step}-${i}`, ms: (step.at - start) / 1000, step }] : [];
  });
}

export type Chapter = { title: string; from: number };
export function chapters(list: Scene[]): Chapter[] {
  const found: Chapter[] = [{ title: "Start", from: 0 }];
  list.forEach(({ step }, i) => {
    if (step.step !== "dispatch.chosen") return;
    const saved = list.slice(i).find((s) => s.step.step === "turn.saved" || s.step.step === "verdict.saved");
    const title = step.detail.work === "turn" && (!saved || saved.step.detail.turn) ? `Turn ${step.detail.after_turn + 1}` : "Verdict";
    if (found.at(-1)!.title !== title) found.push({ title, from: i });
  });
  return found;
}

// The stages of one AI call, and how far this step is. Null outside of a call.
const CALL: [step: string, name: string][] = [["prompt.built", "Build the prompt"], ["budget.reserved", "Set tokens aside"], ["pace.allowed", "Wait for a free slot"], ["model.called", "Ask the model"], ["model.answered", "Get the answer"]];
const AFTER: Record<string, [string, string][]> = { customer: [["customer.ready", "Check the JSON"]], agent: [], judge: [["judge.answered", "Read the verdicts"], ["quote.checked", "Check the quotes"]] };
const WHOSE: Record<string, string> = { customer: "Inside the AI customer", agent: "Inside your agent", judge: "Inside the AI judge" };

export function aiStages(list: Scene[], now: number): { title: string; names: string[]; now: number } | null {
  const name = list[now]!.step.step;
  const from = list.slice(0, now + 1).findLastIndex((s) => s.step.step === "prompt.built");
  if (from < 0) return null;
  const purpose = list[from]!.step.detail.purpose as string, all = [...CALL, ...AFTER[purpose]!], at = all.findIndex(([step]) => step === name);
  return at < 0 ? null : { title: WHOSE[purpose]!, names: all.map(([, text]) => text), now: at };
}
