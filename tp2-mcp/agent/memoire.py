"""Mémoire longue de l'agent enquêteur (TP2, partie 7).

Mémoire courte = les messages de l'enquête en cours (le contexte). Elle disparaît à la fin.
Mémoire longue = ce qui reste d'une enquête à l'autre, stocké hors du modèle et RETROUVÉ À LA DEMANDE :
  - les conclusions de l'enquêteur lui-même (SQLite, fichier local) ;
  - facultatif, la « mémoire de l'équipe » : les incidents résolus par l'agent du TP1 (API /api/incidents),
    avec l'avis des humains quand ils ont noté le diagnostic.

Le rappel est volontairement simple et lisible : même namespace, même Deployment, mots en commun.
Le TP3 fait la même chose avec des embeddings (recherche par le sens) ; le principe ne change pas.

    python -m agent.memoire --lister
    python -m agent.memoire --oublier
"""
import argparse
import json
import os
import re
import sqlite3
import time

import httpx

FICHIER = os.environ.get("MEMOIRE_FICHIER", os.path.expanduser("~/.enqueteur/memoire.db"))
AGENT_URL = os.environ.get("AGENT_URL", "")          # agent du TP1, ex. http://IP_NOEUD:30880 (vide = désactivé)
MOTS_VIDES = {"dans", "pour", "avec", "sans", "cette", "sont", "être", "fait", "pod", "pods", "namespace", "demo",
              "trouve", "cause", "action", "mener", "panne", "est", "les", "des", "une", "the"}


def _connexion() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(FICHIER) or ".", exist_ok=True)
    c = sqlite3.connect(FICHIER)
    c.execute("""CREATE TABLE IF NOT EXISTS souvenirs (
                   id INTEGER PRIMARY KEY, date REAL, namespace TEXT, cible TEXT,
                   consigne TEXT, cause TEXT, action TEXT, preuves TEXT)""")
    return c


def cible_de(pod_ou_texte: str) -> str:
    """web-6c8d9f7b4-q7xkz → web : le Deployment survit aux pods, c'est lui qu'on retient."""
    m = re.search(r"\b([a-z0-9]+(?:-[a-z0-9]+)*?)-[a-z0-9]{5,10}-[a-z0-9]{5}\b", pod_ou_texte or "")
    return m.group(1) if m else ""


def mots(texte: str) -> set[str]:
    return {m for m in re.findall(r"[a-zà-ÿ0-9]{4,}", (texte or "").lower()) if m not in MOTS_VIDES}


def retenir(namespace: str, consigne: str, conclusion: dict) -> None:
    """Garde une conclusion utile (pas les conclusions illisibles ni les enquêtes interrompues)."""
    if not conclusion.get("cause") or conclusion.get("cause") == "conclusion illisible" or conclusion.get("_limite_atteinte"):
        return
    with _connexion() as c:
        c.execute("INSERT INTO souvenirs (date, namespace, cible, consigne, cause, action, preuves) VALUES (?,?,?,?,?,?,?)",
                  (time.time(), namespace, cible_de(consigne), consigne, conclusion["cause"],
                   conclusion.get("action", "aucune"), json.dumps(conclusion.get("preuves", []), ensure_ascii=False)))


def _souvenirs_locaux(namespace: str) -> list[dict]:
    with _connexion() as c:
        lignes = c.execute("SELECT date, namespace, cible, consigne, cause, action, preuves FROM souvenirs "
                           "WHERE namespace = ? ORDER BY date DESC LIMIT 200", (namespace,)).fetchall()
    return [{"source": "enquêteur", "date": d, "namespace": ns, "cible": ci, "texte": f"{co} {ca}",
             "cause": ca, "action": ac, "preuves": json.loads(p or "[]")} for d, ns, ci, co, ca, ac, p in lignes]


def _souvenirs_equipe(namespace: str) -> list[dict]:
    """Incidents résolus par l'agent du TP1. Un diagnostic jugé faux (👎) est remplacé par la vraie cause."""
    if not AGENT_URL:
        return []
    try:
        incidents = httpx.get(f"{AGENT_URL.rstrip('/')}/api/incidents", timeout=5).json()
    except (httpx.HTTPError, ValueError):
        return []
    sortie = []
    for i in incidents:
        d, avis = i.get("diagnostic") or {}, i.get("avis") or {}
        if i.get("namespace") != namespace or not d.get("cause") or avis.get("note") == -1 and not avis.get("vraie_cause"):
            continue
        faux = avis.get("note") == -1
        cause = avis["vraie_cause"] if faux else d["cause"]
        action = (avis.get("action_attendue") or "aucune") if faux else d.get("action", "aucune")
        sortie.append({"source": "équipe (TP1)" + (" — corrigé par un humain" if faux else ""), "date": i.get("debut", 0),
                       "namespace": namespace, "cible": cible_de(i.get("pod", "")),
                       "texte": f"{i.get('alerte', '')} {i.get('pod', '')} {cause}", "cause": cause, "action": action,
                       "preuves": [], "resolu": i.get("etat") == "resolu"})
    return sortie


def rappeler(namespace: str, consigne: str, nombre: int = 3) -> list[dict]:
    """Les souvenirs les plus proches : même Deployment (fort), puis mots en commun, puis les plus récents."""
    cible, cherches = cible_de(consigne), mots(consigne)
    notes = []
    for s in _souvenirs_locaux(namespace) + _souvenirs_equipe(namespace):
        score = (3 if cible and s["cible"] == cible else 0) + len(cherches & mots(s["texte"]))
        if score > 0:
            notes.append((score, s["date"], s))
    notes.sort(key=lambda x: (-x[0], -x[1]))
    return [{**s, "score": score} for score, _, s in notes[:nombre]]


def formater(souvenirs: list[dict]) -> str:
    if not souvenirs:
        return ""
    lignes = [f"- {time.strftime('%d/%m %H:%M', time.localtime(s['date']))} [{s['source']}] {s['cible'] or '?'} : "
              f"cause « {s['cause']} », action {s['action']}" for s in souvenirs]
    return ("SOUVENIRS d'enquêtes passées sur des cas proches (des HYPOTHÈSES à vérifier avec les outils, "
            "ils peuvent être obsolètes ou faux) :\n" + "\n".join(lignes))


def principal() -> None:
    p = argparse.ArgumentParser(description="Mémoire longue de l'enquêteur")
    p.add_argument("--lister", action="store_true")
    p.add_argument("--oublier", action="store_true", help="efface tous les souvenirs locaux")
    a = p.parse_args()
    if a.oublier:
        with _connexion() as c:
            c.execute("DELETE FROM souvenirs")
        print("Mémoire effacée.")
        return
    with _connexion() as c:
        for d, ns, ci, ca, ac in c.execute("SELECT date, namespace, cible, cause, action FROM souvenirs ORDER BY date DESC"):
            print(f"{time.strftime('%d/%m %H:%M', time.localtime(d))}  {ns}/{ci or '?'}  {ac:28}  {ca}")
    print(f"(fichier : {FICHIER})")


if __name__ == "__main__":
    principal()
