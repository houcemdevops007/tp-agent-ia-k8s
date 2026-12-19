"""Transformer du texte en vecteurs avec le modèle d'embedding servi par Ollama."""
import httpx

from rag import config


def vectoriser(textes: list[str], type_texte: str = "document") -> list[list[float]]:
    """nomic-embed-text attend un préfixe qui dit si le texte est un document ou une question.
    Sans ce préfixe, la qualité de la recherche baisse nettement."""
    prefixe = "search_document: " if type_texte == "document" else "search_query: "
    r = httpx.post(f"{config.OLLAMA_URL}/api/embed",
                   json={"model": config.MODELE_EMBEDDING, "input": [prefixe + t for t in textes]}, timeout=120)
    r.raise_for_status()
    vecteurs = r.json()["embeddings"]
    if vecteurs and len(vecteurs[0]) != config.DIMENSIONS:
        raise ValueError(f"le modèle renvoie {len(vecteurs[0])} dimensions, la table en attend {config.DIMENSIONS}")
    return vecteurs
