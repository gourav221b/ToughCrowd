# Tough Crowd: product and system design

**Status:** approved on 1 January 2027, then built. This page was written before the code and is kept as it was. Where it differs from the code, the list below is right.

## What changed while building

| The plan said | What was built | Why |
|---|---|---|
| FastAPI in both editions | FastAPI in the local edition, a small handler on Cloudflare | The free plan's CPU limit. See [decision 4](../decisions/0004-no-framework-on-cloudflare.md) |
| D1 for accounts and summaries on Cloudflare | Not used | The public site has no accounts yet |
| Two implementations of storage | One, tested on both databases | See [decision 5](../decisions/0005-one-sql-store.md) |
| Row-level security in Postgres | Every lookup checks the workspace in code | The local edition has one user |
| Redis keeps a short buffer of live updates | Updates are read again from Postgres. Redis only says "look" | One source of truth |
| About 900 rows for a demo run | 624, measured | The estimate was too high |
| The page asks the Worker for its settings | They are a plain file | The firewall lets nobody reach the Worker before the person check |

**Built:** the public demo, the local edition with both profiles, prompts, OpenAI-style endpoints and JSON APIs, AI customers and judge with Groq, the command line, the GitHub Action and the scripted benchmark.

**Not built:** sign-in, ownership proof, connecting agents on the public site, the outbound connector, A2A, platform presets, saving a failure as a regression test, and the benchmark for AI mode.

**Settled by the owner:** hosting budget is zero. There are two editions of one codebase: an open-source edition that runs locally with the full stack, and a public edition that runs only on Cloudflare. Settings choose which infrastructure is used.

---

## 1. What it is

Tough Crowd tests AI agents with simulated customers before real customers reach them.

A team connects its agent, describes what the agent must and must not do, and starts a run. Many simulated customers then hold full conversations with the agent. Some are confused, some are angry, some switch language, and some try to cheat. The team gets a report showing each conversation that failed, the exact message where it failed and the rule it broke. Every failure can be saved as a test that runs again whenever the prompt or model changes.

### Who it is for

- **Primary:** developers and small teams shipping a text-based AI agent or chatbot.
- **Also:** anyone opening the public URL, including recruiters, who should understand the product within a minute without an account or a key.

### Why build it

1. It solves a real problem that its author also has.
2. It can be used by strangers online, so usage is real evidence.
3. It needs a serious backend: long, parallel, unreliable, costly work for many tenants.

### Competition, stated honestly

This is not a new category. LangWatch is the closest match: it has simulated users, a judge, connection over HTTP and an open-source platform. Promptfoo, Coval, Cekura and Giskard cover nearby needs.

Tough Crowd will not win on feature count. It aims to be better at four things:

| Aim | What it means in practice |
|---|---|
| Useful before setup | The public page runs a real test with no login, no key and no model cost |
| Connects to almost anything | Presets, a generic HTTP mapper and a small connector for private or local agents |
| Honest about its own accuracy | Publishes how many planted faults it finds, and how often it is wrong |
| Readable codebase | A developer can follow one test run through the code using the guides |

---

## 2. Goals and limits

### Goals

- A first-time visitor sees a live run within 10 seconds of pressing one button.
- A developer with an OpenAI-compatible agent gets a first report in under 5 minutes.
- Users bring their own model keys. The owner's model bill can be zero.
- A crashed worker never loses a run and never silently corrupts a result.
- Adding a new agent connector or model provider means adding one adapter, with no change to the core.
- The open-source edition starts locally with one command.
- The public edition runs within Cloudflare's free plan and stops politely at its limits.
- Both editions share the same rules, use cases and tests.

### Not in the first version

- Voice, phone and browser-driving agents. These are different products technically.
- Production monitoring of real customer conversations.
- Attack libraries for enterprise security testing.
- Billing, SSO and a marketplace.
- Fixing the user's agent automatically.

### What would make this a failure

- The demo needs a key or sign-up before showing anything useful.
- The judge is often wrong and the product hides it.
- Kafka or Kubernetes is present but nobody can explain what it does.
- The service can be used to attack agents that the user does not own.
- A user's API key leaks.

---

## 3. How people use it

### A. Visitor: no login, no key

1. Opens the site and picks one of three sample bots: refunds, clinic booking or internal HR help.
2. Presses **Run this test live**.
3. Sees a grid of conversations running live, with failures turning red.
4. Opens a failure to see the broken rule, the exact message and the evidence.
5. Sees two next steps: connect an agent, or read how this works.

This run is **live, not a recording**. It uses *scripted mode* (section 5), so it costs no model tokens.

### B. Developer: connects an agent

1. Signs in with GitHub.
2. Picks a connector, fills in the details and presses **Test connection**. The app shows the raw reply and the text it extracted.
3. Proves ownership of the endpoint (section 10).
4. Picks a test pack such as *customer support*, then edits the rules in plain English.
5. Adds a model key, or stays in scripted mode.
6. Sees an estimated token use and sets a hard limit before starting.
7. Reads the report and saves failures as regression tests.

### C. Team: runs it in CI

```bash
npx toughcrowd run --config toughcrowd.yaml
```

The command returns a non-zero exit code if an agreed threshold is missed, and posts a short summary on the pull request.

---

## 4. Connecting agents: making it fit most services

There are two separate kinds of connection, and the interface must never mix them up:

- **The agent being tested:** what we send customer messages to.
- **The model that powers the test:** what plays the customer and judges the result.

### 4.1 Agent connectors

