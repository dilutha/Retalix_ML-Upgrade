# Architecture

Retalix Intelligence is a decision-support platform built **around** the validated product-discontinuation model
(`src/product_discontinuation`, model 1.1.0). The platform adds a database, an API, a web application, MLOps and
deployment tooling, but it does not reimplement any part of the model: every probability, risk band, SHAP value and
what-if result is produced by the original Python package.

## 1. System context

```mermaid
flowchart LR
  subgraph Users
    A[Administrator]
    P[Planner]
    N[Analyst]
    V[Viewer]
  end
  subgraph Platform["Retalix Intelligence"]
    WEB["Web app<br/>Next.js 15"]
    API["REST API + ML inference<br/>FastAPI (retalix_api + retalix_ml)"]
    JOBS["Jobs<br/>ingest · batch score · monitor · registry · users"]
    MLF["MLflow<br/>tracking + model registry"]
  end
  subgraph Supabase
    AUTH["Supabase Auth<br/>(JWT issuer)"]
    PG[("PostgreSQL<br/>app schema + RLS")]
    ST[("Storage<br/>private buckets")]
  end
  MLDB[("MLflow metadata DB<br/>PostgreSQL")]
  ART[("Artifact store<br/>volume / S3")]
  PKG["product_discontinuation<br/>(validated package, unchanged)"]

  Users -->|HTTPS| WEB
  WEB -->|sign-in| AUTH
  WEB -->|"/api/v1 + Bearer JWT"| API
  API -->|verify JWT via JWKS| AUTH
  API -->|"per-request role 'authenticated' + JWT claims → RLS"| PG
  API --> PKG
  JOBS --> PKG
  JOBS -->|service identity| PG
  JOBS --> ST
  JOBS --> MLF
  API -.->|"optional: load models:/…@production"| MLF
  MLF --> MLDB
  MLF --> ART
```

| Component | Technology | Responsibility |
|---|---|---|
| Web (`web/`) | Next.js 15 App Router, TypeScript, Tailwind, shadcn/ui (Base UI), TanStack Query, React Hook Form + Zod, Recharts | Presentation, input validation for UX, session handling. **Computes no ML.** |
| API (`services/api/retalix_api`) | FastAPI, Pydantic v2, SQLAlchemy 2, psycopg 3 | JWT verification, authorisation, typed REST endpoints, reads/writes under RLS |
| ML layer (`services/ml/retalix_ml`) | Python package around `product_discontinuation` | `InferenceService` (scoring, SHAP, what-if), MLflow tracking/registry, promotion gates, monitoring policy, reproducible pipeline |
| Jobs (`retalix_api.jobs`) | Same image as the API | Ingestion, batch scoring, monitoring, model registration/promotion, user administration |
| Database | Supabase PostgreSQL | 20 application tables, 28 RLS policies, audit and review-history triggers |
| Auth | Supabase Auth | E-mail/password sign-in; issues ES256 JWTs (JWKS) or legacy HS256 |
| MLflow | Self-hosted MLflow 3.5.1 | Experiments, metrics, artefacts, registered model `retalix-discontinuation-h13` with aliases |
| Original app | Streamlit (`deployment/app.py`) | Kept unchanged; see decision D5 |

## 2. Request flow (authenticated read with RLS)

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant W as Next.js (server)
  participant S as Supabase Auth
  participant A as FastAPI
  participant D as PostgreSQL
  B->>S: sign in (e-mail, password)
  S-->>B: access token (JWT) in an HttpOnly-capable cookie via @supabase/ssr
  B->>W: GET /dashboard
  W->>S: getUser() (middleware refreshes the session)
  W-->>B: page shell (signed-out users are redirected to /login)
  B->>A: GET /api/v1/dashboard/overview  Authorization: Bearer <JWT>
  A->>A: verify signature (JWKS/HS256), exp, aud=authenticated, role=authenticated
  A->>D: BEGIN; set_config('request.jwt.claims', …); SET LOCAL ROLE authenticated
  A->>D: role + is_active lookup (user_roles, profiles)
  A->>A: endpoint role check (require_roles)
  A->>D: query (RLS policies filter rows using auth.uid() / has_any_role())
  D-->>A: rows
  A-->>B: typed JSON (Pydantic response model)
