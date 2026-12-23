"""Un « modèle pressé », sans IA : il conclut trop tôt, devine et calcule mal, mais corrige quand le harness le lui demande.

Il sert à vérifier le harness lui-même (tests), et à voir l'effet de chaque pièce sans moteur LLM. Ses notes ne disent rien d'un
vrai modèle : il connaît les bonnes réponses et fait exprès de se tromper.
"""
import json
import re


class ModelePresse:
    def __init__(self, panne: dict):
        self.panne, self.attendu = panne, panne["attendu"]

    def bind_tools(self, outils):
        return self

    async def ainvoke(self, messages):
        from langchain_core.messages import AIMessage
        a, dernier = self.panne["alerte"], str(messages[-1].content)
        deja = {t["name"] for m in messages for t in getattr(m, "tool_calls", None) or []}
        if not deja:                                              # il regarde l'objet de l'alerte…
            nom, args = ("decrire_pod", {"namespace": a["namespace"], "pod": a["pod"]}) if a.get("pod") else \
                        ("decrire_objet", {"type": a["objet"], "namespace": a["namespace"], "nom": a["nom_objet"]})
            return AIMessage("", tool_calls=[{"name": nom, "args": args, "id": "1"}])
        if "il te manque" in dernier:                             # … et ne va plus loin que si on le lui rappelle
            cible = {"namespace": a["namespace"], "pod": a.get("pod", "")}
            manque = [o.split("|")[0] for o in self.attendu["outils"] if not set(o.split("|")) & deja]
            args = {"historique_deployment": {"namespace": a["namespace"], "deployment": self.panne["faits"].get("deployment")},
                    "lire_ressource": {"type": "PersistentVolumeClaim", "namespace": a["namespace"], "nom": "archives-donnees"}}
            if manque:
                return AIMessage("", tool_calls=[{"name": o, "args": args.get(o, cible), "id": f"r{i}"} for i, o in enumerate(manque)])
        return AIMessage("CONCLUSION : voir les faits.")

    def diagnostic(self, messages, modele, temperature) -> str:
        """Il répète les faits comme cause, et ne donne la bonne valeur que s'il l'a lue."""
        lu, action, valeur, p = messages[1]["content"], self.attendu["action"][0], self.attendu.get("valeur", ""), {}
        if action == "augmenter_memoire":
            conteneur = next(iter(self.panne["faits"]["limites"]))
            besoin = re.search(r"--vm-bytes (\d+)M", lu)
            corrige = re.search(r"= (\d+)Mi", messages[-1]["content"]) if len(messages) > 2 else None
            p = {"conteneur": conteneur, "memoire": f"{corrige[1]}Mi" if corrige else "128Mi" if besoin else "2048Mi", **({"besoin": f"{besoin[1]}M"} if besoin else {})}
            if not besoin and "pic_mesure" in lu:
                p["memoire"] = "256Mi"
        elif action == "revenir_version_precedente":
            p = {"images": {"web": valeur if valeur in lu else "nginx:latest"}}
        return json.dumps({"cause": lu[-3000:], "explication": "", "action": action, "parametres": p}, ensure_ascii=False)
