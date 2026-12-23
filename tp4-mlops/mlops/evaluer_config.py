"""Étape « evaluer » : une configuration de l'agent passe l'examen du TP2 (12 pannes enregistrées), la note va dans MLflow.

    python -m mlops.evaluer_config --modele agent --variante en-service        # la configuration actuelle de l'agent
    python -m mlops.evaluer_config --modele qwen2.5:7b --variante prudent
    python -m mlops.evaluer_config --modele qwen2.5:7b --variante base --a-blanc oui   # sans modèle : vérifie le pipeline

C'est le code de agent-ia qui est examiné (enquête MCP, runbooks, diagnostic, garde-fous), avec les modules allumés dans SA
configuration. Seules les réponses du cluster sont enregistrées : une note qui change vient donc du modèle ou des consignes.
"""
import argparse
import contextlib
import hashlib
import json
import os
import pathlib

import mlflow

from evaluation import harnais, simule
from mlops import agent_en_service, reglages, traces

EN_SERVICE = "en-service"


def lire_variante(nom: str) -> str:
    """Une variante = un fichier texte de consignes ajoutées au prompt (ConfigMap variantes-prompt)."""
    chemin = pathlib.Path(reglages.DOSSIER_VARIANTES) / f"{nom}.txt"
    if not chemin.exists():
        raise SystemExit(f"variante inconnue : {nom} (fichiers : {[p.stem for p in chemin.parent.glob('*.txt')]})")
    return chemin.read_text(encoding="utf-8").strip()


def empreinte_examen(pannes: list[dict]) -> str:
    """Deux notes ne se comparent que si l'examen est le même : son empreinte est enregistrée avec la note."""
    return f"{len(pannes)} pannes {hashlib.sha256(json.dumps(pannes, sort_keys=True, default=str).encode()).hexdigest()[:8]}"


@contextlib.contextmanager
def _reglages_de_l_agent(agent, r: dict):
    avant, agent.config.reglages = agent.config.reglages, lambda: r      # diagnostic et garde-fous lisent les mêmes réglages
    try:
        yield
    finally:
        agent.config.reglages = avant


def resumer(essais: list[dict]) -> dict:
    n = len(essais)
    return {"note": round(100 * sum(e["reussi"] for e in essais) / n, 1),
            "actions_refusees": sum(bool(e["refus"]) for e in essais),        # proposées par le modèle, bloquées par les garde-fous
            "essais_en_erreur": sum(bool(e["erreur"]) for e in essais),
            "tokens": sum(sum(e["tokens"].values()) for e in essais),
            "duree_moyenne_s": round(sum(e["duree_s"] for e in essais) / n, 1)}


def evaluer_configuration(modele: str, variante: str, temperature: float | None = None, avec_rag: str = "agent", workflow: str = "",
                          fois: int = 1, pannes: list[str] | None = None, a_blanc: bool = False,
                          sortie: str = "/tmp/resultat.json") -> dict:
    agent = harnais.charger_agent()
    spec = agent_en_service.lire_spec()
    r = agent_en_service.reglages_depuis(spec, agent.config.reglages())
    r["namespaces_autorises"] = ["demo"]                                       # celui des pannes enregistrées
    if modele != "agent":
        r["modele"] = modele
    if temperature is not None and variante != EN_SERVICE:
        r["temperature"] = temperature
    if avec_rag != "agent":
        r["rag_actif"] = avec_rag == "oui"
    if variante != EN_SERVICE:
        r["consignes"] = lire_variante(variante)
    if a_blanc:
        r["rag_actif"] = False
    choisies = harnais.pannes(pannes)
    runbooks = agent_en_service.chercheur_de_runbooks(r) if r["rag_actif"] else None
    mlflow.set_experiment(reglages.EXPERIENCE_AGENT)
    with mlflow.start_run(run_name=f"{r['modele']} · {variante}") as run, _reglages_de_l_agent(agent, r):
        mlflow.set_tags({"type": "evaluation-agent", "candidat": reglages.CANDIDAT, "workflow": workflow, "consignes": r["consignes"],
                         "a_blanc": "oui" if a_blanc else "non"})
        mlflow.log_params({"modele": r["modele"], "variante": variante, "temperature": r["temperature"], "moteur": r["llm_api"],
                           "avec_mcp": r["mcp_actif"], "avec_rag": r["rag_actif"], "fois": fois, "examen": empreinte_examen(choisies)})
        mlflow.log_text(r["consignes"], "consignes.txt")
        essais = []
        for panne in choisies:
            for _ in range(fois):
                with traces.trace(panne, r, workflow or run.info.run_id, variante) as t:
                    e = harnais.essai(agent, panne, r, set() if r["mcp_actif"] else {"mcp"}, simule.ModelePresse(panne) if a_blanc else None,
                                      runbooks, t.rappels)
                    t.noter(e)
                essais.append(e)
                print(f"  {'réussi' if e['reussi'] else 'raté  '} {panne['id']:<18} {e.get('action') or e['erreur']}"
                      + (f" — refusée : {e['refus']}" if e["refus"] else ""), flush=True)
        mlflow.log_dict({"essais": essais}, "essais.json")
        bilan = resumer(essais)
        if bilan["essais_en_erreur"] == len(essais):                           # clé absente, moteur arrêté : ce n'est pas une note
            raise RuntimeError(f"aucun essai n'a abouti : {essais[0]['erreur']}")
        mlflow.log_metrics(bilan)
        for p in choisies:                                                     # une métrique par panne : on voit laquelle régresse
            mlflow.log_metric(f"panne_{p['id']}", sum(e["reussi"] for e in essais if e["panne"] == p["id"]) / fois)
    resultat = {"run_id": run.info.run_id, "modele": r["modele"], "variante": variante, **bilan}
    pathlib.Path(sortie).write_text(json.dumps(resultat, ensure_ascii=False))
    print(json.dumps(resultat, ensure_ascii=False))
    return resultat


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--modele", default="agent", help="« agent » : le modèle actuel de l'agent")
    p.add_argument("--variante", default=EN_SERVICE)
    p.add_argument("--temperature", default="agent", help="« agent » : la température actuelle")
    p.add_argument("--avec-rag", choices=["agent", "oui", "non"], default="agent")
    p.add_argument("--fois", type=int, default=1)
    p.add_argument("--pannes", default="", help="identifiants séparés par des virgules (toutes par défaut)")
    p.add_argument("--a-blanc", choices=["oui", "non"], default="non")
    p.add_argument("--workflow", default=os.environ.get("WORKFLOW_NAME", ""))
    p.add_argument("--sortie", default="/tmp/resultat.json")
    a = p.parse_args()
    evaluer_configuration(a.modele, a.variante, None if a.temperature == "agent" else float(a.temperature), a.avec_rag, a.workflow, a.fois,
                          [x for x in a.pannes.split(",") if x], a.a_blanc == "oui", a.sortie)
