#!/bin/sh
# Start the MLflow server. The backend URI is built from parts when not given whole, so the database password
# can come from a secret store without being written into any configuration file.
set -eu

if [ -z "${MLFLOW_BACKEND_STORE_URI:-}" ]; then
  : "${MLFLOW_DB_HOST:?set MLFLOW_BACKEND_STORE_URI or MLFLOW_DB_HOST/MLFLOW_DB_USER/MLFLOW_DB_PASSWORD}"
  : "${MLFLOW_DB_USER:?MLFLOW_DB_USER is required}"
  : "${MLFLOW_DB_PASSWORD:?MLFLOW_DB_PASSWORD is required}"
  # URL-encode the password (RDS-generated passwords may contain reserved characters).
  ENCODED=$(python -c 'import os, urllib.parse; print(urllib.parse.quote(os.environ["MLFLOW_DB_PASSWORD"], safe=""))')
  MLFLOW_BACKEND_STORE_URI="postgresql://${MLFLOW_DB_USER}:${ENCODED}@${MLFLOW_DB_HOST}:${MLFLOW_DB_PORT:-5432}/${MLFLOW_DB_NAME:-mlflow}?sslmode=${MLFLOW_DB_SSLMODE:-prefer}"
fi

exec mlflow server --host 0.0.0.0 --port 5000 --workers "${MLFLOW_WORKERS:-2}" \
  --backend-store-uri "$MLFLOW_BACKEND_STORE_URI" \
  --artifacts-destination "${MLFLOW_ARTIFACTS_DESTINATION:-/mlflow/artifacts}" \
  --serve-artifacts --allowed-hosts "${MLFLOW_ALLOWED_HOSTS:-*}"
