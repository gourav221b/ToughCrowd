# Contributing

Start with [Follow one run](docs/code/follow-one-run.md). Then:

```
make setup
make check test
```

The tests start their own Postgres, Redis and Kafka stand-in. You need `redis-server`, [uv](https://docs.astral.sh/uv/), Node 22 and pnpm.

- The core in `domain/` and `application/` uses only Python's standard library.
- A bug fix comes with a test that failed before.
- If you change a decision, update its page in `docs/decisions/` in the same pull request.
- Comments say why. Names say what.
- After changing a pack or a sample bot, run `make generate`.
