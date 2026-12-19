#!/usr/bin/env bash
# Sauvegarde des bases (PostgreSQL de Langfuse et de MLflow) et des fichiers MLflow, dans ./sauvegardes/.
# Les traces ClickHouse ne sont pas sauvegardées : pour une formation, elles ne sont pas précieuses.
set -euo pipefail
cd "$(dirname "$0")"
d="sauvegardes/$(date +%Y%m%d-%H%M)"; mkdir -p "$d"
docker exec langfuse-postgres-1 pg_dump -U postgres postgres | gzip > "$d/langfuse-postgres.sql.gz"
docker exec mlflow-mlflow-db-1 pg_dump -U mlflow mlflow | gzip > "$d/mlflow-postgres.sql.gz"
docker ps --format '{{.Names}}' | grep -q '^n8n-n8n-db-1$' && docker exec n8n-n8n-db-1 pg_dump -U n8n n8n | gzip > "$d/n8n-postgres.sql.gz"
docker run --rm -v mlflow_mlflow_artifacts:/data -v "$(pwd)/$d":/sauv alpine tar czf /sauv/mlflow-artifacts.tgz -C /data .
cp .env "$d/env.sauvegarde" && chmod 600 "$d/env.sauvegarde"
du -sh "$d"
