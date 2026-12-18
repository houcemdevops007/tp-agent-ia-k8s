"""Configuration de l'agent : tout vient des variables d'environnement."""
import os


def _int(nom: str, defaut: int) -> int:
    return int(os.environ.get(nom, defaut))


OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://172.16.3.60:11434")
OLLAMA_MODELE = os.environ.get("OLLAMA_MODELE", "qwen2.5:7b")
OLLAMA_TIMEOUT_S = _int("OLLAMA_TIMEOUT_S", 120)

SMTP_HOTE = os.environ.get("SMTP_HOTE", "mailpit.mailpit.svc")
SMTP_PORT = _int("SMTP_PORT", 1025)
MAIL_EXPEDITEUR = os.environ.get("MAIL_EXPEDITEUR", "agent-ia@lab.local")
MAIL_DESTINATAIRE = os.environ.get("MAIL_DESTINATAIRE", "astreinte@lab.local")

# URL par laquelle le navigateur du candidat joint l'agent (liens « Appliquer »)
URL_PUBLIQUE = os.environ.get("URL_PUBLIQUE", "http://localhost:8080").rstrip("/")

BASE_SQLITE = os.environ.get("BASE_SQLITE", "/data/incidents.db")
VALIDITE_APPROBATION_S = _int("VALIDITE_APPROBATION_S", 3600)
LIGNES_LOGS = _int("LIGNES_LOGS", 40)

# Garde-fous des actions
MEMOIRE_MAX_MI = _int("MEMOIRE_MAX_MI", 1024)
REPLICAS_MAX = _int("REPLICAS_MAX", 5)
# Namespaces où l'agent a le droit d'agir (vide = tous sauf les namespaces système)
NAMESPACES_AUTORISES = [n for n in os.environ.get("NAMESPACES_AUTORISES", "").split(",") if n]
NAMESPACES_INTERDITS = ["kube-system", "kube-public", "monitoring", "agent-ia", "mailpit"]
