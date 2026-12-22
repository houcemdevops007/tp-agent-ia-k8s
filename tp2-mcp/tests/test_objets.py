"""decrire_objet : une panne par famille, avec les réponses JSON de l'API Kubernetes."""
import datetime as dt
import json
import pathlib
import socket
import ssl
import threading
from types import SimpleNamespace as N

import pytest
import yaml
from kubernetes import client

from serveur import objets, ressources, serveur

RACINE = pathlib.Path(__file__).resolve().parent.parent


def pod(nom, labels, pret=True, **spec):
    return {"metadata": {"name": nom, "labels": labels}, "spec": {"containers": [{"name": "c", "image": "i"}], **spec},
            "status": {"conditions": [{"type": "Ready", "status": "True" if pret else "False"}]}}


@pytest.fixture()
def api(monkeypatch):
    """api({chemin: réponse}) : tout autre chemin rend une liste vide."""
    def poser(reponses, series=()):
        def get(chemin, **params):
            if isinstance(r := reponses.get(chemin, {"items": []}), int):
                raise client.ApiException(status=r)
            return r
        monkeypatch.setattr(ressources, "_get", get)
        monkeypatch.setattr(serveur, "_series", lambda promql: list(series))
        return lambda *a: json.loads(serveur.decrire_objet(*a))
    return poser


NS = "/api/v1/namespaces/demo"


def test_service_au_mauvais_selecteur(api):
    svc = {"spec": {"selector": {"app": "boutiqe"}, "ports": [{"port": 80, "targetPort": 80}]}}
    pods = {"items": [pod("boutique-1", {"app": "boutique", "pod-template-hash": "x"})]}
    r = api({f"{NS}/services/boutique": svc, f"{NS}/pods": pods})("Service", "demo", "boutique")
    assert r["selecteur"] == {"app": "boutiqe"} and r["adresses_pretes_derriere_le_service"] == 0
    assert r["pods_du_namespace"] == [{"pod": "boutique-1", "labels": {"app": "boutique"}, "pret": True}]
    svc["spec"]["selector"] = {"app": "boutique"}
    assert "pods_du_namespace" not in api({f"{NS}/services/boutique": svc, f"{NS}/pods": pods})("Service", "demo", "boutique")


def test_deploiement_bloque_par_un_quota(api):
    apps = "/apis/apps/v1/namespaces/demo"
    dep = {"spec": {"replicas": 4, "template": pod("", {})}, "status": {"availableReplicas": 2}}
    rs = {"metadata": {"name": "c-1", "ownerReferences": [{"kind": "Deployment", "name": "c"}]}}
    evts = [{"type": "Warning", "reason": "FailedCreate", "message": f'pods "c-1-{i}" is forbidden: exceeded quota'} for i in range(3)]
    quota = {"metadata": {"name": "q"}, "status": {"hard": {"pods": "2"}, "used": {"pods": "2"}}}
    r = api({f"{apps}/deployments/c": dep, f"{apps}/replicasets": {"items": [rs]}, f"{NS}/events": {"items": evts},
             f"{NS}/resourcequotas": {"items": [quota]}})("Deployment", "demo", "c")
    assert (r["replicas_voulus"], r["replicas_disponibles"]) == (4, 2) and len(r["evenements_du_replicaset"]) == 1
    assert r["quotas_du_namespace"] == [{"quota": "q", "maximum": {"pods": "2"}, "utilise": {"pods": "2"}}]


def test_noeud_et_volume(api):
    n = {"metadata": {}, "spec": {}, "status": {"conditions": [{"type": "Ready", "status": "Unknown", "reason": "NodeStatusUnknown"}]}}
    r = api({"/api/v1/nodes/n1": n}, [{"metric": {"mountpoint": "/", "node": "n1"}, "value": [0, "91.6"]}])("Node", "", "n1")
    assert r["conditions"][0].startswith("Ready=Unknown") and r["disque_utilise"] == {"/": "92 %"} and "namespace" not in r
    pvc = {"spec": {"storageClassName": "tp-local"}, "status": {"phase": "Bound", "capacity": {"storage": "100Mi"}}}
    reponses = {f"{NS}/persistentvolumeclaims/j": pvc, "/apis/storage.k8s.io/v1/storageclasses/tp-local": {},
                f"{NS}/pods": {"items": [pod("j-1", {}, volumes=[{"persistentVolumeClaim": {"claimName": "j"}}])]}}
    r = api(reponses, [{"metric": {"persistentvolumeclaim": "j"}, "value": [0, "92"]}])("PersistentVolumeClaim", "demo", "j")
    assert r["rempli_a"] == "92 %" and r["agrandissable"] is False and r["utilise_par"] == ["j-1"]


