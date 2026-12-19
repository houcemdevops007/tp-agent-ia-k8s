"""Réglages communs aux étapes du pipeline."""
import os

CANDIDAT = os.environ.get("CANDIDAT", "anonyme")
EXPERIENCE_AGENT = os.environ.get("EXPERIENCE_AGENT", f"tp4-{CANDIDAT}")
EXPERIENCE_ANOMALIES = os.environ.get("EXPERIENCE_ANOMALIES", f"tp4-{CANDIDAT}-anomalies")
MODELE_ANOMALIES = os.environ.get("MODELE_ANOMALIES", f"anomalies-{CANDIDAT}")
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")
DOSSIER_VARIANTES = os.environ.get("DOSSIER_VARIANTES", "/variantes")
NAMESPACE_AGENT = os.environ.get("NAMESPACE_AGENT", "agent-ia")
