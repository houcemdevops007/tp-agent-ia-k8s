"""Réglages du RAG, lus dans l'environnement."""
import os

RAG_DSN = os.environ.get("RAG_DSN", "postgresql://rag:rag@localhost:5432/rag")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://172.16.3.60:11434")
MODELE_EMBEDDING = os.environ.get("MODELE_EMBEDDING", "nomic-embed-text")
DIMENSIONS = int(os.environ.get("DIMENSIONS_EMBEDDING", "768"))
TAILLE_MAX_MORCEAU = int(os.environ.get("TAILLE_MAX_MORCEAU", "1200"))  # caractères
