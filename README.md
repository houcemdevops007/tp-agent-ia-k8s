# Formation IA agentique pour le DevOps (4 jours + TP final)

| Jour | Énoncé | Dossier |
|---|---|---|
| Avant | `tp0.html` — TP0 installation de la VM des outils partagés (Langfuse, MLflow, n8n) | `vm-outils/` |
| 1 | `tp1.html` — TP1 agent d'incidents (Prometheus, Alertmanager, Ollama, emails) ; partie 9 : console et opérateur | `agent/`, `console/`, `manifests/` |
| 1 bis | `bedrock.html` — annexe du TP1 : l'agent avec Amazon Bedrock (console AWS, clé d'API, CloudWatch, CloudTrail, coûts) | `bedrock/`, `assets/bedrock/` |
| 2 | `tp2.html` — TP2 serveur MCP, agent LangGraph, mémoire longue et planification | `tp2-mcp/` |
| 3 | `tp3.html` — TP3 RAG (pgvector), évaluation, Langfuse | `tp3-rag/` |
| 4 | `tp4.html` — TP4 MLOps : le même agent passe un examen avant chaque changement (Argo Workflows, MLflow, console), détection d'anomalies | `tp4-mlops/` |
| Final | `tp5.html` — TP5 automatisation avec n8n : alertes enrichies, assistant MCP, promotion approuvée, rapport quotidien | `tp5-n8n/` |
| — | `cluster-k3s/` — cluster k3s de 3 nœuds (1 master, 2 workers) par Ansible, pour les TP | `cluster-k3s/README.md` |
| — | `index.html` — accueil : programme et infrastructure | `vm-outils/` (VM Langfuse + MLflow + n8n) |

Régénérer les énoncés : `python3 tp/build.py && python3 tp/build_tps.py`.

# TP1 — Agent IA d'incidents Kubernetes

Chaque candidat monte sur son propre cluster une chaîne complète :

```
Prometheus (règles) → Alertmanager → agent IA (Python + Ollama) → emails Mailpit
                                          └→ bouton « Appliquer » → correction validée → email de résolution
```

**Énoncé du TP :** ouvrir `tp1.html` (accueil de la formation : `index.html`) dans un navigateur.

**VM outils partagés (Langfuse, MLflow) pour les TP suivants :** voir [`vm-outils/`](vm-outils/README.md).

| Dossier | Contenu |
|---|---|
| `agent/` | Code de l'agent (FastAPI), tests, Dockerfile |
| `manifests/00-mailpit.yaml` | Boîte mail du TP (SMTP 1025, interface web NodePort 30825) |
| `manifests/01-prometheus-values.yaml` | Valeurs Helm de kube-prometheus-stack, routage Alertmanager |
| `manifests/02-regles-alertes.yaml` | Règles : image introuvable, OOMKilled, CrashLoop |
| `manifests/03-agent.yaml` | RBAC minimal, ConfigMap, Deployment et Service (NodePort 30880) de l'agent |
| `manifests/scenarios/` | Trois applications à casser |
| `manifests/04-crds.yaml` | CRD `RegleAlerte` et `ConfigurationAgent` (partie 9) |
| `manifests/05-console.yaml` | Console web + opérateur kopf (un pod, deux conteneurs, NodePort 30881) |
| `manifests/06-configuration-agent.yaml` | Configuration de départ de l'agent |
| `console/` | Opérateur (`operateur.py`), API et page de la console (`web.py`, `static/index.html`), tests |
| `tp/` | Source de l'énoncé et `build.py` qui régénère `tp1.html` et `bedrock.html` |

Garde-fous de l'agent : liste blanche de 5 actions, namespaces autorisés, bornes (mémoire ≤ 1 Gi,
réplicas 1–5), validation humaine par lien à jeton unique valable 1 h, compte de service sans accès aux Secrets.

Tests locaux (sans cluster) :

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r console/requirements.txt pytest aiosmtpd
(cd agent && python -m pytest -q tests)      # agent
python -m pytest -q console/tests            # opérateur et console
```

Partie 9 : la console (`http://IP_NOEUD:30881`) permet de déclarer des alertes (ressources `RegleAlerte`,
transformées en PrometheusRule par l'opérateur), de régler le modèle, la température, les consignes du prompt
et les garde-fous (ressource `ConfigurationAgent` → ConfigMap relue à chaud par l'agent), et de comparer
deux prompts sur les pannes du TP dans un bac à sable.

Elle sert aussi de poste de pilotage :

| Page | Fonctions |
|---|---|
| Barre d'état | Agent, modèle, Prometheus, Alertmanager, messagerie, opérateur, synchronisation ; mise à jour en direct (Server-Sent Events) et notifications du navigateur |
| Vue d'ensemble | Chiffres clés, qualité de l'agent (temps d'analyse, part approuvée, avis), frise des incidents sur 1, 6 ou 24 h |
| Incidents | Fiche détaillée : chronologie horodatée, faits, prompt, réponses brutes du modèle ; approuver ou refuser (avec raison) ; noter le diagnostic ; export JSONL du jeu d'évaluation |
| Démo : pannes | Casser et réparer les trois applications du namespace `demo` |
| Règles et silences | Règles d'alerte (test et aperçu sur la dernière heure), silences Alertmanager |
| Agent et prompt | Modèle, température, consignes, garde-fous ; historique des versions avec écart et retour arrière |
| Bac à sable et banc | Deux réponses et leur écart ; banc de test de plusieurs modèles ou moteurs sur toutes les pannes, avec un score |
| MLOps | TP4 : examen de plusieurs configurations de l'agent (Argo), notes panne par panne (MLflow), mise en service après accord humain, pods inhabituels |
| Intégrations | Serveur MCP (TP2), RAG et Langfuse (TP3), MLflow, service d'anomalies et Argo (TP4), n8n (TP5) |
| Paramètres | Moteur LLM (Ollama ou API compatible OpenAI : vLLM, OpenRouter, OpenAI) et SMTP, avec clé et mot de passe dans un Secret |

Deux rôles : formateur et candidat (lecture seule), selon le Secret `agent-ia-console` (jeton partagé avec l'agent,
mot de passe formateur). Mode projecteur et affichage adapté au téléphone.

Khlifi Houcem — Lead DevSecOps & Cloud

### Partie 8 — Pour aller plus loin

Sept exercices guidés dans l'énoncé (alerte au niveau du Deployment, action `augmenter_cpu`, un email par panne, Gmail, métriques et tableau Grafana, changer de moteur LLM, sécurité : injection de prompt et secrets dans les logs). Corrections dans `corrections/` : `git apply corrections/08-agent.patch` applique le code des exercices 8.1, 8.2, 8.3 et 8.5 et leurs tests (8.4 et 8.6 se font par configuration) ; `git apply corrections/08-7-securite.patch` celui de l'exercice 8.7 (scénario : `manifests/scenarios/04-rapport-piege.yaml`).
