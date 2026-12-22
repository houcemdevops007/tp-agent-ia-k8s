"""decrire_objet : l'équivalent de decrire_pod pour tout ce qui n'est pas un pod (TP2, partie 3.4).

lire_ressource rend UN objet. Or une panne se voit presque toujours en comparant deux choses : le sélecteur d'un Service et les
labels des pods, un volume et son taux de remplissage, un CronJob et les logs de sa dernière exécution. Ici, le code réunit les
éléments à comparer ; il ne conclut pas, c'est le travail du modèle.
"""
import datetime as dt
import json
import re
import socket
import ssl

from kubernetes import client

from serveur import ressources

TYPES = ("Service", "Deployment", "Node", "PersistentVolumeClaim", "Job", "CronJob", "Certificat")
MASQUE = re.compile(r"(?i)((?:pass|secret|token|key)\S*[= ])\S+")


def _liste(chemin: str, **params) -> list[dict]:
    return ressources._get(chemin, limit=200, **params).get("items") or []


def _evenements(type_: str, ns: str, nom: str) -> list[str]:
    chemin = f"/api/v1/namespaces/{ns}/events" if ns else "/api/v1/events"
    vus = {}
    for e in _liste(chemin, fieldSelector=f"involvedObject.kind={type_},involvedObject.name={nom}"):
        texte = f"{e.get('type')} {e.get('reason')}: {(e.get('message') or '').removeprefix('(combined from similar events): ')[:300]}"
        vus[re.sub(r'"[^"]*"', "", texte)] = texte      # le même message pour dix pods différents : une seule ligne
    return list(vus.values())[-5:]


def _conditions(objet: dict) -> list[str]:
    return [f"{c['type']}={c['status']} {c.get('reason', '')}: {(c.get('message') or '')[:250]}"
            for c in (objet.get("status") or {}).get("conditions") or []]


def _pret(pod: dict) -> bool:
    return any(c["type"] == "Ready" and c["status"] == "True" for c in (pod.get("status") or {}).get("conditions") or [])


def _pourcents(prom, promql: str, label: str) -> dict:
    """{valeur du label: « 91 % »}, ou un dictionnaire vide si Prometheus ne répond pas."""
    return {s["metric"].get(label, "?"): f"{float(s['value'][1]):.0f} %" for s in prom(promql)}


# ----------------------------------------------------------------- un type = une fonction

def service(ns: str, nom: str, prom) -> dict:
    s = ressources._get(f"/api/v1/namespaces/{ns}/services/{nom}")
    selecteur = s["spec"].get("selector") or {}
    pods = [p for p in _liste(f"/api/v1/namespaces/{ns}/pods")      # un Service ne vise jamais les pods d'une tâche
            if not any(o["kind"] == "Job" for o in p["metadata"].get("ownerReferences") or [])]
    etiquettes = lambda p: {k: v for k, v in (p["metadata"].get("labels") or {}).items() if k != "pod-template-hash"}  # noqa: E731
    choisis = [p for p in pods if selecteur and selecteur.items() <= etiquettes(p).items()]
    tranches = _liste(f"/apis/discovery.k8s.io/v1/namespaces/{ns}/endpointslices", labelSelector=f"kubernetes.io/service-name={nom}")
    prets = sum((e.get("conditions") or {}).get("ready") is not False for t in tranches for e in t.get("endpoints") or [])
    r = {"selecteur": selecteur, "ports": [{"port": p["port"], "targetPort": p.get("targetPort")} for p in s["spec"].get("ports") or []],
         "adresses_pretes_derriere_le_service": prets,
         "pods_choisis_par_le_selecteur": [{"pod": p["metadata"]["name"], "pret": _pret(p),
                                            "ports_du_conteneur": [x["containerPort"] for c in p["spec"]["containers"] for x in c.get("ports") or []]}
                                           for p in choisis[:10]]}
    if not choisis:      # à comparer avec le sélecteur : c'est ici que la faute de frappe se voit
        r["pods_du_namespace"] = [{"pod": p["metadata"]["name"], "labels": etiquettes(p), "pret": _pret(p)} for p in pods[:15]]
    return r


