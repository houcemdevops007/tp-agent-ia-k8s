# Image des étapes du pipeline MLOps et du service d'anomalies. Construite depuis la RACINE du dépôt :
#   docker build -f tp4-mlops/Dockerfile -t $IMAGE_MLOPS .
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1 MLFLOW_DISABLE_TELEMETRY=true
COPY tp3-rag/requirements.txt req-rag.txt
COPY tp4-mlops/requirements.txt req-mlops.txt
RUN pip install --no-cache-dir -r req-rag.txt -r req-mlops.txt
COPY agent/app ./app
COPY tp3-rag/rag ./rag
COPY tp3-rag/evaluation ./evaluation
COPY tp4-mlops/mlops ./mlops
USER 65534
ENV HOME=/tmp
EXPOSE 8080
CMD ["uvicorn", "mlops.service:app", "--host", "0.0.0.0", "--port", "8080"]
