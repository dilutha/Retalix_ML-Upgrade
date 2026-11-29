# Retalix Intelligence — Product Discontinuation Decision Support

Retalix Intelligence helps range planners decide which catalogue products to discontinue at the next range refresh.
It is a full-stack platform built around a validated machine-learning model (model 1.1.0, coursework for
7DATA001W Machine Learning in Practice). The model, its features, calibration, risk bands, SHAP explanations and
what-if scenarios come from the original Python package in `src/product_discontinuation`; the platform adds a
database, a secured API, a web application, MLOps and deployment tooling around it without reimplementing the model.

| Layer | Technology |
|---|---|
| Web | Next.js 15 (App Router), TypeScript, Tailwind, shadcn/ui, TanStack Query, React Hook Form + Zod, Recharts |
| API | FastAPI, Pydantic v2, SQLAlchemy 2, psycopg 3 — ML inference in-process via `retalix_ml` |
| Data | Supabase PostgreSQL (migrations, Row Level Security), Supabase Auth (JWT), Supabase Storage |
| MLOps | MLflow 3.5.1 tracking + registry, promotion gates, monitoring with drift and labelled backtests |
| DevOps | Docker, docker compose, GitHub Actions (CI + OIDC deploy), Terraform for AWS (ECR, ECS Fargate, ALB, RDS, S3, Secrets Manager, CloudWatch) |

**Status:** runs locally end to end and is covered by automated tests (see below). The AWS infrastructure and the
deploy workflow are written and validated but **not deployed**.

## Pages

| Page | Who | What |
|---|---|---|
| Executive Dashboard | all | Risk mix, probability distribution, edition trend, departments, suppliers, model health |
| Catalogue Explorer | all | Search and filter every product-edition |
| Product Risk Explorer | all | Current predictions, highest risk first |
| Product Intelligence | all (what-if: analyst, planner, admin) | Sales vs forecast, prediction, SHAP factors, plain-English summary, server-side what-if |
| Planner Review Centre | read: all · act: planner, admin | Review queue, assignment, decisions, overrides with mandatory reasons, history |
| Model Intelligence | all (metrics: analyst, planner, admin) | Registered versions, verified metrics, CV folds, calibration, departments |
| MLOps Monitoring | analyst, planner, admin | Live drift for unlabelled editions, labelled backtests, alerts |
| Administration | admin | Users, roles, activation, audit trail |

Edition 94 is the live, **unlabelled** edition: the platform shows its predictions and drift but never an accuracy.

## Quick start (local)

Requirements: Python 3.10 (`.venv`), Node 22+, Docker, Supabase CLI, and the raw CSVs in
`data/raw/product_discontinuation/` for ingestion.

```bash
make install       # Python + web dependencies
make supabase      # local Supabase + migrations (resets the local database)
make data          # ingest → register model 1.1.0 → batch score editions 93/94 → monitoring
make seed-users    # admin|planner|analyst|viewer@retalix.local, password RetalixDemo-<role>-2026 (local only)
make up            # api :8000, web :3000, mlflow :5001 in Docker   (or: make api + make web)
```

Open http://localhost:3000 and sign in with a demo account.

## Tests

```bash
make lint typecheck   # ruff, eslint, mypy, tsc
make test             # original model tests, platform ML tests, API integration (throwaway Postgres), web unit
make e2e              # Playwright against the running stack
make tf-validate      # Terraform fmt + validate (no AWS access)
```

Last recorded results: original 122 passed · platform ML 52 passed · API integration 96 passed · web unit 23 passed ·
E2E 13 passed (also against the containerised stack). Details in `docs/TESTING_GUIDE.md`.

## Documentation

| Document | Contents |
|---|---|
| `docs/ARCHITECTURE.md` | Components, request flow, where ML runs, architecture decisions |
| `docs/DATABASE_DESIGN.md` | Tables, ER diagram, integrity rules, RLS matrix |
| `docs/API_DOCUMENTATION.md` | Conventions, roles, every endpoint |
| `docs/SECURITY.md` | JWT verification, API roles + RLS, secrets, hardening, limitations |
| `docs/MLOPS_ARCHITECTURE.md` | Tracking, pipeline, registry, serving, monitoring |
| `docs/MODEL_LIFECYCLE.md` | Promotion gates, verified runs, promote/rollback |
| `docs/LOCAL_DEVELOPMENT.md` | Setup, commands, environment variables, troubleshooting |
| `docs/TESTING_GUIDE.md` | Suites, what they prove, recorded results |
| `docs/DEPLOYMENT_GUIDE.md` | AWS architecture, manual setup, release flow, cost estimate |
| `docs/MLOPS_LEARNING_GUIDE.md` | MLOps explained through this project |
| `docs/ARCHITECTURE_AUDIT.md` | Pre-platform audit and metric verification |
| `docs/IMPLEMENTATION_CHECKLIST.md`, `docs/COMPLETION_REPORT.md` | Status of every item and the final report |

## Repository layout

```
src/product_discontinuation/   validated ML package (unchanged by the platform)
deployment/app.py              original Streamlit prototype (kept)
services/ml/retalix_ml/        inference service, MLflow tracking/registry, gates, monitoring, pipeline
services/api/retalix_api/      FastAPI app and backend jobs
supabase/                      migrations (schema, RLS, triggers, storage) and the test auth shim
web/                           Next.js application with unit and E2E tests
infra/                         MLflow image, Terraform for AWS
.github/workflows/             CI and deployment
```

---

# Original ML pipeline (Intelligent Product Discontinuation Prediction)

Coursework project for 7DATA001W Machine Learning in Practice. The system predicts, for every product listed in a catalogue edition, whether it will be discontinued at the next range refresh (`DiscontinuedTF`).

## Prediction design

| Decision | Choice | Reason |
|---|---|---|
| Prediction unit | Product within a catalogue edition | Target is constant within each (CatEdition, ProductKey); one decision per product per refresh |
| Prediction point | `WeeksOut = -13` (primary), also 24, 6, 1 | Live edition 94 was extracted at week -13; leaves time to act |
| Information used | Weekly rows with `WeeksOut <= -h`, outcomes of earlier editions, product metadata | Point-in-time correctness |
| Excluded | `Status` (planner listing decision), identifiers, future rows, edition-wide observation counts | Leakage / circularity |
| Edition 94 | Unlabelled live edition (100% "True", ends at week -13) | Outcome not yet known |
| Edition 88 | History only, not a training row | No observable prior-edition history |
| Validation | Expanding-window CV over editions 90-92, test on edition 93 | Chronological, no product-edition shared between train and test |

## Project structure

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

## Setup

```bash
conda activate ml_env                         # Python 3.10 environment
python -m venv --system-site-packages .venv   # already created in this repo
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

In VS Code select `.venv/bin/python` as the interpreter / notebook kernel.

## Run order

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

## Calibration and risk bands (model version 1.1.0)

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

## Product Health Check app and explainability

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

### SHAP design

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
