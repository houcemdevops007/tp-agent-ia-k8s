"""Entraîner le détecteur d'anomalies (Isolation Forest) sur les métriques Prometheus et l'enregistrer dans MLflow.

    python -m mlops.anomalies --namespace demo --heures 6

Isolation Forest apprend à quoi ressemble l'état « habituel » des pods, sans étiquettes : un point facile
à isoler des autres (peu de coupes aléatoires suffisent) est atypique, donc suspect.
"""
import argparse
import json

import mlflow
import numpy as np
from mlflow.tracking import MlflowClient
from sklearn.ensemble import IsolationForest

from mlops import caracteristiques, reglages

MINIMUM_LIGNES = 30


def entrainer(lignes: list[dict], contamination: float = 0.05, arbres: int = 100) -> dict:
    if len(lignes) < MINIMUM_LIGNES:
        raise SystemExit(f"seulement {len(lignes)} lignes : laisser tourner Prometheus plus longtemps")
    X = np.array(caracteristiques.matrice(lignes))
    modele = IsolationForest(n_estimators=arbres, contamination=contamination, random_state=42).fit(X)
    predictions = modele.predict(X)
    mlflow.set_experiment(reglages.EXPERIENCE_ANOMALIES)
    with mlflow.start_run(run_name="isolation-forest") as run:
        mlflow.set_tags({"candidat": reglages.CANDIDAT, "type": "anomalies"})
        mlflow.log_params({"contamination": contamination, "arbres": arbres, "caracteristiques": ",".join(caracteristiques.NOMS)})
        mlflow.log_metrics({"lignes": len(lignes), "pods": len({l["pod"] for l in lignes}),
                            "part_anomalies": float((predictions == -1).mean()),
                            **{f"moyenne_{n}": float(X[:, i].mean()) for i, n in enumerate(caracteristiques.NOMS)}})
        atypiques = sorted({l["pod"] for l, p in zip(lignes, predictions) if p == -1})
        mlflow.log_dict({"pods_atypiques": atypiques}, "pods_atypiques.json")
        # MLflow enregistre le modèle au format skops (pas pickle) : seuls les types déclarés « de confiance »
        # sont rechargés. Les arbres d'Isolation Forest utilisent sklearn.tree._tree.Tree.
        info = mlflow.sklearn.log_model(modele, name="modele", input_example=X[:3],
                                        registered_model_name=reglages.MODELE_ANOMALIES,
                                        skops_trusted_types=["sklearn.tree._tree.Tree"])
    version = info.registered_model_version
    # l'alias « champion » désigne la version servie ; le service la recharge sans changer de configuration
    MlflowClient().set_registered_model_alias(reglages.MODELE_ANOMALIES, "champion", version)
    resultat = {"run_id": run.info.run_id, "version": version, "lignes": len(lignes), "pods_atypiques": atypiques}
    print(json.dumps(resultat, ensure_ascii=False))
    return resultat


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--namespace", default="demo")
    p.add_argument("--heures", type=float, default=6)
    p.add_argument("--contamination", type=float, default=0.05)
    a = p.parse_args()
    entrainer(caracteristiques.historique(a.namespace, a.heures), a.contamination)
