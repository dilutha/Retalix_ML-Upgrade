# MLOps Architecture

The MLOps layer (`services/ml/retalix_ml/mlops`) wraps the validated training and evaluation code; it does not
replace it. Its jobs are: make every model run reproducible and traceable, decide (with stated rules) whether a new
model may replace production, keep serving consistent with training, and monitor the live model honestly.

```mermaid
flowchart LR
  RAW[(raw CSVs<br/>sha256)] --> PIPE
  subgraph PIPE["pipeline.py (9 stages)"]
    direction TB
    S1[1 load + validate] --> S2[2 features + leakage assertions] --> S3[3 chronological CV + search]
    S3 --> S4[4 fit final + calibrate] --> S5[5 evaluate hold-out ed. 93]
    S5 --> S6[6 operational checks<br/>load · parity · SHAP · latency] --> S7[7 summary.json]
    S7 --> S8[8 promotion gates] --> S9[9 register candidate]
  end
  PIPE -->|params, metrics, tags, artefacts| MLF[(MLflow tracking)]
  S9 --> REG[(MLflow registry<br/>retalix-discontinuation-h13)]
  REG -->|human approval| PROMO[registry.promote → alias production]
  PROMO --> SYNC[jobs.registry sync-mlflow → model_versions]
  SYNC --> API[API serves model]
  API --> BATCH[jobs.batch_score → product_predictions]
  BATCH --> MON[jobs.monitor → model_monitoring_runs + drift_metrics]
  MON -->|alerts| NOTIF[notifications]
  MON -.->|evidence for a human| PIPE
```

## 1. Experiment tracking

| Item | Implementation |
|---|---|
| Server | Self-hosted MLflow 3.5.1 (`infra/docker/mlflow.Dockerfile`); metadata in its own PostgreSQL database, never the application database |
| Artefacts | Proxied by the server (`--serve-artifacts`): Docker volume locally, S3 in AWS. Clients never hold storage credentials |
| Experiments | `retalix-discontinuation-training` (pipeline + baseline import), `retalix-monitoring` (monitoring runs) |
| Params | Model family, search space, best params, horizon, sample fraction, seeds |
| Metrics | Hold-out ROC-AUC/PR-AUC/precision/recall/F1, CV means and per fold, calibrated Brier/log loss/ECE, latency p95, parity max diff, SHAP additivity error |
| Lineage tags | `git_commit`, `feature_version`, `dataset.<name>.sha256`, `threshold_policy`, `env.<package>` versions |
| Artefacts | `model_dir/models/*.joblib|parquet`, `model_dir/metadata/*.json` (pyfunc), `evaluation/summary.json`, `gates/gate_report.json` |

## 2. Reproducible pipeline (`retalix_ml.mlops.pipeline`)

The pipeline calls the original functions in order: `train.modelling_sets` → `features.build_features` →
`modelling` CV/search → `train.train_primary` → `calibration` → `train.validate_and_report`. Additions:

* **Leakage assertions** (`assert_no_leakage`): no history row after the prediction point, development editions
  strictly before the test edition, no product-edition in both sets, status features excluded, censored edition 94
  never in training or test.
* **Isolated outputs**: each run writes to its own directory; repository `models/` and `reports/` are never
  overwritten, so the validated artefacts stay intact.
* **Operational checks** (`summary.operational_checks`): the saved bundle reloads, sklearn version matches the
  runtime, `InferenceService` reproduces the training probabilities (parity), SHAP additivity holds on sample rows,
  single-product latency p95.

Commands (an MLflow server must be running, e.g. `make up` exposes one on :5001):

```bash
MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python -m retalix_ml.mlops.bootstrap     # import model 1.1.0 as v1 + production
MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python -m retalix_ml.mlops.pipeline --sample-frac 0.1 --n-iter 2  # dev run
MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python -m retalix_ml.mlops.pipeline      # full run (~17 min measured)
```

## 3. Registry

Registered model `retalix-discontinuation-h13`. Each version is a pyfunc (`RetalixDiscontinuationModel`) whose
artefact directory has exactly the layout the API serves from, so `mlflow.pyfunc.load_model()` and
`InferenceService` load the same files.

