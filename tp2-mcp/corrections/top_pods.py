"""Défi 1 — corrigé : l'outil top_pods.

À copier dans tp2-mcp/serveur/serveur.py, juste après requete_prometheus, AVEC le décorateur :

    @mcp.tool(annotations=LECTURE)
    def top_pods(namespace: str) -> str:
        ...

Ici la fonction est écrite sans décorateur pour pouvoir être testée seule (tests/test_corrections.py).
"""
import json
import os
import re

import httpx

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")


def top_pods(namespace: str) -> str:
    """Les 5 pods qui ont consommé le plus de mémoire dans un namespace sur les 15 dernières minutes
    (pic de mémoire de travail, en Mi), avec leur limite et le pourcentage atteint. Au-dessus de 90 % de la
    limite, risque d'OOMKilled ; sous 80 %, la mémoire n'est pas en cause. À utiliser quand on soupçonne un
    problème de mémoire (OOMKilled, lenteur, éviction). Le pic sur 15 minutes inclut les pods qui viennent
    d'être tués et ne consomment plus rien au moment de la question."""
    # le namespace finit dans une requête PromQL : on le valide pour qu'il ne puisse rien y injecter
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?", namespace):
        return "erreur : nom de namespace invalide"
    selecteur = f'namespace="{namespace}", container!="", image!=""'
    requetes = {
        "memoire": f"topk(5, max by (pod) (max_over_time(container_memory_working_set_bytes{{{selecteur}}}[15m])))",
        "limite": f'sum by (pod) (kube_pod_container_resource_limits{{namespace="{namespace}", resource="memory"}})',
    }
    resultats = {}
    for cle, promql in requetes.items():
        corps = httpx.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=15).json()
        if corps.get("status") != "success":
            return f"erreur Prometheus : {corps.get('error', 'réponse invalide')}"
        resultats[cle] = {s["metric"].get("pod"): float(s["value"][1]) for s in corps["data"]["result"]}
    mi = 1024 * 1024
    pods = [{"pod": pod, "memoire_mi": round(octets / mi),
             "limite_mi": round(resultats["limite"][pod] / mi) if pod in resultats["limite"] else None}
            for pod, octets in sorted(resultats["memoire"].items(), key=lambda x: -x[1])]
    for p in pods:  # pourcentage de la limite : ce qui intéresse vraiment pour un OOMKilled
        p["pourcentage_limite"] = round(100 * p["memoire_mi"] / p["limite_mi"]) if p["limite_mi"] else None
    return json.dumps(pods or "aucune mesure (namespace vide ou Prometheus sans métriques cAdvisor)",
                      ensure_ascii=False, indent=1)
