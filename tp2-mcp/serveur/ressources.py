"""lire_ressource : un accès générique à l'API Kubernetes, mais borné par NOTRE code (TP2, partie 2 bis).

Un serveur « tout Kubernetes » laisse le modèle lire n'importe quel objet, tel que l'API le renvoie.
Ici, trois limites sont écrites dans le code, et une quatrième dans le RBAC du serveur (manifests/serveur-mcp.yaml) :
  1. une liste fermée de types (ni Secret, ni ConfigMap) ;
  2. un nettoyage : on retire ce qui n'aide pas le diagnostic, et les valeurs des variables sensibles ;
  3. une taille maximale : un petit modèle se perd dans 300 lignes de YAML.
"""
import json
import re

from kubernetes import client

from app import k8s

# type → (chemin de l'API, dans un namespace ?)
TYPES = {
    "Service": ("/api/v1", "services", True),
    "PersistentVolumeClaim": ("/api/v1", "persistentvolumeclaims", True),
    "PersistentVolume": ("/api/v1", "persistentvolumes", False),
    "StorageClass": ("/apis/storage.k8s.io/v1", "storageclasses", False),
    "Node": ("/api/v1", "nodes", False),
    "ResourceQuota": ("/api/v1", "resourcequotas", True),
    "Deployment": ("/apis/apps/v1", "deployments", True),
    "StatefulSet": ("/apis/apps/v1", "statefulsets", True),
    "DaemonSet": ("/apis/apps/v1", "daemonsets", True),
    "Job": ("/apis/batch/v1", "jobs", True),
    "CronJob": ("/apis/batch/v1", "cronjobs", True),
    "Ingress": ("/apis/networking.k8s.io/v1", "ingresses", True),
    "NetworkPolicy": ("/apis/networking.k8s.io/v1", "networkpolicies", True),
    "EndpointSlice": ("/apis/discovery.k8s.io/v1", "endpointslices", True),
    "HorizontalPodAutoscaler": ("/apis/autoscaling/v2", "horizontalpodautoscalers", True),
}
NOM = re.compile(r"[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?")
SENSIBLE = re.compile(r"pass|secret|token|key|cle|credential|dsn", re.I)
BRUIT = {"managedFields", "uid", "resourceVersion", "generation", "selfLink", "creationTimestamp", "ownerReferences",
         "images", "nodeInfo"}                       # Node : la liste des images fait des milliers de caractères
LISTE_MAX = 40


def _get(chemin: str, **params) -> dict:
    """GET brut sur l'API, avec le jeton du ServiceAccount : c'est le RBAC qui a le dernier mot."""
    api = k8s._core().api_client
    requete = api.param_serialize("GET", chemin, query_params=list(params.items()), auth_settings=["BearerToken"],
                                  header_params={"Accept": "application/json"})
    reponse = api.call_api(*requete, _request_timeout=15)
    corps = reponse.read()
    if not 200 <= reponse.status < 300:
        raise client.ApiException(status=reponse.status, reason=reponse.reason)
    return json.loads(corps)


def nettoyer(objet):
    """Retire le bruit et les valeurs des variables d'environnement au nom sensible."""
    if isinstance(objet, list):
        return [nettoyer(x) for x in objet]
    if not isinstance(objet, dict):
        return objet
    if set(objet) >= {"name", "value"} and SENSIBLE.search(str(objet["name"])):
        return {**objet, "value": "«masqué»"}
    propre = {k: nettoyer(v) for k, v in objet.items() if k not in BRUIT}
    if isinstance(propre.get("annotations"), dict):
        propre["annotations"] = {k: v for k, v in propre["annotations"].items() if "last-applied" not in k}
    return {k: v for k, v in propre.items() if v not in ({}, [], None)}


def _resume(o: dict) -> dict:
    """Une ligne par objet, pour les listes."""
    st = o.get("status") or {}
    etat = st.get("phase") or next((f"{c['type']}={c['status']}" for c in st.get("conditions") or []
                                    if c.get("type") in ("Ready", "Available", "Complete", "Failed")), None)
    r = {"nom": o["metadata"]["name"], "namespace": o["metadata"].get("namespace"), "etat": etat}
    if o["metadata"].get("annotations", {}).get("storageclass.kubernetes.io/is-default-class") == "true":
        r["defaut"] = True
    return {k: v for k, v in r.items() if v}


def lire(type_: str, namespace: str, nom: str) -> dict | str:
    if type_ not in TYPES:
        return f"REFUSÉ : type « {type_} » non autorisé. Types possibles : {', '.join(TYPES)}"
    for valeur in (namespace, nom):
        if valeur and not NOM.fullmatch(valeur):       # ces valeurs entrent dans un chemin d'URL
            return f"REFUSÉ : nom invalide « {valeur[:60]} »"
    base, pluriel, dans_ns = TYPES[type_]
    if dans_ns and nom and not namespace:
        return f"REFUSÉ : préciser le namespace pour lire un {type_}"
    chemin = base + (f"/namespaces/{namespace}" if dans_ns and namespace else "") + f"/{pluriel}"
    try:
        if not nom:
            objets = _get(chemin, limit=LISTE_MAX)["items"]
            return {"type": type_, "objets": [_resume(o) for o in objets]} if objets else f"aucun {type_} trouvé"
        objet = nettoyer(_get(f"{chemin}/{nom}"))
    except client.ApiException as e:
        return f"{type_} illisible ({e.status}) : " + ("introuvable" if e.status == 404 else e.reason or "")
    evts = []
    try:      # la raison d'un blocage est presque toujours dans les événements de l'objet
        for e in k8s._core().list_event_for_all_namespaces(
                field_selector=f"involvedObject.kind={type_},involvedObject.name={nom}", limit=20).items:
            if not namespace or e.metadata.namespace == namespace:
                evts.append(f"{e.type} {e.reason}: {(e.message or '')[:300]}")
    except client.ApiException:
        pass
    return {"objet": objet, "evenements": list(dict.fromkeys(evts))[-5:]}
