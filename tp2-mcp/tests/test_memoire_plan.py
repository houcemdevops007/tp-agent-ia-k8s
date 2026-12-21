"""Partie 7 : mémoire longue et planification de l'enquêteur."""
import json
import time

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from mcp.shared.memory import create_connected_server_and_client_session

from agent import enqueteur_plus, memoire
from serveur import serveur
from test_enqueteur import ModeleScripte
from test_serveur import cluster  # noqa: F401  (fixture)

CONCLUSION_WEB = {"cause": "image nginx:9.9 introuvable", "preuves": ["ImagePullBackOff (decrire_pod)"],
                  "action": "revenir_version_precedente", "parametres": {}, "commande_manuelle": "kubectl -n demo rollout undo deploy/web",
                  "runbook": None}
PLAN = {"hypotheses": ["image introuvable", "registre injoignable"],
        "etapes": [{"objectif": "voir l'état du pod", "outil": "decrire_pod"},
                   {"objectif": "comparer avec la version précédente", "outil": "historique_deployment"},
                   {"objectif": "lire les logs", "outil": "outil_qui_n_existe_pas"}]}


@pytest.fixture()
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def memoire_vide(tmp_path, monkeypatch):
    monkeypatch.setattr(memoire, "FICHIER", str(tmp_path / "memoire.db"))
    monkeypatch.setattr(memoire, "AGENT_URL", "")


def test_cible_et_rappel(memoire_vide):
    assert memoire.cible_de("Le pod demo/web-6c8d9f7b4-q7xkz est en panne") == "web"
    assert memoire.cible_de("traitement-lots-7f9c8d6b5-2mvxp") == "traitement-lots"
    assert memoire.cible_de("pas de pod ici") == ""
    memoire.retenir("demo", "Le pod demo/web-6c8d9f7b4-q7xkz est en panne.", CONCLUSION_WEB)
    memoire.retenir("demo", "Le pod demo/traitement-lots-7f9c8d6b5-2mvxp est en panne.",
                    {"cause": "OOMKilled, limite 32Mi", "action": "augmenter_memoire"})
    memoire.retenir("demo", "x", {"cause": "conclusion illisible", "action": "aucune"})          # ignorée
    memoire.retenir("demo", "y", {"cause": "z", "action": "aucune", "_limite_atteinte": True})   # ignorée
    memoire.retenir("prod", "Le pod prod/web-6c8d9f7b4-aaaaa", CONCLUSION_WEB)                    # autre namespace
    r = memoire.rappeler("demo", "Le pod demo/web-5d4c3b2a1-zzzzz est en panne.")
    assert r[0]["cible"] == "web" and r[0]["action"] == "revenir_version_precedente" and len(r) == 1
    assert memoire.rappeler("recette", "Le pod recette/web-5d4c3b2a1-zzzzz") == []
    assert "HYPOTHÈSES à vérifier" in memoire.formater(r)


def test_memoire_de_l_equipe(memoire_vide, monkeypatch):
    """Les incidents du TP1 : un diagnostic jugé faux est remplacé par la vraie cause donnée par l'humain."""
    monkeypatch.setattr(memoire, "AGENT_URL", "http://agent:8080")
    incidents = [
        {"namespace": "demo", "pod": "api-commandes-5d4b8c7f6-k2l9p", "alerte": "PodCrashLoop", "etat": "resolu", "debut": time.time(),
         "diagnostic": {"cause": "mémoire insuffisante", "action": "augmenter_memoire"},
         "avis": {"note": -1, "vraie_cause": "variable DB_HOST absente", "action_attendue": "aucune"}},
        {"namespace": "demo", "pod": "api-commandes-5d4b8c7f6-zzzzz", "alerte": "PodCrashLoop", "debut": 1,
         "diagnostic": {"cause": "faux et non corrigé", "action": "redemarrer"}, "avis": {"note": -1}},
        {"namespace": "autre", "pod": "api-commandes-5d4b8c7f6-yyyyy", "diagnostic": {"cause": "x"}},
    ]
    monkeypatch.setattr(httpx, "get", lambda url, timeout=None: type("R", (), {"json": lambda self: incidents})())
    r = memoire.rappeler("demo", "Le pod demo/api-commandes-6f5e4d3c2-aaaaa redémarre en boucle.")
    assert len(r) == 1 and r[0]["cause"] == "variable DB_HOST absente" and r[0]["action"] == "aucune"
    assert "corrigé par un humain" in r[0]["source"]


