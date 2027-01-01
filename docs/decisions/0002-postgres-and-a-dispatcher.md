# Postgres and our own dispatcher instead of a workflow engine

## Why a decision was needed

A run has many slow steps, waits for rate limits, and must survive crashes.

## What we chose

Keep the state in Postgres and write a small dispatcher with leases.

## What else was possible

- **Temporal or another workflow engine.** Retries, timers and durable state are ready-made. It is one more system to run, and it would hide the part this project wants to explain.
- **Celery.** Quick to start. Fair sharing, long pauses and recovery in the middle of a conversation would still be our job.

## What it costs

About 200 lines of careful SQL and many tests about crashes.

## When we would choose differently

In a company with a deadline, we would look at Temporal first.
