# Serveur MCP « k8s-incidents ». Construit depuis la RACINE du dépôt :
#   docker build -f tp2-mcp/serveur/Dockerfile -t $IMAGE_MCP .
# Il réutilise le code du TP1 (agent/app) et embarque le module RAG du TP3 (activé par RAG_DSN).
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1
COPY tp2-mcp/serveur/requirements.txt req-mcp.txt
COPY tp3-rag/requirements.txt req-rag.txt
RUN pip install --no-cache-dir -r req-mcp.txt -r req-rag.txt
COPY agent/app ./app
COPY tp2-mcp/serveur ./serveur
COPY tp3-rag/rag ./rag
USER 65534
EXPOSE 8080
CMD ["python", "-m", "serveur.serveur"]
