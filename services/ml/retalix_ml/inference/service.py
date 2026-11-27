"""Authoritative inference service.

Every number the platform shows about a prediction comes from here, and everything here delegates to the
validated `product_discontinuation` package:

* features      -> features.build_features (via predict.predict_weekly)
* probabilities -> predict.positive_probability (pipeline + Platt calibrator from the bundle)
* risk bands    -> predict.risk_category with the bundle's threshold and Medium floor
* SHAP          -> explain.LocalExplainer (additivity checked to 1e-6 on every call)
* what-if       -> predict.apply_scenario, then the same scoring path
* wording       -> narrative.key_factors / summary / recommendations
* input checks  -> monitoring.assess_inputs / input_notes
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn

from product_discontinuation import config, narrative
from product_discontinuation.explain import LocalExplainer, background_paths, load_background
from product_discontinuation.monitoring import assess_inputs, input_notes
from product_discontinuation.persistence import load_bundle, load_metadata, model_paths
from product_discontinuation.predict import apply_scenario, positive_probability, predict_features, predict_weekly

from ..versioning import feature_version as compute_feature_version


class ModelLoadError(RuntimeError):
    """The model artefacts are missing, inconsistent or incompatible with this runtime."""


class ProductNotFoundError(LookupError):
    """No scorable rows exist for the requested product-edition at the model's horizon."""


class ScenarioError(ValueError):
    """A what-if scenario was rejected by the existing validation rules."""


@dataclass(frozen=True)
class ModelArtifacts:
    model_path: Path
    metadata_path: Path
    models_dir: Path
    metadata_dir: Path
    processed_dir: Path

    @classmethod
    def from_layout(cls, models_dir: Path, metadata_dir: Path, processed_dir: Path,
                    horizon: int = config.PRIMARY_HORIZON) -> ModelArtifacts:
        model_path, metadata_path = model_paths(horizon, models_dir, metadata_dir)
        return cls(model_path, metadata_path, Path(models_dir), Path(metadata_dir), Path(processed_dir))

    @classmethod
    def repository_default(cls, horizon: int = config.PRIMARY_HORIZON) -> ModelArtifacts:
        return cls.from_layout(config.MODELS_DIR, config.METADATA_DIR, config.PROCESSED_DIR, horizon)

    @classmethod
    def from_model_dir(cls, model_dir: Path, processed_dir: Path,
                       horizon: int = config.PRIMARY_HORIZON) -> ModelArtifacts:
        """Layout used for MLflow model artefacts: <dir>/models/*.joblib|parquet and <dir>/metadata/*.json."""
        model_dir = Path(model_dir)
        return cls.from_layout(model_dir / "models", model_dir / "metadata", processed_dir, horizon)


@dataclass
class ScenarioInputs:
    actuals: float | None = None
    forecast: float | None = None
    price: float | None = None
    actuals_4_weeks_earlier: float | None = None
    forecast_4_weeks_earlier: float | None = None
    weeks_listed: int | None = None
    new_to_range: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


def _json_value(value: Any) -> Any:
    """Convert numpy / pandas scalars to JSON-safe Python values (NaN -> None)."""
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(float(value)) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def feature_row_to_dict(row: pd.Series, columns: list[str]) -> dict[str, Any]:
    return {c: _json_value(row[c]) for c in columns}


@dataclass
class PredictionResult:
    edition_number: int
    product_key: int
    probability: float
    raw_probability: float
    risk_band: str
    flagged: bool
    decision_threshold: float
    medium_floor: float
    model_version: str
    feature_version: str
    horizon: int
    features: dict[str, Any]
    predicted_at: str
    input_warnings: list[str] = field(default_factory=list)
    input_notes: list[str] = field(default_factory=list)


@dataclass
class ExplanationResult:
    method: str
    base_value: float
    probability: float
    contributions: list[dict[str, Any]]
    raising: list[dict[str, Any]]
    lowering: list[dict[str, Any]]
    summary: str
    recommendations: list[str]
    additivity_error: float
    explainer_config: dict[str, Any]