def deployment(ns: str, nom: str, prom) -> dict:
    d = ressources._get(f"/apis/apps/v1/namespaces/{ns}/deployments/{nom}")
    rs = [r for r in _liste(f"/apis/apps/v1/namespaces/{ns}/replicasets")
          if any(o["kind"] == "Deployment" and o["name"] == nom for o in r["metadata"].get("ownerReferences") or [])]
    actuel = max(rs, key=lambda r: int(r["metadata"].get("annotations", {}).get("deployment.kubernetes.io/revision", 0)), default=None)
    st = d.get("status") or {}
    r = {"replicas_voulus": d["spec"].get("replicas"), "replicas_disponibles": st.get("availableReplicas", 0), "conditions": _conditions(d),
         "ressources_par_pod": {c["name"]: c.get("resources") or "aucune" for c in d["spec"]["template"]["spec"]["containers"]},
         "evenements_du_replicaset": _evenements("ReplicaSet", ns, actuel["metadata"]["name"]) if actuel else []}
    if "quota" in json.dumps(r, ensure_ascii=False).lower():
        r["quotas_du_namespace"] = [{"quota": q["metadata"]["name"], "maximum": (q.get("status") or {}).get("hard"),
                                     "utilise": (q.get("status") or {}).get("used")} for q in _liste(f"/api/v1/namespaces/{ns}/resourcequotas")]
    return r


def noeud(ns: str, nom: str, prom) -> dict:
    n = ressources._get(f"/api/v1/nodes/{nom}")
    pods = _liste("/api/v1/pods", fieldSelector=f"spec.nodeName={nom}")
    ip = f'max by (node, internal_ip) (kube_node_info{{node={json.dumps(nom)}}})'
    sur = lambda m: f'label_replace({m}, "internal_ip", "$1", "instance", "(.*):[0-9]+") * on (internal_ip) group_left (node) {ip}'  # noqa: E731
    disque = 'max by (instance, mountpoint) (100 * (1 - node_filesystem_avail_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs"} / node_filesystem_size_bytes))'
    memoire = '100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)'
    return {"conditions": _conditions(n), "bloque_aux_nouveaux_pods": bool(n["spec"].get("unschedulable")),
            "taints": [f"{t['key']}:{t['effect']}" for t in n["spec"].get("taints") or []],
            "nombre_de_pods": len(pods), "disque_utilise": _pourcents(prom, sur(disque), "mountpoint") or "aucune mesure",
            "memoire_utilisee": next(iter(_pourcents(prom, sur(memoire), "node").values()), "aucune mesure"),
            "creation": n["metadata"].get("creationTimestamp")}


def volume(ns: str, nom: str, prom) -> dict:
    v = ressources._get(f"/api/v1/namespaces/{ns}/persistentvolumeclaims/{nom}")
    classe = v["spec"].get("storageClassName") or ""
    try:
        extensible = bool(ressources._get(f"/apis/storage.k8s.io/v1/storageclasses/{classe}").get("allowVolumeExpansion")) if classe else False
    except client.ApiException:
        extensible = f"StorageClass « {classe} » introuvable"
    cle = f'{{namespace={json.dumps(ns)},persistentvolumeclaim={json.dumps(nom)}}}'
    rempli = _pourcents(prom, f"max by (persistentvolumeclaim) (100 * kubelet_volume_stats_used_bytes{cle} / kubelet_volume_stats_capacity_bytes{cle})",
                        "persistentvolumeclaim")
    return {"etat": (v.get("status") or {}).get("phase"), "taille": (v.get("status") or {}).get("capacity", {}).get("storage"),
            "rempli_a": rempli.get(nom, "aucune mesure"), "classe": classe, "agrandissable": extensible,
            "utilise_par": [p["metadata"]["name"] for p in _liste(f"/api/v1/namespaces/{ns}/pods")
                            if any((x.get("persistentVolumeClaim") or {}).get("claimName") == nom for x in p["spec"].get("volumes") or [])]}


def _execution(ns: str, job: dict) -> dict:
    """Une exécution : réussie ou non, code de sortie, dernières lignes de logs."""
    nom, st = job["metadata"]["name"], job.get("status") or {}
    r = {"job": nom, "debut": st.get("startTime"), "reussie": bool(st.get("succeeded")), "echecs": st.get("failed", 0), "conditions": _conditions(job)}
    pods = _liste(f"/api/v1/namespaces/{ns}/pods", labelSelector=f"job-name={nom}")
    if pods and not r["reussie"]:
        p = max(pods, key=lambda x: x["metadata"].get("creationTimestamp") or "")
        r["pod"] = p["metadata"]["name"]
        r["codes_de_sortie"] = {c["name"]: (c.get("state") or {})["terminated"]["exitCode"]
                                for c in (p.get("status") or {}).get("containerStatuses") or [] if "terminated" in (c.get("state") or {})}
        try:
            r["logs"] = (client.CoreV1Api().read_namespaced_pod_log(r["pod"], ns, tail_lines=20) or "(logs vides)")[-1500:]
        except client.ApiException as e:
            r["logs"] = f"indisponibles ({e.status})"
    return r


