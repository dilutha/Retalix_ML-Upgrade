# syntax=docker/dockerfile:1.7
# Self-hosted MLflow tracking server + model registry.
# Metadata: dedicated PostgreSQL database (never the Supabase application database).
# Artifacts: a local volume (docker compose) or S3 (AWS), proxied by the server (--serve-artifacts),
# so clients need no storage credentials.
#
# Backend store: either MLFLOW_BACKEND_STORE_URI (docker compose), or the parts MLFLOW_DB_HOST / MLFLOW_DB_NAME /
# MLFLOW_DB_USER / MLFLOW_DB_PASSWORD (ECS, where user and password are injected from the RDS-managed secret
# in Secrets Manager and never appear in the task definition).
FROM python:3.10.15-slim-bookworm
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/* \
    && pip install mlflow==3.5.1 psycopg2-binary==2.9.10 boto3==1.38.5 \
    && useradd --uid 10002 --create-home mlflow \
    && mkdir -p /mlflow/artifacts && chown mlflow:mlflow /mlflow/artifacts
COPY --chmod=755 infra/docker/mlflow-entrypoint.sh /usr/local/bin/mlflow-entrypoint.sh
USER mlflow
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD curl -fsS http://127.0.0.1:5000/health || exit 1
ENTRYPOINT ["/usr/local/bin/mlflow-entrypoint.sh"]
