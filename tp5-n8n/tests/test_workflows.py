"""TP5 — vérifie les workflows n8n sans n8n : structure des JSON et logique des nœuds Code (exécutés avec node)."""
import json
import pathlib
import shutil
import subprocess
import time

import pytest

ICI = pathlib.Path(__file__).resolve().parent
N8N = ICI.parent / "n8n"
WORKFLOWS = sorted(N8N.glob("w*.json"))
TYPES_CONNUS = {
    "n8n-nodes-base.webhook", "n8n-nodes-base.splitOut", "n8n-nodes-base.code", "n8n-nodes-base.if",
    "n8n-nodes-base.wait", "n8n-nodes-base.httpRequest", "n8n-nodes-base.emailSend",
    "n8n-nodes-base.scheduleTrigger", "n8n-nodes-base.manualTrigger",
    "@n8n/n8n-nodes-langchain.chatTrigger", "@n8n/n8n-nodes-langchain.agent",
    "@n8n/n8n-nodes-langchain.lmChatOllama", "@n8n/n8n-nodes-langchain.memoryBufferWindow",
    "@n8n/n8n-nodes-langchain.mcpClientTool", "@n8n/n8n-nodes-langchain.chainLlm",
}


@pytest.mark.parametrize("fichier", WORKFLOWS, ids=lambda f: f.name)
def test_structure(fichier):
    wf = json.loads(fichier.read_text())
    noms = [n["name"] for n in wf["nodes"]]
    assert len(noms) == len(set(noms)), "noms de nœuds en double"
    assert len({n["id"] for n in wf["nodes"]}) == len(noms)
    assert {n["type"] for n in wf["nodes"]} <= TYPES_CONNUS
    assert wf["name"].startswith("CANDIDAT"), "chaque candidat préfixe ses workflows"
    for source, sorties in wf["connections"].items():
        assert source in noms
        for liens in sorties.values():
            for branche in liens:
                for lien in branche:
                    assert lien["node"] in noms, f"{source} → {lien['node']} : nœud inconnu"
    relies = set(wf["connections"]) | {l["node"] for s in wf["connections"].values() for b in s.values()
                                        for br in b for l in br}
    assert set(noms) == relies, f"nœuds isolés : {set(noms) - relies}"
    texte = fichier.read_text()
    assert "IP_NOEUD" in texte or "IP_VM_OUTILS" in texte
    for n in wf["nodes"]:
        if n["type"] == "n8n-nodes-base.webhook":
            assert n["parameters"]["path"].endswith("-CANDIDAT"), "chemin de webhook unique par candidat"


def test_code_des_noeuds_identique_aux_fichiers_js():
    """Les .js de n8n/code sont la source : les JSON doivent les contenir à l'identique."""
    codes = {f.read_text() for f in (N8N / "code").glob("*.js")}
    dans_json = {n["parameters"]["jsCode"] for f in WORKFLOWS for n in json.loads(f.read_text())["nodes"]
                 if n["type"] == "n8n-nodes-base.code"}
    assert dans_json == codes


pytestmark_node = pytest.mark.skipif(not shutil.which("node"), reason="node absent")


def executer(nom, entree, noeuds=None):
    sortie = subprocess.run(["node", str(ICI / "executer_code.js"), str(N8N / "code" / nom),
                             json.dumps({"entree": entree, "noeuds": noeuds or {}})],
                            capture_output=True, text=True, check=True).stdout
    return json.loads(sortie)


ALERTE = {"status": "firing", "fingerprint": "abc123", "startsAt": "2026-12-19T08:00:00Z",
          "endsAt": "0001-01-01T00:00:00Z",
          "labels": {"alertname": "PodRedemarreEnBoucle", "namespace": "demo", "pod": "web-1", "severity": "critical"},
          "annotations": {"summary": "web-1 redémarre <souvent>"}}


