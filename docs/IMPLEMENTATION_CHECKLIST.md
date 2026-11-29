# Implementation Checklist

Status legend: [x] done and verified · [~] implemented, partially verified (see note) · [ ] not done

## Phase 1 – Audit
- [x] Repository audit, metric verification, baseline test run (122 passed) – `docs/ARCHITECTURE_AUDIT.md`

## Phase 2 – Supabase database and auth
- [x] Migrations: schema (20 tables), constraints, indexes – `supabase/migrations/`
- [x] RLS policies (28) + role helpers + column grants
- [x] Audit/history triggers, override detection, notifications
- [x] Storage buckets (private `datasets`, `reports`)
- [x] Migration test against PostgreSQL with auth shim (API suite; CI job)
- [x] Migration test against local Supabase stack (applied by the CLI, real ES256 sign-in end to end)

## Phase 3 – FastAPI + ML integration
- [x] Inference service wrapping the existing package (parity ≤ 1e-9 on 54,884 products)
- [x] JWT verification (HS256 secret / JWKS ES256)
- [x] Routers: auth, catalogue, products, predictions, explanations, what-if, reviews, models, monitoring, notifications, admin, health (40 operations)
- [x] Ingestion + batch scoring + monitoring jobs (run on the full local dataset)
- [x] API tests (96), parity tests

## Phase 4/5 – Next.js frontend
- [x] Layout, auth (middleware + server checks), design system, validated chart palette
- [x] Pages A–H
- [x] Unit tests (23) and E2E tests (13; also against the containerised stack)

## Phase 6 – MLOps
- [x] MLflow tracking of the baseline import and pipeline runs
- [x] Registry, aliases, promotion gates, approval, promote/rollback (tested)
- [x] Reproducible training pipeline wrapper (dev run rejected; full run reproduced 1.1.0 → `no_improvement`)
- [x] Monitoring job persisted to DB (live drift for ed. 94, labelled backtest for ed. 93)
- [~] API serving from the registry (`MODEL_SOURCE=mlflow`) – implemented (download, feature-version check); no
      automated test. The default, tested path serves the parity-tested artefact baked into the image

## Phase 7 – DevOps
- [x] Dockerfiles (api, web, mlflow), compose, env templates; images built and the stack run and E2E-tested in Docker
- [~] GitHub Actions CI/CD – `ci.yml`, `deploy.yml` written and linted (actionlint + shellcheck); the test suites
      pass in a CI-like clean copy; the workflows have not yet run on GitHub
- [~] Terraform – `infra/terraform` passes `fmt -check` and `validate`; **not applied** (needs an AWS account and approval)
- [x] Makefile for local operations

## Phase 8 – Docs and validation
- [x] Docs set (architecture, database, API, security, MLOps, lifecycle, local dev, testing, deployment)
- [x] MLOps learning guide (written after verification)
- [x] Completion report – `docs/COMPLETION_REPORT.md`
