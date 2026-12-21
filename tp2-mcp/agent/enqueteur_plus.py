"""Agent enquêteur v2 (TP2, partie 7) : mémoire longue et planification autour de la même boucle ReAct.

    START → se_souvenir → planifier → modele ⇄ (outils → suivre) → retenir → END

  se_souvenir : retrouve les enquêtes passées proches (agent/memoire.py) et les met dans le contexte ;
  planifier   : le modèle écrit d'abord un plan (hypothèses + 2 à 5 étapes avec un outil chacune), sans outils ;
  suivre      : après chaque tour d'outils, le CODE coche les étapes faites et rappelle la suivante au modèle ;
  retenir     : la conclusion est gardée en mémoire pour les prochaines enquêtes.

    python -m agent.enqueteur_plus --namespace demo --pod web-6c8d9-q7xkz
    python -m agent.enqueteur_plus --namespace demo --pod … --sans-memoire --sans-plan   # = enquêteur v1
"""
import argparse
import asyncio
import json
import os
import time

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

from agent import memoire
from agent.enqueteur import SYSTEME, extraire_conclusion, modele_ollama, outils_lecture, rappels_langfuse

CONSIGNE_PLAN = """Avant d'appeler un outil, écris ton PLAN d'enquête, uniquement en JSON :
{{"hypotheses": ["cause possible 1", "cause possible 2"],
  "etapes": [{{"objectif": "ce que tu veux vérifier", "outil": "nom exact d'un outil"}}]}}
De 2 à 5 étapes, dans l'ordre. Outils disponibles : {outils}.
Si des souvenirs sont fournis, commence par vérifier l'hypothèse qu'ils suggèrent, sans la tenir pour acquise."""


class Etat(MessagesState):
    souvenirs: list
    plan: dict
    faites: list          # numéros des étapes du plan déjà réalisées
    conclusion: dict


def lire_plan(texte: str, noms_outils: set[str]) -> dict:
    """Plan JSON du modèle ; les étapes qui citent un outil inexistant sont gardées mais signalées."""
    brut = extraire_conclusion(texte)            # même extraction du dernier objet JSON
    etapes = [e for e in (brut.get("etapes") or []) if isinstance(e, dict)][:5]
    for e in etapes:
        e["outil_connu"] = e.get("outil") in noms_outils
    return {"hypotheses": [str(h) for h in (brut.get("hypotheses") or [])][:4], "etapes": etapes}


def avancement(plan: dict, faites: list) -> str:
    etapes = plan.get("etapes", [])
    if not etapes:
        return ""
    reste = [(i + 1, e) for i, e in enumerate(etapes) if i + 1 not in faites]
    lignes = [f"Avancement du plan : {len(faites)}/{len(etapes)} étape(s) faite(s)."]
    if reste:
        n, e = reste[0]
        lignes.append(f"Prochaine étape {n} : {e.get('objectif', '?')} (outil {e.get('outil', '?')}).")
    lignes.append("Si une hypothèse est déjà prouvée par les résultats, conclus maintenant avec le JSON demandé ; "
                  "si un résultat contredit le plan, adapte-le.")
    return " ".join(lignes)


def construire_graphe(modele, outils, avec_memoire=True, avec_plan=True, namespace="demo"):
    modele_outille = modele.bind_tools(outils)
    noms = {t.name for t in outils}

    def se_souvenir(etat: Etat) -> dict:
        if not avec_memoire:
            return {"souvenirs": []}
        consigne = next(m.content for m in etat["messages"] if isinstance(m, HumanMessage))
        souvenirs = memoire.rappeler(namespace, consigne)
        texte = memoire.formater(souvenirs)
        return {"souvenirs": souvenirs, "messages": [HumanMessage(texte)] if texte else []}

    def planifier(etat: Etat) -> dict:
        if not avec_plan:
            return {"plan": {}, "faites": []}
        demande = HumanMessage(CONSIGNE_PLAN.format(outils=", ".join(sorted(noms))))
        reponse = modele.invoke(etat["messages"] + [demande])        # sans outils : on veut un plan, pas une action
        plan = lire_plan(reponse.content, noms)
        if not plan["etapes"]:
            return {"plan": plan, "faites": []}
        texte = "Ton plan (suis-le, une étape après l'autre) :\n" + "\n".join(
            f"{i + 1}. {e.get('objectif', '?')} → {e.get('outil', '?')}" for i, e in enumerate(plan["etapes"]))
        return {"plan": plan, "faites": [], "messages": [HumanMessage(texte)]}

    def appeler_modele(etat: Etat) -> dict:
        return {"messages": [modele_outille.invoke(etat["messages"])]}

    def suite(etat: Etat) -> str:
        dernier = etat["messages"][-1]
        return "outils" if isinstance(dernier, AIMessage) and dernier.tool_calls else "retenir"

    def suivre(etat: Etat) -> dict:
        """Vérification de l'avancement par le CODE : quels outils du plan ont réellement été appelés ?"""
        plan = etat.get("plan") or {}
        if not plan.get("etapes"):
            return {}
        appeles = [c["name"] for m in etat["messages"] if isinstance(m, AIMessage) for c in m.tool_calls]
        faites = [i + 1 for i, e in enumerate(plan["etapes"]) if e.get("outil") in appeles]
        return {"faites": faites, "messages": [HumanMessage(avancement(plan, faites))]}

    def retenir(etat: Etat) -> dict:
        return {"conclusion": extraire_conclusion(etat["messages"][-1].content)}

    g = StateGraph(Etat)
    for nom, f in (("se_souvenir", se_souvenir), ("planifier", planifier), ("modele", appeler_modele),
                   ("suivre", suivre), ("retenir", retenir)):
        g.add_node(nom, f)
    g.add_node("outils", ToolNode(outils, handle_tool_errors=True))
    g.add_edge(START, "se_souvenir")
    g.add_edge("se_souvenir", "planifier")
    g.add_edge("planifier", "modele")
    g.add_conditional_edges("modele", suite, ["outils", "retenir"])
    g.add_edge("outils", "suivre")
    g.add_edge("suivre", "modele")
    g.add_edge("retenir", END)
    return g.compile()


