import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(RACINE, "tp4-mlops"), os.path.join(RACINE, "tp2-mcp"), os.path.join(RACINE, "agent")]
os.environ.setdefault("BASE_SQLITE", tempfile.mktemp())
os.environ.setdefault("FICHIER_REGLAGES", tempfile.mktemp())
os.environ["MLFLOW_TRACKING_URI"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
os.environ["CANDIDAT"] = "test"
os.chdir(tempfile.mkdtemp())      # MLflow écrit ses artefacts dans le dossier courant