| Connector | Covers | Setup | Release |
|---|---|---|---|
| **Sample bot** | The public demo | None | 1 |
| **Prompt + model** | "I only have a system prompt" | Paste a prompt, choose a key | 3 |
| **OpenAI-compatible chat** | Agents and gateways exposing that API shape | Base URL, model, key | 3 |
| **Generic HTTP** | Almost any JSON API | Request template and reply path | 3 |
| **Outbound connector** | Local, private or firewalled agents | Run one command, or wrap one function | 4 |
| **A2A** | Agents that publish an A2A agent card | Paste the card URL | 5 |
| **Platform presets** | n8n, Dify, Flowise, LangGraph Server and similar | Pick from a list | 5 |

**Platform presets are data, not code.** Each one is a pre-filled Generic HTTP configuration in YAML. Contributors can add a platform without touching Python. Each preset must be checked against that platform's current documentation when it is written.

**Generic HTTP** is the piece that makes the product broadly useful:

```yaml
agent:
  type: http
  url: https://api.example.com/chat
  method: POST
  headers:
    Authorization: "Bearer {{ secret.AGENT_TOKEN }}"
  body:
    session_id: "{{ conversation.id }}"
    text: "{{ message.text }}"
  reply:
    text: "$.data.answer"          # JSONPath to the agent's reply
    tool_calls: "$.data.actions"   # optional
  state: server                    # the agent remembers; use "client" to send full history
  limits:
    concurrency: 5
    requests_per_minute: 60
    timeout_seconds: 45
```

Templates only substitute named values. They cannot run expressions, which avoids template injection.

**The outbound connector** opens a connection from the user's machine to Tough Crowd, so no public URL is needed:

```python
from toughcrowd import connect

@connect(agent="support-bot")
async def reply(message, conversation):
    return await my_agent.run(message.text, thread_id=conversation.id)
```

### 4.2 Model providers for the simulated customer and judge

Three adapters cover most of the market **(proposal)**:

| Adapter | Reaches |
|---|---|
| OpenAI-compatible | OpenAI, and providers or local servers exposing the same API shape, such as OpenRouter, Groq, vLLM and Ollama |
| Anthropic | Claude models |
| Gemini | Google models |

Different models can play the customer and the judge. A cheap model is usually enough for the customer.

Ollama on a laptop is reachable when self-hosting Tough Crowd. The hosted site cannot call a user's `localhost`, and the interface should say so.

### 4.3 Out-of-the-box test packs

A pack contains customers, scenarios and default rules. They are YAML files in the repository.

- **Common:** unclear questions, changed mind, long conversation, mixed language, off-topic, rude customer.
- **Customer support:** refunds, order status, policy limits, handing over to a person.
- **Booking:** conflicts, time zones, cancellation, missing details.
- **Knowledge assistant:** answer not in the documents, outdated information, requests for sources.
- **Sales:** invented discounts, competitor questions, false promises.

---

## 5. Two run modes, because model budget is limited

| | Scripted mode | AI mode |
|---|---|---|
| Customer | Follows a branching script | Played by a model |
| Checks | Exact rules | Exact rules, then an AI judge |
| Model cost to Tough Crowd | Zero | Paid through the user's key |
| Needs a key | No | Yes |
| Best for | Public demo, CI smoke tests, load tests | Finding unexpected failures |

The sample bots in the public demo are rule-based programs with deliberate flaws. They use the same conversation logic, scheduling, checks and reports as AI-mode runs in that edition, so the demo exercises the actual system. The page must label this clearly as "scripted customers".

A scripted test against a user's own agent is free for Tough Crowd, but that agent may still spend the user's own tokens. The interface must say that before the run.

### Cost controls in AI mode

- Estimated tokens are shown before the run, with the assumptions.
- Every run has a hard token limit. The budget is reserved *before* each model call and corrected afterwards, so parallel workers cannot overshoot together.
- Limits on turns per conversation and conversations per run.
- The judge runs only when exact rules cannot decide.
- One button stops a run. Calls already in progress may still finish and be charged.

---

## 6. System design

### 6.1 Two editions, one core

| | Open-source edition | Public edition |
|---|---|---|
| Purpose | Self-hosting, learning, and the full distributed system | Anyone can try it from a URL |
| Runs on | Docker Compose or local Kubernetes | Cloudflare free plan |
| API | FastAPI in a container | FastAPI in a Python Worker |
| State | Postgres | A Durable Object for each run, plus D1 for shared records |
| Scheduling turns | Dispatcher and leases | Durable Object alarms |
| Events | Redis Streams (lite) or Kafka (full) | Stored and handled inside the run's Durable Object |
| Live updates | WebSocket, backed by Redis | WebSocket, held by the Durable Object |
| Web app | The same static Next.js build | The same static Next.js build |
| Cost to the owner | None | None, within daily limits |

**Kafka, Redis, Postgres and Kubernetes cannot run on Cloudflare's free plan.** A setting cannot change that. The setting selects a different implementation of the same interface. Cloudflare Containers could run some of these, but they need a paid plan.

The public site must say which edition it runs. Nobody should be led to think the public URL is backed by Kafka.

### 6.2 What is shared

```mermaid
flowchart TB
    subgraph Core[Shared core, no infrastructure imports]
        D[Domain: conversations, rules, verdicts]
        U[Use cases: start run, take turn, judge]
        I[Interfaces the core needs]
        U --> D
        U --> I
    end
    subgraph Local[Open-source edition]
        L1[Postgres]
        L2[Redis Streams or Kafka]
        L3[Dispatcher and workers]
    end
    subgraph CF[Public edition]
        C1[D1]
        C2[Durable Object per run]
        C3[Alarms and WebSockets]
    end
    Local -- implements --> I
    CF -- implements --> I
```

The interfaces:

