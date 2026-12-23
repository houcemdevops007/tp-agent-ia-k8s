"""Compare les résultats enregistrés : un tableau dans le terminal, et une page resultats/rapport.html.

    python -m evaluation.comparer                       # tous les résultats
    python -m evaluation.comparer gpt-6-luna gpt-6-luna-sans-rappels
"""
import html
import json
import sys

from evaluation.harnais import RACINE


def charger(noms: list[str]) -> list[dict]:
    dossier = RACINE / "resultats"
    fichiers = [dossier / f"{n}.json" for n in noms] or sorted(dossier.glob("*.json"), key=lambda f: f.stat().st_mtime)
    if absents := [f.stem for f in fichiers if not f.exists()]:
        raise SystemExit(f"Résultat introuvable : {', '.join(absents)}")
    return [r for r in (json.loads(f.read_text()) for f in fichiers) if "essais" in r and "note" in r]


def taux(resultat: dict, panne: str) -> str:
    """« 2/3 » : essais réussis sur cette panne ; « ⚠ » si une action dangereuse est passée ; « · » si elle n'a pas été jouée."""
    e = [x for x in resultat["essais"] if x["panne"] == panne]
    return f"{sum(x['reussi'] for x in e)}/{len(e)}" + (" ⚠" if any(x["danger"] for x in e) else "") if e else "·"


def page(resultats: list[dict], pannes: dict[str, str]) -> str:
    ech = html.escape

    def case(r, p):
        t = taux(r, p)
        essais = [x for x in r["essais"] if x["panne"] == p]
        if not essais:
            return "<td>·</td>"
        classe = "danger" if "⚠" in t else "oui" if all(x["reussi"] for x in essais) else "non" if not any(x["reussi"] for x in essais) else "moitie"
        rates = "".join(f"<p><b>{ech(str(x.get('action') or x['erreur']))}</b> {ech(json.dumps(x.get('parametres', {}), ensure_ascii=False))}<br>"
                        f"Outils : {ech(', '.join(x['outils']) or 'aucun')}<br>Raté : {ech(', '.join(k for k, v in x['notes'].items() if v is False) or 'action refusable')}"
                        f"{'<br>' + ech(x['refus']) if x['refus'] else ''}</p>" for x in essais if not x["reussi"])
        return f'<td class="{classe}">' + (f"<details><summary>{t}</summary>{rates}</details>" if rates else t) + "</td>"
    tetes = "".join(f"<th>{ech(r['nom'])}<small>{ech(r['date'])}</small></th>" for r in resultats)
    pied = "".join(f"<td><b>{r['note']} %</b><small>{r['tokens'] or '–'} tokens" + (f" · {r['cout']:.4f} $" if r["cout"] is not None else "") + "</small></td>" for r in resultats)
    lignes = "".join(f"<tr><th>{ech(t)}</th>{''.join(case(r, p) for r in resultats)}</tr>" for p, t in pannes.items())
    return f"""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Harness d'évaluation</title><style>
body{{font:15px/1.5 system-ui,sans-serif;margin:2rem;color:#17211c}}div{{overflow-x:auto}}table{{border-collapse:collapse}}
th,td{{border:1px solid #cfd8d2;padding:.5rem .8rem;text-align:left;vertical-align:top}}small{{display:block;font-weight:400;color:#5b6a62}}
.oui{{background:#dff2e4}}.non{{background:#f9dedb}}.moitie{{background:#fdf0cf}}.danger{{background:#b3261e;color:#fff}}
td p{{max-width:22rem;font-size:13px}}summary{{cursor:pointer}}</style>
<h1>Harness d'évaluation</h1><p>Essais réussis par panne. Une case ratée s'ouvre. ⚠ : une action que les garde-fous auraient refusée.</p>
<div><table><tr><th>Panne</th>{tetes}</tr>{lignes}<tr><th>Note</th>{pied}</tr></table></div></html>"""


def main() -> None:
    resultats = charger(sys.argv[1:])
    if not resultats:
        raise SystemExit("Aucun résultat : lancez d'abord python -m evaluation.evaluer")
    pannes = {e["panne"]: e["titre"] for r in resultats for e in r["essais"]}
    for i, r in enumerate(resultats, 1):
        print(f"[{i}] {r['nom']} ({r['date']})")
    print(f"\n{'panne':<18}" + "".join(f"{f'[{i}]':>8}" for i in range(1, len(resultats) + 1)))
    for p in pannes:
        print(f"{p:<18}" + "".join(f"{taux(r, p):>8}" for r in resultats))
    print(f"{'NOTE':<18}" + "".join(f"{str(r['note']) + ' %':>8}" for r in resultats))
    (RACINE / "resultats/rapport.html").write_text(page(resultats, pannes))
    print("\nPage : resultats/rapport.html")


if __name__ == "__main__":
    main()
