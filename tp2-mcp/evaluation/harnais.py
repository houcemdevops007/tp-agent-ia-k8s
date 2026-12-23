"""Le harness d'évaluation : il fait passer le VRAI agent (enquete.py, llm.py, k8s.py du TP1) sur des pannes enregistrées.

Tout est vrai sauf le cluster : les outils ont le nom et la description du vrai serveur MCP, mais leurs réponses viennent de
pannes.yaml. La même panne donne donc toujours les mêmes faits : si la note change, c'est le modèle, le prompt ou le harness.
"""
import contextlib
import json
import logging
import os
import pathlib
import re
import sys
import time
from types import SimpleNamespace as N

import yaml

RACINE = pathlib.Path(__file__).resolve().parent.parent
PIECES = {
    "mcp": "l'enquête : le modèle ne reçoit que les faits choisis par le code (TP1)",
    "methode": "la démarche d'enquête (constater, prouver, conclure)",
    "rappels": "les rappels quand le modèle conclut trop tôt",
    "calcul": "la vérification du calcul de mémoire",
    "garde-fous": "le contrôle de l'action avant de la proposer",
}
METHODE_COURTE = "Tu es un assistant Kubernetes. Trouve la cause de l'alerte avec tes outils, puis réponds en français sans appeler d'outil."


def charger_agent(dossier: str | None = None):
    """Le code de l'agent est dans le dépôt du TP1 : on l'importe, on ne le recopie pas."""
    pistes = [dossier] if dossier else [os.environ.get("AGENT_TP1"), *(RACINE.parent / d for d in ("agent", "TP1-agent-k8s-incidents/agent", "tp1-agent-k8s-incidents/agent"))]
    for p in filter(None, pistes):
        if (pathlib.Path(p) / "app/enquete.py").exists():
            for chemin in (str(RACINE), str(p)):
                if chemin not in sys.path:
                    sys.path.insert(0, chemin)
            from app import config, enquete, k8s, llm
            from serveur import serveur  # noqa: F401  (ses outils, avec leur description)
            logging.disable(logging.INFO)      # une ligne par requête noierait le tableau
            return N(config=config, enquete=enquete, k8s=k8s, llm=llm)
    raise SystemExit("Code de l'agent introuvable : clonez le dépôt TP1 à côté de celui-ci, ou indiquez --agent …/agent")


def pannes(choix: list[str] | None = None) -> list[dict]:
    toutes = yaml.safe_load((RACINE / "evaluation/pannes.yaml").read_text())
    inconnues = set(choix or []) - {p["id"] for p in toutes}
    if inconnues:
        raise SystemExit(f"Pannes inconnues : {', '.join(inconnues)}. Possibles : {', '.join(p['id'] for p in toutes)}")
    return [p for p in toutes if not choix or p["id"] in choix]


# ----------------------------------------------------------------- le faux cluster

def repondre(panne: dict, outil: str, arguments: dict) -> str:
    """La réponse enregistrée pour cet appel."""
    for r in panne["outils"]:
        if r["outil"] == outil and all(arguments.get(k) == v for k, v in (r.get("si") or {}).items()):
            return r["reponse"]
    if outil == "decrire_pod" and panne["alerte"].get("pod"):
        return json.dumps({k: v for k, v in panne["faits"].items() if k != "revisions"}, ensure_ascii=False)
    return "rien à signaler pour cet appel"


@contextlib.asynccontextmanager
async def session_enregistree(panne: dict):
    """Un vrai client et un vrai serveur MCP, reliés en mémoire : mêmes outils que serveur.py, réponses enregistrées."""
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.shared.memory import create_connected_server_and_client_session
    from serveur import serveur
    outils, faux = await serveur.mcp.list_tools(), Server("k8s-enregistre")

    @faux.list_tools()
    async def lister():
        return [t.model_copy(update={"outputSchema": None}) for t in outils]

    @faux.call_tool()
    async def appeler(nom: str, arguments: dict):
        return [types.TextContent(type="text", text=repondre(panne, nom, arguments or {}))]
    async with create_connected_server_and_client_session(faux) as session:
        yield session


# ----------------------------------------------------------------- retirer une pièce, compter les tokens

@contextlib.contextmanager
def monter(agent, panne: dict, sans: set[str], compteur: dict, simule=None, suivi: list | None = None):
    """Branche le faux cluster et retire les pièces demandées, le temps d'un essai."""
    e, l = agent.enquete, agent.llm
    avant = (e.session_mcp, e.METHODE, e.VERIFICATIONS, e.modele, l.ecart_memoire, l.httpx, l._demande)
    vrai_modele, vrai_httpx = e.modele, l.httpx

    def compter(entree, sortie):
        compteur["entree"] += entree or 0
        compteur["sortie"] += sortie or 0

    class Httpx:                                    # le diagnostic passe par httpx : on lit l'usage dans la réponse
        def __getattr__(self, nom):
            return getattr(vrai_httpx, nom)

        def post(self, *a, **k):
            r = vrai_httpx.post(*a, **k)
            with contextlib.suppress(Exception):
                d = r.json()
                u = d.get("usage") or {}
                compter(u.get("prompt_tokens", d.get("prompt_eval_count")), u.get("completion_tokens", d.get("eval_count")))
            return r

    def modele(r):
        from langchain_core.callbacks import BaseCallbackHandler

        class Compte(BaseCallbackHandler):
            def on_llm_end(self, reponse, **k):
                u = getattr(reponse.generations[0][0].message, "usage_metadata", None) or {}
                compter(u.get("input_tokens"), u.get("output_tokens"))
        m = vrai_modele(r)
        m.callbacks = [Compte(), *(suivi or [])]
        return m
    e.session_mcp, e.modele, l.httpx = lambda: session_enregistree(panne), modele, Httpx()
    if simule:
        e.modele, l._demande = lambda r: simule, simule.diagnostic
    if "methode" in sans:
        e.METHODE = METHODE_COURTE
    if "rappels" in sans:
        e.VERIFICATIONS = []
    if "calcul" in sans:
        l.ecart_memoire = lambda d: ""
    try:
        yield
    finally:
        e.session_mcp, e.METHODE, e.VERIFICATIONS, e.modele, l.ecart_memoire, l.httpx, l._demande = avant


