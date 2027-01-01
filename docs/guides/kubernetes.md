# Kafka and Kubernetes

The full profile runs each process on its own, uses Kafka for messages and collects traces.

## With Docker Compose

```
make full
```

- The app: http://localhost:8000
- Traces: http://localhost:16686. Choose `toughcrowd-simulation` to follow a turn from the dispatcher to the worker.

Kill a worker during a run and watch it recover:

```
docker compose kill --signal SIGKILL simulation
COMPOSE_PROFILES=full docker compose up -d simulation
```

Conversations that were mid-turn continue when their lease ends, after at most 90 seconds.

## On Kubernetes

You need Docker, [kind](https://kind.sigs.k8s.io) and kubectl.

```
make kind
kubectl -n toughcrowd port-forward service/api 8000:80
```

`make kind-delete` removes the cluster.

| File | Contains |
|---|---|
| [`base/app.yaml`](../../deploy/k8s/base/app.yaml) | The database migration and the API |
| [`base/workers.yaml`](../../deploy/k8s/base/workers.yaml) | The five background processes |
| [`base/network.yaml`](../../deploy/k8s/base/network.yaml) | Who may talk to whom: nobody, unless listed |
| [`overlays/local/data.yaml`](../../deploy/k8s/overlays/local/data.yaml) | Single copies of Postgres, Redis and Kafka |
| [`scaling.yaml`](../../deploy/k8s/scaling.yaml) | Optional: more workers when Kafka has a queue |

This is a setup for learning and testing. One copy of each database is not highly available. In production, use managed services or operators, keep secrets in a secret manager, and add sign-in in front of the app: the local edition has one user and no login.

## Load test

```
make load RUNS=20
```

It uses sample bots, so it costs no tokens. It prints the message bus, the machine and the Python version together with the numbers. Keep them together when you quote them.
