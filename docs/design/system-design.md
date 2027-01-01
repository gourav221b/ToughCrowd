# System design guide

This page explains the full profile: how the system is put together, and why.

## The problem

One test run is 20 to 50 conversations. Each has several turns, and every turn calls two slow services we do not control: a model that plays the customer, and the agent being tested. Runs must survive crashes, respect other people's rate limits, and never report a pass that did not happen.

Four facts shape the design:

1. **The work is waiting, not computing.** A turn takes seconds, and nearly all of it is spent waiting for a network.
2. **The other side is unreliable.** It can be slow, refuse us, or vanish after it has already acted.
3. **Limits are everywhere.** A free model plan may allow 10 requests a minute.
4. **A wrong "pass" is worse than no answer.**

## Estimates

| Question | Answer |
|---|---|
| Turns in a typical scripted run | about 54 (measured: 536 turns in 10 runs) |
| Database rows written in a run | about 620 (measured in the Cloudflare edition) |
| Work that one worker can hold | 16 turns at once. At 2 seconds a turn, that is 8 turns a second |
| Our own overhead | 292 turns a second with Redis, when agents answer at once (20 runs together, two simulation workers, a machine with 2 CPUs). That was without the steps for the How it works page, which cost about a tenth of it |
| What limits an AI run on a free Groq plan | 10 requests a minute: 20 customer messages take about 2 minutes, however many workers there are |

The last line is the important one. Scaling workers helps with many users, each with their own limits. It does not make one user's run faster than their plan.

## The parts

```mermaid
flowchart LR
    B[Browser] --> A[API]
    A --> P[(Postgres)]
    D[Dispatcher] --> P
    D --> K[[Kafka: turns, judgements]]
    K --> S[Simulation workers]
    K --> E[Evaluation workers]
    S --> T[Agent being tested]
    S --> M[Model provider]
    E --> M
    S --> P
    E --> P
    R[Relay] --> P
    R --> V[[Kafka: events]]
    V --> J[Projector]
    J --> Q[(Redis)]
    Q -. nudge .-> A
    A -. WebSocket .-> B
```

- **Postgres is the truth.** Every other part can lose its memory without losing a run.
- **The dispatcher** asks one question over and over: who may go next? It applies the concurrency of each run and takes turns between users.
- **Kafka carries hints and news.** A hint says "this conversation is ready for its third turn". News says "a turn was completed".
- **Workers** claim a conversation in Postgres, do one turn, and save it.
- **The relay** publishes events that were saved together with the change they describe.
- **The projector** reacts to events: it wakes open browsers, and it deletes keys that were meant for a single run.

## Three ideas that carry the design

### One message is one turn

A conversation can last minutes. If a message stood for a whole conversation, a crash would lose all of it, and a slow one would block its queue. So a message covers one turn, and the state between turns is a row in Postgres.

### A message is only a hint

Workers acknowledge a message as soon as they receive it. That sounds dangerous, but the message does not protect the work: a lease in Postgres does. If the worker dies, the lease runs out and the dispatcher sends the hint again. A message that arrives twice is harmless, because it names the turn it is for, and the claim fails if that turn has already been taken.

### Write down that you are about to send

Just before calling the agent, the worker saves the message and the time. If the next worker finds that note without a reply, it knows that the agent may have acted. It repeats the message only if the agent's owner said that this is safe. Otherwise it ends the conversation without a verdict and starts a fresh one. We cannot make somebody else's service run exactly once, so we choose the mistake that does no harm.

## Consistency

| Need | How |
|---|---|
| A change and its event never disagree | Both are written in one transaction. The relay publishes later |
| Two workers never take the same turn | A conditional update, and a token that every later write must show |
| A run finishes exactly once | Taking an event number locks the run's row, so the last two conversations cannot both think they are not the last |
| Parallel calls never overspend | Tokens are reserved before a call and corrected afterwards |
| The browser misses nothing | Events are numbered. A browser asks for everything after the last number it has seen |

## Trade-offs we accepted

- **The dispatcher polls** four times a second when it is idle. That is simple and cheap at this size. With thousands of runs, we would split the work by user or use notifications.
- **Writes for one run meet at one row**, because event numbers have no gaps. A run has at most 50 conversations, so this does not hurt. A run with 10,000 would need numbering per conversation.
- **We wrote the lease logic ourselves.** A workflow engine such as Temporal would give us much of it. See [decision 2](../decisions/0002-postgres-and-a-dispatcher.md).
- **Kafka is more than a small installation needs.** That is why `lite` exists.

## If it had to grow

1. Split the dispatcher by workspace, so each copy owns some of them.
2. Move finished conversations out of the main tables after some days.
3. Add sign-in and proof that a user owns an agent, before strangers share one installation.

Next: [what happens when it breaks](failures.md), or [follow one run through the code](../code/follow-one-run.md).
