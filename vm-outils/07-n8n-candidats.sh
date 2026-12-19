#!/usr/bin/env bash
# Étape 7 (TP5) — créer un compte n8n par candidat (API publique de n8n) et ajouter le lien d'invitation à sa fiche.
# Usage : N8N_API_KEY=<clé créée dans Settings → n8n API> ./07-n8n-candidats.sh candidats.txt
# Chaque ligne de candidats.txt : identifiant [email]. Sans email : <identifiant>@formation.local
set -euo pipefail
cd "$(dirname "$0")"
LISTE=${1:-candidats.txt}
: "${N8N_API_KEY:?définir N8N_API_KEY (Settings → n8n API dans n8n)}"
set -a; . ./.env; set +a
mkdir -p fiches

while read -r c email || [ -n "${c:-}" ]; do
  c=$(echo "${c:-}" | tr '[:upper:]' '[:lower:]')
  [ -z "$c" ] && continue
  case "$c" in \#*) continue ;; esac
  [[ "$c" =~ ^[a-z0-9][a-z0-9-]{1,40}$ ]] || { echo "Ignoré : $c"; continue; }
  email=${email:-$c@formation.local}
  reponse=$(curl -sS -X POST "http://localhost:5678/api/v1/users" -H "X-N8N-API-KEY: ${N8N_API_KEY}" \
    -H 'Content-Type: application/json' -d "[{\"email\": \"${email}\", \"role\": \"global:member\"}]")
  lien=$(echo "$reponse" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    u = (d[0] if isinstance(d, list) else d).get("user", {})
    print(u.get("inviteAcceptUrl") or ("déjà inscrit" if "error" in str(d).lower() else ""))
except Exception:
    print("")')
  printf "%-28s %-36s %s\n" "$c" "$email" "${lien:-voir la réponse : $reponse}"
  {
    echo
    echo "n8n (TP5)"
    echo "  Interface        : http://${IP_VM}:5678"
    echo "  Compte           : ${email}"
    echo "  Invitation       : ${lien:-demander le lien au formateur}"
    echo "  Règle            : préfixez vos workflows et vos chemins de webhook par « ${c} »"
  } >> "fiches/${c}.txt"
done < "$LISTE"
echo
echo "Liens d'invitation ajoutés aux fiches. Si un lien manque, le formateur l'obtient dans Settings → Users."