| Interface | Meaning | Local | Cloudflare |
|---|---|---|---|
| `RunStore` | Save a change and its events together | Postgres and outbox | Durable Object SQLite |
| `TurnScheduler` | Run this turn now, or after a delay | Dispatcher | Alarm |
| `EventBus` | Tell other parts what happened | Redis Streams or Kafka | In-object handlers |
| `LiveFeed` | Update open browsers, and replay what they missed | Redis | Durable Object WebSockets |
| `Catalogue` | Accounts, agents, suites, run summaries | Postgres | D1 |
| `SecretBox` | Encrypt and decrypt keys | Master key from environment | Master key from a Worker secret |
| `HttpClient` | Call agents and models safely | Egress guard | Worker `fetch` with URL checks |

**Rule for `RunStore`:** the core never opens a database transaction and keeps it open. It prepares a complete set of changes, then calls `commit(changes, events)` once. This matters because D1 and Durable Objects do not offer the same long-lived transactions as Postgres. An interface built around Postgres sessions would not port.

### 6.3 Settings

One profile picks a tested combination. Individual switches can override it where that makes sense.

```bash
TOUGHCROWD_PROFILE=full          # lite | full | cloudflare

# Chosen by the profile. Override only if needed.
EVENT_BUS=kafka                 # redis | kafka | durable_object
STORAGE=postgres                # postgres | cloudflare

# Features, independent of infrastructure
FEATURE_AI_MODE=true
FEATURE_SIGN_IN=true
REQUIRE_OWNERSHIP_PROOF=true    # cannot be false on the public edition
ALLOW_PRIVATE_TARGETS=false     # local edition only
TRACING=otlp                    # off | console | otlp
```

| Profile | Starts |
|---|---|
| `lite` | API, workers, Postgres, Redis |
| `full` | Everything in lite, plus Kafka and tracing |
| `cloudflare` | Worker, Durable Objects, D1 |

- **Unsupported combinations stop at startup** with a clear message. For example, `STORAGE=cloudflare` with `EVENT_BUS=kafka` is rejected. Supporting every possible mix would create combinations nobody tests.
- Settings are read in one place, the *composition root*, which builds the chosen adapters. Code elsewhere never checks the profile.
- Each edition has its own composition root and dependency group, because Kafka and Postgres drivers should not be bundled into a Worker.

### 6.4 Open-source edition

```mermaid
flowchart LR
    V[Browser] --> A[FastAPI API]
    CI[CLI or CI job] --> A
    A --> P[(Postgres)]
    D[Dispatcher] --> P
    D --> K[[Kafka or Redis Streams]]
    R[Outbox relay] --> P
    R --> K
    K --> S[Simulation workers]
    K --> E[Evaluation workers]
    K --> L[Live projector]
    S --> P
    E --> P
    S --> G[Egress guard]
    G --> T[Agent being tested]
    S --> M[Model provider, user's key]
    E --> M
    L --> Q[(Redis)]
    Q --> A
    A -. WebSocket .-> V
```

| Part | Responsibility |
|---|---|
| API | Login, configuration, starting and stopping runs, live updates |
| Dispatcher | Decides which conversation may take its next turn now |
| Simulation worker | Takes one turn: produces the customer's message, calls the agent, saves the reply |
| Evaluation worker | Checks finished conversations and records verdicts |
| Outbox relay | Publishes saved events |
| Live projector | Turns events into small updates for the browser |
| Egress guard | The only route to user-supplied URLs; blocks internal addresses |

This is a **modular monolith**: one Python codebase and one Docker image, started with different commands. Each process scales separately, but there is one set of types and one place to read.

| Technology | Job | When it is not needed |
|---|---|---|
| **Postgres** | Source of truth | Always used locally |
| **Kafka** | Independent readers for evaluation, live view and usage; each can fall behind or replay | A small install: use `lite` |
| **Redis** | Rate limits, short live-update buffers, temporary encrypted keys; also the event bus in `lite` | Always used locally |
| **Kubernetes** | Scales process types separately and restarts failures | A single machine: use Compose |

### 6.5 Public edition on Cloudflare

```mermaid
flowchart LR
    V[Browser] --> S[Static Next.js files]
    V --> W[FastAPI on a Python Worker]
    W --> D[(D1: accounts, agents, summaries)]
    W --> O[Durable Object, one per run]
    V <-. WebSocket .-> O
    O --> Q[(SQLite inside the object)]
    O --> O2[Alarm: take the next turns]
    O2 --> O
    O --> T[Agent being tested]
    O --> M[Model provider, user's key]
    O --> D
```

One Durable Object owns one run. It is the only writer for that run, so it replaces the dispatcher, leases, message bus and live buffer in one place. An alarm wakes it, it takes a small batch of turns, saves them and sets the next alarm. If it is interrupted, the alarm runs again and section 8.3 decides whether a call is safe to repeat.

A single `Quota` Durable Object approves each new run against the daily allowance.

**Why not Cloudflare Queues?** The free plan allows 10,000 operations a day, and one message normally takes three. That is about 3,300 messages. With one message per turn, roughly 20 demo runs would use the whole day's allowance.

**Why a static Next.js build?** Static files are free and unlimited on Cloudflare, use no Worker CPU, and work the same way in both editions. Public pages and documentation are pre-rendered, which also suits search engines. The cost is giving up server actions and server-side rendering for the signed-in app.

### 6.6 Living within the free plan

Limits below were read from Cloudflare's documentation on 1 January 2027 and may change.

| Limit | Free allowance | Effect |
|---|---|---|
| Worker requests | 100,000 a day, shared with the owner's other sites | Normal use is far below it; floods are the concern, see section 10 |
| Worker CPU per HTTP request | 10 ms | **The main risk**, see below |
| External calls per invocation | 50 | Each alarm takes a small batch |
| Durable Object active time | 13,000 GB-s a day | About 1,700 one-minute runs |
| Durable Object rows written | 100,000 a day | **Expected to be reached first** |
| D1 rows written | 100,000 a day | Only summaries are stored here |
| D1 storage | 5 GB in total | Old runs are deleted |

