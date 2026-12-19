#!/usr/bin/env bash
# Étape 2 — créer le fichier .env : adresse de la VM, compte formateur et tous les secrets (générés au hasard).
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .env ]; then
  echo ".env existe déjà : on le garde (changer les secrets après le premier démarrage casserait les bases)."
  echo "Pour repartir de zéro : ./reinitialiser.sh"
  exit 0
fi

ip_auto=$(hostname -I | awk '{print $1}')
read -r -p "Adresse IP de la VM vue depuis les clusters [${ip_auto}] : " IP_VM
IP_VM=${IP_VM:-$ip_auto}
read -r -p "Email du compte formateur Langfuse [formateur@efi-academy.com] : " EMAIL
EMAIL=${EMAIL:-formateur@efi-academy.com}

hex() { openssl rand -hex "$1"; }
mdp() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "$1"; }

PG=$(mdp 24); CH=$(mdp 24); REDIS=$(mdp 24); MINIO=$(mdp 24); MLDB=$(mdp 24); ADMIN=$(mdp 16)

umask 077
cat > .env <<FIN
# Généré par 02-configurer.sh le $(date '+%d/%m/%Y %H:%M'). Ne pas versionner (voir .gitignore).
IP_VM=${IP_VM}

# ---------- Langfuse ----------
LANGFUSE_IMAGE_TAG=4
NEXTAUTH_URL=http://${IP_VM}:3000
NEXTAUTH_SECRET=$(hex 32)
SALT=$(hex 32)
ENCRYPTION_KEY=$(hex 32)
TELEMETRY_ENABLED=false

POSTGRES_PASSWORD=${PG}
DATABASE_URL=postgresql://postgres:${PG}@postgres:5432/postgres
CLICKHOUSE_PASSWORD=${CH}
REDIS_AUTH=${REDIS}

MINIO_ROOT_USER=minio
MINIO_ROOT_PASSWORD=${MINIO}
LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY=${MINIO}
# adresse utilisée par les navigateurs et les SDK pour les pièces jointes
LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=http://${IP_VM}:9090
LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT=http://${IP_VM}:9090

# création automatique au premier démarrage : organisation, projet partagé, clés d'API, compte formateur
LANGFUSE_INIT_ORG_ID=efi-academy
LANGFUSE_INIT_ORG_NAME="EFI Academy"
LANGFUSE_INIT_PROJECT_ID=formation-agent-ia
LANGFUSE_INIT_PROJECT_NAME="Formation agent IA"
LANGFUSE_INIT_PROJECT_PUBLIC_KEY=pk-lf-$(hex 16)
LANGFUSE_INIT_PROJECT_SECRET_KEY=sk-lf-$(hex 16)
LANGFUSE_INIT_USER_EMAIL=${EMAIL}
LANGFUSE_INIT_USER_NAME=Formateur
LANGFUSE_INIT_USER_PASSWORD=${ADMIN}

# un candidat qui crée son compte rejoint automatiquement le projet partagé
LANGFUSE_DEFAULT_ORG_ID=efi-academy
LANGFUSE_DEFAULT_ORG_ROLE=MEMBER
LANGFUSE_DEFAULT_PROJECT_ID=formation-agent-ia
LANGFUSE_DEFAULT_PROJECT_ROLE=MEMBER
AUTH_DISABLE_SIGNUP=false

# ---------- MLflow ----------
MLFLOW_DB_PASSWORD=${MLDB}

# ---------- n8n (TP5) ----------
N8N_IMAGE_TAG=2.49.9
N8N_ENCRYPTION_KEY=$(hex 32)
N8N_DB_PASSWORD=$(mdp 24)
FIN

echo
echo ".env créé (lisible par vous seul)."
echo "Compte formateur Langfuse : ${EMAIL} / ${ADMIN}"
echo "Notez ce mot de passe maintenant. Étape suivante : ./03-demarrer.sh"
