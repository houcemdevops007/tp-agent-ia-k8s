import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(RACINE, "tp2-mcp"), os.path.join(RACINE, "agent"), os.path.join(RACINE, "tp3-rag")]
os.environ.setdefault("BASE_SQLITE", tempfile.mktemp())
os.environ.setdefault("FICHIER_REGLAGES", tempfile.mktemp())
os.environ["MCP_ECRITURE"] = "true"
