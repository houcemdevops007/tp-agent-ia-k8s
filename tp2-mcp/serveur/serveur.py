"""Serveur MCP « k8s-incidents » : les capacités de l'agent du TP1, exposées en outils MCP.

N'importe quel client MCP (agent LangGraph du TP2, MCP Inspector, VS Code, Claude Desktop…) peut s'en servir.
- outils de LECTURE : toujours disponibles, sans effet sur le cluster ;
- outils d'ÉCRITURE : seulement si MCP_ECRITURE=true, vérifiés par les garde-fous du TP1, puis confirmés
  par l'humain (élicitation MCP) avant d'être appliqués ;
- outils ajoutés aux TP suivants : chercher_runbook (TP3, si RAG_DSN est défini),
  detecter_anomalies (TP4, si ANOMALIES_URL est défini).
"""
import json
import os
import re

import httpx
from kubernetes import client
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from app import k8s  # le code du TP1 : collecte des faits, garde-fous, actions
from serveur import objets, ressources

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")
ALERTMANAGER_URL = os.environ.get("ALERTMANAGER_URL", "http://monitoring-kube-prometheus-alertmanager.monitoring.svc:9093")
ECRITURE = os.environ.get("MCP_ECRITURE", "false").lower() == "true"
RAG_DSN = os.environ.get("RAG_DSN", "")
RESSOURCE_MAX = 5000      # caractères renvoyés par lire_ressource
ANOMALIES_URL = os.environ.get("ANOMALIES_URL", "").rstrip("/")
NAMESPACES_SYSTEME = {"kube-system", "kube-public", "kube-node-lease", "monitoring", "agent-ia", "mailpit"}
HOTES = [h for h in os.environ.get("MCP_HOTES_AUTORISES", "localhost:*,127.0.0.1:*").split(",") if h]

mcp = FastMCP(
    "k8s-incidents",
    instructions=(
        "Outils pour enquêter sur les incidents d'un cluster Kubernetes. Commencez par alertes_actives ou "
        "lister_pods_en_erreur, puis decrire_pod (un pod) ou decrire_objet (tout le reste). Ensuite : historique_deployment "
        "(image introuvable), memoire_pod et logs_pod (OOMKilled), logs_pod (plantage), "
        "et lire_ressource si la cause est ailleurs (volume, réseau, nœud, quota). Les outils d'écriture, "
        "quand ils sont activés, demandent une confirmation humaine."
    ),
    host="0.0.0.0",
    port=int(os.environ.get("PORT", "8080")),
    # TP5 : certains clients (n8n) perdent la session MCP entre deux appels ; en mode sans état, chaque requête
    # est indépendante. Contrepartie : plus d'élicitation, donc les outils d'écriture répondent « NON APPLIQUÉ ».
    stateless_http=os.environ.get("MCP_SANS_ETAT", "false").lower() == "true",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=HOTES,
                                                 allowed_origins=[f"http://{h}" for h in HOTES]),
)
LECTURE = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


def _json(donnees) -> str:
    return json.dumps(donnees, ensure_ascii=False, default=str)      # compact : chaque espace serait relu à chaque tour


def _regrouper(evenements: list[str]) -> list[str]:
    """Les événements répétés (« Pulled … in 529ms », « … in 541ms ») deviennent une ligne avec leur nombre."""
    vus: dict[str, list] = {}
    for e in evenements:
        cle = re.sub(r"\d+(\.\d+)?(ms|s|m)\b", "N", e)
        vus.setdefault(cle, [e, 0])[1] += 1
    return [e if n == 1 else f"{e} (×{n})" for e, n in vus.values()]


# ================================================================= outils de lecture

@mcp.tool(annotations=LECTURE)
def lister_pods_en_erreur(namespace: str = "") -> str:
    """Liste les pods qui ne sont pas prêts (en attente, en redémarrage, en échec).
    namespace vide = tous les namespaces applicatifs (hors namespaces système)."""
    core = k8s._core()
    pods = core.list_namespaced_pod(namespace).items if namespace else core.list_pod_for_all_namespaces().items
    resultat = []
    for p in pods:
        if p.metadata.namespace in NAMESPACES_SYSTEME or p.status.phase == "Succeeded":
            continue
        statuts = p.status.container_statuses or []
        if p.status.phase == "Running" and statuts and all(s.ready for s in statuts):
            continue
        raisons = sorted({s.state.waiting.reason for s in statuts if s.state and s.state.waiting} |
                         {s.last_state.terminated.reason for s in statuts if s.last_state and s.last_state.terminated})
        resultat.append({"namespace": p.metadata.namespace, "pod": p.metadata.name, "phase": p.status.phase,
                         "raisons": raisons, "redemarrages": sum(s.restart_count for s in statuts)})
    return _json(resultat or "aucun pod en erreur")