def test_lire_plan_et_avancement():
    plan = enqueteur_plus.lire_plan("Voici mon plan : " + json.dumps(PLAN), {"decrire_pod", "historique_deployment"})
    assert len(plan["etapes"]) == 3 and plan["etapes"][2]["outil_connu"] is False
    texte = enqueteur_plus.avancement(plan, [1])
    assert "1/3" in texte and "Prochaine étape 2" in texte
    assert enqueteur_plus.lire_plan("pas de plan", set())["etapes"] == []


@pytest.mark.anyio
async def test_enquete_avec_plan_et_memoire(cluster, memoire_vide):  # noqa: F811
    def script():
        return [AIMessage(json.dumps(PLAN)),
                AIMessage("", tool_calls=[{"name": "decrire_pod", "args": {"namespace": "demo", "pod": "web-2-abc"}, "id": "1"}]),
                AIMessage("", tool_calls=[{"name": "historique_deployment", "args": {"namespace": "demo", "deployment": "web"}, "id": "2"}]),
                AIMessage("Conclusion : " + json.dumps(CONCLUSION_WEB))]
    consigne = "Le pod demo/web-6c8d9f7b4-q7xkz est en panne. Trouve la cause et l'action à mener."
    journal = []
    modele = ModeleScripte(script=script(), vus=[])
    async with create_connected_server_and_client_session(serveur.mcp) as session:
        c1 = await enqueteur_plus.enqueter(session, modele, consigne, afficher=journal.append)
    assert c1["action"] == "revenir_version_precedente" and c1["_appels_outils"] == 2
    assert c1["_plan"] == "2/3 étape(s) suivie(s)" and c1["_souvenirs"] == 0
    assert any(l.startswith("  ▣ plan") and "(outil inconnu)" in l for l in journal)
    contexte = modele.vus[-1]
    assert any(isinstance(m, HumanMessage) and "Ton plan" in m.content for m in contexte)
    assert any(isinstance(m, HumanMessage) and m.content.startswith("Avancement du plan : 2/3") for m in contexte)

    # seconde enquête sur un autre pod du même Deployment : le souvenir arrive dans le contexte
    modele2 = ModeleScripte(script=script(), vus=[])
    journal2 = []
    async with create_connected_server_and_client_session(serveur.mcp) as session:
        c2 = await enqueteur_plus.enqueter(session, modele2, consigne.replace("q7xkz", "b8n2m"), afficher=journal2.append)
    assert c2["_souvenirs"] == 1 and any("◆ souvenir" in l for l in journal2)
    premier_appel = modele2.vus[0]   # l'appel de planification voit déjà le souvenir
    assert any("SOUVENIRS" in str(m.content) and "revenir_version_precedente" in str(m.content) for m in premier_appel)


@pytest.mark.anyio
async def test_sans_memoire_ni_plan_equivaut_a_v1(cluster, memoire_vide):  # noqa: F811
    modele = ModeleScripte(script=[
        AIMessage("", tool_calls=[{"name": "decrire_pod", "args": {"namespace": "demo", "pod": "web-2-abc"}, "id": "1"}]),
        AIMessage(json.dumps(CONCLUSION_WEB))], vus=[])
    async with create_connected_server_and_client_session(serveur.mcp) as session:
        c = await enqueteur_plus.enqueter(session, modele, "Le pod demo/web-2-abc est en panne.",
                                          avec_memoire=False, avec_plan=False, afficher=lambda *_: None)
    assert c["_plan"] == "sans plan" and c["_appels_outils"] == 1 and memoire.rappeler("demo", "web-2-abc panne") == []
