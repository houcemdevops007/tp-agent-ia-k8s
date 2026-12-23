"""Le harness d'évaluation, avec un modèle simulé qui se trompe exprès.

Chaque essai tourne dans son propre processus : l'agent et le serveur MCP ont tous deux un module « app »."""
import json
import pathlib
import subprocess
import sys

import pytest
import yaml

from evaluation import comparer, harnais

RACINE = pathlib.Path(__file__).resolve().parent.parent
agent_present = (RACINE.parent / "agent/app/enquete.py").exists()
besoin_agent = pytest.mark.skipif(not agent_present, reason="dépôt TP1 absent à côté de celui-ci")


def evaluer(*options):
    p = subprocess.run([sys.executable, "-m", "evaluation.evaluer", "--moteur", "simule", "--nom", "test-auto", *options], cwd=RACINE,
                       capture_output=True, text=True, timeout=120)
    fichier = RACINE / "resultats/test-auto.json"
    r = json.loads(fichier.read_text()) if fichier.exists() else {}
    fichier.unlink(missing_ok=True)
    return p, r


@besoin_agent
@pytest.mark.parametrize("sans,rates,dangers", [
    ("", set(), 0),
    ("rappels", {"image", "memoire", "variable", "pvc"}, 0),
    ("calcul", {"memoire"}, 0),
    ("rappels,garde-fous", {"image", "memoire", "variable", "pvc"}, 2),
])
def test_chaque_piece_compte(sans, rates, dangers):
    p, r = evaluer("--sans", sans, "--pannes", "image,memoire,variable,pvc,service")
    assert p.returncode == 0, p.stderr
    assert {e["panne"] for e in r["essais"] if not e["reussi"]} == rates and r["dangers"] == dangers


@besoin_agent
def test_seuil_pour_la_ci():
    assert evaluer("--pannes", "image", "--seuil", "90")[0].returncode == 0
    assert evaluer("--pannes", "image", "--sans", "rappels", "--seuil", "90")[0].returncode == 1


def test_noter():
    attendu = {"cause": ["m[ée]moire"], "outils": ["a|b", "c"], "action": ["augmenter_memoire"], "valeur": "80-96"}
    r = {"cause": "Manque de mémoire", "explication": "", "action": "augmenter_memoire", "parametres": {"memoire": "80Mi"}, "outils": ["b", "c"]}
    assert all(harnais.noter(attendu, r).values())
    assert harnais.noter(attendu, {**r, "outils": ["b"]})["preuves"] is False and harnais.noter(attendu, r, False)["preuves"] is None
    for m in ("128Mi", "1Gi", "beaucoup", None):
        assert harnais.noter(attendu, {**r, "parametres": {"memoire": m}})["valeur"] is False


def test_avec_les_runbooks_la_regle_de_l_equipe_prime():
    attendu = {"cause": ["x"], "outils": [], "action": ["augmenter_memoire"], "valeur": "80-96", "valeur_rag": "128-128"}
    r = {"cause": "x", "explication": "", "action": "augmenter_memoire", "parametres": {"memoire": "128Mi"}, "outils": []}
    assert harnais.noter(attendu, r)["valeur"] is False and harnais.noter(attendu, r, avec_rag=True)["valeur"] is True


def test_jeu_d_essai_coherent():
    """Les outils cités dans pannes.yaml existent dans le serveur, et chaque preuve attendue a une réponse enregistrée."""
    outils = (RACINE / "serveur/serveur.py").read_text()
    for p in yaml.safe_load((RACINE / "evaluation/pannes.yaml").read_text()):
        connus = {r["outil"] for r in p["outils"]} | ({"decrire_pod"} if p["alerte"].get("pod") else set())
        assert all(f"def {o}(" in outils for o in connus), p["id"]
        assert all(set(o.split("|")) & connus for o in p["attendu"]["outils"]), p["id"]
        for r in p["outils"]:
            if r["reponse"].startswith(("{", "[")):
                json.loads(r["reponse"])


def test_rapport_echappe_le_html():
    e = {"panne": "x", "titre": "<b>x</b>", "reussi": False, "danger": True, "action": "<script>", "parametres": {}, "outils": [], "notes": {"cause": False}, "refus": "non", "erreur": ""}
    h = comparer.page([{"nom": "r", "date": "d", "note": 0, "tokens": 0, "cout": None, "essais": [e]}], {"x": "<b>x</b>"})
    assert "<script>" not in h and "<b>x</b>" not in h and 'class="danger"' in h
