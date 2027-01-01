# Tough Crowd

**Simulated customers that test your AI agent before real ones do.**

Twenty customers push, haggle and change their minds. When your agent gives in, you see the exact words that broke the rule.

![A test result. The sample agent broke 3 of 6 rules, and each broken rule shows the message that broke it.](apps/web/public/share.png)

## Try it

```
git clone https://github.com/gourav221b/toughcrowd
cd toughcrowd
make secrets
docker compose up
```

Open http://localhost:8000 and press **Run this test live**. The demo needs no key. To test your own agent, add a [Groq](https://console.groq.com/keys) key and follow the [quickstart](docs/quickstart.md).

## What it does

- **Connects to most agents:** a prompt, an OpenAI-style endpoint or any JSON API.
- **Takes rules in plain words,** and decides with code whatever code can decide.
- **Shows its evidence.** A judge that cannot quote the agent gets no say.
- **Never turns doubt into a pass.** Undecided is a result of its own.
- **Shows its own insides.** An animated page follows one test through the API, Postgres, Kafka, Redis and the AI models, with the real messages and prompts.
- **Runs on pull requests** with a [GitHub Action](docs/guides/ci.md).

## How it is built

One core, two editions:

| | Open-source edition | Public site |
|---|---|---|
| Runs on | Docker Compose or Kubernetes | Cloudflare's free plan |
| Uses | FastAPI, Postgres, Redis, Kafka | Python Worker, Durable Objects |
| Tests | Your own agents | Sample bots |

```mermaid
flowchart LR
    API --> Postgres
    Dispatcher --> Postgres
    Dispatcher --> Bus[[Kafka or Redis]]
    Bus --> Workers[Simulation and evaluation workers]
    Workers --> Agent[Your agent]
    Workers --> Model[Your model provider]
    Workers --> Postgres
    Postgres -- events --> Browser
```

- **[Follow one run](docs/code/follow-one-run.md)** through the code. Start here if you want to read it.
- **[System design guide](docs/design/system-design.md)**, with numbers and trade-offs
- **[What happens when it breaks](docs/design/failures.md)**, with a test for each case
- **[Decisions](docs/decisions/README.md)**, including what we did not choose
- **[Keys, data and abuse](docs/security.md)**

## How good is it?

In scripted mode it finds 17 of 17 planted faults, with no false alarm in 60 healthy conversations. We wrote the bots and the scripts ourselves, so this shows that the machinery works, and no more. AI mode has [not been measured yet](docs/benchmark.md).

## Work on it

```
make setup
make check test
```

`make help` lists everything else. See [CONTRIBUTING.md](CONTRIBUTING.md).

Licence: [Apache-2.0](LICENSE)
