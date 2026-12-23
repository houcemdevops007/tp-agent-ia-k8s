"""Langfuse (TP3) : une trace par panne examinée, avec l'enquête étape par étape. Facultatif : sans clés, rien n'est envoyé.

MLflow répond à « quelle configuration est la meilleure ? », Langfuse à « pourquoi celle-ci a raté cette panne ? »."""
import contextlib
import logging
import os

from mlops import reglages


class SansTrace:
    rappels: list = []

    def noter(self, essai: dict) -> None:
        pass


class Trace:
    def __init__(self, lf, observation):
        from langfuse.langchain import CallbackHandler
        self.lf, self.observation, self.rappels = lf, observation, [CallbackHandler()]

    def noter(self, e: dict) -> None:
        self.observation.update(output={k: e.get(k) for k in ("cause", "action", "parametres", "refus", "erreur", "outils", "runbooks")})
        self.lf.score_current_trace(name="reussi", value=1.0 if e["reussi"] else 0.0,
                                    comment="raté : " + ", ".join(k for k, v in e["notes"].items() if v is False) if not e["reussi"] else "")


@contextlib.contextmanager
def trace(panne: dict, r: dict, session: str, variante: str):
    if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        yield SansTrace()
        return
    logging.getLogger("langfuse").setLevel(logging.ERROR)
    from langfuse import get_client, propagate_attributes
    lf = get_client()
    with propagate_attributes(user_id=reglages.CANDIDAT, session_id=session[:200], trace_name=f"examen-{panne['id']}", tags=["tp4", r["modele"], variante]):
        with lf.start_as_current_observation(name=f"examen-{panne['id']}", as_type="agent", input={"alerte": panne["alerte"]}) as o:
            yield Trace(lf, o)
    lf.flush()
