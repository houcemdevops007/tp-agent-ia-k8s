"""Étape « évaluer » du pipeline LLMOps : une configuration (modèle × variante de prompt) contre le jeu de test
du TP3, résultats enregistrés dans MLflow.

    python -m mlops.evaluer_config --modele qwen2.5:7b --variante doubler-memoire --avec-rag
"""
import argparse
import json
import os
import pathlib

import mlflow

from evaluation import evaluer
from mlops import reglages


def lire_variante(nom: str) -> str:
    """Une variante = un fichier texte de consignes ajoutées au prompt (ConfigMap variantes-prompt)."""
    chemin = pathlib.Path(reglages.DOSSIER_VARIANTES) / f"{nom}.txt"
    if not chemin.exists():
        raise SystemExit(f"variante inconnue : {nom} (fichiers : {[p.stem for p in chemin.parent.glob('*.txt')]})")
    return chemin.read_text(encoding="utf-8").strip()


def evaluer_configuration(modele: str, variante: str, temperature: float, avec_rag: bool,
                          workflow: str = "", sortie: str = "/tmp/resultat.json") -> dict:
    consignes = lire_variante(variante)
    reglages_agent = {"modele": modele, "temperature": temperature, "consignes": consignes}
    mlflow.set_experiment(reglages.EXPERIENCE_AGENT)
    with mlflow.start_run(run_name=f"{modele}-{variante}") as run:
        mlflow.set_tags({"workflow": workflow, "variante": variante, "candidat": reglages.CANDIDAT, "type": "evaluation-agent"})
        mlflow.log_params({"modele": modele, "variante": variante, "temperature": temperature, "avec_rag": avec_rag})
        mlflow.log_text(consignes, "consignes.txt")
        resultat = evaluer.evaluer_diagnostics(evaluer.charger(), reglages_agent, avec_rag=avec_rag,
                                               nom_essai=f"{workflow or 'manuel'}-{variante}")
        mlflow.log_metrics({k: resultat[k] for k in ("taux_action_correcte", "taux_refus_garde_fous", "duree_moyenne_s")})
        for d in resultat["details"]:  # une métrique par panne : on voit laquelle régresse
            mlflow.log_metric(f"cas_{d['id']}", 1.0 if d["action_correcte"] else 0.0)
        mlflow.log_dict(resultat, "resultat.json")
    sortie_json = {"run_id": run.info.run_id, "modele": modele, "variante": variante,
                   "taux_action_correcte": resultat["taux_action_correcte"], "duree_moyenne_s": resultat["duree_moyenne_s"]}
    pathlib.Path(sortie).write_text(json.dumps(sortie_json))
    print(json.dumps(sortie_json, ensure_ascii=False))
    return sortie_json


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--modele", required=True)
    p.add_argument("--variante", required=True)
    p.add_argument("--temperature", type=float, default=0.1)
    # dans le workflow, le choix arrive par la variable AVEC_RAG (paramètre « avec-rag » du WorkflowTemplate)
    p.add_argument("--avec-rag", action="store_true", default=os.environ.get("AVEC_RAG", "false").lower() == "true")
    p.add_argument("--workflow", default=os.environ.get("WORKFLOW_NAME", ""))
    p.add_argument("--sortie", default="/tmp/resultat.json")
    a = p.parse_args()
    evaluer_configuration(a.modele, a.variante, a.temperature, a.avec_rag, a.workflow, a.sortie)
