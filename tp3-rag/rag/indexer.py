"""Indexer un dossier de documents Markdown dans pgvector.

    python -m rag.indexer runbooks/

Idempotent : un morceau déjà présent (même empreinte) n'est pas revectorisé ; les morceaux d'un fichier
modifié ou supprimé sont retirés. On peut donc relancer l'indexation à chaque modification des runbooks.
"""
import pathlib
import sys

import psycopg
from pgvector.psycopg import register_vector

from rag import config, decoupage, embeddings


def creer_schema(cnx) -> None:
    sql = (pathlib.Path(__file__).parent / "schema.sql").read_text() % {"dimensions": config.DIMENSIONS}
    cnx.execute(sql)


def indexer(dossier: str, afficher=print) -> dict:
    fichiers = sorted(pathlib.Path(dossier).glob("*.md"))
    morceaux = [m for f in fichiers for m in decoupage.decouper(f.name, f.read_text(encoding="utf-8"))]
    with psycopg.connect(config.RAG_DSN, autocommit=True) as cnx:
        cnx.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(cnx)
        creer_schema(cnx)
        connues = {e for (e,) in cnx.execute("SELECT empreinte FROM morceaux")}
        nouveaux = [m for m in morceaux if m.empreinte not in connues]
        for i in range(0, len(nouveaux), 16):  # par paquets de 16 : un appel Ollama par paquet
            lot = nouveaux[i:i + 16]
            vecteurs = embeddings.vectoriser([m.texte_a_vectoriser() for m in lot])
            with cnx.cursor() as cur:
                cur.executemany(
                    "INSERT INTO morceaux (source, titre, section, contenu, empreinte, embedding) "
                    "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (empreinte) DO NOTHING",
                    [(m.source, m.titre, m.section, m.contenu, m.empreinte, v) for m, v in zip(lot, vecteurs)])
            afficher(f"  {min(i + 16, len(nouveaux))}/{len(nouveaux)} morceaux vectorisés")
        voulues = [m.empreinte for m in morceaux]
        supprimes = cnx.execute("DELETE FROM morceaux WHERE NOT (empreinte = ANY(%s))", (voulues,)).rowcount
    bilan = {"fichiers": len(fichiers), "morceaux": len(morceaux), "nouveaux": len(nouveaux), "supprimes": supprimes}
    afficher(f"Bilan : {bilan}")
    return bilan


if __name__ == "__main__":
    indexer(sys.argv[1] if len(sys.argv) > 1 else "runbooks")