@mcp.tool(annotations=LECTURE)
def decrire_pod(namespace: str, pod: str) -> str:
    """Faits sur un pod : état de chaque conteneur (raison d'attente, dernier arrêt, code de sortie),
    limites de ressources, événements récents, Deployment propriétaire et dernières lignes de logs."""
    faits = k8s.faits_du_pod(namespace, pod, lignes_logs=20)
    faits["evenements"] = _regrouper(faits.get("evenements", []))
    return _json(faits)


@mcp.tool(annotations=LECTURE)
def memoire_pod(namespace: str, pod: str) -> str:
    """Tout pour choisir une limite mémoire après un OOMKilled : pour chaque conteneur, limite et demande actuelles,
    commande lancée (elle dit souvent le besoin : --vm-bytes, -Xmx, --max-old-space-size…), dernier arrêt et pic mesuré sur 1 h."""
    p = k8s._core().read_namespaced_pod(pod, namespace)
    try:
        r = httpx.get(f"{PROMETHEUS_URL}/api/v1/query", timeout=10, params={"query":
                      "max by (container) (max_over_time(container_memory_working_set_bytes"
                      f'{{namespace={json.dumps(namespace)},pod={json.dumps(pod)},container!=""}}[1h]))'})
        pics = {s["metric"].get("container"): f"{float(s['value'][1]) / 2**20:.0f}Mi" for s in r.json()["data"]["result"]}
    except (httpx.HTTPError, ValueError, KeyError):
        pics = {}
    arrets = {s.name: s.last_state.terminated.reason for s in p.status.container_statuses or [] if s.last_state and s.last_state.terminated}
    conteneurs = []
    for c in p.spec.containers:
        res = c.resources
        commande = " ".join([*(c.command or []), *(c.args or [])])[:300]
        conteneurs.append({
            "conteneur": c.name, "limite": ((res and res.limits) or {}).get("memory", "aucune"),
            "demande": ((res and res.requests) or {}).get("memory", "aucune"),
            "commande": re.sub(r"(?i)((?:pass|secret|token|key)\S*[= ])\S+", r"\1«masqué»", commande) or "celle de l'image",
            "dernier_arret": arrets.get(c.name), "pic_mesure_1h": pics.get(c.name, "aucune mesure")})
    return _json({"conteneurs": conteneurs,
                  "a_savoir": "Après un OOMKilled, le vrai besoin dépasse la limite : le pic mesuré ne peut pas la dépasser, "
                              "et un arrêt rapide peut échapper à la mesure."})


@mcp.tool(annotations=LECTURE)
def logs_pod(namespace: str, pod: str, precedent: bool = True, lignes: int = 50) -> str:
    """Dernières lignes de logs d'un pod. precedent=True lit le conteneur qui vient de planter
    (comme kubectl logs --previous) ; utile en CrashLoopBackOff."""
    lignes, erreur = max(5, min(lignes, 200)), ""
    for prec in ((True, False) if precedent else (False,)):      # pas de conteneur précédent : on lit l'actuel, sans tour de plus
        try:
            return k8s._core().read_namespaced_pod_log(pod, namespace, previous=prec, tail_lines=lignes) or "(logs vides)"
        except client.ApiException as e:
            erreur = f"logs indisponibles ({e.status}) : {e.reason}"
    return erreur


@mcp.tool(annotations=LECTURE)
def evenements_namespace(namespace: str, seulement_warnings: bool = True) -> str:
    """Les 15 derniers événements Kubernetes d'un namespace (par défaut seulement les Warning)."""
    selecteur = "type=Warning" if seulement_warnings else None
    evts = k8s._core().list_namespaced_event(namespace, field_selector=selecteur).items
    evts.sort(key=lambda e: str(e.last_timestamp or e.event_time or ""))
    return _json([f"{e.type} {e.involved_object.kind}/{e.involved_object.name} {e.reason}: {(e.message or '')[:200]}"
                  for e in evts[-15:]] or "aucun événement")


