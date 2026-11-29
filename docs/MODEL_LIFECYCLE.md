# Model Lifecycle

```mermaid
stateDiagram-v2
  [*] --> trained: pipeline run
  trained --> rejected: a hard gate or non-inferiority gate failed
  trained --> no_improvement: all gates passed, no material gain
  trained --> candidate: all gates passed + material gain (eligible)
  candidate --> approved: named human approves (registry promote --approved-by)
  approved --> production: alias moved, previous kept as previous-production
  production --> archived: replaced by a newer production model
  archived --> production: rollback (alias moved back)
  rejected --> [*]
  no_improvement --> [*]
```

Nothing in this lifecycle is automatic after the gate report: no model is promoted because a metric is higher, and
no model is retrained because drift was detected.

## 1. Promotion gates (`retalix_ml.mlops.gates`)

### Hard gates (any failure → `rejected`)

| Gate | Category | Rule |
|---|---|---|
| `no_censored_training_editions` | data quality | Training editions do not include censored edition 94 |
| `validation_found_no_unexpected_incomplete_editions` | data quality | Only known censored editions are incomplete |
| `trained_on_full_dataset` | data quality | `sample_frac == 1.0` — development runs can never be promoted |
| `status_features_excluded` | leakage | No planner status features among model inputs |
| `test_edition_after_training_editions` | chronology | Test edition > every training edition |
| `model_loads_for_serving` | operational | The saved bundle reloads |
| `sklearn_version_matches_runtime` | operational | Same scikit-learn as the serving image |
| `prediction_parity` | operational | Served probabilities equal training-time probabilities (≤ 1e-9) |
| `shap_additivity` | operational | SHAP contributions reproduce the probability (≤ 1e-6) |
| `latency_p95_ms` | operational | Single-product scoring p95 ≤ 1000 ms |
| `calibrated_brier_beats_base_rate` | calibration | Calibrated Brier < Brier of predicting the base rate |
| `calibrated_ece` | calibration | ECE ≤ 0.10 (validated: 0.093) |

### Non-inferiority vs production (any failure → `rejected`)

| Gate | Tolerance | Reason |
|---|---|---|
| CV PR-AUC (primary metric) | −0.01 | Fold-to-fold std is 0.10; 0.01 guards against real regressions |
| CV ROC-AUC | −0.01 | Same reasoning |
| Worst CV fold PR-AUC | −0.02 | The weakest edition must not get materially weaker |
| Hold-out (ed. 93) PR-AUC | −0.02 | One edition, partly driven by whole-department exits |
| Calibrated Brier | +0.005 | ≈ 6% relative to 0.088 |
| Worst department ROC-AUC (≥ 200 rows) | −0.05 | Department AUCs are noisy |

### Decision

* `rejected` — any gate failed.
* `eligible` — all gates passed **and** CV PR-AUC improves by ≥ 0.005 **or** calibrated Brier improves by ≥ 0.005
  (or there is no production model to compare with).
* `no_improvement` — all gates passed, gains below those margins; production is kept.

ROC-AUC is deliberately not the decision metric: with a 30-37% positive rate and a review budget, PR-AUC and
calibration matter more, and edition 93's ROC-AUC (0.952) is inflated by whole-department exits.

## 2. Verified runs (local MLflow, this repository)

| Registry version | Model version | Data | Gate decision | Key evidence |
|---|---|---|---|---|
| 1 | 1.1.0 | Full | baseline, `production` | Imported by `bootstrap`; CV PR-AUC 0.6988, CV ROC-AUC 0.8459, test PR-AUC 0.9147, Brier 0.0884, ECE 0.0931, latency p95 18 ms. Approved by "baseline (pre-platform academic validation)" |
| 2 | 20261127201958-dev | 10% sample, 2 search iterations | **rejected** | Failed 7 gates: `trained_on_full_dataset` (0.1), CV PR-AUC 0.668 < 0.689, CV ROC-AUC 0.826 < 0.836, worst fold PR-AUC 0.576 < 0.603, test PR-AUC 0.857 < 0.895, Brier 0.114 > 0.093, worst department AUC 0.744 < 0.787 |
| 3 | 20261127202429-cand | Full retrain (≈ 17 min) | **no_improvement** | All gates passed; identical metrics to 1.1.0 (CV PR-AUC gain 0.0, Brier gain 0.0), parity diff 0.0, SHAP additivity error 9.6e-16. Production stayed on version 1 |

Run 3 is evidence that the pipeline reproduces the validated model deterministically from the same data.

## 3. Operating the lifecycle

```bash
# 1. Train a candidate (logs to MLflow, registers a version with its gate report)
make train                          # MLFLOW_TRACKING_URI defaults to http://127.0.0.1:5001

# 2. Review the gate report in MLflow (artefact gates/gate_report.json) and the evaluation summary.

# 3. Promote an eligible version (requires a named approver; refuses rejected / no_improvement versions)
python -m retalix_api.jobs.registry promote <version> --approved-by "<name or e-mail>"

# 4. Re-score with the new production model and run monitoring
make score monitor

# Roll back to previous-production if needed (reason is recorded)
python -m retalix_api.jobs.registry rollback --reason "<why>"
```

`promote` and `rollback` move the MLflow aliases and update `model_versions` in one job; the database keeps a single
production row (partial unique index) and every stage change is written to `audit_logs`.

## 4. When to retrain

Retraining is worth considering when **labelled** evidence shows degradation, for example a backtest on a newly
labelled edition with ROC-AUC down ≥ 0.05 or ECE > 0.10, or a sustained unseen-department share above 5%. Drift on
unlabelled data alone (as on edition 94) is a reason to watch, not to retrain: edition 94's outcomes are not yet known.
When edition 94 is finalised, load it with `make ingest` (its `label_status` changes to `final`), run a backtest with
`make monitor`, and decide.
