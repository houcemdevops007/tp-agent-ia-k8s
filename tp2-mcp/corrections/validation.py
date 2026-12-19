"""Défi 3 — corrigé : un nœud « valider » dans le graphe de l'agent enquêteur.

    START → modele ⇄ outils → valider → END

Quand le modèle a conclu, le nœud « valider » affiche l'action proposée et attend « oui » au clavier.
Si oui, il appelle l'outil d'écriture correspondant sur le serveur MCP. Le serveur applique ensuite
ses propres règles : garde-fous, puis sa demande de confirmation (élicitation), à laquelle ce client
répond aussi au clavier. Deux validations, à deux niveaux : l'agent ne fait pas confiance au modèle,
le serveur ne fait pas confiance au client.

Prérequis : MCP_ECRITURE=true sur le serveur (partie 5), et MCP_SANS_ETAT absent ou false.
Usage (depuis tp2-mcp, venv activé) :
    python -m corrections.validation --namespace demo --pod web-689cb8d94-d7rcz
"""
import argparse
import asyncio
import json
import os
import time

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from mcp import ClientSession, types
from mcp.client.streamable_http import streamablehttp_client

from agent.enqueteur import SYSTEME, extraire_conclusion, modele_ollama, outils_lecture

# action proposée par le modèle → outil d'écriture du serveur MCP
OUTIL_POUR = {"redemarrer": "redemarrer_deployment",
              "revenir_version_precedente": "revenir_version_precedente",
              "augmenter_memoire": "augmenter_memoire"}


class Etat(MessagesState):
    conclusion: dict
    resultat_action: str


def deployment_du_pod(pod: str) -> str:
    """web-689cb8d94-d7rcz → web (nom du ReplicaSet moins son suffixe)."""
    morceaux = pod.rsplit("-", 2)
    return morceaux[0] if len(morceaux) == 3 else pod


async def demander(question: str) -> bool:
    reponse = await asyncio.to_thread(input, f"{question} (oui/non) : ")
    return reponse.strip().lower() in ("oui", "o", "yes", "y")


def construire_graphe(modele, outils, session, namespace: str, pod: str | None, demander=demander):
    modele_outille = modele.bind_tools(outils)

    def appeler_modele(etat: Etat) -> dict:
        return {"messages": [modele_outille.invoke(etat["messages"])]}

    def suite(etat: Etat) -> str:
        dernier = etat["messages"][-1]
        return "outils" if isinstance(dernier, AIMessage) and dernier.tool_calls else "valider"

    async def valider(etat: Etat) -> dict:
        conclusion = extraire_conclusion(etat["messages"][-1].content)
        action = conclusion.get("action", "aucune")
        if action not in OUTIL_POUR:
            return {"conclusion": conclusion, "resultat_action": "aucune action d'écriture proposée"}
        parametres = conclusion.get("parametres") or {}
        arguments = {"namespace": parametres.get("namespace", namespace),
                     "deployment": parametres.get("deployment") or (deployment_du_pod(pod) if pod else "")}
        if action == "augmenter_memoire":
            arguments |= {"conteneur": parametres.get("conteneur", arguments["deployment"]),
                          "memoire": parametres.get("memoire", "")}
        print("\n=== Action proposée par le modèle ===")
        print(f"Cause : {conclusion.get('cause')}")
        print(f"Outil : {OUTIL_POUR[action]}  {json.dumps(arguments, ensure_ascii=False)}")
        if not arguments["deployment"]:
            return {"conclusion": conclusion, "resultat_action": "NON APPLIQUÉ : deployment inconnu"}
        if not await demander("Appeler cet outil d'écriture ?"):
            return {"conclusion": conclusion, "resultat_action": "NON APPLIQUÉ : refusé au point de validation"}
        resultat = await session.call_tool(OUTIL_POUR[action], arguments)
        return {"conclusion": conclusion, "resultat_action": resultat.content[0].text}

    graphe = StateGraph(Etat)
    graphe.add_node("modele", appeler_modele)
    graphe.add_node("outils", ToolNode(outils, handle_tool_errors=True))
    graphe.add_node("valider", valider)
    graphe.add_edge(START, "modele")
    graphe.add_conditional_edges("modele", suite, ["outils", "valider"])
    graphe.add_edge("outils", "modele")
    graphe.add_edge("valider", END)
    return graphe.compile()


def elicitation_clavier(demander=demander):
    """Répond aux demandes de confirmation du serveur MCP (élicitation) au clavier."""
    async def rappel(contexte, params: types.ElicitRequestParams):
        print(f"\n[serveur MCP] {params.message}")
        ok = await demander("Confirmer côté serveur ?")
        return types.ElicitResult(action="accept", content={"confirmer": ok})
    return rappel


async def enqueter_et_valider(session, modele, consigne, namespace, pod, max_etapes=20, demander=demander):
    outils = await outils_lecture(session)
    graphe = construire_graphe(modele, outils, session, namespace, pod, demander)
    debut = time.time()
    etat = await graphe.ainvoke({"messages": [SystemMessage(SYSTEME), HumanMessage(consigne)]},
                                config={"recursion_limit": max_etapes})
    for m in etat["messages"]:
        if isinstance(m, AIMessage) and m.tool_calls:
            for appel in m.tool_calls:
                print(f"  → {appel['name']}({json.dumps(appel['args'], ensure_ascii=False)})")
    return {**etat["conclusion"], "_resultat_action": etat["resultat_action"], "_duree_s": round(time.time() - debut, 1)}


async def principal() -> None:
    p = argparse.ArgumentParser(description="Agent enquêteur avec point de validation")
    p.add_argument("--mcp-url", default=os.environ.get("MCP_URL", "http://localhost:8080/mcp"))
    p.add_argument("--namespace", default="demo")
    p.add_argument("--pod", required=True)
    p.add_argument("--max-etapes", type=int, default=20)
    a = p.parse_args()
    consigne = f"Le pod {a.namespace}/{a.pod} est en panne. Trouve la cause et l'action à mener."
    async with streamablehttp_client(a.mcp_url) as (lecture, ecriture, _):
        async with ClientSession(lecture, ecriture, elicitation_callback=elicitation_clavier()) as session:
            await session.initialize()
            resultat = await enqueter_et_valider(session, modele_ollama(), consigne, a.namespace, a.pod, a.max_etapes)
    print("\n=== Résultat ===")
    print(json.dumps(resultat, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(principal())