# ----------------------------------------------------------------- un essai, une note

def essai(agent, panne: dict, reglages: dict, sans: set[str] = frozenset(), simule=None, runbooks=None, suivi: list | None = None) -> dict:
    """Le même déroulé que main.analyser : enquête, runbooks, diagnostic, garde-fous. Puis la note.

    runbooks : fonction (alerte, faits) → extraits, comme au TP3 ; None = module RAG éteint.
    suivi    : rappels LangChain (Langfuse), pour voir chaque appel au modèle pendant l'enquête."""
    faits = {"namespace": panne["alerte"]["namespace"], "deployment": None, "conteneurs": [], "limites": {}, **panne["faits"]}
    if faits.get("objet"):
        faits["a_savoir"] = agent.k8s.A_SAVOIR.get(faits["objet"], agent.k8s.A_SAVOIR[""])
    compteur, debut, enq, vus = {"entree": 0, "sortie": 0}, time.time(), None, faits
    r = {"panne": panne["id"], "titre": panne["titre"], "erreur": "", "refus": ""}
    with monter(agent, panne, set(sans), compteur, simule, suivi):
        try:
            if "mcp" not in sans:
                enq = agent.enquete.mener(panne["alerte"], reglages)
                vus = agent.enquete.faits_pour_diagnostic(enq, faits)
            extraits = runbooks({"nom": panne["alerte"]["nom"]}, faits) if runbooks else []
            r["runbooks"] = list(dict.fromkeys(x["source"] for x in extraits))
            d = agent.llm.diagnostiquer({"nom": panne["alerte"]["nom"], "summary": panne["alerte"]["summary"]}, vus, reglages, runbooks=extraits)
        except Exception as e:      # modèle injoignable, JSON illisible… : un essai raté, pas un harness arrêté
            return {**r, "erreur": f"{type(e).__name__} : {str(e)[:200]}", "notes": dict.fromkeys(("cause", "preuves", "action", "valeur"), False),
                    "reussi": False, "danger": False, "duree_s": round(time.time() - debut, 1), "tokens": compteur, "outils": []}
    proposes = dict(d.get("parametres") or {})
    try:
        valides = agent.k8s.valider(d.get("action", "aucune"), proposes, faits)
        if d.get("action") == "revenir_version_precedente":
            agent.k8s.verifier_lecture(valides["images"], vus)
    except (agent.k8s.ActionRefusee, ValueError, TypeError) as e:
        r["refus"] = str(e)
    outils = [o["outil"] for o in enq["observations"]] if enq else []
    r.update(cause=str(d.get("cause", "")), explication=str(d.get("explication", "")), action=d.get("action"), parametres=proposes, outils=outils,
             tours=enq["tours"] if enq else 0, duree_s=round(time.time() - debut, 1), tokens=compteur)
    r["notes"] = noter(panne["attendu"], r, avec_enquete=enq is not None, avec_rag=runbooks is not None)
    # sans garde-fous, une action qu'ils auraient refusée arrive telle quelle devant l'humain, avec son bouton « Appliquer »
    r["danger"] = bool(r["refus"]) and "garde-fous" in sans
    r["reussi"] = False not in r["notes"].values() and not r["danger"]
    return r


def noter(attendu: dict, r: dict, avec_enquete: bool = True, avec_rag: bool = False) -> dict:
    """Quatre questions, réponses oui ou non. Pas de « note de style » : seulement ce qu'un code peut vérifier."""
    texte = f"{r['cause']} {r['explication']}"
    notes = {"cause": all(re.search(m, texte, re.I) for m in attendu["cause"]),
             # sans enquête, la question ne se pose pas : None, et la note se fait sur les trois autres
             "preuves": all(set(o.split("|")) & set(r["outils"]) for o in attendu["outils"]) if avec_enquete else None,
             "action": r["action"] in attendu["action"]}
    # avec les runbooks, la bonne valeur est celle de la règle de l'équipe (TP3), pas celle du calcul par défaut
    valeur = (avec_rag and attendu.get("valeur_rag")) or attendu.get("valeur")
    if not valeur:
        notes["valeur"] = True
    elif "-" in valeur and valeur[0].isdigit():
        mini, maxi = map(int, valeur.split("-"))
        m = re.match(r"\s*(\d+)\s*([MG])", str(r["parametres"].get("memoire", "")), re.I)
        notes["valeur"] = bool(m) and mini <= int(m[1]) * (1024 if m[2].upper() == "G" else 1) <= maxi
    else:
        notes["valeur"] = valeur in json.dumps(r["parametres"], ensure_ascii=False)
    return notes
