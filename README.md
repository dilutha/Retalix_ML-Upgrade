<div align="center">

# RETALIX INTELLIGENCE

### Retail Product Lifecycle & Decision Intelligence Platform

**An Explainable AI Platform for Retail Catalogue Intelligence, Product Risk Prediction and Intelligent Range Planning.**

![Next.js](https://img.shields.io/badge/Next.js-15.5-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?logo=tailwindcss&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL%20%7C%20Auth%20%7C%20RLS-3FCF8E?logo=supabase&logoColor=white)
<br/>
![scikit-learn](https://img.shields.io/badge/scikit--learn-1.7.2-F7931E?logo=scikitlearn&logoColor=white)
![SHAP](https://img.shields.io/badge/SHAP-0.49-6A3CA0)
![MLflow](https://img.shields.io/badge/MLflow-3.5.1-0194E2?logo=mlflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-AWS-844FBA?logo=terraform&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-CI%2FCD-2088FF?logo=githubactions&logoColor=white)

[Overview](#1-overview) ·
[Features](#3-product-features) ·
[Screenshots](#4-application-screenshots) ·
[Architecture](#5-system-architecture) ·
[ML methodology](#6-machine-learning-methodology) ·
[MLOps](#7-mlops-architecture) ·
[DevOps](#8-devops-and-infrastructure) ·
[Run locally](#9-local-installation-guide) ·
[API](#11-api-reference) ·
[Testing](#13-testing-and-quality) ·
[Docs](#16-documentation-index)

</div>

<p align="center">
  <img src="docs/assets/readme/dashboard.png" alt="Retalix Intelligence executive dashboard" width="100%"/>
</p>

> **Project status.** Retalix Intelligence is fully implemented and tested locally (Supabase, FastAPI, Next.js,
> MLflow, all in Docker). The AWS deployment infrastructure (Terraform, GitHub Actions with OIDC) is written and
> validated, but **it has not been deployed**: no cloud resources have been created and the application is not running
> in production.

---

## 1. Overview

Every catalogue refresh, a retailer decides which products stay in the range and which are discontinued. Planners
make these decisions for tens of thousands of products at once, usually with spreadsheets and limited time. Late or
inconsistent decisions leave slow-moving stock on the shelves, tie up supplier commitments and crowd out new products.

**Retalix Intelligence** is a full-stack AI decision-support platform that helps retail range planners:

* **identify** products at risk of discontinuation 13 weeks before the refresh, while there is still time to act;
* **understand** each prediction through calibrated probabilities, risk bands, SHAP explanations and plain-English summaries;
* **test** "what if" scenarios, re-scored by the production model on the server;
* **decide** in a structured review workflow, where every human override of the model needs a reason and is audited;
* **trust** the model through visible validation evidence, a model registry, promotion gates and drift monitoring.

| User | What they do in the platform |
|---|---|
| Range planner | Reviews flagged products, records retain / discontinue / monitor decisions and overrides |
| Analyst | Explores the catalogue, runs what-if scenarios, reads model metrics and monitoring |
| Viewer | Read-only access to the catalogue, predictions and explanations |
| Administrator | Manages users and roles, reads the audit trail |

**What makes it technically interesting**

* The machine-learning model is **not reimplemented** for the web. A validated Python package (model version 1.1.0)
  is wrapped by an inference service, and parity tests prove that the platform reproduces the original model's
  probabilities for all 54,884 scored products to within 1e-9.
* Security is enforced twice. FastAPI verifies Supabase JWTs and checks roles, then every query runs under
  **PostgreSQL Row Level Security** with the same verified identity.
* The MLOps layer refuses to promote a model just because one number went up. **Promotion gates**, human approval,
  rollback and honest monitoring (no accuracy is ever shown for the unlabelled live edition) are built in.

---

## 2. Technology stack

| Layer | Technologies (versions as pinned in the repository) |
|---|---|
| **Frontend** | Next.js 15.5 (App Router), React 19.1, TypeScript 5, Tailwind CSS 4, shadcn/ui (Base UI), TanStack Query 5, React Hook Form + Zod 4, Recharts 3, Lucide icons, `@supabase/ssr` |
| **Backend** | Python 3.10, FastAPI 0.115, Pydantic 2.12, SQLAlchemy 2.0, psycopg 3, PyJWT (JWKS ES256 / HS256), Uvicorn |
| **Database & platform** | Supabase: PostgreSQL, Supabase Auth, Supabase Storage (private buckets), Row Level Security, SQL migrations |
| **Machine learning** | scikit-learn 1.7.2 (`HistGradientBoostingClassifier`), Platt probability calibration, SHAP 0.49 (`PermutationExplainer`), pandas, NumPy |
| **MLOps** | MLflow 3.5.1 (experiment tracking, model registry with aliases), promotion gates, approval, promotion and rollback, PSI drift monitoring, delayed-label back-tests |
| **DevOps** | Docker, Docker Compose, GitHub Actions (CI + OIDC deployment workflow), Terraform for AWS: ECR, ECS Fargate, ALB, S3, RDS, Secrets Manager, CloudWatch, IAM |
| **Testing** | pytest, Vitest + Testing Library, Playwright, Ruff, mypy, ESLint, `tsc`, actionlint, `terraform validate` |

The original **Streamlit** prototype (`deployment/app.py`) is kept unchanged. It was the reference for the
prediction-parity tests.

---

## 3. Product features

| Page | Business purpose | What it does |
|---|---|---|
| **Executive Dashboard** | One view of catalogue risk and model health for decision makers | KPIs for the selected edition, risk mix, calibrated probability distribution, discontinuation trend by edition, department and supplier risk, model-health panel. Every figure is aggregated from the database; nothing is hard-coded |
| **Catalogue Explorer** | Find any product in any edition | Search and filter by edition, product, supplier, category, department, season, outcome, risk band and review status, with sorting and pagination kept in the URL |
| **Product Risk Explorer** | Work through the riskiest products first | Current predictions ranked by calibrated probability, with filters for band, edition and review status |
| **Product Intelligence** | Understand one product before deciding | Catalogue history, weekly sales vs forecast (with the prediction point marked), calibrated probability, risk band, uncalibrated score, model and feature version |
| **SHAP Explanations** | Explain *why* a product was flagged | SHAP contributions on the calibrated log-odds scale, factors raising and lowering the risk in plain English, and suggested next steps. Contributions are checked to add up to the displayed probability |
| **What-if Analysis** | Test assumptions before acting | Edit sales, forecast, price or weeks listed. The scenario is re-scored on the server by the production model through the same feature code as training, with warnings for unusual inputs |
| **Planner Review Centre** | Turn predictions into accountable decisions | Review queue, bulk queueing of high-risk products, assignment, status, decisions (retain / discontinue / monitor), mandatory reasons for overrides, comments, immutable history, notifications |
| **Model Intelligence** | Show the evidence behind the model | Production model, calibration formula, risk thresholds, verified metrics, chronological CV folds, algorithm comparison, department performance, registry versions mirrored from MLflow |
| **MLOps Monitoring** | Detect when the model's assumptions stop holding | Live drift for the unlabelled edition (feature and prediction PSI), labelled back-test performance and calibration, classified alerts. Alerts never trigger automatic retraining |
| **Administration** | Control access | Users, roles (admin, planner, analyst, viewer), activation and the audit trail |

---

## 4. Application screenshots

Screenshots of the application running locally on the full catalogue data (signed in as the local demo planner).

<table>
  <tr>
    <td width="50%"><img src="docs/assets/readme/login.png" alt="Sign-in page"/><br/><sub><b>Sign in</b>: Supabase Auth, no public sign-up form</sub></td>
    <td width="50%"><img src="docs/assets/readme/dashboard.png" alt="Executive dashboard"/><br/><sub><b>Executive dashboard</b>: risk mix, trend and model health</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/readme/catalogue-explorer.png" alt="Catalogue explorer"/><br/><sub><b>Catalogue explorer</b>: filter every product-edition</sub></td>
    <td><img src="docs/assets/readme/product-risk-explorer.png" alt="Product risk explorer"/><br/><sub><b>Product risk explorer</b>: highest calibrated risk first</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/readme/product-intelligence.png" alt="Product intelligence"/><br/><sub><b>Product intelligence</b>: prediction, catalogue snapshot, sales vs forecast</sub></td>
    <td><img src="docs/assets/readme/shap-explanation.png" alt="SHAP explanation"/><br/><sub><b>SHAP explanation</b>: why the product was flagged</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/readme/what-if-analysis.png" alt="What-if analysis"/><br/><sub><b>What-if analysis</b>: server-side re-scoring of an edited scenario</sub></td>
    <td><img src="docs/assets/readme/planner-review-centre.png" alt="Planner review centre"/><br/><sub><b>Planner review centre</b>: queue, decisions and overrides</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/readme/model-intelligence.png" alt="Model intelligence"/><br/><sub><b>Model intelligence</b>: verified metrics, calibration and registry</sub></td>
    <td><img src="docs/assets/readme/mlops-monitoring.png" alt="MLOps monitoring"/><br/><sub><b>MLOps monitoring</b>: live drift vs labelled back-test</sub></td>
  </tr>
</table>

---

## 5. System architecture

```mermaid
flowchart LR
  U["Planners, analysts,<br/>viewers, admins"] -->|HTTPS| WEB

  subgraph LOCAL["Implemented and tested locally (Docker Compose + Supabase CLI)"]
    WEB["Next.js web app<br/>TypeScript · shadcn/ui"]
    API["FastAPI REST API<br/>JWT verification · role checks"]
    ML["Python ML inference<br/>retalix_ml → product_discontinuation<br/>(model 1.1.0, calibration, SHAP, what-if)"]
    JOBS["Backend jobs<br/>ingest · batch score · monitor · registry"]
    MLF["MLflow tracking server<br/>+ model registry"]
    MLDB[("MLflow metadata<br/>PostgreSQL")]
    ART[("MLflow artefacts<br/>Docker volume")]
    subgraph SB["Supabase"]
      AUTH["Supabase Auth<br/>(JWT issuer)"]
      PG[("PostgreSQL<br/>20 tables · RLS")]
      ST[("Storage<br/>private buckets")]
    end
  end

  WEB -->|sign in| AUTH
  WEB -->|"/api/v1 + Bearer JWT"| API
  API -->|verify via JWKS| AUTH
  API --> ML
  API -->|"queries as role 'authenticated' (RLS)"| PG
  JOBS --> ML
  JOBS --> PG
  JOBS --> ST
  JOBS --> MLF
  MLF --> MLDB
  MLF --> ART

  subgraph CLOUD["Configured, NOT deployed (Terraform + GitHub Actions)"]
    GHA["GitHub Actions<br/>CI · OIDC deploy"]
    ECR["AWS ECR"]
    ECS["AWS ECS Fargate<br/>web · api · mlflow"]
    ALB["Application Load Balancer"]
    RDS[("AWS RDS<br/>MLflow metadata")]
    S3[("AWS S3<br/>MLflow artefacts")]
    SM["Secrets Manager"]
    CW["CloudWatch logs + alarms"]
  end

  GHA -.-> ECR -.-> ECS
  ALB -.-> ECS
  ECS -.-> RDS
  ECS -.-> S3
  SM -.-> ECS
  ECS -.-> CW
```

Solid lines are running locally. Dashed lines are infrastructure that is defined but has not been applied to an AWS
account.

<details>
<summary><b>Request flow: how a signed-in request is authorised</b></summary>

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant N as Next.js
  participant S as Supabase Auth
  participant A as FastAPI
  participant D as PostgreSQL
  B->>S: sign in (email + password)
  S-->>B: access token (JWT), stored in cookies by @supabase/ssr
  B->>N: open a page (middleware refreshes the session)
  B->>A: GET /api/v1/... with Authorization: Bearer JWT
  A->>A: verify signature, expiry, audience and role
  A->>D: BEGIN, set request.jwt.claims, SET LOCAL ROLE authenticated
  A->>D: read the user's role and active flag
  A->>A: endpoint role check
  A->>D: query (RLS policies filter rows with auth.uid())
  D-->>A: rows
  A-->>B: typed JSON response
```

</details>

<details>
<summary><b>Key architecture decisions</b></summary>

| Decision | Reason |
|---|---|
| ML runs inside the API process, not as a separate model service | One model, interactive latency (gate-measured p95 of 18–28 ms), and what-if and SHAP need the same in-memory history |
| The frontend computes no ML | Avoids training–serving skew; all features, calibration, bands and SHAP come from the Python package |
| Supabase SQL migrations are the only schema migration tool | RLS policies, auth functions and triggers are SQL-native; a test checks that the ORM models match the schema |
| API role checks **and** RLS | Defence in depth: a missed check in an endpoint cannot leak rows the database denies |
| ML outputs are written only by the service identity | Users can read predictions but can never write or alter them |
| No automatic promotion or retraining | Edition 94 is unlabelled; promotion needs gate evidence and a named approver |

Full details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

</details>

---

## 6. Machine learning methodology

### Problem and data

| Item | Detail |
|---|---|
| Question | Will a product listed in a catalogue edition be discontinued at the next range refresh? (`DiscontinuedTF`) |
| Modelling unit | One **product within a catalogue edition** (the target is constant per edition and product) |
| Data | Retalix catalogue editions 88–94: 178,905 product-editions and about 3.6 million weekly rows (sales, forecast, price, listing status), plus product details (supplier, two hierarchy levels, sourcing, seasonality) |
| Prediction point | **13 weeks before the refresh** (`WeeksOut = -13`). Live edition 94 was extracted at this point, and it leaves time to act |
| Labels | Editions 89–93 are labelled. **Edition 94 is the live, unlabelled edition**: every row says "discontinued" only because its outcome is not yet known, so it is never used for training or for accuracy |

The raw dataset is coursework data and is **not included** in the repository (`data/raw/` is gitignored). The
processed scoring snapshot and the trained model artefacts are included.

### Point-in-time features and leakage prevention

20 features are built by one implementation (`src/product_discontinuation/features.py`), used for training, the
API, batch scoring, what-if and monitoring. They cover sales, forecast and price at the prediction week, trends and
volatility, time listed, previous-edition presence and decision, number of earlier editions, supplier, hierarchy,
sourcing, seasonality and season.

* Only weekly rows at or before week −13 are used.
* The planner's listing `Status` is excluded: it is a human decision that reveals the answer.
* Identifiers, future rows and edition-wide counts are excluded.
* The MLOps pipeline adds explicit **leakage assertions**. Development editions must come strictly before the test
  edition, no product-edition may appear in both sets, and censored edition 94 may appear in neither.

### Model selection and chronological validation

Expanding-window cross-validation: train on earlier editions, validate on editions 90, 91 and 92 in turn, then test
once on held-out **edition 93**. Model selection uses PR-AUC.

| Algorithm | CV PR-AUC | CV ROC-AUC |
|---|---|---|
| **Hist Gradient Boosting** (selected) | **0.699** | **0.846** |
| Logistic Regression | 0.696 | 0.833 |
| Random Forest | 0.686 | 0.834 |

### Verified results: model and calibration version 1.1.0

| Metric | Value | Evaluation |
|---|---|---|
| ROC-AUC | **0.952** | Held-out edition 93 |
| PR-AUC | **0.915** | Held-out edition 93 |
| Mean ROC-AUC | **0.846** | Chronological CV, editions 90–92 (0.79–0.91 per edition) |
| Mean PR-AUC | **0.699** | Chronological CV, editions 90–92 |
| Brier score (calibrated) | **0.0884** | Edition 93 |
| Log loss (calibrated) | **0.307** | Edition 93 |
| ECE (calibrated, 10 quantile bins) | 0.093 | Edition 93 |

> **Read these results with context.** Edition 93 scores higher than the chronological CV average partly because ten
> departments were discontinued in full in that edition. Without them, edition 93 ROC-AUC is 0.928 (PR-AUC 0.812). The
> CV average (ROC-AUC 0.846) is the better guide to a typical edition, and **edition 93 performance should not be read
> as guaranteed future performance.**

**Department dependence.** The model relies heavily on department membership (`HierarchyLevel2`). Without that
feature, edition 93 ROC-AUC falls to 0.800, and for departments never seen in training it ranges from 0.57 to 0.77.
This is why the monitoring layer tracks the share of products from unseen departments.

### Calibration and risk policy

Raw scores were too low on later editions (edition 93: mean raw 0.225, observed rate 0.364). A Platt calibrator fitted
on out-of-fold predictions corrects this without changing the ranking:

```
logit(p_calibrated) = 0.901 × logit(p_raw) + 1.018
```

| Band | Calibrated probability | Meaning |
|---|---|---|
| **High** (flagged) | ≥ 28.3% | The existing max-F1 threshold (raw 0.103) mapped through the calibrator |
| **Medium** | ≥ 14.4% | Floor that leaves at most 5% of discontinued development products in Low |
| **Low** | < 14.4% | |

On live edition 94, 28,101 products are scored: 41.1% High, 20.5% Medium, 38.3% Low.

### Explainability

SHAP `PermutationExplainer` explains the complete fitted pipeline on the calibrated log-odds scale. It uses a
200-row background from development editions only, so contributions add up to the displayed probability, and this
local accuracy is enforced on every call. A TreeSHAP cross-check agrees on global importance (Spearman 0.994).
Explanations describe model behaviour, not causes, and are written in plain English for planners.

---

## 7. MLOps architecture

The MLOps layer (`services/ml/retalix_ml/mlops`) wraps the validated training code instead of replacing it. Its job
is to make every model reproducible and traceable, to decide with stated rules whether a new model may replace
production, to keep serving identical to training, and to monitor the live model honestly.

```mermaid
flowchart TB
  RAW[("Raw catalogue data<br/>SHA-256 recorded")] --> V["1. Load + validate"]
  V --> F["2. Point-in-time features<br/>+ leakage assertions"]
  F --> CV["3. Chronological CV<br/>+ hyper-parameter search"]
  CV --> FIT["4. Fit final model<br/>+ Platt calibration"]
  FIT --> EV["5. Evaluate held-out edition 93"]
  EV --> OPS["6. Operational checks<br/>load · parity · SHAP additivity · latency"]
  OPS --> G{"7. Promotion gates"}
  G -->|rejected| R["Kept in MLflow,<br/>never served"]
  G -->|no_improvement| K["Production unchanged"]
  G -->|eligible| C["Candidate"]
  C -->|"named human approval"| P["Production alias<br/>(previous kept for rollback)"]
  P --> S["FastAPI serving<br/>+ batch scoring"]
  S --> M["Monitoring<br/>live drift · labelled back-test"]
  M -->|"alerts → people, never auto-retrain"| H["Human review of evidence"]
  H -.->|"when labels justify it"| V
  P -.->|rollback| RB["previous-production"]

  EV -. "params, metrics, artefacts, lineage" .-> MLF[("MLflow tracking<br/>+ registry")]
  G -. "gate report" .-> MLF
```

| Capability | Implementation |
|---|---|
| **Data validation** | Schema and integrity checks from the original `data` module, plus an incomplete-edition check (only edition 94 may be incomplete) |
| **Feature engineering** | Single implementation, versioned by a **feature contract** hash (`fs-h13-ea46c95eecdb`) of the column list, horizon and feature source code. The API refuses to serve a model with a different contract |
| **Training pipeline** | `python -m retalix_ml.mlops.pipeline`: 9 stages, isolated outputs, repository artefacts never overwritten |
| **Experiment tracking** | MLflow records parameters, CV and hold-out metrics, calibration, latency, git commit, dataset hashes, package versions, `evaluation/summary.json` and `gates/gate_report.json` |
| **Model registry** | Registered model `retalix-discontinuation-h13` with aliases `production`, `previous-production` and `candidate`, and version tags for gate decision, validation status and approver |
| **Approval gates** | Hard gates (data quality, leakage, chronology, model loads, sklearn version, parity ≤ 1e-9, SHAP additivity, latency, calibration) and non-inferiority vs production (CV PR-AUC, CV ROC-AUC, worst fold, hold-out PR-AUC, Brier, worst department). Only a material PR-AUC or Brier gain makes a model `eligible`; ROC-AUC alone never does |
| **Promotion and rollback** | `python -m retalix_api.jobs.registry promote <version> --approved-by <name>` and `rollback --reason <why>` move MLflow aliases and update the database together, with audit-log entries |
| **Prediction serving** | `InferenceService` in the API: batch and on-demand scoring, calibrated probabilities, risk bands, SHAP and what-if, all through the original package |
| **Drift monitoring** | Live edition: feature PSI, prediction PSI and unseen-department share. Structural drift (season) is annotated instead of alarmed |
| **Delayed-label evaluation** | When an edition's outcomes are final, a back-test measures ROC-AUC, PR-AUC, precision, recall, F1, Brier, ECE and per-department performance. The database refuses accuracy figures for unlabelled runs |

**Verified registry runs (local MLflow).**

| Version | Run | Gate decision | Outcome |
|---|---|---|---|
| 1 | Model 1.1.0 imported as the baseline | `production` | Served by the platform |
| 2 | Development run on a 10% sample | **rejected** | Failed 7 gates, including `trained_on_full_dataset` |
| 3 | Full retrain (about 17 minutes) | **no_improvement** | Reproduced 1.1.0's metrics exactly, so production stayed on version 1 |

**Verified monitoring (stored in the database).** Live edition 94: prediction PSI 0.149 (moderate) and data-drift
warnings on department, supplier, hierarchy and history features, with no accuracy reported. Edition 93 back-test:
ROC-AUC 0.952, PR-AUC 0.915.

MLflow is a **private, self-hosted** service. It runs in Docker locally (http://localhost:5001) and, in the AWS
design, it is reachable only from the API inside the VPC. It is not publicly hosted.

Read more in [`docs/MLOPS_ARCHITECTURE.md`](docs/MLOPS_ARCHITECTURE.md), [`docs/MODEL_LIFECYCLE.md`](docs/MODEL_LIFECYCLE.md)
and the tutorial-style [`docs/MLOPS_LEARNING_GUIDE.md`](docs/MLOPS_LEARNING_GUIDE.md).

---

## 8. DevOps and infrastructure

| Component | What is in the repository |
|---|---|
| **Docker** | `services/api/Dockerfile` (API + ML jobs, non-root), `web/Dockerfile` (Next.js standalone, non-root), `infra/docker/mlflow.Dockerfile` |
| **Docker Compose** | `docker-compose.yml`: `api`, `web`, `mlflow`, `mlflow-db`, plus a `jobs` profile. Supabase runs beside it through the Supabase CLI |
| **CI** (`.github/workflows/ci.yml`) | Ruff, mypy, pip-audit; original and platform ML tests; API integration tests on a PostgreSQL service container; web lint, type-check, unit tests, build and npm audit; Docker builds with a Trivy image scan |
| **CD** (`.github/workflows/deploy.yml`) | Off unless `DEPLOY_ENABLED=true`. Runs CI, applies Supabase migrations, builds and pushes images to ECR, registers new ECS task definitions, waits for stability and smoke-tests `/ready` |
| **GitHub OIDC** | Short-lived AWS credentials; the deploy role trusts only this repository and the matching GitHub environment. No AWS keys are stored |
| **Terraform** (`infra/terraform`) | VPC and security groups, **ALB** with path routing, **ECS Fargate** services (web, api, mlflow) with circuit-breaker rollback, **ECR** repositories, **RDS** PostgreSQL for MLflow metadata, **S3** for MLflow artefacts, **Secrets Manager**, **CloudWatch** logs and alarms, IAM roles, optional scheduled monitoring |

```mermaid
flowchart LR
  PR["Pull request"] --> CI["CI<br/>lint · types · tests<br/>ML parity + gates<br/>API + RLS on Postgres<br/>web build · image scan"]
  CI --> MAIN["Merge to main"]
  MAIN --> D1["Deploy workflow (staging)<br/>CI → migrations → build + push to ECR<br/>→ new ECS task definitions → smoke test"]
  D1 --> D2["Manual dispatch: production<br/>(protected GitHub environment)"]
  D1 -. "OIDC, no stored keys" .- AWS[("AWS account")]
```

> **Cloud deployment has not yet been performed. The deployment infrastructure has been implemented and validated
> locally, but Terraform has not been applied to an AWS account.** The workflows pass `actionlint` but have not yet
> run on GitHub. Creating the AWS resources costs money and needs the owner's credentials and approval. See
> [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) for the manual setup steps and a list-price cost estimate.

---

## 9. Local installation guide

### Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Git | any | |
| Python | **3.10** | Must match the saved model (scikit-learn 1.7.2) |
| Node.js | 22 or newer | For `web/` (developed with Node 24) |
| Docker Desktop | recent | Runs Supabase and the platform containers (allow several GB of disk for images and build cache) |
| Supabase CLI | 2.x | `brew install supabase/tap/supabase` (other platforms: see the Supabase docs) |
| Raw data | `data/raw/product_discontinuation/CatalogueDiscontinuation.csv` and `ProductDetails.csv` | Not in the repository. Needed for `make data` (ingestion) and for retraining |

### Step by step

**1. Clone the repository**

```bash
git clone https://github.com/dilutha/Retalix_ML-Upgrade.git
cd Retalix_ML-Upgrade
```

**2. Create the Python environment and install dependencies**

```bash
python3.10 -m venv .venv
make install        # pip: API + ML + dev tools, editable installs of the three packages; npm ci in web/
```

**3. Configure environment variables**

```bash
cp .env.example .env                    # used by docker compose (local placeholders only)
cp web/.env.example web/.env.local      # used by `make web` (Next.js dev server)
```

The Supabase values (anon key, service-role key) come from your **local** Supabase stack after step 4: run
`supabase status` and paste them in. `make` targets read them automatically through `scripts/supabase-env.sh`, so
for the commands below you only need `web/.env.local` filled in if you use `make web`. Never commit `.env` files.

**4–5. Start local Supabase and apply the migrations**

```bash
make supabase       # supabase start + supabase db reset: a fresh local database with all migrations applied
```

> `make supabase` **resets** the local database. Use `make migrate` to apply only new migrations to an existing one.

**6. Create the local demo users**

```bash
make seed-users     # admin@, planner@, analyst@, viewer@retalix.local (local Supabase only)
```

**7. Load the data, register the model, score and monitor**

```bash
make data           # ingest raw CSVs → register model 1.1.0 → batch-score editions 93/94 → monitoring runs
```

This writes real outputs only: about 178,905 product-editions and 54,884 current predictions. Ingestion takes about a
minute; scoring and monitoring add a few more.

**8. Start the application containers**

```bash
make up             # builds and starts api (:8000), web (:3000), mlflow (:5001), mlflow-db
```

For development with hot reload, use `make api` and `make web` in two terminals instead.

**9–12. Open the application**

| What | URL |
|---|---|
| Web application | http://localhost:3000 |
| API health / readiness | http://localhost:8000/health · http://localhost:8000/ready |
| API documentation (Swagger UI) | http://localhost:8000/docs (disabled when `ENVIRONMENT=production`) |
| MLflow UI | http://localhost:5001 (empty until you run `make mlflow-bootstrap` or a training run) |
| Supabase Studio | http://127.0.0.1:54323 |

**13. Run the tests**

```bash
make lint typecheck   # Ruff + ESLint, mypy + tsc
make test             # original model tests, platform ML tests, API integration tests
                      # (throwaway postgres:16.6 container on :54330 via `make test-db`), web unit tests
make e2e              # Playwright against the running stack (needs steps 6–8)
make tf-validate      # terraform fmt + validate in a container (no AWS access)
```

**14. Stop the application safely**

```bash
make down             # stops the platform containers; Docker volumes (MLflow data) are kept
supabase stop         # stops local Supabase; the database is kept for next time
```

Run `make help` to list the main targets.

<details>
<summary><b>Optional: MLflow registry and training</b></summary>

```bash
make mlflow-bootstrap   # register model 1.1.0 in MLflow as version 1 with alias "production"
make train-dev          # 10% sample, 2 search iterations: fast, and always rejected by the gates by design
make train              # full pipeline (about 17 minutes on a laptop); needs the raw data
eval "$(scripts/supabase-env.sh)" && MLFLOW_TRACKING_URI=http://127.0.0.1:5001 \
  .venv/bin/python -m retalix_api.jobs.registry sync-mlflow     # mirror the registry into the database
```

</details>

<details>
<summary><b>Troubleshooting</b></summary>

| Symptom | Cause and fix |
|---|---|
| `make up` fails: `NEXT_PUBLIC_SUPABASE_ANON_KEY` is missing | Supabase is not running. Run `make supabase` (or `supabase start`) first |
| `/ready` returns 503 with `model` failing | Model artefacts are missing or scikit-learn is not 1.7.2. Reinstall with `make install` |
| Every API call returns 401 | The token comes from a different Supabase project, or `SUPABASE_URL` is not set (JWKS unavailable) |
| A signed-in user gets 403 | The role does not allow that action, or the profile is deactivated |
| Sign-in loops back to `/login` in Docker | The web container cannot reach Supabase: check `SUPABASE_URL_INTERNAL` in `docker-compose.yml` |
| Dashboard is empty | `make data` has not been run, or `make supabase` reset the database |
| `make data` fails with a file-not-found error | The raw CSVs are not in `data/raw/product_discontinuation/` |
| Ports already in use | Stop the other service, or change the published ports in `docker-compose.yml` |

More in [`docs/LOCAL_DEVELOPMENT.md`](docs/LOCAL_DEVELOPMENT.md).

</details>

---

## 10. Demo account access

`make seed-users` creates four **local-only** accounts in your local Supabase, one per role. For a read-only tour,
use the restricted viewer account:

| Account | Email | Password | Access |
|---|---|---|---|
| Viewer (read-only) | `viewer@retalix.local` | `RetalixDemo-viewer-2026` | Dashboard, catalogue, product risk, product detail with SHAP, review queue (read). **No** what-if, monitoring, detailed model metrics, review decisions or administration |

* These accounts exist **only** on a machine that has run `make seed-users` against a local Supabase stack. They are
  not public hosted accounts, and no hosted demo exists yet.
* The planner, analyst and admin accounts are also created for local testing and for the end-to-end tests. To try
  other roles with your own password, create a user with
  `eval "$(scripts/supabase-env.sh)" && .venv/bin/python -m retalix_api.jobs.users create --email you@example.com --role analyst --password '<your password>'`.
* Never create the demo accounts in a hosted Supabase project, and never put service-role keys, database passwords
  or AWS credentials in documentation or frontend variables.

---

## 11. API reference

Interactive documentation: **http://localhost:8000/docs** (OpenAPI schema at `/openapi.json`). All `/api/v1` endpoints
need `Authorization: Bearer <Supabase access token>`. Errors use one envelope:
`{"error": {"code", "message", "request_id"}}`.

<details>
<summary><b>All 40 endpoints, grouped</b> (click to expand)</summary>

Access: **Any** = any active user · **Insight** = admin, analyst, planner · **Planner** = admin, planner · **Admin** = admin.

| Group | Method and path | Access | Purpose |
|---|---|---|---|
| Health | `GET /health` | public | Liveness |
| | `GET /ready` | public | Database reachable and model loaded |
| Authentication | `GET /api/v1/auth/me` | Any | Signed-in user, role and permissions |
| | `PATCH /api/v1/auth/me` | Any | Update own display name |
| Catalogue | `GET /api/v1/catalogues` | Any | Editions with label status and outcome statistics |
| | `GET /api/v1/catalogues/lookups` | Any | Filter values |
| Products | `GET /api/v1/products` | Any | Search, filter, sort and paginate product-editions |
| | `GET /api/v1/products/{product_key}` | Any | Product, edition history, weekly series, current predictions |
| Predictions | `GET /api/v1/predictions` | Any | Risk explorer (highest probability first) |
| | `POST /api/v1/predictions` | Insight | Score one product-edition now (stored as on-demand) |
| | `GET /api/v1/predictions/product/{product_key}` | Any | Stored predictions for a product |
| | `GET /api/v1/predictions/{prediction_id}` | Any | One stored prediction |
| Explanations | `POST /api/v1/explanations` | Any | SHAP explanation of a stored prediction (computed once, cached) |
| | `GET /api/v1/explanations/{prediction_id}` | Any | Cached explanation |
| What-if | `GET /api/v1/what-if/defaults` | Insight | The product's actual figures at the prediction point |
| | `POST /api/v1/what-if` | Insight | Re-score an edited scenario on the server |
| Reviews | `GET /api/v1/reviews` | Any | Review queue with filters |
| | `GET /api/v1/reviews/summary` | Any | Counts by status and decision |
| | `GET /api/v1/reviews/assignees` | Planner | Users who can be assigned |
| | `POST /api/v1/reviews` | Planner | Open a review linked to the current prediction |
| | `POST /api/v1/reviews/bulk` | Planner | Queue the highest-risk unreviewed products |
| | `GET /api/v1/reviews/{review_id}` | Any | One review |
| | `PATCH /api/v1/reviews/{review_id}` | Planner | Status, assignment, decision (overrides need a reason) |
| | `POST /api/v1/reviews/{review_id}/comments` | Planner | Add a comment |
| | `GET /api/v1/reviews/{review_id}/history` | Any | Immutable history |
| Dashboard | `GET /api/v1/dashboard/overview` | Any | Executive dashboard aggregates |
| Models | `GET /api/v1/models` | Any | Registered versions |
| | `GET /api/v1/models/current` | Any | Production model and what this API serves |
| | `GET /api/v1/models/{version}` | Any | Version detail and lineage |
| | `GET /api/v1/models/{version}/metrics` | Insight | All evaluation records |
| Monitoring | `GET /api/v1/monitoring/overview` | Insight | Latest live and back-test runs and alerts |
| | `GET /api/v1/monitoring/runs` | Insight | Run history |
| | `GET /api/v1/monitoring/drift` | Insight | Feature and prediction PSI |
| | `GET /api/v1/monitoring/calibration` | Insight | Reliability data (labelled editions only) |
| Notifications | `GET /api/v1/notifications` | Any | Own notifications |
| | `POST /api/v1/notifications/{notification_id}/read` | Any | Mark one as read |
| | `POST /api/v1/notifications/read-all` | Any | Mark all as read |
| Administration | `GET /api/v1/admin/users` | Admin | Users and roles |
| | `PATCH /api/v1/admin/users/{user_id}` | Admin | Change role or active status |
| | `GET /api/v1/admin/audit-logs` | Admin | Audit trail |

</details>

Example (what-if; omitted fields keep the product's actual values):

```bash
curl -X POST http://localhost:8000/api/v1/what-if \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"edition_number": 94, "product_key": 70394, "price": 7.5, "explain": true}'
```

Full reference: [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md).

---

## 12. Database and security

**Supabase PostgreSQL** holds 20 application tables, defined only by SQL migrations in `supabase/migrations/`
(schema, RLS, workflow and audit triggers, storage, a review-assignee helper).

```mermaid
erDiagram
  profiles ||--|| user_roles : "has role"
  catalogue_editions ||--o{ product_edition_records : contains
  products ||--o{ product_edition_records : "listed in"
  suppliers ||--o{ products : supplies
  departments ||--o{ products : groups
  model_versions ||--o{ product_predictions : produces
  model_versions ||--o{ model_evaluations : "evaluated by"
  model_versions ||--o{ model_monitoring_runs : "monitored by"
  product_predictions ||--o| prediction_explanations : "explained by"
  product_predictions ||--o{ planner_reviews : "reviewed against"
  planner_reviews ||--o{ planner_review_history : history
  model_monitoring_runs ||--o{ drift_metrics : "feature PSI"
  profiles ||--o{ notifications : receives
```

| Area | Implementation |
|---|---|
| **Authentication** | Supabase Auth (email and password). Sessions are handled server-side by `@supabase/ssr` middleware. The login page has no public sign-up form |
| **JWT verification** | FastAPI verifies every token itself: signature via the project JWKS (ES256) or the legacy HS256 secret, expiry, `aud=authenticated`, `role=authenticated`. User IDs are taken from the token only |
| **Roles** | `admin`, `planner`, `analyst`, `viewer`, read from `user_roles` on every request, so role changes and deactivation apply immediately |
| **Row Level Security** | 28 policies. Users can never write predictions, explanations, evaluations or monitoring results. Planners write only review workflow columns (column-level grants). History and audit logs are immutable. An admin cannot demote themselves |
| **Integrity rules** | Triggers and CHECK constraints: no outcome may be stored for censored edition 94, no censored edition may be used for training, no accuracy may be stored for unlabelled monitoring runs, overrides need a reason, and only one production model may exist |
| **Storage** | Private `datasets` and `reports` buckets with storage policies |
| **Audit** | Role changes, activation, model stage changes and review changes are written to `audit_logs`; review events also go to `planner_review_history` |
| **Secrets** | The service-role key is used only by backend jobs, never by the browser. `NEXT_PUBLIC_*` holds only the Supabase URL and anon key. `.env*` files are gitignored |

Read more in [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) and [`docs/SECURITY.md`](docs/SECURITY.md), which
also lists known limitations (no Content-Security-Policy or WAF yet).

---

## 13. Testing and quality

All results below were produced by running the suites. Details: [`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md).

| Check | Result |
|---|---|
| Original model tests (`tests/`) | **122 passed** with the raw data present; **121 passed** without it (1 test needs the raw CSVs) |
| Platform ML tests: parity, promotion gates, monitoring policy, leakage, registry | **52 passed** locally; **50 passed** without the gitignored prediction log (2 tests need it) |
| API integration tests: PostgreSQL + auth shim + all migrations + real data sample + RLS | **96 passed** |
| Web unit tests (Vitest) | **23 passed** |
| End-to-end tests (Playwright) against the containerised stack | **13 / 13 passed** |
| Ruff · mypy · ESLint · TypeScript (`tsc`) | clean |
| `next build` · `npm audit` | success · 0 vulnerabilities |
| `terraform fmt -check` and `terraform validate` | passed |
| GitHub workflow linting (`actionlint` with shellcheck) | passed |

**Not yet verified:**

* The GitHub Actions workflows have **not yet run on GitHub**. That includes the `pip-audit` and Trivy container
  scans, which only run there, so no security-scan result is claimed.
* Serving the model from the MLflow registry (`MODEL_SOURCE=mlflow`) is implemented but has **no automated test**.
  The default, tested path serves the parity-tested model baked into the image.
* End-to-end tests are not part of CI, because they need the raw data and seeded users.

---

## 14. Deployment architecture and status

In the AWS design, one Application Load Balancer routes `/api/*`, `/health` and `/ready` to the FastAPI service and
everything else to Next.js, both on ECS Fargate. MLflow runs as a private Fargate service, reachable only from the
API, with metadata in RDS PostgreSQL and artefacts in a versioned, encrypted S3 bucket. Secrets come from Secrets
Manager at task start, logs and alarms go to CloudWatch, and GitHub Actions deploys through OIDC. Supabase stays the
managed database and auth provider.

| Item | Status |
|---|---|
| Application (web, API, ML inference, jobs, database schema, RLS) | **Implemented and tested locally** |
| Docker images and Docker Compose stack | **Implemented and tested locally** (end-to-end tests pass in containers) |
| MLflow tracking, registry, gates, promotion and rollback | **Implemented and tested locally** |
| Registry-based model serving (`MODEL_SOURCE=mlflow`) | **Partially verified** (implemented, no automated test) |
| GitHub Actions CI and deploy workflows | **Partially verified** (linted; not yet run on GitHub) |
| Terraform for AWS | **Validated** (`terraform validate`); **awaiting cloud credentials and approval** |
| Hosted Supabase projects, AWS resources, public URL | **Not deployed** |

Deployment steps, required GitHub and AWS configuration, a release and rollback flow, a production-hardening list
and a list-price cost estimate are in [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md).

---

## 15. Project structure

```
.
├── src/product_discontinuation/   Validated ML package: data, features, modelling, calibration, SHAP, monitoring
├── services/
│   ├── ml/retalix_ml/             Inference service + MLOps (tracking, registry, gates, monitoring, pipeline)
│   └── api/retalix_api/           FastAPI app: core, authentication, database, repositories, routers, schemas, jobs
├── web/                           Next.js app (src/app, features, components, lib), Vitest and Playwright tests
├── supabase/                      config.toml, migrations/ (schema, RLS, triggers, storage), tests/auth_shim.sql
├── infra/
│   ├── docker/                    MLflow image and entrypoint
│   └── terraform/                 AWS infrastructure (VPC, ALB, ECS, ECR, RDS, S3, IAM, OIDC, CloudWatch)
├── .github/workflows/             ci.yml, deploy.yml
├── deployment/app.py              Original Streamlit prototype (kept)
├── models/                        Trained model bundle, SHAP background and metadata (model 1.1.0)
├── data/processed/                Scoring snapshot (editions 93–94 weekly rows, edition history); data/raw/ is gitignored
├── reports/                       Evaluation figures and result tables from training and validation
├── notebooks/                     EDA, feature, evaluation and deployment notebooks
├── experiments/                   CV results and experiment log
├── tests/                         Original model test suite
├── scripts/supabase-env.sh        Exports local Supabase settings for make targets
├── docs/                          Architecture, database, API, security, MLOps, testing and deployment docs
├── docker-compose.yml             Local platform: api, web, mlflow, mlflow-db (+ jobs profile)
└── Makefile                       Local commands (install, supabase, data, up, test, e2e, tf-validate, ...)
```

---

## 16. Documentation index

| Document | Contents |
|---|---|
| [ARCHITECTURE_AUDIT.md](docs/ARCHITECTURE_AUDIT.md) | Audit of the original repository and verification of every reported metric |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, request flow, where ML runs, architecture decisions |
| [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | Tables, ER diagram, integrity rules, RLS matrix, ingestion |
| [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Conventions, roles and every endpoint |
| [MLOPS_ARCHITECTURE.md](docs/MLOPS_ARCHITECTURE.md) | Tracking, pipeline, registry, serving and monitoring |
| [MLOPS_LEARNING_GUIDE.md](docs/MLOPS_LEARNING_GUIDE.md) | MLOps concepts explained through this project, with exercises |
| [MODEL_LIFECYCLE.md](docs/MODEL_LIFECYCLE.md) | Promotion gates, verified registry runs, promote and rollback |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | AWS architecture, manual setup, release flow, cost estimate |
| [SECURITY.md](docs/SECURITY.md) | Authentication, authorisation layers, secrets, hardening, limitations |
| [LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md) | Setup, commands, environment variables, troubleshooting |
| [TESTING_GUIDE.md](docs/TESTING_GUIDE.md) | Test suites, what they prove, recorded results |
| [COMPLETION_REPORT.md](docs/COMPLETION_REPORT.md) | Final implementation report, limitations and trade-offs |
| [IMPLEMENTATION_CHECKLIST.md](docs/IMPLEMENTATION_CHECKLIST.md) | Status of every implementation item |

---

## 17. Future improvements

* **Public cloud deployment**: apply the Terraform after review, with HTTPS, private subnets and a WAF.
* **More completed-edition evaluation**: back-test edition 94 once its outcomes are final, and add later editions as they complete.
* **Better generalisation to unseen departments**: the model is weaker for departments it has rarely seen (ROC-AUC 0.57–0.77).
* **Security hardening**: Content-Security-Policy, MFA for administrators, invite-only sign-up in hosted projects, rate limiting.
* **Container vulnerability scanning in practice**: run the Trivy and pip-audit jobs on GitHub and act on the findings.
* **End-to-end tests in CI** using a representative seeded dataset.
* **Automated tests for registry-based serving** (`MODEL_SOURCE=mlflow`).
* **Load testing** to size the API's CPU and memory for real traffic.
* **Planner user-acceptance testing** of the review workflow and explanations.

---

<details>
<summary><b>Appendix: original ML pipeline (coursework project, 7DATA001W Machine Learning in Practice)</b></summary>


Coursework project for 7DATA001W Machine Learning in Practice. The system predicts, for every product listed in a catalogue edition, whether it will be discontinued at the next range refresh (`DiscontinuedTF`).

#### Prediction design

| Decision | Choice | Reason |
|---|---|---|
| Prediction unit | Product within a catalogue edition | Target is constant within each (CatEdition, ProductKey); one decision per product per refresh |
| Prediction point | `WeeksOut = -13` (primary), also 24, 6, 1 | Live edition 94 was extracted at week -13; leaves time to act |
| Information used | Weekly rows with `WeeksOut <= -h`, outcomes of earlier editions, product metadata | Point-in-time correctness |
| Excluded | `Status` (planner listing decision), identifiers, future rows, edition-wide observation counts | Leakage / circularity |
| Edition 94 | Unlabelled live edition (100% "True", ends at week -13) | Outcome not yet known |
| Edition 88 | History only, not a training row | No observable prior-edition history |
| Validation | Expanding-window CV over editions 90-92, test on edition 93 | Chronological, no product-edition shared between train and test |

#### Project structure

```
src/product_discontinuation/
  config.py        paths, constants, horizons, split editions
  data.py          loading, schema/integrity validation, product join
  features.py      point-in-time feature engineering (shared by training, app, monitoring)
  modelling.py     preprocessing (ColumnTransformer), models, edition CV, hyperparameter search
  evaluation.py    metrics, threshold selection, plots
  persistence.py   joblib model bundle + JSON metadata
  predict.py       inference, risk categories, what-if scenarios, feature-reset sensitivity analysis (not SHAP)
  calibration.py   Platt calibration, rolling-origin comparison, validated risk bands
  recalibrate.py   adds calibration to an already trained model without refitting it
  final_validation.py  pre-submission evidence: calibration provenance, band budgets, generalisation, SHAP wording
  explain.py       SHAP local explanations for the deployed pipeline (PermutationExplainer)
  shap_analysis.py builds the SHAP background and the explainability evidence
  narrative.py     plain-English wording of predictions, explanations and next steps
  monitoring.py    input validation, prediction logging, PSI drift, outcome evaluation
  train.py         training CLI
  monitor.py       batch scoring / monitoring CLI
deployment/app.py  Retalix Product Health Check (Streamlit)
notebooks/         01 data validation & EDA, 02 features, 03 evaluation, 04 deployment & monitoring
tests/             pytest suite (synthetic data + real-data integrity check)
models/            trained/ (joblib) and metadata/ (JSON)
reports/           figures/ and results/ (CSV/JSON produced by training)
experiments/       CV results and experiment log
```

#### Setup

```bash
conda activate ml_env                         # Python 3.10 environment
python -m venv --system-site-packages .venv   # already created in this repo
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

In VS Code select `.venv/bin/python` as the interpreter / notebook kernel.

#### Run order

```bash
pytest                                          # ~40 s
python -m product_discontinuation.train         # ~30-60 min on the full data
python -m product_discontinuation.monitor       # ~30 s
python -m product_discontinuation.shap_analysis # ~10 min, SHAP background and evidence
python -m product_discontinuation.recalibrate   # ~30 s, only for a model saved before version 1.1.0
python -m product_discontinuation.final_validation  # ~8 min, reports/results/final_*_h13.*; trains nothing it saves
python -m streamlit run deployment/app.py
```

Then run notebooks 01-04 in order (01-02 do not depend on training; 03-04 read training outputs).

Quick development run on a product sample (outputs go to a separate folder):

```bash
python -m product_discontinuation.train --sample-frac 0.1 --n-iter 2 --output-root /tmp/pd_dev
```

#### Calibration and risk bands (model version 1.1.0)

The fitted pipeline is unchanged from version 1.0.0; there was no retraining and no change to ROC-AUC, PR-AUC or the
set of flagged products. Raw model probabilities were too low on later editions (edition 93: mean 0.225, observed
0.364), so displayed probabilities are Platt-calibrated.

| Item | Implementation |
|---|---|
| Calibrator | `log-odds(calibrated) = 0.901 * log-odds(raw) + 1.018`, fitted on out-of-fold predictions of editions 90-92 |
| Why Platt | Better or equal Brier than isotonic in rolling-origin checks on editions 91-92; preserves the ranking; rescales SHAP exactly |
| High band | Calibrated probability >= 0.283, the existing max-F1 threshold (raw 0.103) mapped through the calibrator |
| Medium band | Calibrated probability >= 0.144 |
| Low band | Below the floor that leaves at most 5% of discontinued development products in this band |
| Evidence | `reports/results/calibration_h13.json`, `calibration_rolling_origin_h13.csv`, `risk_bands_h13.csv`, `reliability_test_h13.csv` |

Evaluation tables written by training before calibration (`test_metrics_h13.csv`, `threshold_table_*`) stay on the raw
scale so the model comparison remains reproducible. Edition 93's 0.952 ROC-AUC is helped by ten departments that were
discontinued in full; excluding them it is 0.928 (PR-AUC 0.812), and cross-validated ROC-AUC is 0.846 (0.79-0.91 per edition).
The model relies heavily on department membership: without `HierarchyLevel2` edition 93 ROC-AUC is 0.800, and for departments
never seen in training it is 0.57-0.77 across editions. See `final_generalisation_h13.csv` and `final_diagnostic_refits_h13.csv`.

#### Product Health Check app and explainability

`python -m streamlit run deployment/app.py` opens the **Retalix Product Health Check**. Choose a catalogue edition
and product and press *Check product health* to see the predicted outcome, probability and risk band, a plain-English
summary, the factors raising and lowering the estimate, and suggested review steps. A collapsed technical section
shows the SHAP waterfall plot, top contributors and interpretation notes. Predictions come from the shared
`predict_weekly` path; explanations are a separate layer and never alter a probability, threshold or risk band.
The product list is ordered by product number and can be filtered by risk band, and a what-if section re-scores edited
figures through the same feature code as training, with warnings for missing or unusual inputs.

Prepare the explanations once after training (a training run also writes the background):

```bash
python -m product_discontinuation.shap_analysis    # ~10 min; trains nothing
```

##### SHAP design

| Item | Implementation |
|---|---|
| Explainer | `shap.PermutationExplainer` on the complete fitted pipeline, 1,000 maximum evaluations, seed 42 |
| Why | Takes an explicit background, explains the exact pipeline, and needs no mapping of one-hot columns back to inputs |
| Explained output | Calibrated log-odds of the positive class `DiscontinuedTF = 1`, so values add up to the displayed probability |
| Inputs | The model's 20 original feature columns; categorical values are reversibly encoded only for SHAP's masker |
| Background | 200 rows of development editions 89-92, never edition 93 or 94, in `models/trained/shap_background_h13.parquet` |
| Sampling | Systematic sample of shuffled rows ordered by edition and outcome (seed 42), so strata are proportional |
| Local accuracy | Contributions must reproduce the model's probability on every call, otherwise an error is raised |
| Caching | Streamlit caches the explainer and each product's explanation; a first explanation takes about 1 s |

TreeExplainer loads this model but was not selected. Its path-dependent mode is exact but has no explicit background
and is kept as a cross-check; its interventional mode fails the additivity check for this model in shap 0.49.1 (the
root cause inside SHAP was not identified). Results are in `reports/results/shap_validation_h13.json`.

Limitations: permutation SHAP is a seeded Monte Carlo estimate, and independent masking can create unrealistic
combinations of correlated inputs (for example `forecast_to_actual` is `log_forecast - log_actuals`). Values depend
on the background, describe model behaviour rather than causes, and contributions below 0.05 log-odds are not
described to users. `predict.explain_prediction` is a separate one-feature-at-a-time sensitivity check, not SHAP.

</details>
