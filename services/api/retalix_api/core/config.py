"""Runtime configuration. Every secret comes from the environment (or AWS Secrets Manager via ECS)."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", protected_namespaces=("settings_",))

    environment: Literal["local", "test", "staging", "production"] = "local"
    api_title: str = "Retalix Intelligence API"
    log_level: str = "INFO"
    log_json: bool = True

    # Database (Supabase PostgreSQL). Use the Supavisor pooler URL in deployed environments.
    database_url: SecretStr = SecretStr("postgresql+psycopg://postgres:postgres@127.0.0.1:54322/postgres")
    database_pool_size: int = 5
    database_max_overflow: int = 5
    database_statement_timeout_ms: int = 15000

    # Supabase Auth. Either a legacy HS256 JWT secret or the project's JWKS endpoint (asymmetric keys).
    supabase_url: str | None = None
    supabase_jwt_secret: SecretStr | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_jwt_issuer: str | None = None
    supabase_service_role_key: SecretStr | None = None  # jobs only (Storage uploads); never sent to clients

    cors_origins: list[str] = Field(default_factory=list)

    # Model serving
    model_source: Literal["local", "mlflow"] = "local"
    model_uri: str | None = None            # e.g. models:/retalix-discontinuation-h13@production
    model_cache_dir: str = "/tmp/retalix-model-cache"
    artifact_root: str | None = None        # local override of models/ and metadata/ (like PD_ARTIFACT_ROOT)
    processed_data_dir: str | None = None   # scoring snapshot (app_weekly.parquet, edition_history.parquet)
    load_model_on_startup: bool = True
    mlflow_tracking_uri: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @property
    def jwt_issuer(self) -> str | None:
        if self.supabase_jwt_issuer:
            return self.supabase_jwt_issuer
        return f"{self.supabase_url.rstrip('/')}/auth/v1" if self.supabase_url else None

    @property
    def jwks_url(self) -> str | None:
        return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json" if self.supabase_url else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
