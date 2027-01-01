# One SQL store for two databases

## Why a decision was needed

Runs are stored in Postgres locally and in SQLite on Cloudflare. The first design planned two implementations.

## What we chose

One implementation, with the few differences behind a `dialect` value. All storage tests run on both.

## What else was possible

- **Two implementations.** Each could use its database fully. But the hard part is the order of steps and the conditions, and keeping two copies of that equal is where bugs would come from.
- **An ORM.** Hides differences, but also the SQL that matters here, and it would not run on Cloudflare without more packages.

## What it costs

We can only use SQL that both understand, except for row locks and JSON access. Postgres' row-level security is not used: every lookup checks the workspace in code instead.

## When we would choose differently

If many tenants share one installation, add row-level security in Postgres as a second barrier.
