# Completion Report — Retalix Intelligence

Date: 2026-11-29. Scope: turn the Retalix product-discontinuation coursework repository into a full-stack
decision-support platform while preserving the validated ML pipeline (model 1.1.0).

## 1. Summary

| Area | State |
|---|---|
| Validated ML package (`src/`), Streamlit app, original tests | Unchanged; 122 original tests still pass |
| Supabase schema, RLS, triggers, storage | Done; applied to a local Supabase stack and a plain PostgreSQL test database |
| FastAPI backend + in-process ML inference | Done; 40 operations, parity with model 1.1.0 ≤ 1e-9 |
| Next.js frontend, pages A–H | Done; unit + E2E tested |
| MLOps (MLflow tracking/registry, gates, pipeline, monitoring) | Done; verified with three registered versions |
| Docker / compose | Done; full stack run and E2E-tested in containers |
| GitHub Actions CI/CD | Written and linted; not yet executed on GitHub |
| Terraform (AWS) | Written and validated; **not applied** |
| Documentation | Done (11 documents + this report) |

## 2. What was implemented

* **Database** (`supabase/migrations/`, 5 migrations): 20 tables — `profiles`, `user_roles`, `catalogue_editions`,
  `products`, `suppliers`, `product_categories`, `departments`, `product_edition_records`, `product_predictions`,
  `prediction_explanations`, `planner_reviews`, `planner_review_history`, `model_versions`, `model_evaluations`,
  `model_monitoring_runs`, `drift_metrics`, `datasets`, `data_ingestion_runs`, `audit_logs`, `notifications`.
  28 RLS policies, column-level grants, 17 triggers (new-user profile, role/profile guards, censoring, training-edition
  guard, audit, review preparation/history, immutability, monitoring notifications), private storage buckets.
  `departments` was added beyond the specified list because `HierarchyLevel1` is not nested in `HierarchyLevel2`.
* **API** (`services/api/retalix_api`): JWT verification (JWKS ES256 / HS256), DB-sourced roles, per-request RLS
  context, typed schemas, safe error envelope, structured logging, health/readiness. Endpoints — see
  `API_DOCUMENTATION.md`: auth/me, catalogues, products, predictions, explanations, what-if, reviews (incl. bulk,
  comments, history), dashboard, models, monitoring, notifications, admin users and audit logs, health and ready.
* **Jobs**: ingest (validated raw CSVs → COPY → idempotent upserts; optional Storage upload), batch score,
  monitor, registry (register-local, sync-mlflow, promote, rollback), users (create, set-role).
* **ML layer** (`services/ml/retalix_ml`): `InferenceService` (scoring, SHAP via the original `LocalExplainer`,
  what-if via `apply_scenario`, narrative), feature-version contract, MLflow tracking and pyfunc model, registry with
  aliases, promotion gates with documented thresholds, monitoring policy (live vs backtest, structural features),
  9-stage reproducible pipeline with leakage assertions.
* **Web** (`web/`): Executive Dashboard, Catalogue Explorer, Product Risk Explorer, Product Intelligence (SHAP,
  narrative, server-side what-if), Planner Review Centre, Model Intelligence, MLOps Monitoring, Administration;
  Supabase SSR auth with middleware; role-aware navigation; charts with accessible table views and a validated
  colour palette.
* **DevOps**: Dockerfiles (api, web, mlflow), `docker-compose.yml`, `Makefile`, `scripts/supabase-env.sh`,
  `.github/workflows/ci.yml` and `deploy.yml`, `infra/terraform` (VPC, ALB, ECS Fargate, ECR, RDS, S3, Secrets Manager,
  CloudWatch alarms, GitHub OIDC, optional scheduled monitoring).

Repository structure and architecture diagrams: `ARCHITECTURE.md`. Tables and RLS: `DATABASE_DESIGN.md`.
MLOps: `MLOPS_ARCHITECTURE.md`, `MODEL_LIFECYCLE.md`. DevOps: `DEPLOYMENT_GUIDE.md`.

## 3. Tests executed (actual results)

| Check | Result |
|---|---|
| Original model tests (`tests/`) | **122 passed**; in a clean copy without raw data: 121 passed, 1 deselected |
| Platform ML tests | **52 passed**; in a clean copy without the gitignored prediction log: 50 passed, 2 skipped |
| API integration tests (PostgreSQL + auth shim + all migrations + real data sample) | **96 passed** (local PG16 cluster and `postgres:16.6` container) |
| Web unit tests (Vitest) | **23 passed** |
| E2E (Playwright, live stack: Supabase Auth → Next.js → FastAPI → RLS → Postgres → ML) | **13 passed** against dev servers and again against the containerised stack |
| Ruff · mypy | clean · no issues in 56 files |
| ESLint · tsc · `next build` | clean · clean · success |
| `npm audit` | 0 vulnerabilities |
| `terraform fmt -check` + `validate` (1.10.5) | valid |
| actionlint (with shellcheck) | no findings |
| Docker images | api, web, mlflow built; compose stack healthy (`/ready`: database ok, model 1.1.0) |