@mcp.tool(annotations=LECTURE)
def historique_deployment(namespace: str, deployment: str) -> str:
    """Révisions d'un Deployment (comme kubectl rollout history) avec les images de chaque révision."""
    dep = k8s._apps().read_namespaced_deployment(deployment, namespace)
    sel = ",".join(f"{k}={v}" for k, v in (dep.spec.selector.match_labels or {}).items())
    revisions = []
    for rs in k8s._apps().list_namespaced_replica_set(namespace, label_selector=sel).items:
        if not any(r.kind == "Deployment" and r.name == deployment for r in rs.metadata.owner_references or []):
            continue
        revisions.append({"revision": int((rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision", 0)),
                          "replicaset": rs.metadata.name, "pods_prets": rs.status.ready_replicas or 0,
                          "images": [c.image for c in rs.spec.template.spec.containers]})
    revisions.sort(key=lambda r: r["revision"])
    if revisions:
        revisions[-1]["actuelle"] = True
    return _json(revisions[-6:])


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
def requete_prometheus(promql: str) -> str:
    """Exécute une requête PromQL instantanée et renvoie au plus 20 séries (labels et valeur).
    Exemple : sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="demo"}[5m]))"""
    r = httpx.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=15)
    corps = r.json()
    if corps.get("status") != "success":
        return f"erreur Prometheus : {corps.get('error', r.status_code)}"
    series = corps["data"]["result"]
    return _json({"series": len(series), "resultats": [{"labels": s["metric"], "valeur": s.get("value", [None, None])[1]}
                                                       for s in series[:20]]})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
def alertes_actives() -> str:
    """Alertes actuellement déclenchées dans Alertmanager (nom, namespace, pod, résumé, depuis quand)."""
    r = httpx.get(f"{ALERTMANAGER_URL}/api/v2/alerts", params={"active": "true", "silenced": "false"}, timeout=10)
    alertes = [{"alerte": a["labels"].get("alertname"), "namespace": a["labels"].get("namespace"),
                "pod": a["labels"].get("pod"), "severite": a["labels"].get("severity"),
                "resume": a.get("annotations", {}).get("summary", ""), "depuis": a.get("startsAt")}
               for a in r.json() if a["labels"].get("alertname") not in ("Watchdog", "InfoInhibitor")]
    return _json(alertes or "aucune alerte active")


@mcp.tool(annotations=LECTURE)
def lire_ressource(type: str, namespace: str = "", nom: str = "") -> str:
    """Lit un objet Kubernetes AUTRE qu'un pod, quand la cause est hors du pod : volume bloqué (PersistentVolumeClaim,
    StorageClass), réseau (Service, EndpointSlice, Ingress, NetworkPolicy), nœud (Node), quota (ResourceQuota),
    contrôleur (Deployment, StatefulSet, DaemonSet, Job, CronJob, HorizontalPodAutoscaler).
    Sans nom : la liste des objets de ce type. Avec nom : l'objet et ses événements.
    Exemple : type="PersistentVolumeClaim", namespace="demo", nom="donnees"."""
    r = ressources.lire(type, namespace, nom)
    texte = r if isinstance(r, str) else _json(r)
    return texte if len(texte) <= RESSOURCE_MAX else texte[:RESSOURCE_MAX] + "\n[… tronqué]"


def _series(promql: str) -> list[dict]:
    """Prometheus pour decrire_objet : sans lui, l'outil rend quand même le reste."""
    try:
        return httpx.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=10).json()["data"]["result"]
    except (httpx.HTTPError, ValueError, KeyError):
        return []


@mcp.tool(annotations=LECTURE)
def decrire_objet(type: str, namespace: str = "", nom: str = "") -> str:
    """Tout pour diagnostiquer un objet qui n'est PAS un pod, déjà rassemblé pour être comparé :
    Service (sélecteur, labels des pods, adresses prêtes), Deployment (réplicas manquants, erreurs, quotas),
    Node (conditions, disque, mémoire ; sans namespace), PersistentVolumeClaim (remplissage, agrandissable ?),
    Job et CronJob (codes de sortie, logs), Certificat (nom = le Service HTTPS : expiration, émetteur)."""
    r = objets.decrire(type, namespace, nom, _series)
    return r if isinstance(r, str) else _json(r)[:RESSOURCE_MAX]


# ================================================================= ressource et prompt

@mcp.resource("k8s://{namespace}/deployments", mime_type="application/json")
def etat_deployments(namespace: str) -> str:
    """Résumé des Deployments d'un namespace : réplicas voulus et prêts, images."""
    deps = k8s._apps().list_namespaced_deployment(namespace).items
    return _json([{"deployment": d.metadata.name, "voulus": d.spec.replicas, "prets": d.status.ready_replicas or 0,
                   "images": [c.image for c in d.spec.template.spec.containers]} for d in deps])


