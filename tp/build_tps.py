"""Génère tp0.html, tp2.html à tp5.html et index.html (page d'accueil de la formation) avec le style et le script de l'énoncé du TP1.

Chaque énoncé est un fragment HTML (contenu de <body>) : tp2-mcp/enonce.frag.html, etc.
"""
import pathlib
import re

RACINE = pathlib.Path(__file__).resolve().parent.parent
source = (RACINE / "tp/source.html").read_text()
style = re.search(r"<style>.*?</style>", source, re.S).group(0)
script = re.search(r"<script>.*?</script>", source, re.S).group(0)

PAGES = {
    "tp0.html": ("vm-outils/enonce.frag.html", "TP0 — Installer la VM des outils partagés"),
    "tp2.html": ("tp2-mcp/enonce.frag.html", "TP2 — MCP et agent outillé"),
    "tp3.html": ("tp3-rag/enonce.frag.html", "TP3 — RAG et évaluation"),
    "tp4.html": ("tp4-mlops/enonce.frag.html", "TP4 — MLOps avec Argo Workflows et MLflow"),
    "tp5.html": ("tp5-n8n/enonce.frag.html", "TP5 — Automatiser l'exploitation avec n8n"),
    "index.html": ("tp/formation.frag.html", "Formation IA agentique pour le DevOps"),
}

for sortie, (fragment, titre) in PAGES.items():
    corps = (RACINE / fragment).read_text()
    js = script.replace("var cle='tp-agent-ia-k8s';", f"var cle='tp-agent-ia-k8s-{sortie}';")
    if 'id="avancement"' not in corps:  # page sans étapes à cocher
        js = ""
    html = (f'<!doctype html>\n<html lang="fr">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{titre}</title>\n'
            f'{style}\n</head>\n<body>\n{corps}\n{js}\n</body>\n</html>\n')
    (RACINE / sortie).write_text(html)
    print(f"{sortie} généré")