| Alias | Meaning |
|---|---|
| `production` | The model the platform serves and batch-scores with |
| `previous-production` | Set automatically on promotion; target of `rollback` |
| `candidate` | Latest version that passed its gates (`eligible`) and awaits a decision |

Version tags: `model_version`, `feature_version`, `validation_status`, `gate_decision`, `gates_passed`,
`approved_by`. The database table `model_versions` mirrors the registry (`jobs.registry sync-mlflow`) so the UI can
show models under RLS without MLflow credentials.

## 4. Serving

* Default: the model in the image (`MODEL_SOURCE=local`), which is the parity-tested 1.1.0 artefact.
* Registry: `MODEL_SOURCE=mlflow`, `MODEL_URI=models:/retalix-discontinuation-h13@production`. The API downloads
  the version into `MODEL_CACHE_DIR`, checks its `feature_version` against the running feature code, and refuses
  to start on a mismatch (`ModelProvider.load`).
* `/api/v1/models/current` reports what the instance actually serves (version, feature version, thresholds).

## 5. Monitoring (`retalix_ml.mlops.monitoring`, `jobs.monitor`)

| Run type | Edition | What is computed | What is never computed |
|---|---|---|---|
| `live` | Unlabelled (94) | Input validation notes, feature PSI vs training reference, prediction PSI vs the held-out reference edition, risk-band mix, unseen-department share | Accuracy, AUC, calibration (no labels exist) |
| `backtest` | Labelled (93) | Everything above plus ROC-AUC, PR-AUC, precision/recall/F1 at the threshold, calibration (Brier, ECE, reliability), per-department performance | – |

Alert categories: `data_drift`, `prediction_drift`, `performance_degradation`, `calibration_deterioration`,
`concept_drift`. Thresholds and their reasons (`Thresholds` dataclass):

| Threshold | Value | Reason |
|---|---|---|
| PSI moderate / significant | 0.10 / 0.25 | Common convention for PSI |
| Unseen-department share | 5% | Model is department-dependent: 0.57-0.77 AUC on unseen departments |
| ROC-AUC drop warning / critical | 0.05 / 0.10 | CV fold spread is about ±0.05 (0.79-0.91) |
| PR-AUC drop warning | 0.10 | PR-AUC std across CV folds ≈ 0.10 |
| ECE warning | 0.10 | Validated calibrated ECE is 0.093 |

Structural features (`SpringSummer`) are flagged and explained instead of alerting: the training reference mixes
both seasons while one edition is a single season, so its PSI is large by construction.

**Verified locally** (stored in `model_monitoring_runs`):

| Edition | Run | Labels | Alert level | Prediction PSI | Alerts |
|---|---|---|---|---|---|
| 94 | live | no | warning | 0.1493 | data_drift (5 features ≥ 0.25: HierarchyLevel2, prior_editions, HierarchyLevel1, Supplier, actuals_trend), prediction_drift (moderate) |
| 93 | backtest | yes | warning | – (reference) | data_drift (4 features). Performance: ROC-AUC 0.9518, PR-AUC 0.9147, recall 0.949, precision 0.747 at threshold 0.2825 |

These reproduce the figures produced before the platform (`reports/results/drift_report_live.csv`, edition 94
prediction PSI 0.149).

Drift does **not** trigger retraining. A monitoring alert creates notifications for analysts and administrators;
deciding whether to retrain is a human decision, made with the backtest evidence, once new labelled editions exist.

## 6. What runs where

| Concern | Local | AWS (Terraform) |
|---|---|---|
| Tracking server | `docker compose` service `mlflow` (:5001) | ECS service `mlflow`, private (Cloud Map DNS), not routed by the ALB |
| Metadata DB | `mlflow-db` container | RDS PostgreSQL (password generated by RDS, stored in Secrets Manager) |
| Artefacts | Docker volume `mlflow-artifacts` | S3 bucket (versioned, encrypted, TLS-only, no delete permission for the server) |
| Training | Developer machine (`make train`) | Not automated: run as a one-off ECS task or on a workstation; documented, not scheduled |
| Monitoring | `make monitor` | Optional EventBridge Scheduler → ECS task (`enable_scheduled_monitoring`) |
