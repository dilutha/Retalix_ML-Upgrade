# syntax=docker/dockerfile:1.7
# Retalix Intelligence API + ML jobs image. Build context: repository root.
#   docker build -f services/api/Dockerfile -t retalix-api .
FROM python:3.10.15-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

FROM base AS deps
COPY services/api/requirements.txt /tmp/requirements.txt
RUN pip install --prefix=/install -r /tmp/requirements.txt

FROM base AS runtime
ARG GIT_SHA=unknown
ENV GIT_SHA=${GIT_SHA} PYTHONPATH=/app/src
WORKDIR /app
COPY --from=deps /install /usr/local
# Validated ML package (unchanged) + platform services
COPY pyproject.toml ./
COPY src ./src
COPY services/ml ./services/ml
COPY services/api ./services/api
RUN pip install --no-deps -e . -e services/ml -e services/api
# Local-model fallback and scoring snapshot. In AWS the model is pulled from the MLflow registry
# (MODEL_SOURCE=mlflow) and the snapshot can be replaced by mounting/syncing PROCESSED_DATA_DIR.
COPY models ./models
COPY data/processed ./data/processed
COPY reports/results/final_generalisation_h13.csv reports/results/data_validation.json ./reports/results/
RUN useradd --uid 10001 --create-home retalix && mkdir -p /tmp/retalix-model-cache \
    && chown -R retalix /tmp/retalix-model-cache
USER retalix
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1
# One worker per container: SHAP serialises on a lock; scale with more tasks instead of more workers.
CMD ["uvicorn", "retalix_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
