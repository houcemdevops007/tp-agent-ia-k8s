"""Le serveur MCP testé avec un vrai client MCP en mémoire ; l'API Kubernetes est simulée."""
import json
from types import SimpleNamespace as N

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ElicitResult

from app import k8s
from serveur import serveur


def conteneur(nom, image, limite="32Mi"):
    return N(name=nom, image=image, resources=N(limits={"memory": limite}))


@pytest.fixture()
def cluster(monkeypatch):
    patchs = []
    pods = [
        N(metadata=N(namespace="demo", name="web-2-abc"), status=N(phase="Pending", container_statuses=[
            N(ready=False, restart_count=0, state=N(waiting=N(reason="ImagePullBackOff")), last_state=None)])),
        N(metadata=N(namespace="demo", name="ok-1"), status=N(phase="Running", container_statuses=[
            N(ready=True, restart_count=0, state=N(waiting=None), last_state=None)])),
        N(metadata=N(namespace="kube-system", name="coredns"), status=N(phase="Pending", container_statuses=[])),
    ]
    dep = N(spec=N(selector=N(match_labels={"app": "web"}), template=N(spec=N(containers=[conteneur("web", "nginx:9.9")]))))

    def rs(nom, rev, image):
        return N(metadata=N(name=nom, annotations={"deployment.kubernetes.io/revision": str(rev)},
                            owner_references=[N(kind="Deployment", name="web")]),
                 status=N(ready_replicas=0), spec=N(template=N(spec=N(containers=[conteneur("web", image)]))))

    class Core:
        def list_namespaced_pod(self, ns): return N(items=[p for p in pods if p.metadata.namespace == ns])
        def list_pod_for_all_namespaces(self): return N(items=pods)
        def read_namespaced_pod_log(self, pod, ns, previous, tail_lines): return "ERREUR FATALE: DB_HOST absente"
        def list_namespaced_event(self, ns, field_selector=None):
            return N(items=[N(type="Warning", reason="Failed", message="image introuvable", last_timestamp="2026",
                              event_time=None, involved_object=N(kind="Pod", name="web-2-abc"))])

    class Apps:
        def read_namespaced_deployment(self, nom, ns): return dep
        def list_namespaced_replica_set(self, ns, label_selector): return N(items=[rs("web-2", 2, "nginx:9.9"), rs("web-1", 1, "nginx:1.27")])
        def list_namespaced_deployment(self, ns):
            return N(items=[N(metadata=N(name="web"), spec=N(replicas=2, template=dep.spec.template), status=N(ready_replicas=0))])
        def patch_namespaced_deployment(self, nom, ns, corps): patchs.append((nom, ns, corps))

    monkeypatch.setattr(k8s, "_core", Core)
    monkeypatch.setattr(k8s, "_apps", Apps)
    monkeypatch.setattr(k8s, "faits_du_pod", lambda ns, pod, lignes_logs=40: {"namespace": ns, "pod": pod, "deployment": "web"})
    return patchs


def texte(resultat):
    return resultat.content[0].text


@pytest.mark.anyio
async def test_outils_de_lecture(cluster):
    async with create_connected_server_and_client_session(serveur.mcp) as s:
        noms = {t.name for t in (await s.list_tools()).tools}
        assert {"lister_pods_en_erreur", "decrire_pod", "logs_pod", "historique_deployment", "alertes_actives",
                "redemarrer_deployment", "revenir_version_precedente", "augmenter_memoire"} <= noms
        lecture = {t.name: t.annotations.readOnlyHint for t in (await s.list_tools()).tools}
        assert lecture["decrire_pod"] is True and lecture["revenir_version_precedente"] is False

        pods = json.loads(texte(await s.call_tool("lister_pods_en_erreur", {})))
        assert [p["pod"] for p in pods] == ["web-2-abc"] and pods[0]["raisons"] == ["ImagePullBackOff"]
        hist = json.loads(texte(await s.call_tool("historique_deployment", {"namespace": "demo", "deployment": "web"})))
        assert [h["images"] for h in hist] == [["nginx:1.27"], ["nginx:9.9"]]
        assert "DB_HOST" in texte(await s.call_tool("logs_pod", {"namespace": "demo", "pod": "x"}))
        ressource = await s.read_resource("k8s://demo/deployments")
        assert json.loads(ressource.contents[0].text)[0]["deployment"] == "web"
        prompt = await s.get_prompt("diagnostiquer_incident", {"namespace": "demo", "pod": "web-2-abc"})
        assert "decrire_pod" in prompt.messages[0].content.text


@pytest.mark.anyio
async def test_ecriture_confirmee_refusee_et_bornee(cluster):
    reponses = []

    async def humain(contexte, params):
        reponses.append(params.message)
        return ElicitResult(action="accept", content={"confirmer": True}) if len(reponses) == 1 else ElicitResult(action="decline")

    async with create_connected_server_and_client_session(serveur.mcp, elicitation_callback=humain) as s:
        r = texte(await s.call_tool("revenir_version_precedente", {"namespace": "demo", "deployment": "web"}))
        assert r.startswith("APPLIQUÉ") and "nginx:1.27" in reponses[0]
        assert cluster[0][2]["spec"]["template"]["spec"]["containers"] == [{"name": "web", "image": "nginx:1.27"}]
        r = texte(await s.call_tool("redemarrer_deployment", {"namespace": "demo", "deployment": "web"}))
        assert r == "NON APPLIQUÉ : refusé par l'utilisateur" and len(cluster) == 1
        r = texte(await s.call_tool("augmenter_memoire", {"namespace": "demo", "deployment": "web", "conteneur": "web", "memoire": "64Gi"}))
        assert r.startswith("REFUSÉ par les garde-fous") and len(reponses) == 2  # refusé AVANT de demander à l'humain
        r = texte(await s.call_tool("redemarrer_deployment", {"namespace": "kube-system", "deployment": "coredns"}))
        assert "protégé" in r


@pytest.mark.anyio
async def test_client_sans_elicitation(cluster):
    async with create_connected_server_and_client_session(serveur.mcp) as s:
        r = texte(await s.call_tool("redemarrer_deployment", {"namespace": "demo", "deployment": "web"}))
        assert r.startswith("NON APPLIQUÉ") and cluster == []


@pytest.fixture()
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_outils_des_tp3_et_tp4(monkeypatch):
    """chercher_runbook (TP3) et detecter_anomalies (TP4) n'apparaissent que si leur variable est définie."""
    import importlib

    from rag import recherche
    monkeypatch.setenv("RAG_DSN", "postgresql://x")
    monkeypatch.setenv("ANOMALIES_URL", "http://anomalies:8080")
    monkeypatch.setattr(recherche, "chercher", lambda q, nombre=3: [{"source": "rb-02-oomkilled.md", "question": q}])
    module = importlib.reload(serveur)
    try:
        async with create_connected_server_and_client_session(module.mcp) as s:
            noms = {t.name for t in (await s.list_tools()).tools}
            assert {"chercher_runbook", "detecter_anomalies"} <= noms
            r = json.loads(texte(await s.call_tool("chercher_runbook", {"question": "OOMKilled"})))
            assert r[0]["source"] == "rb-02-oomkilled.md"
            assert texte(await s.call_tool("detecter_anomalies", {"namespace": "Demo; rm"})) == "namespace invalide"
    finally:
        monkeypatch.delenv("RAG_DSN")
        monkeypatch.delenv("ANOMALIES_URL")
        importlib.reload(serveur)
