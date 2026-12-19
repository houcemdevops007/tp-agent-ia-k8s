"""Les mesures qui décrivent l'état d'un pod, lues dans Prometheus. Partagé par l'entraînement et le service :
le modèle doit voir en production exactement les mêmes caractéristiques qu'à l'entraînement."""
import time

import httpx

from mlops import reglages

NOMS = ["memoire_ratio", "cpu_coeurs", "redemarrages_30m"]


def requetes(namespace: str) -> dict:
    ns = f'namespace="{namespace}"'
    return {
        # mémoire utilisée / limite (0 si pas de limite déclarée)
        "memoire_ratio": f'sum by (pod) (container_memory_working_set_bytes{{{ns}, container!="", container!="POD"}})'
                         f' / sum by (pod) (kube_pod_container_resource_limits{{{ns}, resource="memory"}})',
        "cpu_coeurs": f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{ns}, container!="", container!="POD"}}[5m]))',
        "redemarrages_30m": f'sum by (pod) (increase(kube_pod_container_status_restarts_total{{{ns}}}[30m]))',
    }


def _prom(chemin: str, params: dict) -> list:
    r = httpx.get(f"{reglages.PROMETHEUS_URL}{chemin}", params=params, timeout=60)
    corps = r.json()
    if corps.get("status") != "success":
        raise RuntimeError(f"Prometheus : {corps.get('error', r.status_code)}")
    return corps["data"]["result"]


def historique(namespace: str, heures: float, pas: str = "5m") -> list[dict]:
    """Une ligne par (pod, instant) sur la période : le jeu d'entraînement."""
    fin = time.time()
    lignes: dict[tuple, dict] = {}
    for nom, q in requetes(namespace).items():
        for serie in _prom("/api/v1/query_range", {"query": q, "start": fin - heures * 3600, "end": fin, "step": pas}):
            for t, v in serie["values"]:
                ligne = lignes.setdefault((serie["metric"].get("pod", "?"), float(t)), {})
                ligne[nom] = float(v)
    return [{"pod": p, "t": t, **{n: _propre(m.get(n)) for n in NOMS}} for (p, t), m in lignes.items()]


def maintenant(namespace: str) -> list[dict]:
    """Une ligne par pod, à l'instant présent : ce que le service note."""
    pods: dict[str, dict] = {}
    for nom, q in requetes(namespace).items():
        for serie in _prom("/api/v1/query", {"query": q}):
            pods.setdefault(serie["metric"].get("pod", "?"), {})[nom] = float(serie["value"][1])
    return [{"pod": p, **{n: _propre(m.get(n)) for n in NOMS}} for p, m in sorted(pods.items())]


def _propre(v) -> float:
    """Valeur absente, infinie (division par une limite nulle) ou NaN → 0."""
    if v is None or v != v or v in (float("inf"), float("-inf")):
        return 0.0
    return v


def matrice(lignes: list[dict]) -> list[list[float]]:
    return [[l[n] for n in NOMS] for l in lignes]