Data and model runs performed locally:

* Ingestion: 178,905 product-editions (3,625,659 weekly rows) in ≈ 62 s.
* Batch scoring: edition 93 — 26,783 products (High 12,379 · Medium 3,359 · Low 11,045); edition 94 — 28,101
  (High 11,561 · Medium 5,773 · Low 10,767), identical to the pre-platform results.
* Monitoring: edition 94 live run, prediction PSI 0.1493, data- and prediction-drift warnings, no performance figures;
  edition 93 backtest, ROC-AUC 0.9518, PR-AUC 0.9147.
* MLflow: v1 = model 1.1.0 (production); v2 dev run (10% sample) **rejected** on 7 gates; v3 full retrain (≈ 17 min)
  passed every gate with identical metrics → **no_improvement**, production unchanged.

Not executed: the GitHub Actions workflows on GitHub, `pip-audit` and Trivy (both run in CI), `terraform plan/apply`,
any cloud deployment.

## 4. Commands

```bash
make install && make supabase && make data && make seed-users   # local platform with real data
make up            # Docker: api :8000, web :3000, mlflow :5001
make test          # original + ML + API (throwaway Postgres) + web unit tests
make e2e           # Playwright against the running stack
make lint typecheck tf-validate
make mlflow-bootstrap train-dev train   # MLOps
python -m retalix_api.jobs.registry promote <version> --approved-by "<name>"
```

## 5. Manual configuration required

| Item | Where |
|---|---|
| Hosted Supabase projects (staging, production): auth settings, migrations, first admin | `DEPLOYMENT_GUIDE.md` §2.1 |
| AWS account, Terraform state bucket, ACM certificate, `terraform apply` (requires approval; costs money) | §2.2 |
| Secret values in Secrets Manager (`database_url`, `supabase_service_role_key`) | §2.2 |
| GitHub environments, variables, secrets, `DEPLOY_ENABLED=true` | §2.3 |
| Local `.env` / `web/.env.local` from the examples | `LOCAL_DEVELOPMENT.md` |

No credentials were invented; every secret is read from the environment or a secret store.

## 6. Incomplete features and known limitations

* **Not deployed.** No AWS resources or hosted Supabase project were created. Cost figures in the deployment guide
  are list-price estimates, not observed bills.
* **CI/CD not yet run on GitHub.** Suites were verified in a CI-like clean copy; first runs may still surface
  environment differences (e.g. runner timing).
* **E2E tests are not in CI**: they need Supabase Auth, the full ingested catalogue (raw CSVs are not committed) and
  seeded users.
* **Registry-based serving** (`MODEL_SOURCE=mlflow`) is implemented but has no automated test; the tested path serves
  the baked artefact.
* **Training is not automated in AWS** (run on a workstation or as a one-off task), by design.
* **No Content-Security-Policy or WAF** yet; default AWS network uses public subnets (inbound restricted to the ALB)
  to avoid NAT cost. Both are listed in the production hardening checklist.
* **Streamlit prototype retained.** Parity tests pass, so it may be retired, but removing it is the owner's decision.

## 7. Decisions and trade-offs

| Decision | Trade-off |
|---|---|
| Supabase migrations as the single schema tool; no Alembic for the app schema | RLS/auth/storage stay SQL-native; ORM parity guarded by a test instead of autogeneration |
| ML in the API process | Simple, fast (p95 18-28 ms); API memory sized for the model + history (3 GB task) |
| API role checks **and** RLS | Some rules exist twice; a missed endpoint check cannot leak data |
| ML outputs written only by the service identity | Users cannot forge predictions; on-demand scoring uses the service session after the role check |
| No auto-promotion, no auto-retraining | Slower model turnover; every change has gate evidence and a named approver |
| MinIO removed (images no longer publicly pullable) → Docker volume locally, S3 in AWS | Local storage differs from AWS, hidden by MLflow's artefact proxy |
| Model baked into the image by default | Model updates need an image build unless `MODEL_SOURCE=mlflow` is enabled |
| Public subnets without NAT | ≈ 35 USD/month saved per environment; private subnets recommended for production |
| Web image built per environment | `NEXT_PUBLIC_*` values are compiled in; one extra build per environment |

## 8. Changes made in the final session

* Fixed a test leak that wrote MLflow artefacts to `./mlruns`; the stray `mlruns/` directory (62 test files committed
  in `a515413`) was removed from the working tree and gitignored.
* Replaced MinIO in compose; MLflow image accepts either a full backend URI or separate DB credentials.
* Fixed login inside Docker: server-side Supabase URL (`SUPABASE_URL_INTERNAL`) with a pinned auth cookie name.
* Added CI/CD workflows, Terraform, Makefile, documentation, checklist and this report.
