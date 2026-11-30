# Install with Docker Compose (development & testing)

LeastAction is self-hosted and ships as Docker images (backend, frontend) plus infra (MongoDB, Redis, PostgreSQL, Keto). There are two install paths:

| Path | Use it for | This page |
|------|-----------|-----------|
| **Docker Compose** | Development & testing | ← you are here |
| **Blue-Green** | Production / self-hosting | [Production (Blue-Green)](/path?laui=getting-started-02-installation-03-production-blue-green&itemtype=doc.file&itemname=Production%20Blue%20Green) |

## Requirements

| Need | Why |
|---|---|
| Docker 24+ with Compose v2 | Docker Desktop on macOS/Windows, Docker Engine on Linux |
| About **8 GB** of memory for Docker | 20 containers; the task worker alone may use up to 4 GB. Docker Desktop: Settings → Resources → Memory |
| About **15 GB** of free disk | images (~8.5 GB) plus build cache |
| Ports **8080, 8082, 6333, 5555** free | the app, Keycloak, Qdrant, Flower |
| x86_64 or arm64 | Apple Silicon works |
| Windows: WSL2 | clone into the Linux filesystem (e.g. `~/LeastAction`), not `/mnt/c/...` |

## Install

From the repo root:

```bash
git clone https://github.com/LeastAction-Labs/LeastAction.git
cd LeastAction

# First time — build images and start
docker compose up -d --build

# Subsequent starts — reuse already-built images
docker compose up -d
```

`--build` compiles the `backend` and `frontend` images locally (the first build takes 10–20 minutes); the Celery workers reuse the backend image by tag. Pass `--build` again any time you pull new source changes.

To use the AI chat and the agents, set `CLAUDE_API_KEY` in `.env` before the first start — see [Configure](#configure).

**While it starts:** the page answers **502 Bad Gateway** until the backend is ready (usually
1–3 minutes on a first start, while it loads the catalog). `docker compose ps` shows the backend
`healthy` when it is.

The app comes up at **<http://localhost:8080>** (default login `admin@example.com` or username `admin123` / password `admin123`). The first run also runs the **setup helper**, which creates the root user, loads the bootstrap catalog (operators, connections, configs, skills, usecases), and bundles a **dbt** runner plus a **`postgres-demo`** database. On a fresh install it seeds a demo Postgres workflow that **starts running on its own within ~3 minutes** — see the [Quickstart](/path?laui=getting-started-01-getting-started-02-quickstart&itemtype=doc.file&itemname=Quickstart).

| Port | URL | What's there |
|------|-----|--------------|
| 8080 | http://localhost:8080 | UI, REST API (`/api/`), MCP endpoint (`/mcp/`) |
| 5555 | http://localhost:5555 | Flower — Celery worker monitor |
| 8082 | http://localhost:8082 | Keycloak — single sign-on (off by default) |
| 6333 | — | Qdrant — the agents' document search |

## Scale workers

Every Celery queue is its own service — all of them can be scaled with `--scale`, individually or together:

```bash
docker compose up -d --scale celery-task-worker=3 \
                     --scale celery-action-worker=2 \
                     --scale celery-cron-worker=2
```

## Stop

```bash
docker compose down       # stop
docker compose down -v    # stop and wipe all data
```

## Configure

One file: `.env` in the repo root. Copy [`.env.example`](../../.env.example) and set what you need —
most people set only `CLAUDE_API_KEY`. `docker compose`
reads it automatically; the blue-green deploy reads it too. Everything works with no `.env` at all
except the AI. See [Configuration](/path?laui=getting-started-02-installation-02-configuration&itemtype=doc.file&itemname=Configuration).

Added the key after the first start? Paste it into the `ClaudeApi` connection in the UI, or set it
in `.env` and run `docker compose run --rm setup-helper` (setup only fills empty fields).

## Going to production?

Use the blue-green deploy for zero-downtime, self-hosted production — it runs two slots and switches traffic only when the new one is healthy. (It also can't run at the same time as the compose stack, since both use port 8080.) See [Production (Blue-Green)](/path?laui=getting-started-02-installation-03-production-blue-green&itemtype=doc.file&itemname=Production%20Blue%20Green).

## Next
- [Configuration](/path?laui=getting-started-02-installation-02-configuration&itemtype=doc.file&itemname=Configuration) — `system.yml`, secrets, environment knobs.
- [Quickstart](/path?laui=getting-started-01-getting-started-02-quickstart&itemtype=doc.file&itemname=Quickstart) — run your first task.
