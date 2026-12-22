"""RAG testé sur un vrai PostgreSQL + pgvector (RAG_DSN) ; le modèle d'embedding est remplacé par un
hachage des mots (déterministe), suffisant pour vérifier la mécanique : découpage, index, recherche, évaluation."""
import hashlib
import json
import math
import pathlib
import re
import shutil

import psycopg
import pytest

from rag import config, decoupage, embeddings, indexer, recherche
from evaluation import evaluer

RUNBOOKS = pathlib.Path(__file__).parent.parent / "runbooks"


def faux_vecteurs(textes, type_texte="document"):
    vecteurs = []
    for t in textes:
        v = [0.0] * config.DIMENSIONS
        for mot in re.findall(r"\w{3,}", t.lower()):
            v[int(hashlib.md5(mot.encode()).hexdigest(), 16) % config.DIMENSIONS] += 1
        norme = math.sqrt(sum(x * x for x in v)) or 1
        vecteurs.append([x / norme for x in v])
    return vecteurs


@pytest.fixture()
def base(monkeypatch):
    try:
        psycopg.connect(config.RAG_DSN).close()
    except psycopg.OperationalError:
        pytest.skip("pas de PostgreSQL pgvector sur RAG_DSN")
    monkeypatch.setattr(embeddings, "vectoriser", faux_vecteurs)
    with psycopg.connect(config.RAG_DSN, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS morceaux")
    yield


def test_decoupage():
    texte = (RUNBOOKS / "rb-02-oomkilled.md").read_text()
    m = decoupage.decouper("rb-02-oomkilled.md", texte)
    assert [x.section for x in m] == ["Symptômes", "Causes fréquentes", "Diagnostic", "Correction", "Prévention"]
    assert m[0].titre.startswith("Runbook : conteneur tué") and "OOMKilled" in m[0].texte_a_vectoriser()
    longs = decoupage.decouper("x.md", "# T\n## S\n" + "\n\n".join(["mot " * 100] * 6), taille_max=900)
    assert len(longs) == 3 and all(len(x.contenu) <= 900 for x in longs)


def test_indexation_idempotente_et_recherche(base, tmp_path):
    for f in RUNBOOKS.glob("*.md"):
        shutil.copy(f, tmp_path)
    b1 = indexer.indexer(str(tmp_path), afficher=lambda *_: None)
    assert b1["fichiers"] == 10 and b1["nouveaux"] == b1["morceaux"] > 40
    b2 = indexer.indexer(str(tmp_path), afficher=lambda *_: None)
    assert b2["nouveaux"] == 0 and b2["supprimes"] == 0
    (tmp_path / "rb-08-dns.md").unlink()
    b3 = indexer.indexer(str(tmp_path), afficher=lambda *_: None)
    assert b3["supprimes"] == 5

    r = recherche.chercher("0/3 nodes are available Insufficient cpu", nombre=3, mode="mots")
    assert r[0]["source"] == "rb-04-pod-non-planifiable.md"
    r = recherche.chercher("conteneur OOMKilled code 137 limite mémoire", nombre=3)
    assert r[0]["source"] in ("rb-02-oomkilled.md", "pm-2026-11-traitement-nuit.md") and r[0]["extrait"]
    assert recherche.chercher("zzzz qqqq", mode="mots") == []


def test_evaluation_recherche_et_diagnostic(base, monkeypatch):
    indexer.indexer(str(RUNBOOKS), afficher=lambda *_: None)
    jeu = evaluer.charger()
    bilan = evaluer.evaluer_recherche(jeu)
    assert set(bilan) == {"vecteur", "mots", "hybride"}
    assert bilan["hybride"]["hit@3"] >= 0.7, bilan

    vus = []

    def faux_diagnostic(alerte, faits, reglages, runbooks=None):
        vus.append(runbooks)
        if alerte["nom"] == "PodOOMKilled":
            # avec le runbook, le « modèle » applique la règle de l'équipe (double + 64Mi) ; sans, il double
            memoire = "128Mi" if runbooks else "64Mi"
            return {"cause": "oom", "action": "augmenter_memoire", "parametres": {"conteneur": "stress", "memoire": memoire}}
        if alerte["nom"] == "PodImageIntrouvable":
            return {"cause": "image", "action": "revenir_version_precedente", "parametres": {}}
        return {"cause": "?", "action": "aucune", "parametres": {}}

    monkeypatch.setattr(evaluer.agent_llm, "diagnostiquer", faux_diagnostic)
    reglages = {"modele": "faux", "temperature": 0.1, "consignes": ""}
    sans = evaluer.evaluer_diagnostics(jeu, reglages, avec_rag=False, afficher=lambda *_: None)
    avec = evaluer.evaluer_diagnostics(jeu, reglages, avec_rag=True, afficher=lambda *_: None)
    assert sans["taux_action_correcte"] < avec["taux_action_correcte"]
    assert vus[0] == [] and vus[-1]
    oom = vus[len(jeu["diagnostics"]) + [c["id"] for c in jeu["diagnostics"]].index("oom")]
    assert any(x["source"] == oom[0]["source"] and x["section"] == "Correction" for x in oom)
    assert {d["id"]: d["garde_fous"] for d in avec["details"]}["oom"] == "accepte"
    json.dumps(avec)  # sérialisable pour MLflow (TP4)


def test_requete_depuis_faits():
    jeu = evaluer.charger()
    cas = next(c for c in jeu["diagnostics"] if c["id"] == "config")
    q = evaluer.requete_depuis_faits(cas["alerte"], cas["faits"])
    assert "CrashLoopBackOff" in q and "DB_HOST" in q and "code 1" in q
