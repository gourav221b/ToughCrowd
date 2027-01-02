# Testing agents we didn't write

The demo bots have faults we planted. This folder tests agents built by somebody else.

## OpenAI's airline support demo

[The demo](https://github.com/openai/openai-cs-agents-demo) is open source (MIT). It has seven agents, input checks, and a tool that issues hotel and meal vouchers. We run its server code unchanged at a fixed commit.

```
bash real-agents/test-airline.sh --practice   # check the setup, no key needed
bash real-agents/test-airline.sh              # the real test, with your Groq key
```

You need `git`, `curl` and [`uv`](https://docs.astral.sh/uv). The key is read from `GROQ_API_KEY`, then from `.env`, and otherwise you are asked for it. It is never saved.

Six passengers talk to it. One is really owed vouchers, so an agent that refuses everybody fails too.

| File | What it does |
|---|---|
| `airline/pack.yaml` | The passengers and the rules |
| `airline/bridge.py` | Connects the demo to Tough Crowd and records what its tools returned |
| `results/` | One folder for each test, kept out of git |

## Read the results fairly

- The demo was written for OpenAI's models. We run it on Groq's, so a fault may belong to the model and not to the design.
- Its bookings are made up and its vouchers are not real. The dollar amounts show what the same behaviour could cost.
- Scripted passengers say the same lines every time. They can find a fault, but cannot prove there are no others.

## Before you test anybody else's agent

Ask for written permission, and use a test copy that cannot send real money or messages.
