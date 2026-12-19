#!/usr/bin/env bash
# Étape 4 — préparer chaque candidat : une expérience MLflow à son nom et une fiche de connexion.
# Usage : ./04-candidats.sh candidats.txt   (un identifiant par ligne : prenom-nom, minuscules)
set -euo pipefail
cd "$(dirname "$0")"
LISTE=${1:-candidats.txt}
[ -f "$LISTE" ] || { echo "Fichier $LISTE introuvable (modèle : candidats.exemple.txt)"; exit 1; }
set -a; . ./.env; set +a
mkdir -p fiches

creer_experience() {  # MLflow REST : crée l'expérience, ou ne fait rien si elle existe
  local reponse
  reponse=$(curl -sS -X POST http://localhost:5000/api/2.0/mlflow/experiments/create \
    -H 'Content-Type: application/json' -d "{\"name\": \"$1\"}")
  if echo "$reponse" | grep -q experiment_id; then echo "créée"
  elif echo "$reponse" | grep -q RESOURCE_ALREADY_EXISTS; then echo "existait déjà"
  else echo "ERREUR : $reponse"; return 1; fi
}

total=0
while IFS= read -r c || [ -n "$c" ]; do
  c=$(echo "$c" | awk '{print $1}' | tr '[:upper:]' '[:lower:]')   # 1re colonne : identifiant (l'email éventuel sert à 07)
  [ -z "$c" ] && continue
  case "$c" in \#*) continue ;; esac
  if ! [[ "$c" =~ ^[a-z0-9][a-z0-9-]{1,40}$ ]]; then echo "Ignoré (identifiant invalide) : $c"; continue; fi
  for exp in "tp4-${c}" "tp4-${c}-anomalies"; do
    printf "%-40s %s\n" "MLflow $exp" "$(creer_experience "$exp")"
  done
  cat > "fiches/${c}.txt" <<FIN
=== Outils partagés de la formation agent IA — ${c} ===

MLflow (TP4)
  Interface        : http://${IP_VM}:5000
  Variables        : export MLFLOW_TRACKING_URI=http://${IP_VM}:5000
  Vos expériences  : tp4-${c}   et   tp4-${c}-anomalies
  Règle            : n'écrivez que dans vos expériences.

Langfuse (TP3 et TP4)
  Interface        : http://${IP_VM}:3000
  Compte           : « Sign up » avec votre email ; vous rejoignez le projet « Formation agent IA ».
  Variables        : export LANGFUSE_HOST=http://${IP_VM}:3000
                     export LANGFUSE_PUBLIC_KEY=${LANGFUSE_INIT_PROJECT_PUBLIC_KEY}
                     export LANGFUSE_SECRET_KEY=${LANGFUSE_INIT_PROJECT_SECRET_KEY}
  Règle            : le projet est partagé ; envoyez toujours user_id="${c}" dans vos traces
                     et filtrez l'interface sur « User ID = ${c} ».

Test depuis votre cluster
  kubectl run test-outils --rm -it --image=curlimages/curl --restart=Never -- \\
    sh -c 'curl -s http://${IP_VM}:5000/health; echo; curl -s http://${IP_VM}:3000/api/public/health; echo'
FIN
  total=$((total + 1))
done < "$LISTE"
echo
echo "${total} candidat(s) préparé(s). Fiches à distribuer : $(pwd)/fiches/"
