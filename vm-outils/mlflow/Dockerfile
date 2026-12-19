# Serveur MLflow avec le pilote PostgreSQL (absent de l'image officielle).
FROM python:3.12-slim
ARG MLFLOW_VERSION=3.18.2
RUN pip install --no-cache-dir "mlflow==${MLFLOW_VERSION}" psycopg2-binary \
 && mkdir -p /mlflow/artifacts
EXPOSE 5000
