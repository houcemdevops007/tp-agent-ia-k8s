"""Service de score d'anomalies : sert la version « champion » du modèle enregistré dans MLflow.

GET  /score?namespace=demo   score de chaque pod (plus haut = plus atypique)
POST /recharger              recharge le champion (appelé par le workflow après un entraînement)
"""
import threading
from contextlib import asynccontextmanager

import mlflow
from fastapi import FastAPI, HTTPException

from mlops import caracteristiques, reglages

_etat = {"modele": None, "version": None, "erreur": None}
_verrou = threading.Lock()


def charger() -> None:
    uri = f"models:/{reglages.MODELE_ANOMALIES}@champion"
    try:
        modele = mlflow.sklearn.load_model(uri)
        version = mlflow.MlflowClient().get_model_version_by_alias(reglages.MODELE_ANOMALIES, "champion").version
        with _verrou:
            _etat.update(modele=modele, version=version, erreur=None)
    except Exception as e:  # pas encore de modèle entraîné : le service démarre quand même
        with _verrou:
            _etat.update(erreur=f"{type(e).__name__}: {e}"[:300])


@asynccontextmanager
async def cycle_de_vie(_app):
    charger()
    yield


app = FastAPI(title="Score d'anomalies", lifespan=cycle_de_vie)


@app.get("/sante")
def sante() -> dict:
    return {"ok": True, "version": _etat["version"], "erreur": _etat["erreur"]}


@app.post("/recharger")
def recharger() -> dict:
    charger()
    if _etat["modele"] is None:
        raise HTTPException(503, _etat["erreur"])
    return {"version": _etat["version"]}


@app.get("/score")
def score(namespace: str) -> dict:
    modele = _etat["modele"]
    if modele is None:
        raise HTTPException(503, f"aucun modèle champion ({_etat['erreur']}) : lancer le workflow anomalies")
    pods = caracteristiques.maintenant(namespace)
    if not pods:
        return {"namespace": namespace, "version": _etat["version"], "pods": []}
    X = caracteristiques.matrice(pods)
    scores = -modele.score_samples(X)          # plus haut = plus atypique
    verdicts = modele.predict(X)               # -1 = anomalie
    resultat = sorted(({**p, "score": round(float(s), 3), "anomalie": bool(v == -1)}
                       for p, s, v in zip(pods, scores, verdicts)), key=lambda x: -x["score"])
    return {"namespace": namespace, "version": _etat["version"], "pods": resultat}
