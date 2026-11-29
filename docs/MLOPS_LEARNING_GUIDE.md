# MLOps Learning Guide — explained through Retalix Intelligence

This guide explains the main MLOps ideas using things that actually happened in this repository. Every number
quoted here was produced by running the code (see `TESTING_GUIDE.md` and `MODEL_LIFECYCLE.md`). It is written for
someone who knows how to train a model in a notebook and wants to understand what changes when the model has to
serve real users for years.

## 1. The core problem: a model is not a file, it is a promise

A trained model in a notebook makes an implicit promise: *"given inputs like the ones I was validated on, my outputs
are as good as my test metrics say."* MLOps is the work of keeping that promise true after the notebook is closed:

| The promise breaks when… | What protects it here |
|---|---|
| Serving computes features differently from training | One feature implementation + parity tests |
| A different model is served than the one validated | Registry, versions, feature-version hash, `/models/current` |
| Someone "improves" the model with a worse one | Promotion gates + human approval |
| The world changes | Monitoring: drift on live data, performance on labelled data |
| Nobody can say how a prediction was made | Lineage tags, stored predictions, SHAP explanations, audit logs |

## 2. Training-serving skew, and why parity is a test

**Skew** is when the model sees different features in production than in training. It is the most common silent
failure: the API returns numbers, nothing crashes, and the numbers are wrong.

The classic cause is rewriting feature engineering for the serving stack (for example in TypeScript for a web app).
This project forbids that: the web app computes nothing; the API calls `product_discontinuation.features.build_features`
— the same function training used.

"Same function" is still a belief until it is tested. `test_inference_parity.py` scores all 54,884 products of
editions 93 and 94 through the new `InferenceService` and compares them with:

1. the original `predict_weekly` path, and
2. the prediction log written by model 1.1.0 **before this platform existed**.

The maximum allowed difference is 1e-9, and the risk band must match for every product. Comparing against an artefact
produced earlier, by different code, is what makes this a real test rather than a function compared with itself.

> **Lesson:** decide a numerical tolerance, compare against an independent reference, and run it in CI.

## 3. Versioning: three things, not one

A prediction depends on (a) the code, (b) the data, (c) the model weights. MLflow records all three for each run:

* `git_commit` — the code.
* `dataset.<name>.sha256` — the exact input files.
* the model artefact itself, plus `feature_version`.

`feature_version` (`fs-h13-ea46c95eecdb`) deserves attention. It is a hash of the feature column list, the horizon and
the **source code** of `features.py`. If anyone edits the feature code, the hash changes, and the API refuses to load
a model registered with the old hash. That turns a subtle skew bug into a loud startup error.

> **Lesson:** version the *contract* between model and serving code, not just the model file.

## 4. Experiment tracking: memory for the team

Without tracking, "which settings gave 0.699 PR-AUC?" is answered from someone's memory. With MLflow, every run
stores parameters, metrics (including per CV fold), tags and artefacts (`evaluation/summary.json`,
`gates/gate_report.json`). The three registered versions in this project can be compared side by side in the MLflow
UI, years later, by someone who never met the author.

Tracking also separates concerns: MLflow has its **own** database and artefact store. The application database holds
only what the product needs (a mirrored `model_versions` row), so users can see model information under RLS without
MLflow credentials.

## 5. Chronological validation and leakage

This data is a time series of catalogue editions. Random cross-validation would let the model learn from the future.
The original project already used expanding-window CV (train on editions before *n*, validate on *n*) and a held-out
edition 93. The MLOps pipeline adds **assertions** that fail the run if:

* any history row comes after the prediction point (week −13),
* a development edition is not strictly before the test edition,
* a product-edition appears in both training and test,
* planner status features (a human decision that reveals the answer) are model inputs,
* the censored edition 94 is used for training or testing.

Edition 94 is the subtle one. Every one of its rows says `DiscontinuedTF = True` only because the outcome is not known
yet — its data ends at week −13. Training on it would teach the model "everything gets discontinued". The database
encodes the same fact: a trigger prevents storing an outcome for a censored edition, and a CHECK prevents storing
accuracy for an unlabelled monitoring run.

> **Lesson:** write your validation assumptions down as code that can fail.

## 6. Promotion gates: deciding, not just measuring

A pipeline that automatically deploys "the model with the highest ROC-AUC" is a liability. ROC-AUC can rise while the
model gets worse where it matters. Here, edition 93's ROC-AUC (0.952) is inflated by ten departments discontinued in
full; cross-validated ROC-AUC is 0.846.

The gates (`gates.py`) work in three layers:

1. **Hard gates** — must all pass: data quality, leakage, chronology, the model loads, scikit-learn versions match,
   parity, SHAP additivity, latency, calibration better than the base rate, ECE ≤ 0.10.
2. **Non-inferiority** — the candidate may not be worse than production beyond a tolerance on CV PR-AUC, CV ROC-AUC,
   the worst CV fold, hold-out PR-AUC, calibrated Brier and the worst department. Each tolerance has a written reason
   (for example, CV PR-AUC varies by ±0.10 between folds, so a 0.01 drop is the guard).
3. **Material improvement** — CV PR-AUC +0.005 or Brier −0.005. Otherwise: `no_improvement`, keep production.

What happened when this ran:

