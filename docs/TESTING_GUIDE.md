# Testing Guide

## 1. Suites

| Suite | Location | Count | Needs | Command |
|---|---|---|---|---|
| Original model tests | `tests/` | 122 | Model artefacts; 1 test needs raw CSVs (`full_data` marker) | `make test-original` |
| Platform ML | `services/ml/tests/` | 52 | Artefacts + `data/processed`; 2 tests need the 1.1.0 prediction log | `make test-ml` |
| API integration | `services/api/tests/` | 96 | Throwaway PostgreSQL (`make test-db`) | `make test-api` |
| Web unit | `web/src/test/` | 23 | Node | `make test-web` |
| End-to-end | `web/e2e/` | 13 | Running stack (Supabase Auth, API, web) + `make data` + `make seed-users` | `make e2e` |
| Static checks | – | – | – | `make lint typecheck`, `make tf-validate` |

### Platform ML (`services/ml/tests`)

| File | Tests | What it proves |
|---|---|---|
| `test_inference_parity.py` | 14 | `InferenceService` reproduces `predict.predict_weekly` and the 1.1.0 prediction log for **every** product of editions 93 (26,783) and 94 (28,101) within 1e-9, same risk bands; single-product = batch; explanations add up; what-if validation |
| `test_gates.py` | 20 | First model with all hard gates is eligible; an identical candidate is not promoted; a material PR-AUC gain is eligible; a higher ROC-AUC alone does not win; hard-gate failures (incl. sample runs) reject; worse calibration rejects despite better ranking; a weaker worst department rejects; small departments are ignored; the report documents each threshold's reason |
| `test_monitoring_policy.py` | 10 | The live edition gets no performance/calibration and reproduces the pre-platform monitoring summary; structural drift raises no data-drift alert; labels for a censored edition are refused; the backtest reproduces the held-out metrics; shuffled labels raise degradation; concept drift is detected when performance drops without input drift; alert levels |
| `test_leakage_and_registry.py` | 8 | Censored edition or censored outcomes in training are rejected; features ignore rows after the prediction week; status features excluded; promotion requires an `eligible` gate decision; promote → rollback moves aliases; version comparison (temporary SQLite MLflow store) |

### API integration (`services/api/tests`)

The session fixture creates `<db>_pytest`, applies `supabase/tests/auth_shim.sql` and all migrations, ingests 240
real products with the production ingestion code, registers the real model, batch-scores editions 93/94 and runs
monitoring. Tests call the API through `TestClient` with signed JWTs for six users (admin, two planners, analyst,
viewer, inactive).

| File | Tests | Focus |
|---|---|---|
| `test_auth.py` | 18 | Missing/expired/wrong-audience/wrong-signature tokens, inactive users, role from DB not token, error envelope hides details |
| `test_rls.py` | 19 | Direct SQL as each role: SELECT-only ML tables, column grants, own-row rules, immutable history/audit, self-demotion guard, censored-edition and accuracy CHECKs |
| `test_catalogue.py` | 19 | Filters, sorting, pagination, product detail, edition 94 never exposes outcomes |
| `test_predictions.py` | 17 | Risk explorer, on-demand scoring equals batch, SHAP explanation caching and additivity, what-if validation and persistence, role restrictions |
| `test_reviews.py` | 8 | Create/bulk/assign/decide, override detection and mandatory reason, history events, notifications |
| `test_platform.py` | 13 | Dashboard aggregates match SQL, models/metrics, monitoring (no edition 94 accuracy), admin users and audit |
| `test_schema_parity.py` | 2 | ORM models match the migrated schema |

### Web

* Unit (Vitest + Testing Library): API client (bearer token, error envelope → `ApiError` with request id, non-JSON
  failures, query strings), forms (login validation and safe same-site redirects, what-if input bounds, override
  detection and mandatory reason), components (status never shown by colour alone, page states, pagination,
  accessible table view for charts), formatting/permission helpers, Supabase server config.
* E2E (Playwright, Chromium): sign-in errors and redirects, role-based navigation, dashboard figures from the API,
  catalogue filters, risk explorer → product detail → SHAP → what-if, inline validation errors, planner review with an
  override, monitoring separates live drift from labelled performance, model intelligence, admin users and audit,
  access message for non-admins.

## 2. Results recorded for this implementation

All results below were produced by actually running the commands on 2026-11-28/29 on macOS (Apple Silicon),
Python 3.10.15, Node 24.10 (local).

| Suite | Result | Conditions |
|---|---|---|
| Original model tests | 122 passed | Full repository with raw data |
| Original model tests | 121 passed, 1 deselected | Clean copy without raw data (`-m "not full_data"`), as in CI |
| Platform ML | 52 passed | With prediction log |
| Platform ML | 50 passed, 2 skipped | Clean copy without the (gitignored) prediction log, as in CI |
| API integration | 96 passed | Local PostgreSQL 16 cluster, and again against the `postgres:16.6` container (`make test-api`) |
| Web unit | 23 passed | |
| E2E | 13 passed | Against host dev servers, and again against the fully containerised stack (`docker compose`: api, web, mlflow, mlflow-db) with Supabase CLI |
| Ruff / mypy | clean / no issues in 56 files | |
| ESLint / tsc / `next build` | clean / clean / success | |
| `terraform validate` | valid (`fmt -check` clean) | Terraform 1.10.5 container, `init -backend=false` |
| actionlint (incl. shellcheck) | no findings | `ci.yml`, `deploy.yml` |
| `npm audit` | 0 vulnerabilities | |

Not run: the GitHub Actions workflows themselves (they run on GitHub after push), `pip-audit` and Trivy (run in CI).

## 3. Writing tests

* Use real artefacts and real data samples, not mocks of the model. Parity and gate tests must stay exact.
* API tests: add fixtures to `conftest.py`, call endpoints via `client` with `auth(user)` headers, and add an RLS test
  in `test_rls.py` for any new table or policy.
* Never point `TEST_DATABASE_URL` at the Supabase dev database: the suite drops and recreates its database and
  installs an auth shim. (A run against the Supabase container crashed a backend process; Postgres recovered, but
  this is why `make test-api` uses its own container.)
* E2E tests read credentials from `E2E_*` variables; defaults match `make seed-users` for local use only.