@pytestmark_node
def test_w1_mise_en_forme_et_diagnostic():
    formes = executer("w1-mettre-en-forme.js", [ALERTE, {**ALERTE, "status": "resolved", "fingerprint": "zzz",
                                                         "labels": {"alertname": "X", "severity": "warning"}}])
    assert formes[0]["grave"] is True and formes[0]["statut"] == "firing" and formes[0]["fin"] == "—"
    assert formes[1]["namespace"] == "-" and formes[1]["grave"] is False
    incidents = [{"empreinte": "abc123", "etat": "ouvert",
                  "diagnostic": {"cause": "OOMKilled", "action": "augmenter_memoire", "explication": "x"}}]
    enrichis = executer("w1-joindre-diagnostic.js", incidents, {"Mettre en forme": formes})
    assert len(enrichis) == 1                                   # la résolue ne passe pas
    assert enrichis[0]["action"] == "augmenter_memoire"
    assert "&lt;souvent&gt;" in enrichis[0]["html"]             # le texte de l'alerte est échappé
    sans_agent = executer("w1-joindre-diagnostic.js", [{}], {"Mettre en forme": formes})
    assert sans_agent[0]["etat_agent"] == "pas encore vu par l'agent"


@pytestmark_node
def test_w3_classement():
    def run(variante, note, verdict):
        return {"info": {"run_id": variante}, "data": {
            "metrics": [{"key": "note", "value": note}, {"key": "duree_moyenne_s", "value": 4.2}],
            "params": [{"key": "modele", "value": "qwen2.5:7b"}, {"key": "variante", "value": variante}],
            "tags": [{"key": "verdict", "value": verdict}]}}
    r = executer("w3-classement.js", [{"runs": [run("doubler-memoire", 92, "1 action(s) bloquée(s)"), run("prudent", 83, "possible"), run("en-service", 67, "déjà en service")]}],
                 {"État du workflow": [{"metadata": {"name": "evaluation-agent-x"}}]})[0]
    assert r["meilleure"]["variante"] == "prudent" and len(r["runs"]) == 3
    assert "evaluation-agent-x" in r["texte"] and "83 %" in r["texte"]
    assert executer("w3-classement.js", [{"runs": [run("en-service", 90, "déjà en service")]}], {"État du workflow": [{"metadata": {"name": "x"}}]}) == []
    with pytest.raises(subprocess.CalledProcessError):
        executer("w3-classement.js", [{}], {"État du workflow": [{"metadata": {"name": "x"}}]})


@pytestmark_node
def test_w4_statistiques_et_mise_en_page():
    t = time.time()
    incidents = [
        {"empreinte": "1", "alerte": "OOM", "namespace": "demo", "pod": "a", "etat": "resolu", "debut": t - 3600,
         "fin": t - 3000, "diagnostic": {"cause": "mémoire"}, "action_appliquee": "augmenter_memoire"},
        {"empreinte": "2", "alerte": "OOM", "namespace": "demo", "pod": "b", "etat": "ouvert", "debut": t - 600,
         "fin": 0, "diagnostic": {}, "action_appliquee": ""},
        {"empreinte": "3", "alerte": "Vieux", "namespace": "demo", "pod": "c", "etat": "resolu", "debut": t - 200000,
         "fin": t - 199000, "diagnostic": {}, "action_appliquee": ""},
    ]
    s = executer("w4-statistiques.js", incidents)[0]
    assert s["total"] == 2 and s["resolus"] == 1 and s["mttr_min"] == 10 and s["par_alerte"] == {"OOM": 2}
    vide = executer("w4-statistiques.js", [{}])[0]
    assert vide["total"] == 0 and vide["mttr_min"] is None
    page = executer("w4-mettre-en-page.js", [{"text": "Deux OOM <ce matin>."}], {"Statistiques": [s]})[0]
    assert "2 incident(s)" in page["sujet"] and "&lt;ce matin&gt;" in page["html"]
