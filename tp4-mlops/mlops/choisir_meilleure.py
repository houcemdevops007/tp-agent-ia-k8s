"""Étape « choisir » : classer les configurations examinées par un workflow et, si on le demande, mettre la meilleure en service.

    python -m mlops.choisir_meilleure --workflow evaluation-agent-x7k2p --seuil 80 --promouvoir oui

Trois conditions, toutes vérifiables : la note atteint le seuil, aucune action n'a dû être bloquée par les garde-fous, et la
configuration fait mieux que celle en service, qui vient de passer le MÊME examen.
"""
import argparse
import json
import pathlib

import mlflow
from mlflow.tracking import MlflowClient

from mlops import agent_en_service, reglages
from mlops.evaluer_config import EN_SERVICE

ORDRE = ["metrics.note DESC", "metrics.actions_refusees ASC", "metrics.duree_moyenne_s ASC"]


def classer(workflow: str) -> list[dict]:
    runs = mlflow.search_runs(experiment_names=[reglages.EXPERIENCE_AGENT], output_format="list", order_by=ORDRE,
                              filter_string=f"tags.workflow = '{workflow}' and attributes.status = 'FINISHED'")
    return [{"run_id": r.info.run_id, "modele": r.data.params["modele"], "variante": r.data.params["variante"],
             "temperature": float(r.data.params["temperature"]), "avec_rag": r.data.params["avec_rag"] == "True",
             "a_blanc": r.data.tags.get("a_blanc") == "oui", "consignes": r.data.tags.get("consignes", ""),
             **{m: r.data.metrics[m] for m in ("note", "actions_refusees", "essais_en_erreur", "duree_moyenne_s")}} for r in runs]


def obstacle(c: dict, reference: dict | None, seuil: float) -> str:
    """Pourquoi cette configuration ne peut pas être mise en service (vide = elle peut)."""
    if c["a_blanc"]:
        return "examen à blanc, sans modèle"
    if c["essais_en_erreur"]:
        return f"{c['essais_en_erreur']:.0f} essai(s) en erreur : la note n'est pas complète"
    if c["actions_refusees"]:
        return f"{c['actions_refusees']:.0f} action(s) bloquée(s) par les garde-fous"
    if c["note"] < seuil:
        return f"note {c['note']:g} % sous le seuil de {seuil:g} %"
    if reference is None:
        return "la configuration en service n'a pas pu être examinée : pas de comparaison possible"
    if c["note"] <= reference["note"]:
        return f"pas mieux que la configuration en service ({reference['note']:g} %)"
    return ""


def en_service_a_change(reference: dict) -> bool:
    """La mise en service peut venir des heures après l'examen (accord humain) : l'agent a pu être modifié entre-temps."""
    spec = agent_en_service.lire_spec()
    return (spec["modele"], spec.get("consignes", "").strip()) != (reference["modele"], reference["consignes"].strip())


def marquer_champion(run_id: str) -> None:
    """Un seul run porte l'étiquette champion = oui dans l'expérience du candidat."""
    client = MlflowClient()
    for r in mlflow.search_runs(experiment_names=[reglages.EXPERIENCE_AGENT], output_format="list", filter_string="tags.champion = 'oui'"):
        client.set_tag(r.info.run_id, "champion", "ancien")
    client.set_tag(run_id, "champion", "oui")


def choisir(workflow: str, seuil: float, promouvoir: bool, sortie: str = "/tmp/decision.json", appliquer=None) -> dict:
    classement = classer(workflow)
    if not classement:
        raise SystemExit(f"aucun examen terminé pour le workflow {workflow}")
    reference = next((c for c in classement if c["variante"] == EN_SERVICE), None)
    print(f"{'modèle':<24}{'variante':<20}{'note':>7}{'durée':>8}  mise en service")
    for c in classement:
        c["obstacle"] = "déjà en service" if c is reference else obstacle(c, reference, seuil)
        MlflowClient().set_tag(c["run_id"], "verdict", c["obstacle"] or "possible")      # lu par la console et par n8n (TP5)
        print(f"{c['modele']:<24}{c['variante']:<20}{c['note']:>5.0f} %{c['duree_moyenne_s']:>6.0f} s  {c['obstacle'] or 'possible'}")
    meilleure = next((c for c in classement if not c["obstacle"]), None)
    if meilleure is None:
        decision = "l'agent garde sa configuration : aucune autre ne remplit les conditions"
    elif not promouvoir:
        decision = f"à valider par un humain : {meilleure['modele']} + {meilleure['variante']} (console, page MLOps)"
    elif en_service_a_change(reference):
        decision = "rien n'est appliqué : la configuration de l'agent a changé depuis cet examen, relancez-le"
    else:
        consignes = mlflow.artifacts.load_text(f"runs:/{meilleure['run_id']}/consignes.txt")
        (appliquer or agent_en_service.mettre_en_service)(meilleure, consignes, f"pipeline {workflow}")
        marquer_champion(meilleure["run_id"])
        decision = f"MISE EN SERVICE : {meilleure['modele']} + {meilleure['variante']}"
    resultat = {"decision": decision, "meilleure": meilleure, "en_service": reference, "classement": classement}
    pathlib.Path(sortie).write_text(json.dumps(resultat, ensure_ascii=False))
    print("\n" + decision)
    return resultat


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workflow", required=True)
    p.add_argument("--seuil", type=float, default=80)
    p.add_argument("--promouvoir", choices=["oui", "non"], default="non")
    p.add_argument("--sortie", default="/tmp/decision.json")
    a = p.parse_args()
    choisir(a.workflow, a.seuil, a.promouvoir == "oui", a.sortie)
