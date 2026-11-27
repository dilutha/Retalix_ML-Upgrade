# syntax=docker/dockerfile:1.7
# Self-hosted MLflow tracking server + model registry.
# Metadata: dedicated PostgreSQL database (never the Supabase application database).
# Artifacts: S3-compatible bucket (MinIO locally, S3 in AWS), proxied by the server (--serve-artifacts),
# so clients need no storage credentials.
FROM python:3.10.15-slim-bookworm
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/* \
    && pip install mlflow==3.5.1 psycopg2-binary==2.9.10 boto3==1.38.5 \
    && useradd --uid 10002 --create-home mlflow
USER mlflow
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD curl -fsS http://127.0.0.1:5000/health || exit 1
ENTRYPOINT ["sh", "-c", "exec mlflow server --host 0.0.0.0 --port 5000 --workers ${MLFLOW_WORKERS:-2} \
  --backend-store-uri \"$MLFLOW_BACKEND_STORE_URI\" --artifacts-destination \"$MLFLOW_ARTIFACTS_DESTINATION\" \
  --serve-artifacts --allowed-hosts \"${MLFLOW_ALLOWED_HOSTS:-*}\""]