def _commande(modele: dict) -> dict:
    return {c["name"]: MASQUE.sub(r"\1«masqué»", " ".join([*(c.get("command") or []), *(c.get("args") or [])])[:500]) or f"celle de l'image {c['image']}"
            for c in modele["spec"]["containers"]}


def job(ns: str, nom: str, prom) -> dict:
    j = ressources._get(f"/apis/batch/v1/namespaces/{ns}/jobs/{nom}")
    return {"commande": _commande(j["spec"]["template"]), "essais_permis": j["spec"].get("backoffLimit"), "execution": _execution(ns, j)}


def cronjob(ns: str, nom: str, prom) -> dict:
    c = ressources._get(f"/apis/batch/v1/namespaces/{ns}/cronjobs/{nom}")
    jobs = [j for j in _liste(f"/apis/batch/v1/namespaces/{ns}/jobs")
            if any(o["kind"] == "CronJob" and o["name"] == nom for o in j["metadata"].get("ownerReferences") or [])]
    jobs.sort(key=lambda j: j["metadata"].get("creationTimestamp") or "")
    return {"horaire": c["spec"]["schedule"], "suspendu": bool(c["spec"].get("suspend")),
            "derniere_reussite": (c.get("status") or {}).get("lastSuccessfulTime", "aucune"),
            "commande": _commande(c["spec"]["jobTemplate"]["spec"]["template"]), "dernieres_executions": [_execution(ns, j) for j in jobs[-2:]]}


def _presente(hote: str, port: int) -> bytes:
    """Le certificat que le serveur présente, comme le verrait un navigateur (sans le valider : on veut justement l'examiner)."""
    contexte = ssl.create_default_context()
    contexte.check_hostname, contexte.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection((hote, port), timeout=5) as s, contexte.wrap_socket(s, server_hostname=hote) as tls:
        return tls.getpeercert(binary_form=True)


def certificat(ns: str, nom: str, prom) -> dict:
    """On regarde le certificat PRÉSENTÉ par le Service : aucun droit de lire les Secrets n'est nécessaire."""
    from cryptography import x509
    s = ressources._get(f"/api/v1/namespaces/{ns}/services/{nom}")
    ports = s["spec"].get("ports") or []
    port = next((p["port"] for p in ports if p["port"] in (443, 8443, 6443) or p.get("name") == "https"), ports[0]["port"])
    try:
        cert = x509.load_der_x509_certificate(_presente(f"{nom}.{ns}.svc", port))
    except (OSError, ValueError) as e:
        return {"port": port, "erreur": f"pas de certificat lisible : {type(e).__name__} : {e}"}
    try:
        noms = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        noms = []
    selecteur = s["spec"].get("selector") or {}
    pods = [p for p in _liste(f"/api/v1/namespaces/{ns}/pods") if selecteur and selecteur.items() <= (p["metadata"].get("labels") or {}).items()]
    return {"port": port, "sujet": cert.subject.rfc4514_string(), "noms": noms, "emetteur": cert.issuer.rfc4514_string(),
            "autosigne": cert.subject == cert.issuer, "expire_le": cert.not_valid_after_utc.strftime("%Y-%m-%d %H:%M UTC"),
            "jours_restants": (cert.not_valid_after_utc - dt.datetime.now(dt.timezone.utc)).days,
            "secrets_montes_par_les_pods": sorted({v["secret"]["secretName"] for p in pods for v in p["spec"].get("volumes") or [] if "secret" in v}),
            "gere_par_cert_manager": "cert-manager" in cert.issuer.rfc4514_string().lower() or None}


FONCTIONS = dict(zip(TYPES, (service, deployment, noeud, volume, job, cronjob, certificat)))


def decrire(type_: str, ns: str, nom: str, prom) -> dict | str:
    """prom(promql) → liste de séries ; liste vide si Prometheus est absent."""
    if type_ not in FONCTIONS:
        return f"REFUSÉ : type « {type_[:40]} » inconnu. Types possibles : {', '.join(TYPES)} (pour un pod : decrire_pod)"
    if not ressources.NOM.fullmatch(nom or "") or (type_ != "Node" and not ressources.NOM.fullmatch(ns or "")):
        return "REFUSÉ : nom ou namespace absent ou invalide"
    ns = "" if type_ == "Node" else ns
    try:
        r = FONCTIONS[type_](ns, nom, prom)
    except client.ApiException as e:
        return f"{type_} {nom} illisible ({e.status}) : " + ("introuvable" if e.status == 404 else e.reason or "")
    r = {"type": type_, "namespace": ns, "nom": nom, **r}
    if type_ != "Certificat":
        r["evenements"] = _evenements(type_, ns, nom)
    return {k: v for k, v in r.items() if v not in (None, "", [])}
