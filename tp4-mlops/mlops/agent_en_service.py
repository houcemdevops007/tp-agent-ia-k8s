"""L'agent du TP1 vu par le pipeline : lire sa configuration, l'examiner dans les mêmes conditions, la remplacer.

Rien n'est recopié : la configuration vient de la ConfigurationAgent « agent », le code de l'agent est celui de son image.
"""
import os

from mlops import reglages

GROUPE, VERSION = "agent-ia.efi-academy.com", "v1"
CHAMPS = {"modele": "modele", "temperature": "temperature", "consignes": "consignes", "memoireMaxMi": "memoire_max_mi",
          "replicasMax": "replicas_max", "lignesLogs": "lignes_logs"}


def _api():
    from kubernetes import client, config
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.CustomObjectsApi()


def lire_spec() -> dict:
    return _api().get_namespaced_custom_object(GROUPE, VERSION, reglages.NAMESPACE_AGENT, "configurationagents", "agent")["spec"]


def reglages_depuis(spec: dict, defauts: dict) -> dict:
    """La spec de la ressource → les réglages que comprend le code de l'agent (même correspondance que l'opérateur du TP1)."""
    r = {**defauts, **{cible: spec[cle] for cle, cible in CHAMPS.items() if cle in spec}}
    for bloc, cles in (("llm", {"api": "llm_api", "url": "llm_url"}), ("mcp", {"actif": "mcp_actif", "tours": "mcp_tours"}),
                       ("rag", {"actif": "rag_actif", "nombre": "rag_nombre"})):
        r.update({cible: spec[bloc][cle] for cle, cible in cles.items() if (spec.get(bloc) or {}).get(cle) not in (None, "")})
    return r


def mettre_en_service(configuration: dict, consignes: str, par: str) -> None:
    """Modifie la ConfigurationAgent. L'opérateur du TP1 transmet à l'agent, qui l'utilise au prochain incident."""
    _api().patch_namespaced_custom_object(
        GROUPE, VERSION, reglages.NAMESPACE_AGENT, "configurationagents", "agent",
        {"metadata": {"annotations": {f"{GROUPE}/modifie-par": par}},
         "spec": {"modele": configuration["modele"], "temperature": configuration["temperature"], "consignes": consignes,
                  "rag": {"actif": configuration["avec_rag"]}}})


def chercheur_de_runbooks(r: dict):
    """La recherche du TP3, avec la base de l'agent (Secret rag-dsn copié dans mlops)."""
    from psycopg.conninfo import conninfo_to_dict

    from app import config, runbooks
    d = conninfo_to_dict(os.environ["RAG_DSN"])
    conf = {**config.RAG_DEFAUTS, "hote": d["host"], "port": str(d.get("port", 5432)), "base": d["dbname"], "utilisateur": d["user"]}
    return lambda alerte, faits: runbooks.chercher(runbooks.requete(alerte, faits), int(r["rag_nombre"]), r, conf, d.get("password", ""))[0]
