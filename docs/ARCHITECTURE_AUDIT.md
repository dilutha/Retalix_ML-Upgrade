# Architecture Audit: Retalix Product Discontinuation ML (pre-platform baseline)

Audit date: 2026-11-28. Baseline commit: `41d2710`. Working tree was clean at the start of the audit.

This document records what existed **before** the Retalix Intelligence platform work, which parts are reused
unchanged, the technical risks found, and how the new services are integrated around the existing code.

## 1. Verified baseline

| Check | Result |
|---|---|
| Existing test suite | `pytest`: **122 passed** in 88 s (Python 3.10.15, `.venv`) |
| Python stack | scikit-learn 1.7.2, shap 0.49.1, pandas 2.3.3, numpy 1.26.4, pyarrow 21.0.0, scipy 1.15.2 |
| Raw data | `data/raw/product_discontinuation/` present locally (git-ignored): `CatalogueDiscontinuation.csv` (173 MB), `ProductDetails.csv` (77,372 products), `DataDictionary.xlsx` |
| Processed app data | `data/processed/app_weekly.parquet` (952,673 weekly rows, editions 93 and 94), `edition_history.parquet` (178,905 product-editions, editions 88-94) |
| Model artefacts | `models/trained/discontinuation_model_h13.joblib`, `models/trained/shap_background_h13.parquet` + JSON metadata |

### Reported results, verified against the artefacts

All values were read from `models/metadata/discontinuation_model_h13.json`, `reports/results/calibration_h13.json`,
`reports/results/final_validation_h13.json` and `reports/results/shap_validation_h13.json`.

| Claim | Artefact value | Source key |
|---|---|---|
| Edition 93 ROC-AUC 0.952 | 0.95182 | `test_metrics.roc_auc` |
| Edition 93 PR-AUC 0.915 | 0.91466 | `test_metrics.pr_auc` |
| Chronological CV mean ROC-AUC 0.846 | 0.84590 | `cv_summary[hist_gradient_boosting].cv_roc_auc` |
| Chronological CV mean PR-AUC 0.699 | 0.69880 | `cv_summary[...].cv_pr_auc` |
| Calibrated Brier 0.0884 | 0.08842 | `calibration.test_calibrated.brier` |
| Calibrated log loss 0.307 | 0.30675 | `calibration.test_calibrated.log_loss` |
| TreeSHAP cross-check Spearman 0.994 | 0.99398 | `tree_path_dependent_cross_check.spearman_global_mean_abs` |
| Edition 94 unlabelled | Confirmed: `config.CENSORED_EDITIONS = (94,)`; every row `DiscontinuedTF=True`, last week -13 | `config.py`, `data_validation.json` |
| Department dependence | Without `HierarchyLevel2`, edition 93 ROC-AUC 0.800; unseen departments 0.57-0.77 | README, `final_diagnostic_refits_h13.csv` |

Additional facts that the platform must surface honestly:

* Edition 93 contains 10 departments (21.8% of rows) discontinued in full. Excluding them ROC-AUC is 0.928 and
  PR-AUC 0.812. CV per edition ranges 0.79-0.91 ROC-AUC.
* Calibrated ECE (10 quantile bins) on edition 93: 0.093 (raw: 0.144).
* Model version **1.1.0** = pipeline trained 2026-11-06 (version 1.0.0) plus Platt calibration added 2026-11-08
  without refitting. Calibrator: `logit(p_cal) = 0.9011 * logit(p_raw) + 1.0177`.
* Decision threshold (High band) 0.2825 calibrated (0.1031 raw); Medium floor 0.1439.
* Live edition 94: 28,101 products scored; 41.1% High, 20.5% Medium, 38.3% Low; prediction PSI vs edition 93 = 0.149;
  6 features with PSI >= 0.25 (`SpringSummer`, `HierarchyLevel2`, `prior_editions`, `HierarchyLevel1`, `Supplier`,
  `actuals_trend`). The `SpringSummer` PSI is expected: the training reference mixes seasons while a single edition
  is one season. This must be explained, not presented as an alarm by itself.

## 2. Existing package structure

```
src/product_discontinuation/
  config.py            paths, constants, horizons, chronological split, MODEL_VERSION = "1.1.0"
  data.py              CSV loading, schema/integrity validation, product join, labelled/censored split
  features.py          point-in-time feature engineering (single implementation)
  modelling.py         ColumnTransformer + LR / RF / HGB, expanding-window CV, search, out-of-fold predictions
  evaluation.py        metrics, max-F1 threshold, plots
  calibration.py       Platt calibration, rolling-origin comparison, risk bands, ECE
  persistence.py       joblib bundle + JSON metadata, bundle validation
  predict.py           inference entry point, risk bands, what-if scenarios (apply_scenario)
  explain.py           LocalExplainer (shap.PermutationExplainer on the full pipeline), TreeSHAP cross-check
  narrative.py         plain-English factor sentences, summaries, recommendations
  monitoring.py        scoring-input validation, PSI drift, prediction log, outcome evaluation
  train.py             training CLI (tuning, selection, evaluation, ablation, horizon study, persistence)
  monitor.py           batch scoring + monitoring CLI
  recalibrate.py       adds calibration to a pre-1.1.0 bundle
  shap_analysis.py     SHAP background + evidence
  final_validation.py  pre-submission evidence (provenance, generalisation, wording audit)
deployment/app.py      Streamlit "Retalix Product Health Check"
tests/                 122 pytest tests (synthetic data + a real-data integrity check)
```

## 3. Component inventory and reuse decision