@pytest.mark.parametrize("logs", ["ERREUR: variable BUCKET absente", None])
def test_tache_en_echec(api, monkeypatch, logs):
    monkeypatch.setattr(client, "CoreV1Api", lambda: N(read_namespaced_pod_log=lambda *a, **k: logs))
    batch = "/apis/batch/v1/namespaces/demo"
    modele = {"spec": {"containers": [{"name": "s", "image": "i", "command": ["sh", "--token=abc"]}]}}
    j = {"metadata": {"name": "s-1", "ownerReferences": [{"kind": "CronJob", "name": "s"}]}, "spec": {"template": modele},
         "status": {"failed": 1, "conditions": [{"type": "Failed", "status": "True", "reason": "BackoffLimitExceeded"}]}}
    p = {"metadata": {"name": "s-1-x"}, "spec": {}, "status": {"containerStatuses": [{"name": "s", "state": {"terminated": {"exitCode": 2}}}]}}
    voir = api({f"{batch}/cronjobs/s": {"spec": {"schedule": "*/2 * * * *", "jobTemplate": {"spec": {"template": modele}}}},
                f"{batch}/jobs": {"items": [j]}, f"{batch}/jobs/s-1": j, f"{NS}/pods": {"items": [p]}})
    for r in (voir("CronJob", "demo", "s")["dernieres_executions"][0], voir("Job", "demo", "s-1")["execution"]):
        assert r["codes_de_sortie"] == {"s": 2} and r["logs"] == (logs or "(logs vides)") and r["reussie"] is False
    assert "abc" not in json.dumps(voir("Job", "demo", "s-1")["commande"])


@pytest.fixture()
def serveur_https(tmp_path):
    """Un vrai serveur TLS local, avec un certificat autosigné qui expire dans 5 jours."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    cle, nom, t = ec.generate_private_key(ec.SECP256R1()), x509.Name.from_rfc4514_string("CN=vitrine"), dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key()).serial_number(1)
            .not_valid_before(t).not_valid_after(t + dt.timedelta(days=5, hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("vitrine.demo.svc")]), False).sign(cle, hashes.SHA256()))
    f = tmp_path / "c.pem"
    f.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + cle.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    contexte = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexte.load_cert_chain(f)
    ecoute = socket.create_server(("127.0.0.1", 0))

    def servir():
        try:
            with contexte.wrap_socket(ecoute.accept()[0], server_side=True) as c:
                c.recv(1)
        except OSError:
            pass
    threading.Thread(target=servir, daemon=True).start()
    yield ecoute.getsockname()[1]
    ecoute.close()


def test_certificat_lu_sans_les_secrets(api, monkeypatch, serveur_https):
    vrai = objets._presente
    monkeypatch.setattr(objets, "_presente", lambda hote, port: vrai("127.0.0.1", serveur_https) if (hote, port) == ("vitrine.demo.svc", 443) else 1 / 0)
    svc = {"spec": {"selector": {"app": "v"}, "ports": [{"port": 80}, {"port": 443, "name": "https"}]}}
    pods = {"items": [pod("v-1", {"app": "v"}, volumes=[{"secret": {"secretName": "vitrine-tls"}}])]}
    r = api({f"{NS}/services/vitrine": svc, f"{NS}/pods": pods})("Certificat", "demo", "vitrine")
    assert r["jours_restants"] == 5 and r["autosigne"] is True and r["noms"] == ["vitrine.demo.svc"]
    assert r["secrets_montes_par_les_pods"] == ["vitrine-tls"]


def test_refus_et_absences(api):
    api({f"{NS}/services/absent": 404})
    assert "introuvable" in serveur.decrire_objet("Service", "demo", "absent")
    for a in (("Secret", "demo", "x"), ("Service", "", "x"), ("Service", "demo", "../secrets/x"), ("Node", "", "")):
        assert serveur.decrire_objet(*a).startswith("REFUSÉ")


def test_regles_et_scenarios_coherents():
    """Chaque règle dit à l'agent de quel objet elle parle, avec un type que l'outil sait décrire."""
    doc = yaml.safe_load((RACINE / "manifests/objets/regles.yaml").read_text())
    regles = [r for g in doc["spec"]["groups"] for r in g["rules"]]
    assert {r["labels"]["objet"] for r in regles} == set(objets.TYPES) and all(r["labels"]["source"] == "tp-agent" for r in regles)
    for f in (RACINE / "manifests/scenarios").glob("1*.yaml"):
        assert all(d.get("kind") for d in yaml.safe_load_all(f.read_text()))
