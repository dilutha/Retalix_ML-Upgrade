"""Promotion gates: when may a candidate model replace the production model?

A candidate is never promoted because one number is higher. The decision has three outcomes:

* ``rejected``        a hard gate failed (data quality, leakage, chronology, operations, calibration) or the
                      candidate is worse than production beyond tolerance on any comparative gate;
* ``no_improvement``  every gate passed but there is no material improvement, so production is kept;
* ``eligible``        every gate passed and the candidate improves chronological PR-AUC (the primary metric) or
                      held-out calibration (Brier) by a material margin. A human still approves and promotes.

Thresholds and their reasons are listed in GATE_POLICY and documented in docs/MODEL_LIFECYCLE.md.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from product_discontinuation import config
from product_discontinuation.features import STATUS_FEATURES

GATE_POLICY = {
    "cv_pr_auc_tolerance": (0.01, "fold-to-fold std of CV PR-AUC is 0.10; 0.01 guards against real regressions"),
    "cv_roc_auc_tolerance": (0.01, "same reasoning on ROC-AUC"),
    "worst_fold_pr_auc_tolerance": (0.02, "the weakest edition must not get materially weaker"),
    "test_pr_auc_tolerance": (0.02, "held-out edition 93 is one edition and partly driven by department exits"),
    "brier_tolerance": (0.005, "calibrated Brier on edition 93 is 0.088; 0.005 is ~6% relative"),
    "department_auc_tolerance": (0.05, "per-department AUC is noisy (17-26 departments, some small)"),
    "max_ece": (0.10, "validated calibrated ECE is 0.093"),
    "max_latency_p95_ms": (1000.0, "single-product scoring in the API must stay interactive"),
    "parity_tolerance": (1e-9, "served probabilities must equal the training-time probabilities"),
    "shap_additivity_tolerance": (1e-6, "the explainer's own local-accuracy check"),
    "material_cv_pr_auc_gain": (0.005, "smallest PR-AUC gain worth a model change"),
    "material_brier_gain": (0.005, "smallest calibration gain worth a model change"),
    "department_min_rows": (200, "departments smaller than this are excluded from the department gate"),
}


def _p(name: str) -> float:
    return GATE_POLICY[name][0]


@dataclass
class Gate:
    name: str
    category: str
    passed: bool
    value: Any = None
    threshold: Any = None
    hard: bool = True
    detail: str = ""


def _worst_department_auc(summary: dict) -> float | None:
    values = [d["roc_auc"] for d in summary.get("departments", [])
              if d.get("roc_auc") is not None and d["n"] >= _p("department_min_rows")]
    return min(values) if values else None


def evaluate(candidate: dict[str, Any], production: dict[str, Any] | None) -> dict[str, Any]:
    gates: list[Gate] = []
    train, test = set(candidate["train_editions"]), candidate["test_edition"]
    dq = candidate.get("data_quality", {})
    gates += [
        Gate("no_censored_training_editions", "data_quality", not train & set(config.CENSORED_EDITIONS),
             sorted(train), f"no overlap with censored {list(config.CENSORED_EDITIONS)}"),
        Gate("validation_found_no_unexpected_incomplete_editions", "data_quality",
             set(dq.get("incomplete_editions", [])) <= set(config.CENSORED_EDITIONS), dq.get("incomplete_editions")),
        Gate("trained_on_full_dataset", "data_quality", float(candidate.get("sample_frac", 1.0)) == 1.0,
             candidate.get("sample_frac", 1.0), 1.0, detail="development runs on a product sample cannot be promoted"),
        Gate("status_features_excluded", "leakage", not set(candidate["feature_columns"]) & set(STATUS_FEATURES),
             sorted(set(candidate["feature_columns"]) & set(STATUS_FEATURES)), "none"),
        Gate("test_edition_after_training_editions", "chronology", test > max(train), test, f"> {max(train)}"),
    ]
    ops = candidate.get("operational", {})
    gates += [
        Gate("model_loads_for_serving", "operational", bool(ops.get("loads")), ops.get("loads"), True),
        Gate("sklearn_version_matches_runtime", "operational", bool(ops.get("sklearn_match")),
             ops.get("sklearn_version"), ops.get("runtime_sklearn")),
        Gate("prediction_parity", "operational", ops.get("parity_max_diff", 1) <= _p("parity_tolerance"),
             ops.get("parity_max_diff"), _p("parity_tolerance")),
        Gate("shap_additivity", "operational", ops.get("shap_max_additivity_error", 1) <= _p("shap_additivity_tolerance"),
             ops.get("shap_max_additivity_error"), _p("shap_additivity_tolerance")),
        Gate("latency_p95_ms", "operational", ops.get("latency_p95_ms", 1e9) <= _p("max_latency_p95_ms"),
             ops.get("latency_p95_ms"), _p("max_latency_p95_ms")),
    ]
    cal = candidate["calibration"]
    gates += [
        Gate("calibrated_brier_beats_base_rate", "calibration", cal["brier"] < cal["brier_of_base_rate"],
             cal["brier"], cal["brier_of_base_rate"]),
        Gate("calibrated_ece", "calibration", cal["ece"] <= _p("max_ece"), cal["ece"], _p("max_ece")),
    ]

    improvement = None
    if production is not None:
        def worse(name, cand, prod, tol, higher_is_better=True, category="chronological"):
            ok = cand >= prod - tol if higher_is_better else cand <= prod + tol
            gates.append(Gate(name, category, ok, cand, prod - tol if higher_is_better else prod + tol, hard=False,
                              detail=f"production {prod:.4f}"))

        worse("cv_pr_auc_non_inferior", candidate["cv"]["pr_auc"], production["cv"]["pr_auc"], _p("cv_pr_auc_tolerance"))
        worse("cv_roc_auc_non_inferior", candidate["cv"]["roc_auc"], production["cv"]["roc_auc"],
              _p("cv_roc_auc_tolerance"))
        worse("worst_fold_pr_auc_non_inferior", min(f["pr_auc"] for f in candidate["cv"]["folds"]),
              min(f["pr_auc"] for f in production["cv"]["folds"]), _p("worst_fold_pr_auc_tolerance"))
        worse("test_pr_auc_non_inferior", candidate["test"]["pr_auc"], production["test"]["pr_auc"],
              _p("test_pr_auc_tolerance"), category="holdout")
        worse("calibrated_brier_non_inferior", cal["brier"], production["calibration"]["brier"],
              _p("brier_tolerance"), higher_is_better=False, category="calibration")
        cand_dept, prod_dept = _worst_department_auc(candidate), _worst_department_auc(production)
        if cand_dept is not None and prod_dept is not None:
            worse("worst_department_auc_non_inferior", cand_dept, prod_dept, _p("department_auc_tolerance"),
                  category="department")
        else:
            gates.append(Gate("worst_department_auc_non_inferior", "department", False, cand_dept, prod_dept,
                              hard=False, detail="department metrics missing"))
        improvement = {
            "cv_pr_auc_gain": candidate["cv"]["pr_auc"] - production["cv"]["pr_auc"],
            "brier_gain": production["calibration"]["brier"] - cal["brier"],
        }

    failed = [g for g in gates if not g.passed]
    material = improvement is None or (improvement["cv_pr_auc_gain"] >= _p("material_cv_pr_auc_gain")
                                       or improvement["brier_gain"] >= _p("material_brier_gain"))
    if failed:
        decision = "rejected"
    elif material:  # first model (nothing to compare with) or a material gain over production
        decision = "eligible"
    else:
        decision = "no_improvement"
    return {"decision": decision, "passed": not failed, "failed": [g.name for g in failed],
            "improvement": improvement, "compared_with": production.get("model_version") if production else None,
            "gates": [asdict(g) for g in gates],
            "policy": {k: {"value": v, "reason": r} for k, (v, r) in GATE_POLICY.items()}}
