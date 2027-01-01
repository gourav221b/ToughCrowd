# Map of folders and patterns

## Folders

| Folder | What is in it | What must not be in it |
|---|---|---|
| [`domain/`](../../apps/backend/src/toughcrowd/domain/model.py) | States, rules, checks, scripts | Databases, HTTP, models |
| [`application/`](../../apps/backend/src/toughcrowd/application/ports.py) | Use cases, and the interfaces they need | Anything about Postgres, Kafka or Cloudflare |
| [`adapters/`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) | One implementation for each outside service | Decisions about the product |
| [`editions/`](../../apps/backend/src/toughcrowd/editions/local.py) | Builds the adapters and starts processes | Business rules |
| [`api/`](../../apps/backend/src/toughcrowd/api/local.py) | HTTP routes of the local edition | SQL |
| [`bots/`](../../apps/backend/src/toughcrowd/bots/base.py) | Sample bots with switchable flaws | |
| [`packs/`](../../packs/common.yaml) | Test packs in YAML | |
| [`apps/web/`](../../apps/web/app/page.tsx) | The website | Server code |
| [`deploy/`](../../deploy/cloudflare/wrangler.jsonc) | Cloudflare and Kubernetes | |
| [`benchmarks/`](../../benchmarks/run.py) | Accuracy and load tests | |

Dependencies point inwards: `adapters` may import `application`, which may import `domain`, and never the other way round. [`test_boundaries.py`](../../apps/backend/tests/test_boundaries.py) enforces it.

## Patterns

A pattern is here only because it solves a problem we have.

| Pattern | Where | Problem it solves |
|---|---|---|
| Ports and adapters | [`ports.py`](../../apps/backend/src/toughcrowd/application/ports.py) | Two editions share one core |
| Composition root | [`build`](../../apps/backend/src/toughcrowd/editions/local.py) | Only one place knows which infrastructure is used |
| State machine | [`check_move`](../../apps/backend/src/toughcrowd/domain/model.py) | A conversation cannot skip a step |
| Strategy | [`CustomerForMode`](../../apps/backend/src/toughcrowd/application/customers.py) | Scripts and models play the same role |
| Repository | [`SqlRunStore`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) | Use cases never see SQL |
| Transactional outbox | [`SqlRunStore._event`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) | A change and its event cannot disagree |
| Lease with a token | [`SqlRunStore.claim`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) | Crashed and slow workers do no harm |
| Idempotent consumer | [`Work`](../../apps/backend/src/toughcrowd/application/ports.py) | Late copies of a message are ignored |
| Reservation | [`SqlRunStore.reserve_tokens`](../../apps/backend/src/toughcrowd/adapters/sql/store.py) | Parallel calls cannot overspend |
| Early stop | [`TurnService._retry_or_give_up`](../../apps/backend/src/toughcrowd/application/turns.py) | A dead agent is not called again and again |
| Rate limiting (GCRA) | [`RedisRateLimiter`](../../apps/backend/src/toughcrowd/adapters/local/redis_tools.py) | All workers share one polite pace |
| Envelope encryption | [`Vault`](../../apps/backend/src/toughcrowd/adapters/local/vault.py) | A copied database does not reveal keys |
| Decorator | [`BudgetedModel`](../../apps/backend/src/toughcrowd/adapters/models/openai_chat.py) | Every model call is counted |
| Observer | [`note`](../../apps/backend/src/toughcrowd/application/steps.py) | The steps can be watched, and the core does not know by whom |
| Single owner (actor) | [`PublicRun`](../../apps/backend/src/toughcrowd/editions/cloudflare.py) | No locks are needed on Cloudflare |
