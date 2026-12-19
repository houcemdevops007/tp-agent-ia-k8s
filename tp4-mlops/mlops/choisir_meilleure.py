"""Étape « choisir » du pipeline LLMOps : classer les configurations évaluées par un workflow, puis
promouvoir la meilleure dans la ConfigurationAgent du TP1 si elle bat le champion actuel.

    python -m mlops.choisir_meilleure --workflow evaluation-agent-x7k2p --seuil 0.8 --promouvoir
"""
import argparse
import json
import pathlib

import mlflow
from mlflow.tracking import MlflowClient

from mlops import reglages

CRITERES = ["metrics.taux_action_correcte DESC", "metrics.duree_moyenne_s ASC"]


def classer(workflow: str) -> list[dict]:
    runs = mlflow.search_runs(experiment_names=[reglages.EXPERIENCE_AGENT], output_format="list",
                              filter_string=f"tags.workflow = '{workflow}' and attributes.status = 'FINISHED'",
                              order_by=CRITERES)
    return [{"run_id": r.info.run_id, "modele": r.data.params["modele"], "variante": r.data.params["variante"],
             "temperature": float(r.data.params["temperature"]),
             "taux_action_correcte": r.data.metrics["taux_action_correcte"],
             "duree_moyenne_s": r.data.metrics["duree_moyenne_s"]} for r in runs]


def champion_actuel() -> dict | None:
    runs = mlflow.search_runs(experiment_names=[reglages.EXPERIENCE_AGENT], output_format="list",
                              filter_string="tags.champion = 'oui'", max_results=1)
    if not runs:
        return None
    return {"run_id": runs[0].info.run_id, "taux_action_correcte": runs[0].data.metrics["taux_action_correcte"]}


def appliquer_dans_le_cluster(meilleure: dict, consignes: str) -> None:
    """Met à jour la ConfigurationAgent « agent » du TP1 : l'opérateur pousse la config à l'agent."""
    from kubernetes import client, config
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    client.CustomObjectsApi().patch_namespaced_custom_object(
        "agent-ia.efi-academy.com", "v1", reglages.NAMESPACE_AGENT, "configurationagents", "agent",
        {"spec": {"modele": meilleure["modele"], "temperature": meilleure["temperature"], "consignes": consignes}})


def choisir(workflow: str, seuil: float, promouvoir: bool, sortie: str = "/tmp/decision.json", appliquer=None) -> dict:
    classement = classer(workflow)
    if not classement:
        raise SystemExit(f"aucun run terminé pour le workflow {workflow}")
    meilleure, champion = classement[0], champion_actuel()
    print(f"{'modèle':<18}{'variante':<22}{'taux':>6}{'durée':>8}")
    for c in classement:
        print(f"{c['modele']:<18}{c['variante']:<22}{c['taux_action_correcte']:>6}{c['duree_moyenne_s']:>7}s")
    if meilleure["taux_action_correcte"] < seuil:
        decision = f"pas de promotion : {meilleure['taux_action_correcte']} < seuil {seuil}"
    elif champion and meilleure["taux_action_correcte"] <= champion["taux_action_correcte"]:
        decision = f"pas de promotion : ne bat pas le champion ({champion['taux_action_correcte']})"
    elif not promouvoir:
        decision = "promotion possible, non appliquée (paramètre promouvoir=false)"
    else:
        consignes = mlflow.artifacts.load_text(f"runs:/{meilleure['run_id']}/consignes.txt")
        (appliquer or appliquer_dans_le_cluster)(meilleure, consignes)
        client = MlflowClient()
        if champion:
            client.set_tag(champion["run_id"], "champion", "ancien")
        client.set_tag(meilleure["run_id"], "champion", "oui")
        decision = f"PROMUE : {meilleure['modele']} + {meilleure['variante']} appliquée à l'agent"
    resultat = {"decision": decision, "meilleure": meilleure, "champion_precedent": champion, "classement": classement}
    pathlib.Path(sortie).write_text(json.dumps(resultat, ensure_ascii=False))
    print(decision)
    return resultat


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workflow", required=True)
    p.add_argument("--seuil", type=float, default=0.8)
    p.add_argument("--promouvoir", choices=["true", "false"], default="false")
    p.add_argument("--sortie", default="/tmp/decision.json")
    a = p.parse_args()
    choisir(a.workflow, a.seuil, a.promouvoir == "true", a.sortie)
