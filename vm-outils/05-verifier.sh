#!/usr/bin/env bash
# Étape 5 — vérifier l'état des services, les ressources, et donner la commande de test depuis un cluster.
set -uo pipefail
cd "$(dirname "$0")"
set -a; . ./.env; set +a
ok=0
verifier() {
  if curl -fsS -o /dev/null -m 5 "$2"; then printf "  %-28s OK\n" "$1"; else printf "  %-28s ÉCHEC (%s)\n" "$1" "$2"; ok=1; fi
}
echo "Services (depuis la VM) :"
verifier "MLflow /health"            "http://localhost:5000/health"
verifier "Langfuse /api/public/health" "http://localhost:3000/api/public/health"
verifier "MLflow par l'IP de la VM"  "http://${IP_VM}:5000/health"
verifier "Langfuse par l'IP de la VM" "http://${IP_VM}:3000/api/public/health"
if grep -q '^N8N_ENCRYPTION_KEY=' .env; then
  verifier "n8n /healthz"            "http://localhost:5678/healthz"
  verifier "n8n par l'IP de la VM"   "http://${IP_VM}:5678/healthz"
fi
echo
echo "Clés du projet Langfuse :"
if curl -fsS -m 5 -u "${LANGFUSE_INIT_PROJECT_PUBLIC_KEY}:${LANGFUSE_INIT_PROJECT_SECRET_KEY}" \
     "http://localhost:3000/api/public/projects" | grep -q formation-agent-ia; then
  echo "  projet formation-agent-ia accessible avec les clés du .env : OK"
  echo "  pour les afficher : grep LANGFUSE_INIT_PROJECT .env"
else echo "  ÉCHEC : projet ou clés introuvables (premier démarrage pas terminé ?)"; ok=1; fi
echo
echo "Conteneurs :"
docker ps --format '  {{.Names}}\t{{.Status}}' | sort
echo
echo "Mémoire et disque :"
free -h | sed 's/^/  /'
df -h / | sed 's/^/  /'
echo
echo "À lancer depuis le master de chaque cluster :"
echo "  kubectl run test-outils --rm -it --image=curlimages/curl --restart=Never -- \\"
echo "    sh -c 'curl -s http://${IP_VM}:5000/health; echo; curl -s http://${IP_VM}:3000/api/public/health; echo; curl -s http://${IP_VM}:5678/healthz; echo'"
exit $ok
