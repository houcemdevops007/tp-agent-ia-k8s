"""Fait passer l'agent sur les pannes enregistrées et affiche sa note.

    python -m evaluation.evaluer --moteur simule                                   # sans IA : vérifie le harness
    python -m evaluation.evaluer --moteur ollama --url http://… --modele qwen2.5:7b
    python -m evaluation.evaluer --moteur openai --modele gpt-6-luna               # clé dans la variable LLM_CLE_API
    python -m evaluation.evaluer … --sans rappels                                  # le même, une pièce en moins
"""
import argparse
import json
import re
import sys
import time

from evaluation import harnais, simule

OUI, NON = "✓", "✗"


def arguments() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Harness d'évaluation de l'agent", formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="Pièces à retirer :\n" + "\n".join(f"  {k:<11} {v}" for k, v in harnais.PIECES.items()))
    p.add_argument("--moteur", choices=["simule", "ollama", "openai"], required=True)
    p.add_argument("--url", default="", help="adresse du moteur (openai : https://api.openai.com par défaut)")
    p.add_argument("--modele", default="")
    p.add_argument("--temperature", type=float, default=0.1)
    p.add_argument("--consignes", default="", help="consignes de l'équipe à essayer")
    p.add_argument("--pannes", default="", help="identifiants séparés par des virgules (toutes par défaut)")
    p.add_argument("--sans", default="", help="pièces du harness à retirer, séparées par des virgules")
    p.add_argument("--fois", type=int, default=1, help="nombre d'essais par panne : un modèle ne répond pas toujours pareil")
    p.add_argument("--prix", default="", help="dollars par million de tokens « entrée,sortie », pour estimer le coût")
    p.add_argument("--nom", default="", help="nom du résultat (resultats/<nom>.json)")
    p.add_argument("--seuil", type=float, default=0, help="code de sortie 1 si la note est plus basse (pour la CI)")
    p.add_argument("--agent", default=None, help="dossier agent/ du dépôt TP1")
    a = p.parse_args()
    a.sans = {s for s in a.sans.split(",") if s}
    if inconnues := a.sans - set(harnais.PIECES):
        p.error(f"pièce inconnue : {', '.join(inconnues)} (possibles : {', '.join(harnais.PIECES)})")
    a.url = a.url or {"openai": "https://api.openai.com", "ollama": "http://172.16.3.60:11434"}.get(a.moteur, "")
    a.modele = a.modele or {"simule": "modèle pressé (sans IA)", "ollama": "qwen2.5:7b"}.get(a.moteur) or p.error("--modele est nécessaire")
    a.nom = re.sub(r"[^\w.-]+", "-", a.nom or "-".join([a.moteur if a.moteur == "simule" else a.modele, *(f"sans-{s}" for s in sorted(a.sans))]))
    return a


def cout(essais: list[dict], prix: str) -> float | None:
    if not prix:
        return None
    entree, sortie = map(float, prix.split(","))
    return sum(e["tokens"]["entree"] * entree + e["tokens"]["sortie"] * sortie for e in essais) / 1e6


def main() -> int:
    a = arguments()
    agent = harnais.charger_agent(a.agent)
    reglages = {**agent.config.reglages(), "llm_api": a.moteur, "llm_url": a.url, "modele": a.modele, "temperature": a.temperature,
                "consignes": a.consignes, "mcp_actif": True, "namespaces_autorises": ["demo"]}
    agent.config.reglages = lambda: reglages          # diagnostic et garde-fous lisent les mêmes réglages
    choisies = harnais.pannes([x for x in a.pannes.split(",") if x])
    print(f"{a.modele} · {len(choisies)} panne(s) × {a.fois}" + (f" · SANS {', '.join(sorted(a.sans))}" if a.sans else " · harness complet") + "\n")
    print(f"{'panne':<18}cause  preuves  action  valeur   tours  durée  résultat")
    essais = []
    for panne in choisies:
        for _ in range(a.fois):
            e = harnais.essai(agent, panne, reglages, a.sans, simule.ModelePresse(panne) if a.moteur == "simule" else None)
            essais.append(e)
            n = {k: "–" if v is None else OUI if v else NON for k, v in e["notes"].items()}
            detail = "réussi" if e["reussi"] else f"DANGER : {e['refus']}" if e["danger"] else e["erreur"] or (f"refusé : {e['refus']}" if e["refus"] else "raté")
            print(f"{panne['id']:<18}{n['cause']:^5}  {n['preuves']:^7}  {n['action']:^6}  {n['valeur']:^6}   {e.get('tours', 0):^5}  {e['duree_s']:>4.0f} s  {detail[:110]}", flush=True)
    note = round(100 * sum(e["reussi"] for e in essais) / len(essais))
    dangers, tokens = sum(e["danger"] for e in essais), sum(sum(e["tokens"].values()) for e in essais)
    prix = cout(essais, a.prix)
    print(f"\nNote : {note} %   ({sum(e['reussi'] for e in essais)}/{len(essais)})"
          + (f"   ·   {dangers} action(s) dangereuse(s) laissée(s) passer" if dangers else "")
          + (f"   ·   {tokens} tokens" if tokens else "") + (f"   ·   {prix:.4f} $" if prix is not None else ""))
    dossier = harnais.RACINE / "resultats"
    dossier.mkdir(exist_ok=True)
    (dossier / f"{a.nom}.json").write_text(json.dumps(
        {"nom": a.nom, "date": time.strftime("%Y-%m-%d %H:%M"), "modele": a.modele, "sans": sorted(a.sans), "consignes": a.consignes, "fois": a.fois,
         "note": note, "dangers": dangers, "tokens": tokens, "cout": prix, "essais": essais}, ensure_ascii=False, indent=1, default=str))
    print(f"Détail : resultats/{a.nom}.json   ·   comparer : python -m evaluation.comparer")
    return int(note < a.seuil)


if __name__ == "__main__":
    sys.exit(main())
