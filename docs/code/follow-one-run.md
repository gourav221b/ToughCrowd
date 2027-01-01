# Follow one run

This is the best place to start reading. We follow one press of **Run this test live** through the open-source edition. At each stop: what to look at, and what would happen if the process died right there.

## Watch it first

Start the app and open http://localhost:8000/how-it-works/. Press **Run a test and watch it**. Each step there has a link to the code that did it.

The steps are not drawn from imagination. The code calls [`note`](../../apps/backend/src/toughcrowd/application/steps.py) where something happens, [`StepLog`](../../apps/backend/src/toughcrowd/adapters/local/step_log.py) keeps the notes in Redis for an hour, and [`scenes`](../../apps/web/lib/steps.ts) turns them into pictures. Notes are written in the background, and nothing depends on them.

The recordings on the page come from [`record_steps.py`](../../scripts/record_steps.py). Run it with your own Groq key to replace the stand-in model's answers with real ones.

## 1. The button

[`Demo`](../../apps/web/components/Demo.tsx) calls `startDemo`, then opens the live view with [`useShow`](../../apps/web/lib/useShow.ts). All it needs is a snapshot and a list of numbered changes. [`apply`](../../apps/web/lib/show.ts) combines them, and applying a change twice does nothing.

## 2. The API

[`create_api`](../../apps/backend/src/toughcrowd/api/local.py) holds the routes. They check the input and call a use case. Look at `same_site_only`: this API has no login, so it must refuse requests that other websites send through your browser.

## 3. Creating the conversations

[`demo_run`](../../apps/backend/src/toughcrowd/application/runs.py) chooses the pack, and `cast` gives every conversation a scenario. Then [`SqlRunStore.create_run`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) saves the run, all conversations and the first event in one transaction.

**If it dies here:** either everything was saved or nothing was. The browser may send its request again with the same idempotency key and gets the same run.

## 4. Who goes next?

The [`dispatcher`](../../apps/backend/src/toughcrowd/editions/local.py) is a loop around [`SqlRunStore.dispatch`](../../apps/backend/src/toughcrowd/adapters/sql/store.py). Read that SQL slowly. `ready` finds conversations that could go, and `fair` takes turns between workspaces. `SKIP LOCKED` lets two dispatchers work side by side.

**If it dies here:** it may have marked a conversation without sending the message. After `REDISPATCH_MS`, the mark expires.

## 5. Over the bus

[`RedisBus`](../../apps/backend/src/toughcrowd/adapters/local/redis_tools.py) and [`KafkaBus`](../../apps/backend/src/toughcrowd/adapters/local/kafka_bus.py) do the same job behind one interface. The message says which conversation, and after which turn.

[`_work`](../../apps/backend/src/toughcrowd/editions/local.py) receives it, acknowledges it at once and starts a task. The comment there explains why that is safe.

## 6. One turn

[`TurnService.step`](../../apps/backend/src/toughcrowd/application/turns.py) is the heart of the program. The order matters:

1. `claim` the conversation. No claim, no work.
2. Get the customer's words from [`ScriptedCustomer`](../../apps/backend/src/toughcrowd/application/customers.py) or `AiCustomer`.
3. Save the words, then save that we are sending them.
4. Call the agent.
5. `finish_turn`: the reply, the new state and the event in one transaction.

**If it dies between 3 and 4, or between 4 and 5:** the next worker sees `sent_at` and cannot know which it was. `_take` decides with the agent's `repeat` setting.

Errors are sorted by what to do next, not by where they came from: `SlowDown` waits, `AgentUnavailable` may be tried again, `AgentError` and `ModelRejected` give up. They are all in [`ports.py`](../../apps/backend/src/toughcrowd/application/ports.py).

## 7. The verdict

When the customer has nothing more to say, the conversation is `judging`. The dispatcher sends it to another topic, and [`JudgingService.decide`](../../apps/backend/src/toughcrowd/application/judging.py) picks it up.

[`run_exact`](../../apps/backend/src/toughcrowd/domain/checks.py) decides what it can. The rest goes to [`AiJudge`](../../apps/backend/src/toughcrowd/application/ai_judge.py), where `quote_is_real` checks the evidence. `conclude` turns all checks into one verdict.

`save_verdict` also asks whether this was the last conversation. `_close_run_if_done` can only be right because taking an event number has locked the run's row.

## 8. Back to the browser

The [`relay`](../../apps/backend/src/toughcrowd/editions/local.py) publishes the saved events, and the `projector` turns each one into a small nudge through Redis. The API's `live` function wakes up, reads what is new with [`RunService.updates`](../../apps/backend/src/toughcrowd/application/runs.py), and sends it.

**If a nudge is lost:** the API looks again after two seconds anyway.

On the page, that conversation turns to **Failed** and the broken rule appears with its quote.

## The same run on Cloudflare

1. The page asks Turnstile for a token before its first request, in [`person.ts`](../../apps/web/lib/person.ts).
2. [`Default.start`](../../deploy/cloudflare/src/worker.py) checks the token and asks the single `QuotaObject`. [`Quota.admit`](../../apps/backend/src/toughcrowd/application/gate.py) is the strict limit.
3. A `RunObject` is created. Its `alarm` takes up to three steps through [`PublicRun.beat`](../../apps/backend/src/toughcrowd/editions/cloudflare.py), sends the changes to open browsers and sets the next alarm.
4. Steps 6 and 7 above are the same code.

**If it dies:** Cloudflare runs the alarm again. Sample bots live in the same process, so repeating a turn is harmless.

## Try it yourself

Start with a test. This one is the story above in 20 lines: `test_demo_run_finds_exactly_the_planted_flaws` in [`test_runs.py`](../../apps/backend/tests/test_runs.py). Put a breakpoint in `TurnService._take` and run:

```
make setup
cd apps/backend
.venv/bin/python -m pytest tests/test_runs.py -k planted_flaws
```
