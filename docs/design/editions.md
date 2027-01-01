# Two editions, one core

| | Open-source edition | Public site |
|---|---|---|
| Runs on | Your computer, with Docker or Kubernetes | Cloudflare's free plan |
| What you can test | Sample bots and your own agents | Sample bots |
| State | Postgres | SQLite inside a Durable Object, one for each run |
| Who goes next | Dispatcher, leases and a message bus | An alarm inside the same object |
| Live view | Redis wakes the API, which reads Postgres | The object sends changes directly |
| Keys | Encrypted in Postgres | It has none |
| HTTP API | FastAPI | A small handler without a framework |

Kafka, Redis, Postgres and Kubernetes do not run on Cloudflare's free plan. A setting cannot change that. A setting chooses a different implementation of the same interface.

## What is shared

All the rules of the product: the conversation states, customers, sample bots, checks, turn-taking, judging and the SQL for storing a run. The website is the same static build as well.

The shared code uses only Python's standard library. This is not a matter of taste. It starts quickly, uses little CPU time and runs unchanged in Cloudflare's Python. A test, [`test_boundaries.py`](../../apps/backend/tests/test_boundaries.py), fails if somebody imports anything else there.

## What replaces what

On Cloudflare, one object owns one run and is the only one that writes to it. So there is nobody to race against, and the lease, the bus and the dispatcher loop have nothing to do. The code still takes the same steps through [`Pump.tick`](../../apps/backend/src/toughcrowd/application/pump.py): dispatch, claim, take a turn, judge.

## Choosing a profile

`TOUGHCROWD_PROFILE` is `lite` or `full`. Docker Compose sets it for you.

| Profile | Message bus | For |
|---|---|---|
| `lite` | Redis Streams | Everyday use |
| `full` | Kafka | Learning, scaling and testing the distributed setup |

`EVENT_BUS` can override the bus. Combinations that cannot work stop the program at the start with an explanation. The rules are in [`Settings.read`](../../apps/backend/src/toughcrowd/editions/settings.py).

## What was tested where

| Part | How |
|---|---|
| Shared storage code | The same tests on SQLite and on Postgres |
| Message bus | The same tests on Redis and on Kafka. Laptops use a Kafka protocol mock, and CI uses a real broker |
| Worker code | In the same Python build that Cloudflare uses, with stand-ins for the platform |
| Worker in Cloudflare's local runtime | In CI |
| Everything on Kubernetes | In CI, with a worker deleted during a run |
