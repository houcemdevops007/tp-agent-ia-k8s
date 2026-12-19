#!/usr/bin/env bash
# Tout supprimer (conteneurs, données, .env) pour repartir de zéro, par exemple entre deux sessions.
set -euo pipefail
cd "$(dirname "$0")"
read -r -p "Supprimer TOUTES les traces, expériences et modèles ? Taper « oui » : " r
[ "$r" = oui ] || { echo "Annulé."; exit 1; }
docker compose --env-file .env -p langfuse -f langfuse/docker-compose.yml down -v || true
docker compose --env-file .env -p mlflow   -f mlflow/docker-compose.yml   down -v || true
docker compose --env-file .env -p n8n      -f n8n/docker-compose.yml      down -v || true
rm -f .env; rm -rf fiches
echo "Fait. Recommencer avec ./02-configurer.sh"
