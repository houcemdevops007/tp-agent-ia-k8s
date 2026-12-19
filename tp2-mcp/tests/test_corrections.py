"""Corrigés des défis du TP2 : top_pods (Prometheus simulé) et le nœud de validation (serveur MCP en mémoire)."""
import json
from types import SimpleNamespace as N

import pytest
from langchain_core.messages import AIMessage
from mcp.shared.memory import create_connected_server_and_client_session

from corrections import top_pods as defi1
from corrections import validation
from serveur import serveur
from test_enqueteur import ModeleScripte
from test_serveur import cluster  # noqa: F401  (fixture)


def test_top_pods(monkeypatch):
    def faux_get(url, params, timeout):
        q = params["query"]
        if q.startswith("topk"):
            assert 'namespace="demo"' in q
            res = [{"metric": {"pod": "lots-1"}, "value": [0, str(60 * 1024 * 1024)]},
                   {"metric": {"pod": "web-1"}, "value": [0, str(10 * 1024 * 1024)]}]
        else:
            res = [{"metric": {"pod": "lots-1"}, "value": [0, str(64 * 1024 * 1024)]}]
        return N(json=lambda: {"status": "success", "data": {"result": res}})
    monkeypatch.setattr(defi1.httpx, "get", faux_get)
    pods = json.loads(defi1.top_pods("demo"))
    assert pods[0] == {"pod": "lots-1", "memoire_mi": 60, "limite_mi": 64, "pourcentage_limite": 94}
    assert pods[1]["limite_mi"] is None
    assert "invalide" in defi1.top_pods('demo"} or vector(1) #')


def test_deployment_du_pod():
    assert validation.deployment_du_pod("web-689cb8d94-d7rcz") == "web"
    assert validation.deployment_du_pod("api-commandes-7f9c4-abcde") == "api-commandes"


def script():
    return [AIMessage("", tool_calls=[{"name": "decrire_pod", "args": {"namespace": "demo", "pod": "web-2-abc"}, "id": "1"}]),
            AIMessage(json.dumps({"cause": "image introuvable", "preuves": [], "action": "revenir_version_precedente",
                                  "parametres": {}, "commande_manuelle": "", "runbook": None}))]


@pytest.mark.anyio
@pytest.mark.parametrize("agent_dit, serveur_dit, attendu, patchs_attendus", [
    (True, True, "APPLIQUÉ", 1),
    (True, False, "NON APPLIQUÉ : refusé par l'utilisateur", 0),
    (False, None, "NON APPLIQUÉ : refusé au point de validation", 0),
])
async def test_point_de_validation(cluster, agent_dit, serveur_dit, attendu, patchs_attendus):  # noqa: F811
    reponses = [agent_dit, serveur_dit]

    async def demander(question):
        return reponses.pop(0)

    async with create_connected_server_and_client_session(
            serveur.mcp, elicitation_callback=validation.elicitation_clavier(demander)) as session:
        resultat = await validation.enqueter_et_valider(session, ModeleScripte(script=script()),
                                                        "Le pod demo/web-2-abc est en panne.", "demo", "web-2-abc",
                                                        demander=demander)
    assert resultat["_resultat_action"].startswith(attendu)
    assert len(cluster) == patchs_attendus
