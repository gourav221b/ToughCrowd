.PHONY: help secrets lite full stop setup test check web benchmark load kind kind-delete cloudflare-test cloudflare-dev cloudflare-trial cloudflare-build cloudflare-deploy generate

PY := apps/backend/.venv/bin/python

help: ## Show this list
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

secrets: ## Create .env with random secrets (never overwrites one)
	@test -f .env && echo ".env already exists, nothing changed" || python3 scripts/make_secrets.py

lite: ## Start the lite profile at http://localhost:8000
	COMPOSE_PROFILES=lite docker compose up --build

full: ## Start the full profile: Kafka, tracing, one container per process
	COMPOSE_PROFILES=full docker compose up --build --scale simulation=2

stop: ## Stop everything and keep the data
	COMPOSE_PROFILES=lite,full docker compose down

setup: ## Install what you need to work on the code
	cd apps/backend && uv sync --extra local
	cd apps/web && pnpm install
	cd deploy/cloudflare && npm install

generate: ## Rebuild generated files after changing packs or sample bots
	$(PY) scripts/build_packs.py
	$(PY) scripts/build_site_data.py
	for bot in support clinic hr; do $(PY) -m toughcrowd.editions.cli demo $$bot --quiet --json apps/web/public/recorded/$$bot.json > /dev/null || true; done

check: ## Lint and type-check
	cd apps/backend && .venv/bin/ruff check src tests && .venv/bin/mypy
	$(PY) scripts/build_packs.py --check
	$(PY) scripts/check_docs.py
	cd apps/web && pnpm types

test: ## Run every test
	cd apps/backend && .venv/bin/python -m pytest -q
	cd apps/web && pnpm test
	$(MAKE) cloudflare-test

web: ## Build the website
	cd apps/web && pnpm build

benchmark: ## Measure how many planted faults are found
	$(PY) benchmarks/run.py

load: ## Load test a running app: make load RUNS=20
	$(PY) benchmarks/load.py --runs $(or $(RUNS),20)

kind: ## Run everything on Kubernetes in Docker
	sh deploy/k8s/kind.sh

kind-delete: ## Remove the Kubernetes test cluster
	kind delete cluster --name toughcrowd

cloudflare-test: ## Run the Worker code in Cloudflare's Python build
	python3 deploy/cloudflare/build.py --core-only
	cd deploy/cloudflare && npm test

cloudflare-dev: web ## Run the public edition on this computer
	python3 deploy/cloudflare/build.py --trial
	cd deploy/cloudflare && cp -n trial.vars .dev.vars; uv run pywrangler dev -c wrangler.trial.json --port 8787

cloudflare-trial: web ## Deploy a short-lived copy to workers.dev to measure CPU time
	python3 deploy/cloudflare/build.py --trial
	cd deploy/cloudflare && uv run pywrangler deploy -c wrangler.trial.json --secrets-file trial.vars

cloudflare-build: ## What Cloudflare runs when main changes: install and build, before the deploy
	cd apps/web && pnpm install --frozen-lockfile && pnpm build
	python3 deploy/cloudflare/build.py

cloudflare-deploy: web ## Put the public edition online from this computer
	python3 deploy/cloudflare/build.py
	cd deploy/cloudflare && uv run pywrangler deploy
