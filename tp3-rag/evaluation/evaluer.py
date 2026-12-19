"""Mesurer la recherche et l'agent sur le jeu de test (TP3), réutilisé par le pipeline du TP4.

    python -m evaluation.evaluer recherche
    python -m evaluation.evaluer diagnostic --sans-rag
    python -m evaluation.evaluer diagnostic --avec-rag

Avec LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_HOST définies, chaque cas devient une trace
Langfuse (user_id = CANDIDAT) avec un score « action_correcte ».
"""
import argparse
import contextlib
import json
import os
import pathlib
import re
import statistics
import time
import uuid

import yaml

from app import config as agent_config, k8s as agent_k8s, llm as agent_llm
from rag import recherche

JEU = pathlib.Path(__file__).with_name("jeu_de_test.yaml")
CANDIDAT = os.environ.get("CANDIDAT", "anonyme")


def charger(chemin=JEU) -> dict:
    return yaml.safe_load(pathlib.Path(chemin).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1. la recherche trouve-t-elle le bon document ?

def evaluer_recherche(jeu: dict, modes=("vecteur", "mots", "hybride")) -> dict:
    """hit@1 : le bon document arrive en premier ; hit@3 : dans les trois premiers ; MRR : 1/rang moyen."""
    bilan = {}
    for mode in modes:
        rangs = []
        for cas in jeu["recherche"]:
            sources = [r["source"] for r in recherche.chercher(cas["question"], nombre=5, mode=mode)]
            # un même document peut sortir plusieurs fois (une fois par section) : on garde le premier rang
            uniques = list(dict.fromkeys(sources))
            rangs.append(uniques.index(cas["attendu"]) + 1 if cas["attendu"] in uniques else None)
        n = len(rangs)
        bilan[mode] = {"hit@1": round(sum(r == 1 for r in rangs) / n, 3),
                       "hit@3": round(sum(r is not None and r <= 3 for r in rangs) / n, 3),
                       "mrr": round(sum(1 / r for r in rangs if r) / n, 3)}
    return bilan


# ---------------------------------------------------------------- 2. l'agent choisit-il la bonne action ?

def requete_depuis_faits(alerte: dict, faits: dict) -> str:
    """Le symptôme en quelques mots : nom d'alerte, raisons, événements, dernière ligne de log."""
    morceaux = [alerte.get("nom", "")]
    for c in faits.get("conteneurs") or []:
        morceaux += [(c.get("en_attente") or {}).get("raison", ""), (c.get("dernier_arret") or {}).get("raison", "")]
        if (c.get("dernier_arret") or {}).get("code_sortie"):
            morceaux.append(f"code {c['dernier_arret']['code_sortie']}")
    morceaux += [e.split(":", 1)[-1][:120] for e in faits.get("evenements") or []]
    lignes = [l for l in (faits.get("logs") or "").splitlines() if l.strip()]
    if lignes:
        morceaux.append(lignes[-1][:120])
    return " ".join(m for m in morceaux if m)


def _memoire_mi(valeur) -> int:
    m = re.fullmatch(r"(\d+)(Mi|Gi)", str(valeur or "").strip())
    return int(m.group(1)) * (1024 if m.group(2) == "Gi" else 1) if m else 0


def noter(cas: dict, diagnostic: dict) -> dict:
    """Note un diagnostic. action_correcte = bonne action ET paramètres acceptables."""
    action_ok = diagnostic.get("action") == cas["action_attendue"]
    if action_ok and cas.get("memoire_min_mi"):
        action_ok = _memoire_mi((diagnostic.get("parametres") or {}).get("memoire")) >= cas["memoire_min_mi"]
    try:
        agent_k8s.valider(diagnostic.get("action", "aucune"), diagnostic.get("parametres") or {}, cas["faits"])
        garde_fous = "accepte"
    except agent_k8s.ActionRefusee:
        garde_fous = "refuse"
    except Exception:
        garde_fous = "non_verifiable"  # retour arrière : demande l'historique réel du cluster
    return {"action_correcte": action_ok, "garde_fous": garde_fous}


def _traceur():
    if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        return None
    from langfuse import get_client
    return get_client()


def evaluer_diagnostics(jeu: dict, reglages: dict | None = None, avec_rag: bool = False,
                        nom_essai: str | None = None, afficher=print) -> dict:
    """Rejoue chaque panne du jeu de test. Renvoie les métriques globales et le détail par cas."""
    reglages = reglages or agent_config.reglages()
    lf, essai = _traceur(), nom_essai or f"essai-{uuid.uuid4().hex[:6]}"
    details = []
    for cas in jeu["diagnostics"]:
        faits = dict(cas["faits"])
        runbooks = []
        if avec_rag:
            runbooks = recherche.chercher(requete_depuis_faits(cas["alerte"], faits), nombre=2)
            # les extraits de runbooks deviennent des faits : le prompt du TP1 dit de se baser sur les faits
            faits["runbooks_pertinents"] = [{"source": r["source"], "section": r["section"], "extrait": r["extrait"]}
                                            for r in runbooks]
        debut = time.time()
        contexte = contextlib.ExitStack()
        if lf:
            from langfuse import propagate_attributes
            contexte.enter_context(propagate_attributes(user_id=CANDIDAT, session_id=essai, trace_name=f"eval-{cas['id']}",
                                                        tags=["avec-rag" if avec_rag else "sans-rag", reglages["modele"]]))
            contexte.enter_context(lf.start_as_current_observation(
                name="diagnostic", as_type="generation", model=reglages["modele"], input={"alerte": cas["alerte"], "faits": faits},
                model_parameters={"temperature": reglages["temperature"]}))
        with contexte:
            try:
                diagnostic = agent_llm.diagnostiquer(cas["alerte"], faits, reglages)
            except Exception as e:
                diagnostic = {"cause": f"erreur : {e}", "action": "erreur"}
            note = noter(cas, diagnostic)
            if lf:
                lf.update_current_generation(output=diagnostic)
                lf.score_current_trace(name="action_correcte", value=1.0 if note["action_correcte"] else 0.0,
                                       comment=f"attendu {cas['action_attendue']}, obtenu {diagnostic.get('action')}")
        ligne = {"id": cas["id"], "attendu": cas["action_attendue"], "obtenu": diagnostic.get("action"),
                 "parametres": diagnostic.get("parametres"), "duree_s": round(time.time() - debut, 1),
                 "runbook_trouve": bool(runbooks) and runbooks[0]["source"] == cas.get("runbook_attendu"), **note}
        details.append(ligne)
        afficher(f"  {'OK ' if note['action_correcte'] else 'KO '} {cas['id']:<14} attendu {cas['action_attendue']:<28}"
                 f" obtenu {str(diagnostic.get('action')):<28} {ligne['duree_s']} s")
    if lf:
        lf.flush()
    n = len(details)
    return {
        "essai": essai, "modele": reglages["modele"], "temperature": reglages["temperature"], "avec_rag": avec_rag,
        "taux_action_correcte": round(sum(d["action_correcte"] for d in details) / n, 3),
        "taux_refus_garde_fous": round(sum(d["garde_fous"] == "refuse" for d in details) / n, 3),
        "duree_moyenne_s": round(statistics.mean(d["duree_s"] for d in details), 1),
        "details": details,
    }


def principal() -> None:
    p = argparse.ArgumentParser(description="Évaluer la recherche ou l'agent sur le jeu de test")
    p.add_argument("quoi", choices=["recherche", "diagnostic"])
    p.add_argument("--avec-rag", action="store_true")
    p.add_argument("--sans-rag", action="store_true")
    p.add_argument("--sortie", help="fichier JSON des résultats")
    a = p.parse_args()
    jeu = charger()
    if a.quoi == "recherche":
        resultat = evaluer_recherche(jeu)
        print(f"{'mode':<10}{'hit@1':>8}{'hit@3':>8}{'MRR':>8}")
        for mode, m in resultat.items():
            print(f"{mode:<10}{m['hit@1']:>8}{m['hit@3']:>8}{m['mrr']:>8}")
    else:
        resultat = evaluer_diagnostics(jeu, avec_rag=a.avec_rag and not a.sans_rag)
        print(json.dumps({k: v for k, v in resultat.items() if k != "details"}, ensure_ascii=False, indent=2))
    if a.sortie:
        pathlib.Path(a.sortie).write_text(json.dumps(resultat, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    principal()
