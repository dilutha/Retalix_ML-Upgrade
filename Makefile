# Retalix Intelligence - local developer commands.
# Requirements: Python 3.10 venv at .venv, Node 22, Docker, Supabase CLI. See docs/LOCAL_DEVELOPMENT.md.
#
#   make install           Python + web dependencies
#   make supabase          start local Supabase and apply migrations (fresh database)
#   make data              ingest -> register model -> batch score -> monitor  (needs data/raw)
#   make seed-users        four local demo users (one per role)
#   make api / make web    run the API / web app on the host (dev servers)
#   make up                the whole platform in Docker (api, web, mlflow, mlflow-db)
#   make test              all automated tests that need no running stack
#   make e2e               Playwright against a running stack

SHELL := /bin/bash
PY ?= .venv/bin/python
# Exports SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, NEXT_PUBLIC_SUPABASE_*, DATABASE_URL from `supabase status`.
SUPABASE_ENV = eval "$$(scripts/supabase-env.sh)"
# Throwaway PostgreSQL for the API integration suite (`make test-db`; same image as CI). The suite creates and
# drops <db>_pytest and applies a Supabase auth shim, so never point it at the Supabase dev database.
TEST_DATABASE_URL ?= postgresql+psycopg://postgres:postgres@127.0.0.1:54330/retalix
MLFLOW_TRACKING_URI ?= http://127.0.0.1:5001

.PHONY: help install supabase migrate data ingest register score monitor seed-users api web up down \
        mlflow-bootstrap train-dev train lint typecheck test test-original test-ml test-api test-web e2e \
        tf-validate test-db

help:
	@grep -E '^#   make' Makefile | sed 's/^#   //'

install:
	$(PY) -m pip install -r services/api/requirements-dev.txt
	$(PY) -m pip install --no-deps -e . -e services/ml -e services/api
	cd web && npm ci

# --- Supabase (local) --------------------------------------------------------------------------------
supabase:
	supabase start
	supabase db reset   # applies supabase/migrations/* to a fresh local database

migrate:
	supabase migration up

# --- Data + model (writes real outputs from the repository data and model) ---------------------------
ingest:
	$(SUPABASE_ENV) && $(PY) -m retalix_api.jobs.ingest

register:
	$(SUPABASE_ENV) && $(PY) -m retalix_api.jobs.registry register-local --stage production

score:
	$(SUPABASE_ENV) && $(PY) -m retalix_api.jobs.batch_score

monitor:
	$(SUPABASE_ENV) && $(PY) -m retalix_api.jobs.monitor

data: ingest register score monitor

# Local-only demo accounts (passwords are fixed so the E2E suite can sign in; never use in a hosted project).
seed-users:
	@$(SUPABASE_ENV) && for role in admin planner analyst viewer; do \
	  $(PY) -m retalix_api.jobs.users create --email $$role@retalix.local --role $$role \
	    --password "RetalixDemo-$$role-2026" --name "Demo $$role" || exit 1; done

# --- Run ----------------------------------------------------------------------------------------------
api:
	$(SUPABASE_ENV) && ENVIRONMENT=local $(PY) -m uvicorn retalix_api.main:app --host 127.0.0.1 --port 8000 --reload

web:
	cd web && npm run dev

up:
	$(SUPABASE_ENV) && unset DATABASE_URL SUPABASE_URL SUPABASE_JWT_ISSUER && GIT_SHA=$$(git rev-parse --short HEAD) docker compose up -d --build

down:
	docker compose down

# --- MLOps (needs an MLflow server: `make up` exposes one on :5001) ----------------------------------
mlflow-bootstrap:
	MLFLOW_TRACKING_URI=$(MLFLOW_TRACKING_URI) $(PY) -m retalix_ml.mlops.bootstrap

train-dev:
	MLFLOW_TRACKING_URI=$(MLFLOW_TRACKING_URI) $(PY) -m retalix_ml.mlops.pipeline --sample-frac 0.1 --n-iter 2

train:
	MLFLOW_TRACKING_URI=$(MLFLOW_TRACKING_URI) $(PY) -m retalix_ml.mlops.pipeline

# --- Quality ------------------------------------------------------------------------------------------
lint:
	$(PY) -m ruff check .
	cd web && npm run lint

typecheck:
	$(PY) -m mypy services/ml/retalix_ml services/api/retalix_api
	cd web && npm run typecheck

test-original:
	$(PY) -m pytest tests -q

test-ml:
	$(PY) -m pytest services/ml/tests -q

test-db:
	@docker inspect retalix-test-pg >/dev/null 2>&1 || docker run -d --name retalix-test-pg -p 127.0.0.1:54330:5432 \
	  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=retalix postgres:16.6 >/dev/null
	@docker start retalix-test-pg >/dev/null
	@until docker exec retalix-test-pg pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; echo "test database ready on :54330"

test-api: test-db
	cd services/api && TEST_DATABASE_URL=$(TEST_DATABASE_URL) ../../$(PY) -m pytest -q

test-web:
	cd web && npm test

test: test-original test-ml test-api test-web

e2e:
	cd web && npx playwright test

tf-validate:
	docker run --rm -v "$$PWD/infra/terraform:/tf" -w /tf --entrypoint sh hashicorp/terraform:1.10.5 \
	  -c "terraform init -backend=false -input=false >/dev/null && terraform fmt -check -recursive && terraform validate"
