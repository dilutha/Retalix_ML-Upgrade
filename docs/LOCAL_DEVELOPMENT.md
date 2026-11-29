# Local Development

## Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Python | 3.10 (`.venv`) | Same as the validated model (scikit-learn 1.7.2 must match the saved bundle) |
| Node.js | 22.x (CI) — 24.x also works locally | For `web/` |
| Docker | Docker Desktop | Supabase local stack and the platform containers |
| Supabase CLI | 2.x | `brew install supabase/tap/supabase` |
| Raw data | `data/raw/product_discontinuation/*.csv` | Not in git. Needed only for ingestion and training; tests use `data/processed/` |

## 1. Install

```bash
python -m venv .venv            # once (or reuse the existing .venv)
make install                    # pip: API + ML + dev tools; editable installs; npm ci in web/
cp .env.example .env            # values for docker compose; fill the keys from `supabase status`
cp web/.env.example web/.env.local
```

## 2. Database, data and users

```bash
make supabase     # supabase start + db reset (applies all migrations to a fresh local database)
make data         # ingest raw CSVs → register model 1.1.0 → batch score editions 93/94 → monitoring
make seed-users   # admin / planner / analyst / viewer @retalix.local  (local only)
```

`make data` writes real outputs only: 178,905 product-editions, 54,884 current predictions (edition 93: 26,783;
edition 94: 28,101), a live run for edition 94 and a backtest run for edition 93. Ingestion took about 62 s locally; scoring and
monitoring add a few minutes. `make supabase` **resets** the local database; re-run `make data` afterwards.

Supabase Studio is at http://127.0.0.1:54323, the local mail catcher (sign-up e-mails) at http://127.0.0.1:54324.

## 3. Run

Option A: dev servers on the host (hot reload)

```bash
make api     # FastAPI on http://127.0.0.1:8000  (docs at /docs)
make web     # Next.js on http://localhost:3000
```

Option B: everything in containers

```bash
make up      # api, web, mlflow, mlflow-db (Supabase stays on the CLI stack)
make down
```

| Service | URL |
|---|---|
| Web | http://localhost:3000 |
| API | http://localhost:8000 (`/health`, `/ready`, `/docs`) |
| MLflow | http://localhost:5001 |
| Supabase API / Studio | http://127.0.0.1:54321 / http://127.0.0.1:54323 |

Inside containers, the API and the Next.js server reach Supabase at `host.docker.internal:54321`
(`SUPABASE_URL_INTERNAL`), while the browser keeps using `127.0.0.1:54321`. The Supabase auth cookie name is pinned to
the public URL so both addresses share one session.

## 4. MLflow and training

```bash
make up                 # starts MLflow on :5001
make mlflow-bootstrap   # registers model 1.1.0 as version 1 with alias production
make train-dev          # 10% sample, 2 iterations: fast, and always rejected by the gates (by design)
make train              # full pipeline (~17 minutes on a laptop)
python -m retalix_api.jobs.registry sync-mlflow   # mirror the registry into model_versions (with Supabase env loaded)
```

## 5. Everyday commands

```bash
make lint typecheck     # ruff + eslint, mypy + tsc
make test               # original tests, ML tests, API integration tests (throwaway Postgres container), web unit tests
make e2e                # Playwright against a running stack with seeded users
make tf-validate        # terraform fmt/validate in a container (no AWS access needed)
```

## 6. Environment variables

| Variable | Used by | Notes |
|---|---|---|
| `DATABASE_URL` | API, jobs | `postgresql+psycopg://…` |
| `SUPABASE_URL` | API, jobs | JWKS discovery and Storage/Admin API |
| `SUPABASE_JWT_ISSUER` | API | Optional issuer check |
| `SUPABASE_JWT_SECRET` | API | Only for legacy HS256 projects; empty = JWKS |
| `SUPABASE_SERVICE_ROLE_KEY` | jobs | User administration, Storage uploads. Never for the browser |
| `MODEL_SOURCE`, `MODEL_URI` | API | `local` (default) or `mlflow` + `models:/retalix-discontinuation-h13@production` |
| `MLFLOW_TRACKING_URI` | API, jobs, pipeline | e.g. `http://127.0.0.1:5001` |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | web | Public by design |
| `API_INTERNAL_URL` | web (server) | Target of the `/api/v1` rewrite |
| `SUPABASE_URL_INTERNAL` | web (server), compose | Server-side address of the same Supabase project |

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `/ready` returns 503, `model` failing | Model artefacts missing or scikit-learn version differs; reinstall from `services/api/requirements.txt` |
| 401 from every API call | Token from a different Supabase project, or `SUPABASE_URL` not set (JWKS unavailable) |
| 403 for a signed-in user | Role does not allow the endpoint, or `profiles.is_active = false` |
| Login loops back to `/login` in Docker | `SUPABASE_URL_INTERNAL` not set for the web container |
| Empty dashboard | `make data` not run, or the user is inactive |
| `docker compose` complains about `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Set it in `.env` or use `make up`, which reads it from `supabase status` |
