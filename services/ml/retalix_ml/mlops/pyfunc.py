"""MLflow pyfunc wrapper so a registered version is a standard, loadable MLflow model.

The artefact directory has the same layout the platform serves from (models/*.joblib|parquet, metadata/*.json),
so the API can download `models:/<name>@production` and serve it with InferenceService, while any MLflow tool can
`mlflow.pyfunc.load_model(...)` it and get calibrated probabilities and risk bands from feature rows.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from mlflow.pyfunc import PythonModel


class RetalixDiscontinuationModel(PythonModel):
    def load_context(self, context) -> None:
        from product_discontinuation.persistence import load_bundle, model_paths

        model_dir = Path(context.artifacts["model_dir"])
        bundle_path = next((model_dir / "models").glob("discontinuation_model_h*.joblib"))
        horizon = int(bundle_path.stem.rsplit("_h", 1)[1])
        self.bundle = load_bundle(model_paths(horizon, model_dir / "models", model_dir / "metadata")[0])

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:
        from product_discontinuation.predict import predict_features

        frame = model_input.copy()
        for key in ("CatEdition", "ProductKey"):
            if key not in frame:
                frame[key] = -1
        out = predict_features(self.bundle, frame)
        return out[["probability", "predicted_discontinued", "risk_category"]].reset_index(drop=True)
