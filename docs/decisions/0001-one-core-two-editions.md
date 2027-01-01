# One core, two editions

## Why a decision was needed

The public site must cost nothing, and the project should also show a full distributed system. Free hosting cannot run Kafka, Redis, Postgres or Kubernetes.

## What we chose

Write the product once, without infrastructure, and give it two sets of adapters.

## What else was possible

- **Two separate programs.** Each is simpler, but they drift apart and every feature is built twice.
- **`if cloudflare` inside the code.** Quick at first, then hard to read and test.
- **A public site with recorded runs only.** Almost no work, but visitors cannot try anything.

## What it costs

The interfaces need care: an interface shaped around long Postgres transactions would not fit a Durable Object. Both editions must be tested.

## When we would choose differently

If the public site could use a paid server, one edition would be enough.
