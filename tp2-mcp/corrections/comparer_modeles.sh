#!/usr/bin/env bash
# Défi 2 — corrigé : même enquête, plusieurs modèles, un tableau de comparaison.
# Usage (depuis tp2-mcp, venv activé, MCP_URL et OLLAMA_URL exportés) :
#   ./corrections/comparer_modeles.sh demo web-689cb8d94-d7rcz qwen2.5:7b llama3.1:8b
# Sans modèle en argument : les modèles présents sur Ollama sont listés.
set -euo pipefail
NS=${1:?namespace}; POD=${2:?pod}; shift 2
: "${OLLAMA_URL:=http://172.16.3.60:11434}"
if [ $# -eq 0 ]; then
  echo "Modèles disponibles sur $OLLAMA_URL :"
  curl -s "$OLLAMA_URL/api/tags" | python3 -c 'import json,sys; [print("  " + m["name"]) for m in json.load(sys.stdin)["models"]]'
  exit 0
fi
mkdir -p resultats
for MODELE in "$@"; do
  fichier="resultats/$(echo "$MODELE" | tr ':/' '__').txt"
  echo "== $MODELE"
  OLLAMA_MODELE=$MODELE python -m agent.enqueteur --namespace "$NS" --pod "$POD" > "$fichier" 2>&1 || true
done
echo
python3 - "$@" <<'PY'
import json, re, sys
print(f"{'modèle':<18} {'appels':>6} {'durée s':>8}  {'action':<28} cause")
for modele in sys.argv[1:]:
    texte = open("resultats/" + modele.replace(":", "_").replace("/", "_") + ".txt").read()
    bloc = texte.split("=== Conclusion ===")[-1]
    try:
        c = json.loads(re.search(r"\{.*\}", bloc, re.S).group(0))
    except Exception:
        print(f"{modele:<18} {'—':>6} {'—':>8}  échec (voir resultats/)"); continue
    print(f"{modele:<18} {c.get('_appels_outils', '?'):>6} {c.get('_duree_s', '?'):>8}  "
          f"{c.get('action', '?'):<28} {str(c.get('cause', ''))[:70]}")
PY
echo
echo "Journaux complets : tp2-mcp/resultats/. Jugez la justesse à la main : la cause est-elle prouvée par un outil ?"