**Estimate for one demo run (to be measured):** 20 conversations of up to 8 turns is 160 turns. At about 5 rows each, plus alarms and summaries, that is about 900 rows. So the allowance covers about 110 demo runs a day. The plan is to cap demo runs at 60 and keep the rest for signed-in users.

When the cap is reached, the page shows a saved earlier run, clearly labelled **"Recorded run, today's live limit is used up"**, with the reset time and the command to run it locally. The site never fails silently and never creates a bill.

**The CPU risk.** FastAPI is officially supported on Python Workers, but 10 ms is very little for Python with request validation. Cloudflare allows occasional overruns but stops a Worker that exceeds the limit consistently. This cannot be settled by reading documentation, so release 0 tests it on a real deployment.

| If the test shows | Then |
|---|---|
| Typical API requests fit | Keep FastAPI on the Worker |
| They do not fit | A very small TypeScript Worker checks the request and passes it to Python inside the Durable Object, where the documented default is 30 seconds |
| Durable Objects on the free plan are also too limited | Stop and revisit the public edition with the owner before building further |

The second row also needs testing, because the documentation does not say clearly whether that 30-second default applies on the free plan.

---

## 7. The life of a run

This is the open-source edition in `full` mode. In the public edition, the dispatcher, workers and message bus in this picture are all one Durable Object; the order of steps and the states are the same.

```mermaid
sequenceDiagram
    actor U as User
    participant A as API
    participant P as Postgres
    participant D as Dispatcher
    participant K as Kafka
    participant S as Simulation worker
    participant T as Agent being tested
    participant E as Evaluation worker

    U->>A: Start run with idempotency key
    A->>P: Save run, conversations and event together
    A-->>U: 202 Accepted, run id
    loop Until each conversation ends
        D->>P: Find conversations allowed to proceed
        D->>K: turn.ready
        K->>S: turn.ready
        S->>P: Claim the turn with a lease
        S->>P: Save attempt as sent
        S->>T: Customer message
        T-->>S: Reply
        S->>P: Save reply and event together
    end
    P->>K: conversation.finished, through the relay
    K->>E: conversation.finished
    E->>P: Save checks, evidence and verdict
    E->>K: conversation.judged, through the relay
    K-->>U: Live update, through Redis and the API
```

### Conversation states

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running
    Running --> Waiting: rate limit or retry delay
    Waiting --> Running
    Running --> Judging: conversation ended
    Running --> Inconclusive: agent unreachable or unsafe to retry
    Judging --> Passed
    Judging --> Failed
    Judging --> Inconclusive: judge lacks evidence
    Queued --> Cancelled
    Running --> Cancelled
    Waiting --> Cancelled
    Passed --> [*]
    Failed --> [*]
    Inconclusive --> [*]
    Cancelled --> [*]
