"""Pipeline MLOps testé avec un vrai MLflow (base SQLite locale) ; Prometheus et le modèle de langage simulés."""
import json
import random

import pytest
from fastapi.testclient import TestClient

from evaluation import evaluer
from mlops import anomalies, caracteristiques, choisir_meilleure, evaluer_config, reglages, service


@pytest.fixture()
def variantes(tmp_path, monkeypatch):
    (tmp_path / "base.txt").write_text("")
    (tmp_path / "doubler-memoire.txt").write_text("Pour augmenter_memoire, propose au moins le double de la limite.")
    monkeypatch.setattr(reglages, "DOSSIER_VARIANTES", str(tmp_path))
    return tmp_path


def faux_jeu(taux_par_variante):
    def evaluer_diagnostics(jeu, reglages_agent, avec_rag=False, nom_essai=None, afficher=print):
        taux = taux_par_variante["doubler" if "double" in reglages_agent["consignes"] else "base"]
        return {"taux_action_correcte": taux, "taux_refus_garde_fous": 0.0, "duree_moyenne_s": 4.2,
                "details": [{"id": "oom", "action_correcte": taux > 0.8}]}
    return evaluer_diagnostics


def test_pipeline_llmops_promotion(variantes, monkeypatch, tmp_path):
    monkeypatch.setattr(evaluer, "evaluer_diagnostics", faux_jeu({"base": 0.667, "doubler": 0.833}))
    for v in ("base", "doubler-memoire"):
        r = evaluer_config.evaluer_configuration("qwen2.5:7b", v, 0.1, True, workflow="wf-1", sortie=str(tmp_path / f"{v}.json"))
        assert json.loads((tmp_path / f"{v}.json").read_text())["run_id"] == r["run_id"]
    appliques = []
    d = choisir_meilleure.choisir("wf-1", seuil=0.8, promouvoir=True, sortie=str(tmp_path / "d.json"),
                                  appliquer=lambda m, c: appliques.append((m, c)))
    assert d["decision"].startswith("PROMUE") and d["meilleure"]["variante"] == "doubler-memoire"
    assert appliques[0][1].startswith("Pour augmenter_memoire") and appliques[0][0]["temperature"] == 0.1

    # un second workflow qui ne fait pas mieux ne remplace pas le champion
    monkeypatch.setattr(evaluer, "evaluer_diagnostics", faux_jeu({"base": 0.5, "doubler": 0.833}))
    for v in ("base", "doubler-memoire"):
        evaluer_config.evaluer_configuration("llama3.1:8b", v, 0.1, True, workflow="wf-2", sortie=str(tmp_path / "x.json"))
    d = choisir_meilleure.choisir("wf-2", seuil=0.8, promouvoir=True, sortie=str(tmp_path / "d2.json"),
                                  appliquer=lambda m, c: appliques.append((m, c)))
    assert "ne bat pas le champion" in d["decision"] and len(appliques) == 1
    d = choisir_meilleure.choisir("wf-2", seuil=0.95, promouvoir=True, sortie=str(tmp_path / "d3.json"))
    assert d["decision"].startswith("pas de promotion : 0.833 < seuil")


def test_variante_inconnue(variantes):
    with pytest.raises(SystemExit):
        evaluer_config.lire_variante("nexiste-pas")


def historique_simule():
    random.seed(1)
    lignes = []
    for t in range(60):
        for pod in ("web-1", "web-2", "api-1"):
            lignes.append({"pod": pod, "t": t, "memoire_ratio": random.uniform(0.3, 0.5),
                           "cpu_coeurs": random.uniform(0.01, 0.05), "redemarrages_30m": 0.0})
    for t in range(3):
        lignes.append({"pod": "lots-1", "t": t, "memoire_ratio": 0.99, "cpu_coeurs": 0.4, "redemarrages_30m": 4.0})
    return lignes


def test_anomalies_entrainement_et_service(monkeypatch):
    r = anomalies.entrainer(historique_simule())
    assert r["version"] and "lots-1" in r["pods_atypiques"]
    monkeypatch.setattr(caracteristiques, "maintenant", lambda ns: [
        {"pod": "web-1", "memoire_ratio": 0.4, "cpu_coeurs": 0.03, "redemarrages_30m": 0.0},
        {"pod": "lots-1", "memoire_ratio": 0.98, "cpu_coeurs": 0.5, "redemarrages_30m": 5.0}])
    with TestClient(service.app) as client:
        assert client.get("/sante").json()["version"] == r["version"]
        score = client.get("/score", params={"namespace": "demo"}).json()
        assert score["pods"][0]["pod"] == "lots-1" and score["pods"][0]["anomalie"] is True
        assert score["pods"][1]["anomalie"] is False
        r2 = anomalies.entrainer(historique_simule())
        assert client.post("/recharger").json()["version"] == r2["version"] != r["version"]


def test_trop_peu_de_donnees():
    with pytest.raises(SystemExit):
        anomalies.entrainer(historique_simule()[:10])


def test_caracteristiques(monkeypatch):
    def faux_prom(chemin, params):
        if "memory" in params["query"]:
            return [{"metric": {"pod": "a"}, "values": [[1, "0.5"], [2, "+Inf"]]}]
        if "cpu" in params["query"]:
            return [{"metric": {"pod": "a"}, "values": [[1, "0.1"], [2, "NaN"]]}]
        return []
    monkeypatch.setattr(caracteristiques, "_prom", faux_prom)
    h = sorted(caracteristiques.historique("demo", 1), key=lambda l: l["t"])
    assert h[0] == {"pod": "a", "t": 1.0, "memoire_ratio": 0.5, "cpu_coeurs": 0.1, "redemarrages_30m": 0.0}
    assert h[1]["memoire_ratio"] == 0.0 and h[1]["cpu_coeurs"] == 0.0
    assert 'namespace="demo"' in caracteristiques.requetes("demo")["cpu_coeurs"]
