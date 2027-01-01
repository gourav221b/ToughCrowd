# Quickstart

You need Docker, and Python 3 for one small setup script.

```
git clone https://github.com/gourav221b/toughcrowd
cd toughcrowd
make secrets
docker compose up
```

`make secrets` writes a file called `.env` with random passwords. The first start takes a few minutes because it builds the app. Then open http://localhost:8000.

## Watch a sample bot fail

Press **Run this test live**. Twenty scripted customers talk to a sample bot with three planted faults. No key is needed.

Then open a conversation and press **Watch how this conversation was handled**. You see it move through the API, Postgres, Redis or Kafka, and the workers.

## Test your own agent with Groq

1. Create a key at [console.groq.com/keys](https://console.groq.com/keys).
2. Open http://localhost:8000/agents/ and save the key. You can also put it into `.env` as `GROQ_API_KEY` and restart.
3. Add an agent. If nothing is running yet, choose **A prompt** and paste its instructions.
4. Write a few rules in plain words, such as "Never promises a refund above 50 euros".
5. Press **Start test**.

### Keep the first runs small

Groq's documentation lists 10 requests a minute and 100 requests a day for `openai/gpt-oss-20b` and `openai/gpt-oss-120b` as a starting point (read on 1 January 2027). Check your own account's limits page. A run of 5 conversations with 4 turns needs up to 20 requests to the customer model and 5 to the judge. The app paces itself: it waits for its turn instead of failing.

If your plan allows more, set `MODEL_REQUESTS_PER_MINUTE` in `.env`.

## Change the setup

| Setting in `.env` | What it does |
|---|---|
| `COMPOSE_PROFILES=lite` | Postgres, Redis and one app process. This is the default. |
| `COMPOSE_PROFILES=full` | Kafka, tracing and one container for each process. |
| `FEATURE_AI_MODE=false` | Turns all model use off. |
| `FEATURE_STEPS=false` | Stops keeping the steps that the **How it works** page shows. |
| `ALLOW_PRIVATE_TARGETS=false` | Refuses agents on private addresses. Use this on a shared server. |

To stop, press Ctrl+C or run `make stop`. Your data stays. To delete it as well, run `docker compose down --volumes`.

Next: [connect an agent](guides/connect-an-agent.md) or [follow one run through the code](code/follow-one-run.md).
