"""La boucle LangGraph avec de vrais outils MCP (serveur en mémoire) et un modèle simulé qui suit un script."""
import json

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from mcp.shared.memory import create_connected_server_and_client_session

from agent import enqueteur
from serveur import serveur
from test_serveur import cluster  # noqa: F401  (fixture)


class ModeleScripte(BaseChatModel):
    """Rejoue une suite de réponses ; mémorise les outils qu'on lui a présentés."""
    script: list
    vus: list = []
    outils: list = []

    @property
    def _llm_type(self):
        return "scripte"

    def bind_tools(self, outils, **_):
        self.outils.extend(t.name for t in outils)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **_):
        self.vus.append(messages)
        return ChatResult(generations=[ChatGeneration(message=self.script.pop(0))])


@pytest.mark.anyio
async def test_boucle_react(cluster):  # noqa: F811
    modele = ModeleScripte(script=[
        AIMessage("", tool_calls=[{"name": "lister_pods_en_erreur", "args": {"namespace": "demo"}, "id": "1"}]),
        AIMessage("", tool_calls=[{"name": "decrire_pod", "args": {"namespace": "demo", "pod": "web-2-abc"}, "id": "2"},
                                  {"name": "historique_deployment", "args": {"namespace": "demo", "deployment": "web"}, "id": "3"}]),
        AIMessage("Voici ma conclusion : " + json.dumps({
            "cause": "image nginx:9.9 introuvable", "preuves": ["ImagePullBackOff (lister_pods_en_erreur)"],
            "action": "revenir_version_precedente", "parametres": {}, "commande_manuelle": "kubectl rollout undo", "runbook": None})),
    ])
    journal = []
    async with create_connected_server_and_client_session(serveur.mcp) as session:
        conclusion = await enqueteur.enqueter(session, modele, "Le pod demo/web-2-abc est en panne.", afficher=journal.append)
    assert conclusion["action"] == "revenir_version_precedente" and conclusion["_appels_outils"] == 3
    assert "redemarrer_deployment" not in modele.outils and "decrire_pod" in modele.outils  # lecture seule
    dernier_contexte = modele.vus[-1]
    assert any("nginx:1.27" in str(m.content) for m in dernier_contexte)  # le résultat de l'outil est revenu au modèle
    assert any(l.startswith("  → historique_deployment") for l in journal)


def test_conclusion_illisible_ou_action_inventee():
    assert enqueteur.extraire_conclusion("je ne sais pas")["action"] == "aucune"
    c = enqueteur.extraire_conclusion('{"cause": "x", "action": "supprimer_cluster"}')
    assert c["action"] == "aucune" and c["action_refusee"] == "supprimer_cluster"


@pytest.fixture()
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_limite_atteinte_conclusion_forcee(cluster):  # noqa: F811
    """Un modèle qui ne s'arrête pas : à la limite, l'agent ne plante pas et force une conclusion sans outils."""
    appel = lambda i: AIMessage("", tool_calls=[{"name": "lister_pods_en_erreur", "args": {"namespace": "demo"}, "id": str(i)}])
    finale = AIMessage(json.dumps({"cause": "image introuvable", "preuves": [], "action": "aucune",
                                   "parametres": {}, "commande_manuelle": "", "runbook": None}))
    modele = ModeleScripte(script=[appel(i) for i in range(3)] + [finale])  # 3 tours = 6 étapes, puis la limite
    journal = []
    async with create_connected_server_and_client_session(serveur.mcp) as session:
        conclusion = await enqueteur.enqueter(session, modele, "Le pod demo/web-2-abc est en panne.",
                                              max_etapes=6, afficher=journal.append)
    assert conclusion["_limite_atteinte"] is True and conclusion["cause"] == "image introuvable"
    assert any("limite de 6 étapes" in l for l in journal)
