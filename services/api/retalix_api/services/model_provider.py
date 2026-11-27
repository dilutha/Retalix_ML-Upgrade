"""Loads the approved model once per process and exposes it to request handlers.

MODEL_SOURCE=local   models/, metadata/ from the repository (or ARTIFACT_ROOT) - development and CI.
MODEL_SOURCE=mlflow  downloads MODEL_URI (e.g. models:/retalix-discontinuation-h13@production) from the
                     MLflow registry. The registry alias, not the image, decides which model is served.

Before serving, the registered feature contract (model_versions.feature_version) is compared with the one the
running code produces; a mismatch makes the service not-ready instead of serving skewed predictions.
"""
from __future__ import annotations

import logging
import threading
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from product_discontinuation import config as ml_config
from retalix_ml.inference import InferenceService, ModelArtifacts, ModelLoadError

from ..core.config import Settings
from ..core.errors import ServiceUnavailableError
from ..database.models import ModelVersion

logger = logging.getLogger(__name__)


class ModelProvider:
    def __init__(self) -> None:
        self._service: InferenceService | None = None
        self._error: str | None = None
        self._lock = threading.Lock()
        self._version_ids: dict[str, uuid.UUID] = {}

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def loaded(self) -> bool:
        return self._service is not None

    def set_service(self, service: InferenceService | None) -> None:
        self._service, self._error = service, None

    def _artifacts(self, settings: Settings) -> ModelArtifacts:
        processed = Path(settings.processed_data_dir) if settings.processed_data_dir else ml_config.PROCESSED_DIR
        if settings.model_source == "mlflow":
            if not settings.model_uri:
                raise ModelLoadError("MODEL_SOURCE=mlflow requires MODEL_URI")
            import mlflow

            if settings.mlflow_tracking_uri:
                mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
            local = mlflow.artifacts.download_artifacts(artifact_uri=settings.model_uri,
                                                        dst_path=settings.model_cache_dir)
            model_dir = Path(local) / "artifacts" / "model_dir" if (Path(local) / "artifacts").exists() else Path(local)
            return ModelArtifacts.from_model_dir(model_dir, processed)
        if settings.artifact_root:
            return ModelArtifacts.from_model_dir(Path(settings.artifact_root), processed)
        return ModelArtifacts.from_layout(ml_config.MODELS_DIR, ml_config.METADATA_DIR, processed)

    def load(self, settings: Settings, expected_feature_version: str | None = None) -> None:
        with self._lock:
            try:
                service = InferenceService(self._artifacts(settings), expected_feature_version=expected_feature_version)
                self._service, self._error = service, None
                logger.info("model loaded", extra={"model_version": service.model_version,
                                                   "feature_version": service.feature_version})
            except Exception as err:
                self._service, self._error = None, f"{type(err).__name__}: {err}"
                logger.error("model failed to load", extra={"error": self._error})

    def get(self) -> InferenceService:
        if self._service is None:
            raise ServiceUnavailableError("The prediction service is not available.")
        return self._service

    def model_version_id(self, session: Session) -> uuid.UUID:
        """Registry id of the served model; predictions cannot be stored for an unregistered model."""
        service = self.get()
        cached = self._version_ids.get(service.model_version)
        if cached:
            return cached
        row = session.execute(select(ModelVersion.id, ModelVersion.feature_version)
                              .where(ModelVersion.version == service.model_version)).first()
        if row is None:
            raise ServiceUnavailableError("The served model is not registered. Run the registry sync job.")
        if row.feature_version != service.feature_version:
            raise ServiceUnavailableError("The served model's feature contract does not match its registration.")
        self._version_ids[service.model_version] = row.id
        return row.id


provider = ModelProvider()


def get_inference() -> InferenceService:
    return provider.get()