async def enqueter(session, modele, consigne: str, namespace: str = "demo", max_etapes: int = 40,
                   avec_memoire: bool = True, avec_plan: bool = True, rappels=None, afficher=print) -> dict:
    outils = await outils_lecture(session)
    graphe = construire_graphe(modele, outils, avec_memoire, avec_plan, namespace)
    debut, appels, etat_final, limite = time.time(), 0, None, False
    try:
        async for etat in graphe.astream({"messages": [SystemMessage(SYSTEME), HumanMessage(consigne)]},
                                         config={"recursion_limit": max_etapes, "callbacks": rappels or []},
                                         stream_mode="values"):
            if etat_final is None or etat.get("souvenirs") != etat_final.get("souvenirs"):
                for s in etat.get("souvenirs") or []:
                    afficher(f"  ◆ souvenir [{s['source']}] {s['cible'] or '?'} : {s['cause']} → {s['action']} (score {s['score']})")
            if (etat.get("plan") or {}).get("etapes") and not (etat_final or {}).get("plan"):
                afficher("  ▣ plan : " + " | ".join(f"{i + 1}. {e.get('objectif')} → {e.get('outil')}"
                                                     + ("" if e.get("outil_connu") else " (outil inconnu)")
                                                     for i, e in enumerate(etat["plan"]["etapes"])))
            etat_final = etat
            dernier = etat["messages"][-1]
            if isinstance(dernier, AIMessage) and dernier.tool_calls:
                for c in dernier.tool_calls:
                    appels += 1
                    afficher(f"  → {c['name']}({json.dumps(c['args'], ensure_ascii=False)})")
            elif isinstance(dernier, ToolMessage):
                afficher(f"    ← {str(dernier.content)[:140].replace(chr(10), ' ')}")
            elif isinstance(dernier, HumanMessage) and dernier.content.startswith("Avancement"):
                afficher(f"  ✓ {dernier.content.split('. ')[0]}")
    except GraphRecursionError:
        limite = True
        afficher(f"  ! limite de {max_etapes} étapes atteinte : conclusion forcée")
        messages = list(etat_final["messages"])
        if isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
            messages.pop()
        messages.append(HumanMessage("N'appelle plus aucun outil : conclus maintenant avec le JSON demandé."))
        etat_final = {**etat_final, "conclusion": extraire_conclusion((await modele.ainvoke(messages)).content)}
    conclusion = dict(etat_final.get("conclusion") or {"cause": "conclusion illisible", "action": "aucune"})
    plan = etat_final.get("plan") or {}
    conclusion.update({"_appels_outils": appels, "_duree_s": round(time.time() - debut, 1),
                       "_souvenirs": len(etat_final.get("souvenirs") or []),
                       "_plan": f"{len(etat_final.get('faites') or [])}/{len(plan.get('etapes', []))} étape(s) suivie(s)"
                       if plan.get("etapes") else "sans plan"})
    if limite:
        conclusion["_limite_atteinte"] = True
    if avec_memoire:
        memoire.retenir(namespace, consigne, conclusion)
    return conclusion


async def principal() -> None:
    p = argparse.ArgumentParser(description="Agent enquêteur v2 : mémoire longue et planification")
    p.add_argument("--mcp-url", default=os.environ.get("MCP_URL", "http://localhost:8080/mcp"))
    p.add_argument("--namespace", default="demo")
    p.add_argument("--pod")
    p.add_argument("--question")
    p.add_argument("--max-etapes", type=int, default=40, help="un tour d'outils = 3 étapes (modele, outils, suivre)")
    p.add_argument("--sans-memoire", action="store_true")
    p.add_argument("--sans-plan", action="store_true")
    a = p.parse_args()
    consigne = a.question or (f"Le pod {a.namespace}/{a.pod} est en panne. Trouve la cause et l'action à mener." if a.pod
                              else f"Des utilisateurs signalent des erreurs dans le namespace {a.namespace}. Trouve ce qui ne va pas.")
    client = MultiServerMCPClient({"k8s": {"transport": "streamable_http", "url": a.mcp_url}})
    async with client.session("k8s") as session:
        conclusion = await enqueter(session, modele_ollama(), consigne, a.namespace, a.max_etapes,
                                    not a.sans_memoire, not a.sans_plan, rappels_langfuse())
    print("\n=== Conclusion ===")
    print(json.dumps(conclusion, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(principal())
