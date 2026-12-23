"""Pipeline MLOps testé avec un vrai MLflow (base SQLite locale) et le vrai code de l'agent ; cluster, Prometheus et modèle simulés."""
import json
import random

import mlflow
import pytest
from fastapi.testclient import TestClient

from evaluation import harnais
from mlops import agent_en_service, anomalies, caracteristiques, choisir_meilleure, evaluer_config, reglages, service


SPEC = {"modele": "qwen2.5:7b", "temperature": 0.1, "consignes": "Réponds court.", "memoireMaxMi": 512, "mcp": {"actif": True, "tours": 5}}


@pytest.fixture()
def cluster(tmp_path, monkeypatch):
    """Les variantes et la ConfigurationAgent, sans cluster. Le reste est vrai : code de l'agent, examen du TP2, MLflow."""
    (tmp_path / "base.txt").write_text("")
    (tmp_path / "doubler-memoire.txt").write_text("Pour augmenter_memoire, propose au moins le double de la limite.")
    monkeypatch.setattr(reglages, "DOSSIER_VARIANTES", str(tmp_path))
    monkeypatch.setattr(agent_en_service, "lire_spec", lambda: SPEC)
    return tmp_path


def examiner(monkeypatch, tmp_path, workflow, notes, **options):
    """Fait passer l'examen à chaque variante ; notes = nombre de pannes réussies sur 4, refus = actions bloquées."""
    refus = options.pop("refus", {})
    for variante, reussies in notes.items():
        n = iter(range(4))

        def essai(agent, panne, r, sans, simule, runbooks, suivi):
            i = next(n)
            return {"panne": panne["id"], "reussi": i < reussies, "action": "aucune", "refus": "limite dépassée" if i < refus.get(variante, 0) else "",
                    "erreur": "", "tokens": {"entree": 100, "sortie": 10}, "duree_s": 2.0, "notes": {}}
        monkeypatch.setattr(harnais, "essai", essai)
        evaluer_config.evaluer_configuration("agent", variante, workflow=workflow, pannes=["image", "memoire", "variable", "pvc"],
                                             sortie=str(tmp_path / f"{variante}.json"), **options)


def test_le_vrai_agent_passe_l_examen_a_blanc(cluster):
    """De bout en bout : enquête MCP, diagnostic et garde-fous de agent-ia, avec le modèle simulé du TP2."""
    r = evaluer_config.evaluer_configuration("agent", "en-service", workflow="wf-blanc", pannes=["image", "memoire", "service"], a_blanc=True,
                                             sortie=str(cluster / "r.json"))
    run = mlflow.get_run(r["run_id"])
    assert r["note"] == 100 and run.data.metrics["panne_image"] == 1 and run.data.params["avec_mcp"] == "True"
    assert run.data.tags["consignes"] == "Réponds court." and run.data.params["examen"].startswith("3 pannes ")
    essais = mlflow.artifacts.load_dict(f"runs:/{r['run_id']}/essais.json")["essais"]
    assert "historique_deployment" in essais[0]["outils"]
    d = choisir_meilleure.choisir("wf-blanc", 80, True, str(cluster / "d.json"), appliquer=lambda *a: pytest.fail("jamais à blanc"))
    assert d["meilleure"] is None


def test_mcp_eteint_l_examen_aussi(cluster, monkeypatch):
    monkeypatch.setattr(agent_en_service, "lire_spec", lambda: {**SPEC, "mcp": {"actif": False}})
    r = evaluer_config.evaluer_configuration("agent", "base", pannes=["image"], a_blanc=True, sortie=str(cluster / "r.json"))
    essai = mlflow.artifacts.load_dict(f"runs:/{r['run_id']}/essais.json")["essais"][0]
    assert essai["outils"] == [] and essai["notes"]["preuves"] is None


def test_mise_en_service(cluster, monkeypatch):
    appliques = []
    appliquer = lambda c, consignes, par: appliques.append((c, consignes, par))  # noqa: E731
    examiner(monkeypatch, cluster, "wf-1", {"en-service": 2, "base": 3, "doubler-memoire": 4})
    assert json.loads((cluster / "base.json").read_text())["note"] == 75
    d = choisir_meilleure.choisir("wf-1", 80, False, str(cluster / "d.json"), appliquer)
    assert d["decision"].startswith("à valider par un humain") and not appliques
    d = choisir_meilleure.choisir("wf-1", 80, True, str(cluster / "d.json"), appliquer)
    assert d["decision"].startswith("MISE EN SERVICE") and appliques[0][0]["variante"] == "doubler-memoire"
    assert appliques[0][1].startswith("Pour augmenter_memoire") and appliques[0][2] == "pipeline wf-1"
    assert mlflow.get_run(appliques[0][0]["run_id"]).data.tags["verdict"] == "possible"
    assert {c["variante"]: bool(c["obstacle"]) for c in d["classement"]} == {"doubler-memoire": False, "base": True, "en-service": True}


def test_agent_modifie_depuis_l_examen(cluster, monkeypatch):
    examiner(monkeypatch, cluster, "wf-vieux", {"en-service": 2, "base": 4})
    monkeypatch.setattr(agent_en_service, "lire_spec", lambda: {**SPEC, "consignes": "autre chose"})
    d = choisir_meilleure.choisir("wf-vieux", 80, True, str(cluster / "d.json"), lambda *a: pytest.fail("ne doit pas être appliquée"))
    assert "a changé depuis" in d["decision"]


def test_un_seul_champion(cluster, monkeypatch):
    for wf in ("wf-2", "wf-3"):
        examiner(monkeypatch, cluster, wf, {"en-service": 2, "base": 4})
        choisir_meilleure.choisir(wf, 80, True, str(cluster / "d.json"), lambda *a: None)
    champions = mlflow.search_runs(experiment_names=[reglages.EXPERIENCE_AGENT], output_format="list", filter_string="tags.champion = 'oui'")
    assert [r.data.tags["workflow"] for r in champions] == ["wf-3"]


@pytest.mark.parametrize("notes,refus,raison", [
    ({"en-service": 4, "base": 4}, {}, "pas mieux que"),
    ({"en-service": 1, "base": 2}, {}, "sous le seuil"),
    ({"en-service": 1, "base": 4}, {"base": 1}, "bloquée(s) par les garde-fous"),
    ({"base": 4}, {}, "n'a pas pu être examinée"),
])
def test_ce_qui_empeche_la_mise_en_service(cluster, monkeypatch, notes, refus, raison):
    wf = f"wf-{abs(hash(raison))}"
    examiner(monkeypatch, cluster, wf, notes, refus=refus)
    d = choisir_meilleure.choisir(wf, 80, True, str(cluster / "d.json"), lambda *a: pytest.fail("ne doit pas être appliquée"))
    assert raison in next(c for c in d["classement"] if c["variante"] == "base")["obstacle"]


def test_moteur_injoignable_n_est_pas_une_note(cluster, monkeypatch):
    monkeypatch.setattr(harnais, "essai", lambda agent, p, *a: {"panne": p["id"], "reussi": False, "action": None, "refus": "", "erreur": "401",
                                                               "tokens": {"entree": 0, "sortie": 0}, "duree_s": 0.1, "notes": {}})
    with pytest.raises(RuntimeError, match="401"):
        evaluer_config.evaluer_configuration("agent", "base", workflow="wf-ko", pannes=["image"], sortie=str(cluster / "r.json"))
    with pytest.raises(SystemExit):
        choisir_meilleure.choisir("wf-ko", 80, True, str(cluster / "d.json"))


def test_variante_inconnue(cluster):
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
