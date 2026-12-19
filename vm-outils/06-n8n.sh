#!/usr/bin/env bash
# Étape 6 (TP5) — ajouter n8n à la VM : complète .env si besoin (installation déjà faite), puis démarre n8n.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || { echo "Lancer d'abord ./02-configurer.sh"; exit 1; }
if ! grep -q '^N8N_ENCRYPTION_KEY=' .env; then
  {
    echo
    echo "# ---------- n8n (ajouté par 06-n8n.sh le $(date '+%d/%m/%Y %H:%M')) ----------"
    echo "N8N_IMAGE_TAG=2.49.9"
    echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)"
    echo "N8N_DB_PASSWORD=$(openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c 24)"
  } >> .env
  echo "Variables n8n ajoutées à .env (sauvegardez N8N_ENCRYPTION_KEY : sans elle, les identifiants sont perdus)."
fi
set -a; . ./.env; set +a
docker compose --env-file .env -p n8n -f n8n/docker-compose.yml up -d
printf "Attente de n8n "
fin=$((SECONDS + 240))
until curl -fsS -o /dev/null http://localhost:5678/healthz; do
  [ $SECONDS -lt $fin ] || { echo " ÉCHEC : docker logs n8n-n8n-1"; exit 1; }
  printf "."; sleep 5
done
echo " prêt"
cat <<FIN

n8n : http://${IP_VM}:5678
1. Ouvrez l'adresse et créez le compte propriétaire (formateur).
2. Settings → n8n API → Create an API key ; copiez la clé.
3. Inscrivez les candidats : N8N_API_KEY=<clé> ./07-n8n-candidats.sh candidats.txt
FIN
