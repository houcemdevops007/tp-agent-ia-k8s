import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(RACINE, "tp3-rag"), os.path.join(RACINE, "agent")]
os.environ.setdefault("BASE_SQLITE", tempfile.mktemp())
os.environ.setdefault("FICHIER_REGLAGES", tempfile.mktemp())
os.environ.setdefault("RAG_DSN", "postgresql://rag:rag@localhost:5433/rag")
