#!/usr/bin/env bash
# Étape 3 — démarrer Langfuse et MLflow, puis attendre qu'ils répondent.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || { echo "Lancer d'abord ./02-configurer.sh"; exit 1; }
set -a; . ./.env; set +a

lf()  { docker compose --env-file .env -p langfuse -f langfuse/docker-compose.yml "$@"; }
mlf() { docker compose --env-file .env -p mlflow   -f mlflow/docker-compose.yml   "$@"; }

echo "Téléchargement des images (5 à 10 minutes la première fois)…"
lf pull -q
mlf build -q
lf up -d
mlf up -d
if grep -q '^N8N_ENCRYPTION_KEY=' .env; then
  docker compose --env-file .env -p n8n -f n8n/docker-compose.yml up -d
fi

attendre() {  # nom, url, délai max en secondes
  local fin=$((SECONDS + $3))
  printf "Attente de %s " "$1"
  until curl -fsS -o /dev/null "$2"; do
    [ $SECONDS -lt $fin ] || { echo " ÉCHEC"; return 1; }
    printf "."; sleep 5
  done
  echo " prêt"
}
attendre "MLflow"   "http://localhost:5000/health" 180
attendre "Langfuse" "http://localhost:3000/api/public/health" 420   # migrations au premier démarrage

echo
echo "Langfuse : http://${IP_VM}:3000   (compte formateur : ${LANGFUSE_INIT_USER_EMAIL})"
echo "MLflow   : http://${IP_VM}:5000"
if grep -q '^N8N_ENCRYPTION_KEY=' .env; then
  echo "n8n      : http://${IP_VM}:5678   (premier accès : créer le compte propriétaire)"
fi
echo "Étape suivante : ./04-candidats.sh candidats.txt"
