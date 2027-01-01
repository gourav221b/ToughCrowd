# Kafka carries hints, Postgres keeps the truth

## Why a decision was needed

Work must be spread over processes, and several parts want to know when something happens.

## What we chose

Messages only say "look at this conversation". Losing or repeating one is harmless. Workers acknowledge at once.

## What else was possible

- **Kafka as the source of truth.** Every reader would rebuild the state from events. Powerful, and far more complex than this needs.
- **Acknowledge after the work.** A slow turn would block its partition, and repeats would still have to be handled.
- **No bus, workers ask Postgres.** Honestly enough for a small installation. We keep the bus to scale process types separately and to add readers without touching the writers.

## What it costs

The dispatcher must send lost hints again. The `lite` profile uses Redis Streams, so small installations do not need Kafka.

## When we would choose differently

If events were needed for analytics or audits, Kafka would keep them longer and carry more.