@mcp.prompt()
def diagnostiquer_incident(namespace: str, pod: str) -> str:
    """Méthode d'enquête d'un SRE sur un pod en panne, à donner à un modèle."""
    return (f"Le pod {namespace}/{pod} est en panne. Enquête dans cet ordre : decrire_pod, puis logs_pod "
            f"(precedent=True) si le conteneur redémarre, puis historique_deployment si une mise à jour récente "
            f"est possible, puis chercher_runbook si l'outil existe. Ne conclus qu'à partir de faits obtenus "
            f"par les outils. Termine par : cause probable, preuves, action recommandée et commande kubectl.")


# ================================================================= outils d'écriture (confirmation humaine)

class Confirmation(BaseModel):
    confirmer: bool = Field(description="Cocher pour appliquer l'action sur le cluster")


def _faits_deployment(namespace: str, deployment: str) -> dict:
    """Les faits minimaux qu'attend k8s.valider, lus sur le Deployment."""
    dep = k8s._apps().read_namespaced_deployment(deployment, namespace)
    conteneurs = dep.spec.template.spec.containers
    return {"namespace": namespace, "deployment": deployment,
            "conteneurs": [{"nom": c.name} for c in conteneurs],
            "limites": {c.name: (c.resources.limits or {}) if c.resources else {} for c in conteneurs}}


async def _action(ctx: Context, action: str, parametres: dict, namespace: str, deployment: str) -> str:
    try:
        propres = k8s.valider(action, parametres, _faits_deployment(namespace, deployment))
    except k8s.ActionRefusee as e:
        return f"REFUSÉ par les garde-fous : {e}"
    except client.ApiException as e:
        return f"REFUSÉ : Deployment {namespace}/{deployment} illisible ({e.status})"
    try:
        reponse = await ctx.elicit(f"Appliquer « {action} » {propres} sur {namespace}/{deployment} ?", Confirmation)
    except Exception as e:  # client sans support de l'élicitation : on n'agit jamais sans confirmation
        return f"NON APPLIQUÉ : ce client ne sait pas demander de confirmation ({type(e).__name__})"
    if reponse.action != "accept" or not reponse.data or not reponse.data.confirmer:
        return "NON APPLIQUÉ : refusé par l'utilisateur"
    return "APPLIQUÉ : " + k8s.appliquer(action, propres, namespace, deployment)


if ECRITURE:
    ECRIT = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False)

    @mcp.tool(annotations=ECRIT)
    async def redemarrer_deployment(namespace: str, deployment: str, ctx: Context) -> str:
        """Redémarre les pods d'un Deployment (rollout restart). Demande une confirmation humaine."""
        return await _action(ctx, "redemarrer", {}, namespace, deployment)

    @mcp.tool(annotations=ECRIT)
    async def revenir_version_precedente(namespace: str, deployment: str, ctx: Context) -> str:
        """Remet les images de la révision précédente du Deployment. Demande une confirmation humaine."""
        return await _action(ctx, "revenir_version_precedente", {"images": k8s.images_precedentes(namespace, deployment)},
                             namespace, deployment)

    @mcp.tool(annotations=ECRIT)
    async def augmenter_memoire(namespace: str, deployment: str, conteneur: str, memoire: str, ctx: Context) -> str:
        """Change la limite mémoire d'un conteneur (ex. memoire="256Mi"). Bornée par les garde-fous ;
        demande une confirmation humaine."""
        return await _action(ctx, "augmenter_memoire", {"conteneur": conteneur, "memoire": memoire}, namespace, deployment)


# ================================================================= TP3 : recherche dans les runbooks

if RAG_DSN:
    @mcp.tool(annotations=LECTURE)
    def chercher_runbook(question: str, nombre: int = 3) -> str:
        """Cherche dans les runbooks et post-mortems de l'équipe (recherche hybride sémantique + mots-clés).
        Décrire le symptôme, par exemple : « conteneur OOMKilled code 137 limite mémoire »."""
        from rag import recherche  # module du TP3, installé dans l'image
        return _json(recherche.chercher(question, nombre=max(1, min(nombre, 5))))


# ================================================================= TP4 : détection d'anomalies

if ANOMALIES_URL:
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def detecter_anomalies(namespace: str) -> str:
        """Score d'anomalie de chaque pod d'un namespace, calculé par le modèle entraîné au TP4
        (mémoire, CPU, redémarrages). Plus le score est haut, plus le pod est atypique."""
        if not re.fullmatch(r"[a-z0-9-]{1,63}", namespace):
            return "namespace invalide"
        r = httpx.get(f"{ANOMALIES_URL}/score", params={"namespace": namespace}, timeout=30)
        return r.text


def principal() -> None:
    k8s.connecter()
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    principal()