| Version | Run | Decision | Why |
|---|---|---|---|
| 2 | 10% sample, 2 search iterations | `rejected` | 7 failed gates, starting with `trained_on_full_dataset`; every metric worse than production |
| 3 | Full retrain, ≈ 17 minutes | `no_improvement` | All gates passed; metrics identical to 1.1.0 (gain 0.0) |

Version 3 is a good result even though nothing was promoted. It shows the pipeline reproduces the validated model
from the same data, and the gates correctly refused to churn production for no gain.

And even an `eligible` model is not deployed automatically: `registry promote` requires `--approved-by`, records it on
the model version, and writes the stage change to the audit log.

> **Lesson:** a gate report should be able to say "no" and explain why, in terms a reviewer can check.

## 7. Calibration: probabilities people can act on

Planners read "28% risk" as a statement about frequency. Model 1.1.0's raw scores were too low on later editions
(edition 93 mean raw 0.225 vs observed 0.364), so a Platt calibrator was fitted on out-of-fold predictions:
`logit(p) = 0.901·logit(raw) + 1.018`. Calibration does not change the ranking (ROC-AUC unchanged) but makes the
numbers honest (Brier 0.088, ECE 0.093). Calibration is therefore a gate (ECE ≤ 0.10) and is monitored in backtests.

## 8. Monitoring: two different questions

Monitoring answers two questions that need different data:

| Question | Needs labels? | This project |
|---|---|---|
| *Are the inputs or predictions different from what the model was validated on?* (drift) | No | Live run on edition 94: feature PSI, prediction PSI 0.149 (moderate), unseen-department share |
| *Is the model still accurate and calibrated?* (performance) | Yes | Backtest on edition 93: ROC-AUC 0.952, PR-AUC 0.915, ECE |

Mixing these up is a classic mistake: reporting "accuracy" on edition 94 would be fiction, because its labels do not
exist. The platform makes that impossible at the database level.

Drift also needs interpretation. `SpringSummer` shows huge PSI on every single edition because the training reference
mixes both seasons and an edition is one season. That is **structural**, so it is annotated rather than alarmed.
Real signals here are shifts in departments and suppliers — expected for a model known to depend heavily on
department membership (0.57-0.77 AUC on unseen departments), which is why unseen-department share is monitored.

PSI thresholds (0.1 moderate, 0.25 significant) are conventions, not laws; the guide documents them as such.

> **Lesson:** drift tells you where to look; only labelled evidence tells you whether the model got worse.

## 9. Why not retrain automatically on drift?

Because drift on unlabelled data does not tell you whether the model is wrong, and a retrain cannot use edition 94
anyway (its labels do not exist yet). Automatic retraining would mostly produce new models trained on the same data —
exactly what version 3 demonstrated. The sound loop is:

```mermaid
flowchart LR
  D[drift alert] --> H[human looks at evidence]
  L[edition finalised: labels arrive] --> B[backtest]
  B -->|degradation| T[train candidate]
  H -->|justified| T
  T --> G[gates]
  G -->|eligible| A[human approval] --> P[promote]
  G -->|rejected / no_improvement| K[keep production]
```

## 10. Serving architecture choices

* **In-process model, not a model server.** One model, millisecond latency (gate-measured p95 18-28 ms), and what-if
  and SHAP need the same in-memory history. A separate service would add a network hop, auth between services and a
  second deployment for no benefit at this scale. The ML code is still a separate package (`retalix_ml`) so it could
  move later.
* **Batch + on-demand.** Most predictions are batch-scored per edition and stored (fast pages, reproducible
  dashboards). On-demand scoring and what-if reuse the same `InferenceService`, and on-demand results are stored with
  their source.
* **Explanations are cached** per prediction and checked for additivity: SHAP values must add up to the displayed
  probability, or an error is raised instead of showing a misleading explanation.

## 11. Security is part of MLOps

Model outputs feed decisions, so who can write them matters. Users can read predictions but never write them —
only the service identity can, enforced by PostgreSQL RLS, not only by the API. Human overrides of the model are
allowed but must carry a reason, and both the decision and the model's view are kept in an immutable history. That is
what makes the system auditable: for any product, you can show what the model said, which model said it, and what a
person decided and why.

## 12. Infrastructure as code and CI/CD

* **CI** runs the model's own guarantees on every change: parity, gates, leakage, monitoring policy, API + RLS
  integration on real PostgreSQL, web build, container scans.
* **Deployment** uses short-lived GitHub OIDC credentials (no AWS keys stored), immutable image tags, database
  migrations before application rollout, ECS circuit-breaker rollback and a smoke test on `/ready` (which checks the
  database *and* that the model loaded).
* **Terraform** describes the AWS environment, including what is deliberately *not* public (MLflow, its database).
  It was validated but not applied — infrastructure costs money and needs an owner's approval.

## 13. Exercises

1. Change a constant in `features.py`, run `make test-ml` and watch the parity tests fail; then print
   `InferenceService(ModelArtifacts.repository_default(), load_data=False).feature_version` before and after the
   edit to see the feature contract change. (Revert the edit afterwards.)
2. Run `make train-dev` and read `gates/gate_report.json` in MLflow: list every failed gate and its threshold.
3. In `gates.py`, find the rule that stops a model winning on ROC-AUC alone; read `test_higher_roc_auc_alone_does_not_win`.
4. Query `model_monitoring_runs` for edition 94 and try to insert a `performance` value — read the CHECK that refuses it.
5. As a planner in the web app, record `retain` for a High-risk product without a reason; then find the history row.
