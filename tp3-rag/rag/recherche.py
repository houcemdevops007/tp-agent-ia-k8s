"""Recherche hybride : sens (vecteurs) + mots exacts (plein texte), fusionnés par RRF.

    python -m rag.recherche "conteneur OOMKilled code 137"
"""
import sys

import psycopg
from pgvector.psycopg import register_vector

from rag import config, embeddings

RRF_K = 60  # constante habituelle de la Reciprocal Rank Fusion

SQL_VECTEUR = """
SELECT id, source, titre, section, contenu, 1 - (embedding <=> %(v)s::vector) AS score
FROM morceaux ORDER BY embedding <=> %(v)s::vector LIMIT %(n)s"""

# plainto_tsquery exige TOUS les mots ; on remplace « & » par « | » pour accepter n'importe lequel
SQL_MOTS = """
WITH q AS (SELECT replace(plainto_tsquery('french', %(q)s)::text, '&', '|')::tsquery AS requete)
SELECT id, source, titre, section, contenu, ts_rank_cd(tsv, q.requete) AS score
FROM morceaux, q WHERE q.requete::text <> '' AND tsv @@ q.requete
ORDER BY score DESC LIMIT %(n)s"""


def _lignes(cur) -> list[dict]:
    noms = [c.name for c in cur.description]
    return [dict(zip(noms, l)) for l in cur.fetchall()]


def chercher(question: str, nombre: int = 3, mode: str = "hybride", candidats: int = 20) -> list[dict]:
    """mode : « vecteur », « mots » ou « hybride ». Renvoie les meilleurs morceaux avec leur source."""
    with psycopg.connect(config.RAG_DSN) as cnx:
        register_vector(cnx)
        resultats = {}
        if mode in ("vecteur", "hybride"):
            v = embeddings.vectoriser([question], type_texte="question")[0]
            resultats["vecteur"] = _lignes(cnx.execute(SQL_VECTEUR, {"v": v, "n": candidats}))
        if mode in ("mots", "hybride"):
            resultats["mots"] = _lignes(cnx.execute(SQL_MOTS, {"q": question, "n": candidats}))
    if mode != "hybride":
        classement = resultats[mode]
    else:
        # RRF : chaque liste donne 1/(k + rang) ; un morceau bien classé dans les deux listes passe devant
        scores, morceaux = {}, {}
        for liste in resultats.values():
            for rang, m in enumerate(liste, start=1):
                scores[m["id"]] = scores.get(m["id"], 0) + 1 / (RRF_K + rang)
                morceaux[m["id"]] = m
        classement = [dict(morceaux[i], score=round(s, 4)) for i, s in sorted(scores.items(), key=lambda x: -x[1])]
    return [{"source": m["source"], "titre": m["titre"], "section": m["section"],
             "extrait": m["contenu"], "score": round(float(m["score"]), 4)} for m in classement[:nombre]]


if __name__ == "__main__":
    for r in chercher(" ".join(sys.argv[1:]) or "pod OOMKilled"):
        print(f"[{r['score']}] {r['source']} — {r['section']}\n    {r['extrait'][:160]}…\n")
