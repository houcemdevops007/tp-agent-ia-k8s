"""Agent enquêteur (TP2) : un graphe LangGraph qui choisit lui-même les outils MCP à appeler.

À la différence de l'agent du TP1 (chemin fixe : collecter → demander → vérifier), celui-ci boucle :
le modèle décide quel outil appeler, lit le résultat, et recommence jusqu'à pouvoir conclure.

    python -m agent.enqueteur --namespace demo --pod web-6c8d9-q7xkz
    python -m agent.enqueteur --alertes          # enquête sur les alertes actives
"""
import argparse
import asyncio
import json
import os
import re
import time

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

ACTIONS = ("redemarrer", "revenir_version_precedente", "augmenter_memoire", "ajuster_replicas", "aucune")

SYSTEME = f"""Tu es un ingénieur SRE d'astreinte qui enquête sur un incident Kubernetes.
Tu disposes d'outils (MCP) pour observer le cluster. Méthode :
1. Observe avant de conclure : appelle les outils utiles, un ou plusieurs à la fois.
2. N'invente jamais un fait : chaque affirmation doit venir du résultat d'un outil.
3. Si un outil chercher_runbook existe, consulte-le avec le symptôme observé et cite le runbook utilisé.
4. Arrête-toi dès que tu as assez de preuves (8 appels d'outils au plus).
Ta DERNIÈRE réponse, sans appel d'outil, est uniquement ce JSON :
{{"cause": "...", "preuves": ["fait 1 (outil)", "fait 2 (outil)"], "action": "une valeur parmi {list(ACTIONS)}",
  "parametres": {{}}, "commande_manuelle": "kubectl ...", "runbook": "titre ou null"}}"""


def construire_graphe(modele, outils):
    """Le graphe ReAct, écrit à la main pour voir la boucle : modele → (outils → modele)* → fin."""
    modele_outille = modele.bind_tools(outils)

    def appeler_modele(etat: MessagesState) -> dict:
        return {"messages": [modele_outille.invoke(etat["messages"])]}

    def suite(etat: MessagesState) -> str:
        dernier = etat["messages"][-1]
        return "outils" if isinstance(dernier, AIMessage) and dernier.tool_calls else END

    graphe = StateGraph(MessagesState)
    graphe.add_node("modele", appeler_modele)
    graphe.add_node("outils", ToolNode(outils, handle_tool_errors=True))
    graphe.add_edge(START, "modele")
    graphe.add_conditional_edges("modele", suite, ["outils", END])
    graphe.add_edge("outils", "modele")
    return graphe.compile()


def extraire_conclusion(texte: str) -> dict:
    """Le dernier objet JSON du message final ; action hors liste blanche → « aucune »."""
    blocs = re.findall(r"\{.*\}", texte or "", flags=re.S)
    try:
        conclusion = json.loads(blocs[-1]) if blocs else {}
    except json.JSONDecodeError:
        conclusion = {}
    if not conclusion:
        return {"cause": "conclusion illisible", "brut": (texte or "")[:500], "action": "aucune"}
    if conclusion.get("action") not in ACTIONS:
        conclusion["action_refusee"] = conclusion.get("action")
        conclusion["action"] = "aucune"
    return conclusion


async def outils_lecture(session):
    """Seulement les outils marqués readOnlyHint par le serveur : l'enquêteur ne peut rien modifier."""
    lecture = {t.name for t in (await session.list_tools()).tools if t.annotations and t.annotations.readOnlyHint}
    return [t for t in await load_mcp_tools(session) if t.name in lecture]