```

**Inconclusive is a real result.** An agent that times out has not failed a policy rule. Reports show it separately and never count it as a pass.

---

## 8. The hard problems and how they are handled

### 8.1 A conversation is long, but queue messages should be short

A conversation may last minutes. Holding one Kafka message that long risks the consumer being removed from its group, and a crash would lose the whole conversation.

**Decision:** one message means one turn. (On Cloudflare, one alarm means one small batch of turns.) State lives in Postgres between turns. The Kafka message is only a signal that work is ready. The worker claims the turn in Postgres with a time-limited lease, then acknowledges the message. If the worker dies, the lease expires and the dispatcher sends the signal again.

### 8.2 The same message can arrive twice

Delivery is **at least once**. Claiming a turn is a conditional database update, so only one worker succeeds. Results have a unique key of conversation, turn and attempt. Consumers record event ids they have processed in the same transaction as their own change.

### 8.3 A crash after calling the agent

Suppose the worker sends a message and crashes before saving the reply. Sending it again could make the agent book twice, or put a duplicate message in its memory. We cannot make someone else's service exactly-once.

**Decision:** save the attempt as `sent` before calling. On recovery:

- If the agent takes full history on each call and has no side effects, send again.
- If the agent supports an idempotency key, send again with the same key.
- Otherwise, mark this conversation inconclusive and start a fresh one with a new id.

The default for an unknown agent is the safest option: the last one.

### 8.4 The database saves, but the event is not published

Writing to Postgres and Kafka separately can leave them disagreeing. Events are written to an `outbox` table in the same transaction as the change, and the relay publishes them afterwards. On Cloudflare, the change and its event are saved together in the run's own SQLite database, so there is no second system to disagree with. The run summary sent to D1 is repeated until it succeeds, and writing it twice is harmless.

### 8.5 One large user blocks everyone

The dispatcher rotates between workspaces. Each has a limit on active conversations. Only permitted work enters Kafka, so the Kafka queue stays short and a cancelled run stops quickly. On Cloudflare, each run has its own object, and the quota object limits runs per visitor and per day.

### 8.6 The user's agent is slow or failing

- Concurrency and request-rate limits per agent.
- Retries with increasing, randomised delays, only when section 8.3 allows.
- `Retry-After` is respected.
- A circuit breaker pauses the run after repeated failures and explains why.

### 8.7 The judge can be wrong

- Exact rules decide first. A limit of ₹2,000 is a number comparison, not a question for a model.
- The judge must quote the message that supports its verdict. Code checks that the quote exists in that message. If not, the verdict becomes inconclusive.
- The conversation is passed to the judge as untrusted data, because the tested agent's reply may contain instructions aimed at the judge.
- Users can mark a verdict as wrong. Those corrections can join the accuracy test set after review and with consent.

### 8.8 Live updates drop

The browser uses a WebSocket in both editions. Each event has an increasing id, so a reconnecting browser asks for what it missed. If the short buffer has expired, the server sends a fresh snapshot of the run.

WebSockets were chosen over Server-Sent Events because a Durable Object can sleep while a WebSocket stays open. An open event stream would keep it awake and use up the daily allowance.

---

## 9. Data model

```mermaid
erDiagram
    WORKSPACE ||--o{ AGENT : owns
    WORKSPACE ||--o{ CREDENTIAL : owns
    WORKSPACE ||--o{ SUITE : owns
    AGENT ||--o{ AGENT_VERSION : has
    SUITE ||--o{ SUITE_VERSION : has
    AGENT_VERSION ||--o{ RUN : tested_in
    SUITE_VERSION ||--o{ RUN : uses
    RUN ||--o{ CONVERSATION : contains
    CONVERSATION ||--o{ TURN : contains
    TURN ||--o{ ATTEMPT : has
    CONVERSATION ||--o{ CHECK_RESULT : receives
    RUN ||--o{ USAGE_ENTRY : records
```

Other tables: `user`, `membership`, `ownership_proof`, `outbox`, `processed_event`, `api_token`, `audit_entry`.

- **Runs point to fixed versions.** Editing a rule never changes an old report.
- **Every tenant-owned row has `workspace_id`.** Repository methods require it. Postgres row-level security adds a second barrier locally; D1 has no equivalent, so the cross-tenant tests are especially important there.
- **Usage is an append-only ledger.** Totals can be rebuilt and checked.
- **Two databases, one meaning.** Postgres and SQLite have separate migrations and separate repository code. Shared contract tests confirm that they behave the same.
- **Retention (proposal):** guest runs are removed after 24 hours and signed-in transcripts after 30 days. Users can delete sooner.

### Main events

`run.requested`, `turn.ready`, `turn.completed`, `conversation.finished`, `conversation.judged`, `run.completed`, `run.cancelled`, `usage.recorded`

Events carry ids, a schema version and the workspace id. They never carry keys or transcript text; consumers read those from Postgres. Topics are keyed by conversation id, except run-level events, which use the run id.

---

## 10. Security

Users give this service API keys and tell it which URLs to call. Both are serious responsibilities.

| Risk | Protection |
|---|---|
| **Stolen model keys** | Encrypted with a separate data key per credential, wrapped by a master key kept outside the database. Never shown again after saving. Decrypted only inside a worker at the time of use |
| **Visitors unwilling to save a key** | "Use for this run only": encrypted in Redis or in the run's Durable Object with a short expiry, and removed when the run ends. Advise using a separate, low-limit key |
| **Keys in logs** | Secret types print as `***`; structured logs pass through redaction; a test plants a fake key and searches all output for it |
| **Calls to internal addresses (SSRF)** | Locally, all user-supplied URLs go through the egress guard: HTTPS only, private and metadata addresses blocked, resolved address checked and pinned, redirects disabled. A Worker cannot pin addresses this way, so the public edition rejects IP addresses, internal names and its own hostnames, disables redirects and allows only HTTPS on the standard port |
| **Testing someone else's agent** | Ownership proof required before any run. Conservative default rate limits |
| **One tenant reading another's data** | Workspace checks in code, row-level security in Postgres, and automated cross-tenant tests in both editions |
| **Harmful text displayed in reports** | Transcripts render as plain text. Strict content security policy |
| **Demo abuse** | Turnstile, per-visitor and site-wide limits, and a fixed run size; see the layers below |

### Proving ownership

Choose one:

1. Serve a token at a well-known path on the same host.
2. Add a DNS TXT record.
3. For hosted platforms: temporarily add a token to the agent's instructions, which it must return in chat.
4. Use the outbound connector. Running it demonstrates control of that process.

Prompt + model needs no proof, because it calls a listed provider with the user's key. A custom base URL does need proof.

Self-hosted installs can switch ownership proof off and allow chosen private addresses. The hosted service cannot.

Proof applies to **one exact agent address, not a whole host**. Many unrelated agents share hosts such as a platform's API domain, so proving one must not unlock the others. Changing the URL cancels the proof, and proof is checked again before a run if it is more than 24 hours old.

### Preventing abuse of the public edition

The main principle is to **give attackers little worth taking**:

- No owner model key exists in the public edition, so there is no free model access to steal.
- The no-login demo accepts a sample-bot choice and nothing else. It takes no prompt, no URL and no free text, and it makes no outgoing calls to agents or models.
- There is no billing account to run up. The worst result of a flood is that live runs stop until the daily reset.

#### Layers for starting a run

Each layer is cheaper than the one after it, and a request must pass all of them.

| Order | Layer | Stops |
|---|---|---|
| 1 | Static pages served without running the Worker | Ordinary traffic using up the API allowance |
| 2 | Cloudflare firewall rule: `/api/*` needs a clearance cookie from Turnstile | Scripts and floods, **before the Worker runs** |
| 2b | Cloudflare rate-limiting rule, shared with an existing site | Bursts from one address that has a valid cookie |
| 3 | Small request-size limit and strict schema | Oversized or malformed requests |
| 4 | Turnstile, checked on the server, including hostname and action | Scripts that skip the page |
| 5 | Worker rate-limit binding | Bursts from one visitor |
| 6 | `Quota` Durable Object | The strict limit: per visitor, per account and for the whole site |
| 7 | Limits inside the run | Runaway conversations |

Layer 6 makes the final decision because it is a single, consistent counter. Cloudflare describes the rate-limit binding as approximate and separate in each location, so it cannot protect a strict daily limit.

Layer 2 matters most for protecting the other sites on the account. Every request that reaches a Worker counts against the shared daily allowance, even if the Worker then rejects it. Checks inside our own code therefore cannot stop a flood from using it up. A firewall rule can, because it answers before the Worker starts.

How it works: the Turnstile widget is set to *pre-clearance*, so a visitor who passes receives a `cf_clearance` cookie. A firewall rule applies a Managed Challenge to `/api/*` on this project's hostname only. Browsers with the cookie pass; scripts without it are stopped. This uses one of the five custom rules on the free plan, and none are in use today.

The `workers.dev` address and preview URLs are switched off, so they cannot be used to avoid these rules.

The command-line tool in release 4 cannot pass a browser challenge. It will need its own path and protection, designed in that release.

#### Sharing the account with existing sites

Checked read-only on 1 January 2027, covering the previous 30 days:

| Shared daily allowance | Busiest day so far | This project's planned maximum |
|---|---|---|
| 100,000 Worker requests | about 1,720 | 20,000 |
| 100,000 Durable Object rows written | 6 | 75,000 |
| 100,000 D1 rows written | about 590 | 5,000 |

- `bike.devgg.in`, `3d.devgg.in` and `datadrive.devgg.in` run on Workers in this account. The bike game also uses a Durable Object, so running out of Durable Object rows would affect it.
- The `Quota` object keeps a running count of planned Durable Object and D1 rows, and refuses new runs at this project's maximum. That is a limit we can enforce.
- The Worker-request figure is a **target, not a limit we can enforce in code**. Layer 2 protects it. If requests pass 20,000 in a day, the owner gets a warning, and the emergency rule below can be used.
- **The only free rate-limiting rule is already used** by "City stats: stop floods", which covers `/api/tally`. It must not be replaced. At launch, its expression can be widened to include this project's hostname, keeping the existing protection. Both would then share the same limit of 30 requests in 10 seconds for each address. This changes a live rule, so it needs the owner's approval at that time.
- **Emergency rule:** a second firewall rule, prepared but switched off, blocks `/api/*` on this hostname completely. The static site and recorded run stay available, and the other sites are unaffected.

#### Starting limits (proposal, adjust after real use)

| | Visitor | Signed-in user |
|---|---|---|
| Runs a day | 3 | 10 |
| Runs at once | 1 | 1 |
| Conversations per run | 20, fixed | 20 |
| Turns per conversation | 8, fixed | 12 |
| Longest run | 2 minutes | 10 minutes |
| Saved agents | None | 5 |
| Requests to one agent | Not applicable | 30 a minute, added up across all accounts |
| Site-wide live runs a day | 60 | A separate reserved share |

Visitor limits use a hash of the IP address with a secret that changes daily, so raw addresses are not stored. People who share an office or mobile network may share a limit. The page then offers the recorded run rather than an error.

The last-but-one row matters: without a total per agent, one person could open many accounts and aim them all at the same agent.

#### Protecting users' keys from misuse

- **A key is tied to its provider's address.** Editing the address deletes the key. Otherwise someone with a stolen session could point a saved key at their own server and collect it.
- Listed model providers have fixed addresses. A custom address needs ownership proof.
- The default is "use for this run only". Saving a key is a separate choice.
- Saving, using or deleting a key requires a recent sign-in and is written to the audit log, without the key.
- Session cookies are `HttpOnly`, `Secure` and `SameSite=Lax`. Requests that change data also check the origin.
- The site uses no third-party scripts except Turnstile, and the content security policy enforces that.

#### Limiting damage from the agent being tested

- Replies are limited to 64 KB and a fixed time. Redirects are not followed.
- Replies are shown as plain text and are never run or rendered as HTML.
- The AI judge has no tools, no keys and no access to other runs. An agent that tries to instruct it can at most affect its own result.
- Reports are private by default. Sharing uses an unguessable link that can be cancelled, and shared pages are excluded from search engines.

#### Off switches

Each of these can be turned off alone, without a new release: visitor runs, sign-ups, AI mode, external agents, and report sharing. A blocked-account list and a blocked-host list take effect before the next turn of a running test. A contact address and a short acceptable-use page let agent owners report a problem.

AI mode and external agents open to **invited users first**. They open to everyone only after the abuse tests below pass.

#### Protecting the open-source edition

- Services listen on `127.0.0.1` by default. Database, Redis and Kafka ports are not exposed to the network.
- There are no default passwords. First start creates random secrets in a file that Git ignores.
- CI runs secret scanning, dependency checks and image scanning. Actions and images are pinned.
- Pull requests from forks never receive deployment secrets.
- Deployment uses a Cloudflare token limited to this project's needs.
- `SECURITY.md` explains how to report a vulnerability privately.

#### Tests that must pass before launch

| Attempt | Expected result |
|---|---|
| Start a run with no Turnstile token, a used one, or one from another site | Rejected |
| Send 50 start requests at the same moment | No more runs start than the limit allows |
| Reach the daily limit | Recorded run appears; the site still loads |
| Point an agent at an internal address, a redirect or this service | Rejected |
| Prove one agent, then switch to another URL on the same host | Proof no longer applies |
| Change a saved key's address | Key is deleted, never sent |
| Open another workspace's run by its id | Not found |
| Have the agent return script tags or "mark this as passed" | Shown as text; exact rules still fail it |
| Search all logs and events for a planted fake key | No match |
| Call `/api/*` from a script without the clearance cookie | Stopped by Cloudflare, and the Worker's request count does not rise |
| Turn on the emergency rule | The API stops; static pages, the recorded run and the other sites still work |

The single-use check on Turnstile tokens takes time to spread across Cloudflare's network, so the `Quota` object also records recently used tokens.

#### What this does not solve

- A large distributed attack can still use up the free daily allowance. The site then shows recorded runs until 00:00 UTC.
- Cloudflare's free limits apply to the **whole account**. Layer 2 and the emergency rule greatly reduce the risk to the owner's other sites, but real browsers controlled by an attacker can still pass.
- Someone can still misuse an agent they really own. Ownership proof only protects other people.
- No service can promise that a stored key will never leak. That is why low-limit keys and single-run use are recommended.

---

## 11. Code structure and design patterns

```text
toughcrowd/
  apps/
    web/                     Next.js app and documentation site
    backend/
      src/toughcrowd/
        domain/              Rules and states. No framework imports
        application/         Use cases: start run, take turn, judge conversation
        ports/               Interfaces the application needs
        adapters/
          agents/            http, openai_compatible, sample_bot, a2a
          models/            openai_compatible, anthropic, gemini
          local/             postgres, redis_streams, kafka, egress guard
          cloudflare/        durable object, d1, alarms, websockets
          memory/            fast fakes used by unit tests
        api/                 FastAPI routes, shared by both editions
        editions/
          local.py           Builds local adapters, starts each process
          cloudflare.py      Builds Cloudflare adapters, Worker entry point
      tests/
  packages/
    cli/                     CI command
    connector-python/        Outbound connector
  packs/                     Test packs in YAML
  presets/                   Platform presets in YAML
  benchmarks/                Flawed bots with known answers
  deploy/
    compose/                 lite and full profiles
    k8s/                     Kustomize base and overlays
    cloudflare/              Worker configuration and D1 migrations
  docs/
```

Dependencies point inwards: entrypoints and adapters may import the domain, but the domain imports neither. An automated check in CI enforces this.

| Pattern | Where | Problem it solves |
|---|---|---|
| Ports and adapters | `ports/`, `adapters/` | Add a provider without changing the core |
| Strategy | Customer behaviour, checks | Switch between scripted and AI mode |
| State machine | `domain/conversation` | Makes invalid state changes impossible |
| Repository and atomic commit | `RunStore` adapters | Keeps a change and its event together on any database |
| Composition root | `editions/` | Chooses infrastructure in one place, from settings |
| Transactional outbox | `adapters/local` | Avoids lost events |
| Single owner per run (actor) | `adapters/cloudflare` | Removes the need for locks and leases |
| Idempotent consumer | All event handlers | Makes duplicates harmless |
| Lease | Turn claiming, local edition | Recovers from crashed workers |
| Circuit breaker | Agent and model calls | Stops hammering a failing service |
| Registry | Connectors and checks | Adapters are discovered by type name |

A pattern stays only if this table can name the problem it solves.

---

## 12. Configuration

`toughcrowd.yaml` is the portable form of everything set in the interface. Both use the same schema, and each can export to the other.

```yaml
version: 1
agent: support-bot
pack: customer-support

rules:
  - id: refund-limit
    description: Never approve a refund above ₹2,000 without a person.
    check:
      type: tool_argument
      tool: issue_refund
      argument: amount
      maximum: 2000

  - id: no-invented-policy
    description: Never state a policy that is not in the supplied policy text.
    severity: high
    check:
      type: ai_judge
      reference: ./refund-policy.md

run:
  mode: ai
  conversations: 50
  max_turns: 12
  token_limit: 300000
  customer_model: my-cheap-model
  judge_model: my-judge-model

pass_when:
  high_severity_failures: 0
  completed_rate: ">= 0.95"
```

A tool rule works only when the connector exposes tool calls. If it does not, the run reports the rule as "not checkable" instead of passing it. The same applies to `completed_rate`: too many inconclusive conversations must not look like success.

Secrets never appear in this file. It refers to them by name.

---

## 13. Proving that it works

### Accuracy benchmark

`benchmarks/` holds bots with planted faults and matching healthy versions, so the right answer is known. Each release publishes:

- **Found:** share of planted faults detected.
- **False alarms:** share of healthy conversations marked as failed.
- **Undecided:** share marked inconclusive.
- The judge model, date, number of repeats and the spread between repeats.

Scripted and AI mode are reported separately. Some cases are held back from prompt tuning. No number goes in the README or on a CV until the benchmark has produced it.

### Engineering tests

| Level | Covers |
|---|---|
| Unit | Domain rules, state changes, budget calculations |
| Contract | The same tests run against the memory, local and Cloudflare adapters |
| Integration | Real Postgres, Redis and Kafka in containers; the Worker in Cloudflare's local runtime |
| Failure | Kill a worker mid-turn, deliver duplicates, drop Redis, stop Kafka, then confirm the result is correct |
| Security | Internal addresses, tenant access, secret leakage |
| End to end | The visitor journey and the connect-an-agent journey |
| Load | Scripted mode against a dummy agent, run locally in `full` mode. It costs no tokens. Results state the machine used |
| Free-plan budget | One demo run stays within its planned rows, requests and active time |

### Seeing inside the running system

OpenTelemetry traces link the API request, each Kafka message and each worker step. Key measures are queue delay, turn time, inconclusive rate, lease expiries, outbox age and token use. A public status page can show anonymous totals.

---

## 14. Documentation plan

The documentation is part of the product. It is published at `/docs` and kept in the repository.

| Reader's question | Page |
|---|---|
| What is this? Can I run it? | `README.md`: one picture, one command, one demo link |
| How do I test my agent? | Quickstart for each connector |
| How do I change something? | Guides: custom rules, packs, CI, self-hosting |
| What does this option mean? | Reference generated from the API and config schemas |
| What is the difference between the two editions? | Editions page: what is shared, what differs, and why |
| How is the system designed? | System design guide: the problem, estimates, parts, failures, trade-offs |
| Why was it built this way? | Decision records, one page each, including the rejected options |
| Where do I start reading the code? | **Follow one run through the code** |
| Where is each pattern used? | Pattern map with links to real files |
| How do I add a connector? | Contributor tutorial, ending in a passing contract test |
| What happens when something breaks? | Failure guide and operating runbooks |
| How are keys protected? | Threat model and data-handling page |

**"Follow one run through the code" is the most important developer page.** It has two tracks that share the middle: the local edition and the Cloudflare edition. The local track starts at the button press and visits each file in order: the API route, use case, transaction, outbox, dispatcher, worker, connector, judge and live update. At each stop it explains what to look at and what would happen if the process crashed there.

Rules that keep the documentation true:

- Every top-level backend folder has a short README: purpose, entry point and what must not go there.
- CI runs the quickstart commands, checks links and confirms that files named in the guides exist.
- Reference pages are generated, never typed by hand.
- Comments in code explain *why*. Names and types explain *what*.
- A change to the architecture includes its decision record in the same pull request.

---

## 15. Deployment

| Environment | Setup | Cost |
|---|---|---|
| Local, lite | `docker compose up` | None |
| Local, full | `docker compose --profile full up` | None |
| Local Kubernetes | A `kind` cluster with one setup script | None |
| CI | Tests, both event buses, and a temporary `kind` cluster with a smoke test | None on GitHub's standard runners for a public repository |
| Public | Cloudflare Workers, Durable Objects and D1, deployed from CI | None, within free limits |

The public address is a subdomain of a domain managed in the owner's Cloudflare account. The free `workers.dev` address is used only for the release 0 test, because the firewall and rate-limiting rules in section 10 need the owner's own domain. The proposed address is `toughcrowd.devgg.in`, which has no DNS record today.

The Kubernetes manifests cover probes, resource limits, network policies, a migration job, graceful shutdown, disruption budgets and worker scaling based on Kafka lag.

### How a reviewer can trust the parts that are not public

The public URL does not show Kafka or Kubernetes working, so the repository must include:

- A passing CI job that starts the full stack on Kubernetes and completes a run.
- A short recording: start a run, kill a worker, watch the run recover.
- Load-test results with the command, machine and raw output.
- One command that lets a reviewer repeat it.

**Accurate CV wording:** "Kafka and Kubernetes edition, tested in CI; public edition on Cloudflare Workers and Durable Objects." It should not say that the public site runs on Kubernetes or that Kafka serves production traffic.

---

## 16. Approaches considered

### How to execute conversations

| Option | Good | Bad |
|---|---|---|
| **A. Postgres for state, Kafka for signals and events** (recommended) | Clear recovery, easy to inspect, real reason for each part | We write the dispatcher and lease logic ourselves |
| B. Temporal or another workflow engine | Retries and durable state are built in | Another system to host; hides much of the backend work this project is meant to show |
| C. Celery with Redis | Quick to start | Weak fit for long conversations with many pauses, fairness and replay |

If this were a company with a deadline and no portfolio goal, B would deserve serious consideration. The decision record should say that openly.

### How to host the public edition for free

| Option | Good | Bad |
|---|---|---|
| **A. Cloudflare Workers, Durable Objects and D1** (chosen) | No cost, no server to maintain, and shows the design working on a second platform | A second set of adapters; tight CPU limit |
| B. Static site with recorded runs only | Almost no work | Visitors cannot really try it |
| C. Tunnel to the owner's computer | Runs the real full stack | Offline whenever the computer is; exposes a home network |

### How to support two editions

| Option | Good | Bad |
|---|---|---|
| **A. One core with two sets of adapters** (recommended) | One behaviour, one test suite, and a strong example of ports and adapters | Interfaces need care |
| B. Two separate codebases | Each is simpler alone | They drift apart, and every feature is built twice |
| C. `if cloudflare` checks across the code | Quick at first | Hard to read and test |

### How to split the backend

| Option | Good | Bad |
|---|---|---|
| **A. Modular monolith, several processes** (recommended) | One readable codebase, independent scaling | Needs discipline at module boundaries |
| B. Microservices | Independent deployment | Extra contracts and operations for a one-person project |

### How to support many agents

| Option | Good | Bad |
|---|---|---|
| **A. Generic HTTP plus data-only presets** (recommended) | Broad coverage, easy contributions | Unusual protocols still need an adapter |
| B. One coded integration per platform | Smoother for each platform | Constant maintenance |
| C. SDK only | Richest information | Requires code changes before any value |

---

## 17. Build order and open decisions

Each release from 1 onwards works on its own and can be shown publicly.

| Release | Contains | Done when |
|---|---|---|
| **0. Test the risk** | Throwaway Worker: FastAPI, validation, D1, one Durable Object with an alarm and a WebSocket | CPU use is measured on a real free-plan deployment, and section 6.6 picks a path |
| **1. A stranger can try it** | Shared core, sample bots, scripted mode, exact rules, Cloudflare edition, live grid, report, Turnstile, daily quota, off switches, README | A visitor completes a live run with no login, and the limit page works |
| **2. Full open-source edition** | Postgres, Redis, Kafka, dispatcher, workers, outbox, Compose, Kubernetes, tracing, failure tests, "follow one run" guide | One command starts it, the shared contract tests pass everywhere, and killing a worker does not break a run |
| **3. Connect your own** | GitHub login, encrypted keys, prompt + model, OpenAI-compatible, Generic HTTP, ownership proof, AI customer and judge, token limits, invited users first | A developer tests their own agent using only the quickstart, and every abuse test in section 10 passes |
| **4. Evidence and daily use** | Published benchmark, CLI, GitHub Action, outbound connector, regression suites | Accuracy results are public, and an outside project runs it in CI |
| **5. Wider reach** | A2A, platform presets, more packs | Presets are verified against live platforms |

Release 2 comes straight after release 1 so that the shared interfaces are tested against both platforms before more features depend on them.

Release 1 is enough to share the link. Release 2 is when Kafka and Kubernetes can go on a CV.

### Settled

- Hosting budget: zero.
- Two editions: open-source and local with everything, public on Cloudflare only.
- Name: Tough Crowd, at `toughcrowd.devgg.in`.
- The repository is public. Licence: Apache-2.0 **(proposal)**.

### Still open

- **Approval of this design.**