class InferenceService:
    """Loads one approved model bundle and serves predictions, explanations and what-if scenarios."""

    def __init__(self, artifacts: ModelArtifacts, expected_feature_version: str | None = None,
                 allow_sklearn_mismatch: bool = False, load_data: bool = True):
        self.artifacts = artifacts
        try:
            self.bundle = load_bundle(artifacts.model_path)
            self.metadata = load_metadata(artifacts.metadata_path)
        except (FileNotFoundError, ValueError) as err:
            raise ModelLoadError(str(err)) from err

        trained_with = self.bundle.get("sklearn_version")
        if trained_with != sklearn.__version__ and not allow_sklearn_mismatch:
            raise ModelLoadError(f"model was trained with scikit-learn {trained_with} but the runtime has "
                                 f"{sklearn.__version__}; refusing to serve a possibly different model")
        if self.bundle.get("calibrator") is None:
            raise ModelLoadError("bundle has no calibrator; serving requires model version >= 1.1.0")

        self.columns: list[str] = list(self.bundle["feature_columns"])
        self.horizon: int = int(self.bundle["horizon"])
        self.model_version: str = str(self.bundle["model_version"])
        self.feature_version = compute_feature_version(self.columns, self.horizon)
        if expected_feature_version and expected_feature_version != self.feature_version:
            raise ModelLoadError(f"feature contract mismatch: model registered with {expected_feature_version}, "
                                 f"running code produces {self.feature_version}")

        self._explainer: LocalExplainer | None = None
        self._explainer_lock = threading.Lock()
        self._score_cache: dict[int, tuple[pd.DataFrame, pd.DataFrame]] = {}
        self._score_lock = threading.Lock()
        self.weekly: pd.DataFrame | None = None
        self.history: pd.DataFrame | None = None
        self._groups: dict[tuple[int, int], np.ndarray] = {}
        if load_data:
            self.load_scoring_data()

    # ------------------------------------------------------------------ data
    def load_scoring_data(self) -> None:
        processed = self.artifacts.processed_dir
        weekly_path, history_path = processed / "app_weekly.parquet", processed / "edition_history.parquet"
        for path in (weekly_path, history_path):
            if not path.exists():
                raise ModelLoadError(f"scoring data not found: {path}")
        self.weekly = pd.read_parquet(weekly_path)
        self.history = pd.read_parquet(history_path)
        self._groups = {(int(e), int(p)): idx for (e, p), idx in
                        self.weekly.groupby(config.GROUP_KEYS, sort=False).indices.items()}

    @property
    def editions(self) -> list[int]:
        if self.weekly is None:
            return []
        return sorted(int(e) for e in self.weekly["CatEdition"].unique())

    def product_rows(self, edition: int, product_key: int) -> pd.DataFrame:
        if self.weekly is None:
            raise ModelLoadError("scoring data is not loaded")
        idx = self._groups.get((int(edition), int(product_key)))
        if idx is None:
            raise ProductNotFoundError(f"product {product_key} has no scoring data in edition {edition}")
        return self.weekly.iloc[idx].sort_values("WeeksOut")

    # ------------------------------------------------------------------ info
    def info(self) -> dict[str, Any]:
        calibration = self.metadata.get("calibration", {})
        return {
            "model_version": self.model_version,
            "algorithm": self.bundle["model_name"],
            "horizon": self.horizon,
            "feature_version": self.feature_version,
            "feature_columns": self.columns,
            "decision_threshold": float(self.bundle["threshold"]),
            "medium_floor": float(self.bundle["risk_medium_floor"]),
            "calibrator": self.bundle["calibrator"],
            "calibrated_at": self.metadata.get("calibrated_at"),
            "trained_at": self.bundle.get("trained_at"),
            "sklearn_version": self.bundle.get("sklearn_version"),
            "train_editions": self.metadata.get("train_editions"),
            "test_edition": self.metadata.get("test_edition"),
            "calibration_fitted_on": calibration.get("fitted_on"),
            "scoring_editions": self.editions,
        }

    # ------------------------------------------------------------------ scoring
    def _raw_probability(self, features: pd.DataFrame) -> np.ndarray:
        return positive_probability({**self.bundle, "calibrator": None}, features)

    def score_edition(self, edition: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Score every product of an edition exactly as the Streamlit app and monitor.py do."""
        edition = int(edition)
        with self._score_lock:
            if edition not in self._score_cache:
                if self.weekly is None or self.history is None:
                    raise ModelLoadError("scoring data is not loaded")
                rows = self.weekly[self.weekly["CatEdition"] == edition]
                if rows.empty:
                    raise ProductNotFoundError(f"no scoring data for edition {edition}")
                rows = rows.drop(columns=[config.TARGET], errors="ignore")
                features, preds = predict_weekly(self.bundle, rows, history=self.history)
                preds = preds.assign(raw_probability=self._raw_probability(features))
                self._score_cache[edition] = (features.reset_index(drop=True), preds.reset_index(drop=True))
            return self._score_cache[edition]

    def _result(self, features: pd.DataFrame, preds: pd.DataFrame, with_checks: bool = True) -> PredictionResult:
        row, pred = features.iloc[0], preds.iloc[0]
        raw = float(self._raw_probability(features.iloc[[0]])[0])
        return PredictionResult(
            edition_number=int(row["CatEdition"]), product_key=int(row["ProductKey"]),
            probability=float(pred["probability"]), raw_probability=raw, risk_band=str(pred["risk_category"]),
            flagged=bool(pred["predicted_discontinued"]), decision_threshold=float(self.bundle["threshold"]),
            medium_floor=float(self.bundle["risk_medium_floor"]), model_version=self.model_version,
            feature_version=self.feature_version, horizon=self.horizon,
            features=feature_row_to_dict(row, self.columns),
            predicted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            input_warnings=assess_inputs(self.bundle, features.iloc[[0]]) if with_checks else [],
            input_notes=input_notes(self.bundle, features.iloc[[0]]) if with_checks else [],
        )

    def predict_product(self, edition: int, product_key: int) -> PredictionResult:
        rows = self.product_rows(edition, product_key).drop(columns=[config.TARGET], errors="ignore")
        try:
            features, preds = predict_weekly(self.bundle, rows, history=self.history)
        except ValueError as err:
            raise ProductNotFoundError(f"product {product_key} cannot be scored in edition {edition}: {err}") from err
        return self._result(features, preds)

    def predict_from_features(self, features: dict[str, Any], edition: int, product_key: int) -> PredictionResult:
        """Re-score a stored feature row (used to verify stored predictions before explaining them)."""
        frame = self.features_frame(features, edition, product_key)
        return self._result(frame, predict_features(self.bundle, frame), with_checks=False)

    def features_frame(self, features: dict[str, Any], edition: int, product_key: int) -> pd.DataFrame:
        missing = [c for c in self.columns if c not in features]
        if missing:
            raise ValueError(f"stored feature row is missing model columns: {missing}")
        frame = pd.DataFrame([{**{c: features[c] for c in self.columns},
                               "CatEdition": int(edition), "ProductKey": int(product_key)}])
        for col in self.columns:
            if col not in ("Supplier", "HierarchyLevel1", "HierarchyLevel2", "DIorDOM"):
                frame[col] = pd.to_numeric(frame[col], errors="raise").astype(float)
        return frame

    # ------------------------------------------------------------------ SHAP
    def explainer(self) -> LocalExplainer:
        with self._explainer_lock:
            if self._explainer is None:
                path = background_paths(self.horizon, self.artifacts.models_dir, self.artifacts.metadata_dir)[0]
                if not path.exists():
                    raise ModelLoadError(f"SHAP background not found: {path}")
                background = load_background(self.horizon, self.artifacts.models_dir, self.artifacts.metadata_dir)
                self._explainer = LocalExplainer(self.bundle, background)
            return self._explainer

    def explain_features(self, frame: pd.DataFrame) -> ExplanationResult:
        explainer = self.explainer()
        explanation = explainer.explain(frame.iloc[[0]])
        raising, lowering = narrative.key_factors(explanation.contributions, self.bundle["reference_values"])
        band = str(predict_features(self.bundle, frame.iloc[[0]])["risk_category"].iloc[0])
        threshold = float(self.bundle["threshold"])
        contributions = [{"feature": r.feature, "label": narrative.label(r.feature), "value": _json_value(r.value),
                          "contribution": float(r.contribution),
                          "negligible": bool(narrative.is_negligible(r.contribution))}
                         for r in explanation.contributions.itertuples()]
        log_odds = explanation.log_odds
        additivity_error = abs(1 / (1 + math.exp(-log_odds)) - explanation.probability)
        return ExplanationResult(
            method=explainer.method, base_value=float(explanation.base_value),
            probability=float(explanation.probability), contributions=contributions,
            raising=_clean_factors(raising), lowering=_clean_factors(lowering),
            summary=narrative.summary(explanation.probability, band, threshold, raising, lowering),
            recommendations=narrative.recommendations(band, raising),
            additivity_error=float(additivity_error),
            explainer_config={"max_evals": explainer.max_evals, "seed": explainer.seed,
                              "background_rows": len(explainer.background),
                              "output": "calibrated log-odds of DiscontinuedTF = 1",
                              "negligible_threshold": narrative.NEGLIGIBLE},
        )

    def explain_product(self, edition: int, product_key: int) -> tuple[PredictionResult, ExplanationResult]:
        rows = self.product_rows(edition, product_key).drop(columns=[config.TARGET], errors="ignore")
        features, preds = predict_weekly(self.bundle, rows, history=self.history)
        return self._result(features, preds), self.explain_features(features)

    # ------------------------------------------------------------------ what-if
    def scenario_defaults(self, edition: int, product_key: int) -> dict[str, Any]:
        """The product's actual figures at the prediction point, used to pre-fill a scenario form."""
        raw = self.product_rows(edition, product_key)
        cutoff = -self.horizon
        past = raw[raw["WeeksOut"] <= cutoff]
        if past.empty or cutoff not in set(past["WeeksOut"]):
            raise ProductNotFoundError(f"product {product_key} has no data at WeeksOut = {cutoff}")
        latest = past[past["WeeksOut"] == cutoff].iloc[0]
        earlier = past[past["WeeksOut"] == cutoff - config.TREND_LOOKBACK_WEEKS]
        return {
            "actuals": float(latest["ActualsPerWeek"]), "forecast": float(latest["ForecastPerWeek"]),
            "price": float(latest["SalePriceIncVAT"]),
            "actuals_4_weeks_earlier": float(earlier["ActualsPerWeek"].iloc[0]) if not earlier.empty else None,
            "forecast_4_weeks_earlier": float(earlier["ForecastPerWeek"].iloc[0]) if not earlier.empty else None,
            "weeks_listed": int(cutoff - past["WeeksOut"].min() + 1),
            "max_weeks_listed": int(config.MAX_WEEKS_OUT - self.horizon + 1),
            "has_earlier_point": not earlier.empty,
        }

    def what_if(self, edition: int, product_key: int, inputs: ScenarioInputs,
                explain: bool = False) -> tuple[PredictionResult, PredictionResult, ExplanationResult | None]:
        """Return (baseline, scenario, optional scenario explanation). Both go through build_features."""
        baseline = self.predict_product(edition, product_key)
        raw = self.product_rows(edition, product_key)
        earlier_exists = (raw["WeeksOut"] == -self.horizon - config.TREND_LOOKBACK_WEEKS).any()
        try:
            rows, scenario_history = apply_scenario(
                raw, self.horizon, self.history, actuals=inputs.actuals, forecast=inputs.forecast,
                price=inputs.price, weeks_listed=inputs.weeks_listed,
                actuals_4_weeks_earlier=inputs.actuals_4_weeks_earlier if earlier_exists else None,
                forecast_4_weeks_earlier=inputs.forecast_4_weeks_earlier if earlier_exists else None,
                new_to_range=inputs.new_to_range)
            features, preds = predict_weekly(self.bundle, rows, history=scenario_history)
        except ValueError as err:
            raise ScenarioError(str(err)) from err
        scenario = self._result(features, preds)
        return baseline, scenario, (self.explain_features(features) if explain else None)


def _clean_factors(factors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"feature": f["feature"], "label": f["label"], "contribution": float(f["contribution"]),
             "sentence": f["sentence"]} for f in factors]