| # | Component | Implementation | Reuse in the platform |
|---|---|---|---|
| 1 | Package | `product_discontinuation` installed editable from `src/` | Imported unchanged by the ML service; not moved |
| 2 | Training pipeline | `train.main` -> `train_primary`: validate -> features -> tune 3 models with edition CV -> select by CV PR-AUC -> OOF max-F1 threshold -> test on 93 -> `attach_calibration` -> save bundle + SHAP background | Wrapped by the MLOps pipeline (`retalix_ml.mlops.pipeline`), which calls these functions and adds MLflow logging, gates and registration |
| 3 | Trained model + calibration | Single joblib bundle: `pipeline`, `calibrator {a,b}`, `threshold`, `risk_medium_floor`, `input_profile`, `drift_reference`, `reference_probabilities`, `reference_values`, `feature_columns` | Served as-is. Registered in MLflow as the production reference (version 1.1.0) without retraining |
| 4 | Metadata / version | `models/metadata/discontinuation_model_h13.json`, `config.MODEL_VERSION` | Imported into `model_versions` / `model_evaluations` tables and MLflow |
| 5 | Feature engineering | `features.build_features(weekly, horizon, history)` | The only feature implementation. API, batch scoring, what-if and training call it. No TypeScript copy |
| 6 | SHAP | `explain.LocalExplainer.explain(row)` with additivity check (1e-6) | Called by the explanation endpoint; results cached in `prediction_explanations` |
| 7 | Risk rules | `predict.risk_category(p, threshold, medium_floor)`; thresholds live in the bundle | Read from the loaded bundle only |
| 8 | What-if | `predict.apply_scenario(...)` then `predict_weekly` | Called by `POST /api/v1/what-if` |
| 9 | Monitoring | `monitoring.feature_drift_report`, `prediction_drift`, `prediction_summary`, `evaluate_against_outcomes` | Called by the monitoring job, which persists results to the database and MLflow |
| 10 | Streamlit app | `deployment/app.py` | Kept, untouched, until the new frontend passes parity tests |
| 11 | Tests | 122 tests | Kept and run in CI unchanged |
| 12 | Config / deps | `pyproject.toml`, `requirements.txt` | Kept. New services add their own dependency files |
| 13 | Input format | Weekly rows keyed by (CatEdition, ProductKey, WeeksOut) + product details | Ingestion job reads the same CSVs through `data.load_dataset` validation |
| 14 | Reports | `reports/results/*.json|csv`, `reports/figures/*.png` | Logged to MLflow as artefacts of the baseline run; imported into evaluation tables |

## 4. Technical risks found

| Risk | Detail | Mitigation in the platform |
|---|---|---|
| Pickle/version coupling | The bundle is a joblib pickle tied to scikit-learn 1.7.2 (`load_bundle` only warns on mismatch) | Pin `scikit-learn==1.7.2` in every image; the serving loader **refuses** a mismatched version; CI model-loading test |
| SHAP cost and global state | ~1.2 s per explanation; `_SHAP_LOCK` serialises calls | Explanations computed on request and cached in `prediction_explanations`; single worker per container documented; batch pre-computation optional |
| Large raw data | 173 MB CSV, ~6M weekly rows | Raw files stay in object storage (Supabase Storage bucket); PostgreSQL holds one row per product-edition with compact weekly arrays |
| Edition 94 labels | All rows labelled True; outcome unknown | `discontinued` stored as NULL for censored editions; database CHECK + training guard + monitoring never computes metrics without real labels |
| Status leakage | `Status` is a planner decision | Not a model feature (only used in a leakage benchmark). Ingestion stores `latest_status` for display only and the platform never feeds it to the model |
| Department dependence | Unseen departments degrade to 0.57-0.77 ROC-AUC | Promotion gate checks per-department performance; UI shows a caveat; monitoring flags unseen departments |
| `SpringSummer` drift artefact | Single-season edition vs mixed-season reference gives PSI 4.8 | Monitoring classifies known structural features separately and documents the reason |
| In-sample predictions | Scoring editions 89-92 with the final model would be in-sample | Batch scoring is limited to edition 93 (held-out back-test) and 94 (live), as in the Streamlit app |
| Committed archive | `Product_Discontinuation_ML_FINAL.zip` (4.4 MB) is tracked | Left in place (not deleted); excluded from Docker build contexts |
| Stale venv shebangs | `.venv/bin/pip` points to an old project path | Use `python -m pip`; documented in LOCAL_DEVELOPMENT |
| `.conda/` folder | A local conda env lives inside the repo (untracked) | Excluded from Docker contexts and git |

## 5. Integration plan (what was built around the existing code)

```mermaid
flowchart LR
  subgraph Existing["Existing ML package (unchanged)"]
    F[features.build_features]
    P[predict.predict_weekly / apply_scenario]
    E[explain.LocalExplainer]
    M[monitoring.*]
    T[train.train_primary]
  end
  subgraph ML["services/ml (retalix_ml)"]
    INF[inference.InferenceService]
    JOBS[jobs: ingest, batch_score, monitor]
    PIPE[mlops.pipeline + registry + gates]
  end
  API[services/api FastAPI] --> INF
  INF --> P & E
  P --> F
  JOBS --> INF & M
  PIPE --> T
  PIPE --> MLF[(MLflow)]
  API --> DB[(Supabase Postgres)]
  JOBS --> DB
  WEB[web Next.js] --> API
  WEB --> AUTH[Supabase Auth]
```

Principles applied:

1. `src/product_discontinuation` is not modified. New code imports it.
2. Exactly one place computes features, probabilities, calibration, bands, SHAP and what-if: the Python package.
3. The FastAPI process hosts the inference service in-process (no extra network hop or microservice). The same
   image also runs the batch/MLOps jobs as one-off containers.
4. Historical artefacts (models, reports, experiments, prediction log) are kept in place.
