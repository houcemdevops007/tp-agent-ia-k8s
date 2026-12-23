# Image des étapes du pipeline MLOps et du service d'anomalies. Construite depuis la RACINE du dépôt :
#   docker build -f tp4-mlops/Dockerfile -t $IMAGE_MLOPS .
# Elle contient le code de l'agent (agent/app), les outils du serveur MCP et l'examen du TP2 : à reconstruire quand l'agent change.
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONPATH=/srv AGENT_TP1=/srv PYTHONUNBUFFERED=1 MLFLOW_DISABLE_TELEMETRY=true
COPY agent/requirements.txt req-agent.txt
COPY tp2-mcp/serveur/requirements.txt req-mcp.txt
COPY tp3-rag/requirements.txt req-rag.txt
COPY tp4-mlops/requirements.txt req-mlops.txt
RUN pip install --no-cache-dir -r req-agent.txt -r req-mcp.txt -r req-rag.txt -r req-mlops.txt
COPY agent/app ./app
COPY tp2-mcp/serveur ./serveur
COPY tp2-mcp/evaluation ./evaluation
COPY tp3-rag/rag ./rag
# l'évaluation de la recherche du TP3 (hit@3) : python -m evaluation_rag.evaluer recherche
COPY tp3-rag/evaluation ./evaluation_rag
COPY tp4-mlops/mlops ./mlops
USER 65534
ENV HOME=/tmp
EXPOSE 8080
CMD ["uvicorn", "mlops.service:app", "--host", "0.0.0.0", "--port", "8080"]
