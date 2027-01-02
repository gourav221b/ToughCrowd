# One image for every process. The command decides which one it runs.

FROM node:26-slim AS web
WORKDIR /src
RUN npm install --global pnpm@10.28.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml apps/web/
RUN cd apps/web && pnpm install --frozen-lockfile
COPY apps/web apps/web
COPY docs docs
COPY blog blog
COPY benchmarks/results.json benchmarks/results.json
RUN cd apps/web && pnpm build

FROM python:3.13-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY apps/backend/pyproject.toml apps/backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra local --no-install-project
COPY apps/backend/src src
RUN uv sync --frozen --no-dev --extra local --no-editable

FROM python:3.13-slim
RUN useradd --uid 10001 --no-create-home toughcrowd
COPY --from=python /app/.venv /app/.venv
COPY --from=web /src/apps/web/out /app/web
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 WEB_DIR=/app/web HOST=0.0.0.0
USER 10001
EXPOSE 8000
ENTRYPOINT ["python", "-m", "toughcrowd.editions.local"]
CMD ["all"]
