"""Génère index.html à partir de tp/source.html en y insérant le code de l'agent."""
import html
import pathlib

RACINE = pathlib.Path(__file__).resolve().parent.parent
FICHIERS = ["config.py", "main.py", "k8s.py", "llm.py", "mail.py", "store.py"]

blocs = "".join(
    f'<details class="fichier"><summary>agent/app/{f}</summary><div class="bloc"><pre><code>'
    f'{html.escape((RACINE / "agent/app" / f).read_text())}</code></pre></div></details>\n'
    for f in FICHIERS
)
source = (RACINE / "tp/source.html").read_text()
(RACINE / "index.html").write_text(source.replace("{{fichiers}}", blocs))
print("index.html généré")
