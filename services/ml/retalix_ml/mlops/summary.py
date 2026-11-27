"""Evaluation summary: one structure, built the same way for the production baseline and every candidate.

The promotion gates compare two of these, so production and candidates are always judged on identical terms.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from scipy.stats import spearmanr

from product_discontinuation import config
from product_discontinuation.explain import tree_path_dependent_values
from product_discontinuation.predict import positive_probability, predict_features

from ..inference import InferenceService


def operational_checks(service: InferenceService, test_features: pd.DataFrame, n_shap: int = 10,
                       seed: int = config.RANDOM_STATE) -> dict[str, Any]:
    bundle = service.bundle
    probabilities = positive_probability(bundle, test_features)
    reference = np.sort(np.asarray(bundle["reference_probabilities"], dtype=float))
    parity = (float(np.max(np.abs(np.sort(probabilities) - reference)))
              if len(reference) == len(probabilities) else float("inf"))

    rows = test_features.sample(min(n_shap, len(test_features)), random_state=seed)
    explainer = service.explainer()
    explanations = [explainer.explain(rows.iloc[[i]]) for i in range(len(rows))]
    additivity = max(abs(1 / (1 + np.exp(-e.log_odds)) - e.probability) for e in explanations)
    permutation = pd.DataFrame([e.contributions.set_index("feature")["contribution"] for e in explanations])
    tree, _ = tree_path_dependent_values(bundle, rows)
    columns = service.columns
    rho = float(spearmanr(permutation[columns].abs().mean(), tree[columns].abs().mean()).statistic)

    timings = []
    for i in range(50):
        start = time.perf_counter()
        predict_features(bundle, test_features.iloc[[i % len(test_features)]])
        timings.append((time.perf_counter() - start) * 1000)
    return {"loads": True, "sklearn_version": bundle.get("sklearn_version"), "runtime_sklearn": sklearn.__version__,
            "sklearn_match": bundle.get("sklearn_version") == sklearn.__version__, "parity_max_diff": parity,
            "shap_rows": len(rows), "shap_max_additivity_error": float(additivity),
            "shap_tree_spearman": rho, "latency_p95_ms": float(np.percentile(timings, 95))}


def build_summary(service: InferenceService, *, test_features: pd.DataFrame, test_labels: pd.Series,
                  fold_metrics: list[dict[str, Any]], departments: list[dict[str, Any]],
                  data_quality: dict[str, Any], sample_frac: float, operational: dict[str, Any]) -> dict[str, Any]:
    from product_discontinuation.calibration import probability_metrics
    from product_discontinuation.evaluation import classification_metrics

    metadata = service.metadata
    probability = positive_probability(service.bundle, test_features)
    y = test_labels.astype(int).to_numpy()
    test = classification_metrics(y, probability, service.bundle["threshold"])
    cal = probability_metrics(y, probability)
    return {
        "model_version": service.model_version, "algorithm": service.bundle["model_name"],
        "feature_version": service.feature_version, "feature_columns": service.columns,
        "train_editions": metadata["train_editions"], "test_edition": metadata["test_edition"],
        "sample_frac": sample_frac, "best_params": metadata.get("best_params"),
        "cv": {"roc_auc": float(np.mean([f["roc_auc"] for f in fold_metrics])),
               "pr_auc": float(np.mean([f["pr_auc"] for f in fold_metrics])), "folds": fold_metrics},
        "test": {k: float(test[k]) for k in ("roc_auc", "pr_auc", "precision", "recall", "f1", "balanced_accuracy")},
        "calibration": {"brier": cal["brier"], "brier_of_base_rate": cal["brier_of_base_rate"],
                        "log_loss": cal["log_loss"], "ece": cal["ece_10_quantile_bins"],
                        "mean_predicted": cal["mean_predicted"], "observed_rate": cal["observed_rate"]},
        "calibrator": service.bundle["calibrator"], "decision_threshold": float(service.bundle["threshold"]),
        "medium_floor": float(service.bundle["risk_medium_floor"]),
        "departments": departments, "data_quality": data_quality, "operational": operational,
    }