```

The browser talks to one origin. Locally, Next.js rewrites `/api/v1/*` to the API (`API_INTERNAL_URL`); in AWS the
load balancer routes `/api/*`, `/health` and `/ready` to the API directly.

## 3. Where ML runs

```mermaid
flowchart TB
  subgraph API process
    R[routers/predictions.py] --> IS[retalix_ml.inference.InferenceService]
  end
  IS -->|build_features| F[product_discontinuation.features]
  IS -->|predict_features / positive_probability| PR[product_discontinuation.predict]
  IS -->|LocalExplainer| EX[product_discontinuation.explain]
  IS -->|apply_scenario| PR
  IS -->|key_factors / summary / recommendations| NA[product_discontinuation.narrative]
  IS --> B[(model bundle h13<br/>+ SHAP background)]
```

* Batch predictions (`jobs.batch_score`) and on-demand predictions (`POST /predictions`, `POST /what-if`) call the
  same `InferenceService`, which calls the same functions the Streamlit app and the training code use.
* Parity is a test, not an assumption: `services/ml/tests/test_inference_parity.py` checks every product of editions
  93 and 94 against `predict.predict_weekly` and against the prediction log written by model 1.1.0 before this
  platform existed (maximum absolute difference ≤ 1e-9).
* The served model is identified by `model_version` and a `feature_version` hash (`fs-h13-<sha12>`) computed from the
  feature column list, horizon and the source of `features.py`. A model whose feature version does not match the
  running code is refused at load time.

## 4. Repository layout

```
src/product_discontinuation/   validated ML package (unchanged)
deployment/app.py              original Streamlit app (unchanged)
services/ml/retalix_ml/        inference service, MLflow tracking/registry, gates, monitoring, pipeline
services/api/retalix_api/      FastAPI app: core/, authentication/, database/, repositories/, routers/, schemas/, jobs/
supabase/migrations/           schema, RLS, triggers, storage (source of truth for the database)
supabase/tests/auth_shim.sql   minimal Supabase auth stand-in for plain-PostgreSQL tests
web/                           Next.js application, unit tests (Vitest) and E2E tests (Playwright)
infra/docker/                  MLflow image
infra/terraform/               AWS infrastructure definition (not applied)
.github/workflows/             CI and deployment workflows
docker-compose.yml, Makefile   local platform
```

## 5. Architecture decisions

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| D1 | **Supabase migrations are the only schema migration tool** (no Alembic for the application schema) | Alembic + SQLAlchemy models | RLS policies, `auth.*` functions, triggers and storage policies are SQL-first and Supabase-native. Two tools migrating the same schema would drift. `services/api/tests/test_schema_parity.py` checks that the ORM models match the migrated schema. (MLflow runs its own Alembic migrations on its separate database.) |
| D2 | **ML runs inside the API process** (no separate model-serving microservice) | Separate inference service, MLflow model serving | One model, interactive latency (p95 18-28 ms measured by the gates), and what-if/SHAP need the same in-memory history. A second service would add a network hop, a second deployment and auth between services without benefit at this scale. The boundary is still clean: `retalix_ml` is a separate package with no web dependencies. |
| D3 | **The API enforces roles AND PostgreSQL RLS enforces them again** | API-only checks; direct browser access to Supabase | Defence in depth: a bug in an endpoint cannot leak rows RLS denies. User requests run as `authenticated` with the verified JWT claims; only jobs and ML-output writes use the service connection. |
| D4 | **ML outputs are written only by the service identity** | Let users insert predictions | Users can never forge predictions, explanations, evaluations or monitoring results; RLS grants them SELECT only on these tables. |
| D5 | **Streamlit app kept** | Delete after migration | The specification forbids deletion until the replacement passes prediction-parity tests. Parity tests now pass, but deletion is a product decision for the owner, so the app is left in place and unchanged. |
| D6 | **Local MLflow artefacts on a Docker volume, S3 in AWS** (MinIO removed) | MinIO | The pinned MinIO images are no longer publicly pullable (Docker Hub and quay.io both refuse). The MLflow server proxies artefacts (`--serve-artifacts`), so clients are unaffected by the storage backend. |
| D7 | **Model baked into the API image by default; MLflow registry loading is opt-in** (`MODEL_SOURCE=mlflow`) | Always load from the registry | The baked model is the parity-tested artefact and needs no network at startup. Registry loading (download `models:/retalix-discontinuation-h13@production`, verify feature version) is implemented and documented for when retrained models are promoted. |
| D8 | **No auto-promotion, no auto-retraining** | Promote on best ROC-AUC; retrain on drift | Required by the specification and justified by the data: edition 94 is unlabelled, and drift on `SpringSummer` is structural. Gates produce `eligible`/`no_improvement`/`rejected`; a named human approves promotion. |