async def enqueter(session, modele, consigne: str, max_etapes: int = 20, rappels=None, afficher=print) -> dict:
    outils = await outils_lecture(session)
    afficher(f"Outils disponibles : {', '.join(sorted(t.name for t in outils))}")
    graphe = construire_graphe(modele, outils)
    debut, appels = time.time(), 0
    etat_final = None
    config = {"recursion_limit": max_etapes, "callbacks": rappels or []}
    limite_atteinte = False
    try:
        async for etat in graphe.astream({"messages": [SystemMessage(SYSTEME), HumanMessage(consigne)]},
                                         config=config, stream_mode="values"):
            etat_final = etat
            dernier = etat["messages"][-1]
            if isinstance(dernier, AIMessage) and dernier.tool_calls:
                for appel in dernier.tool_calls:
                    appels += 1
                    afficher(f"  → {appel['name']}({json.dumps(appel['args'], ensure_ascii=False)})")
            elif isinstance(dernier, ToolMessage):
                afficher(f"    ← {str(dernier.content)[:160].replace(chr(10), ' ')}")
    except GraphRecursionError:
        # garde-fou de boucle atteint : au lieu de planter, on demande au modèle de conclure avec ce qu'il a,
        # SANS outils. Si l'état s'arrête sur une demande d'outil restée sans réponse, on la retire.
        limite_atteinte = True
        afficher(f"  ! limite de {max_etapes} étapes atteinte : conclusion forcée avec les preuves déjà réunies")
        messages = list(etat_final["messages"])
        if isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
            messages.pop()
        messages.append(HumanMessage("Tu as atteint la limite d'étapes. N'appelle plus aucun outil : "
                                     "conclus maintenant avec le JSON demandé, à partir des résultats déjà obtenus."))
        etat_final = {"messages": messages + [await modele.ainvoke(messages, config={"callbacks": rappels or []})]}
    conclusion = extraire_conclusion(etat_final["messages"][-1].content)
    if limite_atteinte:
        conclusion["_limite_atteinte"] = True
    conclusion["_appels_outils"] = appels
    conclusion["_duree_s"] = round(time.time() - debut, 1)
    return conclusion


def modele_ollama():
    from langchain_ollama import ChatOllama
    return ChatOllama(model=os.environ.get("OLLAMA_MODELE", "qwen2.5:7b"),
                      base_url=os.environ.get("OLLAMA_URL", "http://172.16.3.60:11434"),
                      temperature=float(os.environ.get("TEMPERATURE", "0.1")))


def rappels_langfuse() -> list:
    """TP3 : si les variables Langfuse sont définies, chaque étape de l'enquête devient une trace."""
    if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        return []
    from langfuse.langchain import CallbackHandler
    return [CallbackHandler()]


async def principal() -> None:
    p = argparse.ArgumentParser(description="Agent enquêteur MCP")
    p.add_argument("--mcp-url", default=os.environ.get("MCP_URL", "http://localhost:8080/mcp"))
    p.add_argument("--namespace", default="demo")
    p.add_argument("--pod")
    p.add_argument("--alertes", action="store_true", help="enquêter sur les alertes actives")
    p.add_argument("--max-etapes", type=int, default=30, help="étapes du graphe (un appel d'outil = 2 étapes)")
    p.add_argument("--question", help="consigne libre, par exemple « quels pods manquent de mémoire dans demo ? »")
    a = p.parse_args()
    if a.question:
        consigne = a.question
    elif a.pod:
        consigne = f"Le pod {a.namespace}/{a.pod} est en panne. Trouve la cause et l'action à mener."
    elif a.alertes:
        consigne = "Regarde les alertes actives et enquête sur la plus grave. Trouve la cause et l'action à mener."
    else:
        consigne = f"Des utilisateurs signalent des erreurs dans le namespace {a.namespace}. Trouve ce qui ne va pas."
    client = MultiServerMCPClient({"k8s": {"transport": "streamable_http", "url": a.mcp_url}})
    async with client.session("k8s") as session:
        conclusion = await enqueter(session, modele_ollama(), consigne, a.max_etapes, rappels_langfuse())
    print("\n=== Conclusion ===")
    print(json.dumps(conclusion, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(principal())
