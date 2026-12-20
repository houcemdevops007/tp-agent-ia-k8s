# Formation IA agentique pour le DevOps (4 jours + TP final)

| Jour | Énoncé | Dossier |
|---|---|---|
| Avant | `tp0.html` — TP0 installation de la VM des outils partagés (Langfuse, MLflow, n8n) | `vm-outils/` |
| 1 | `tp1.html` — TP1 agent d'incidents (Prometheus, Alertmanager, Ollama, emails) ; partie 9 : console et opérateur | `agent/`, `console/`, `manifests/` |
| 2 | `tp2.html` — TP2 serveur MCP et agent LangGraph | `tp2-mcp/` |
| 3 | `tp3.html` — TP3 RAG (pgvector), évaluation, Langfuse | `tp3-rag/` |
| 4 | `tp4.html` — TP4 MLOps : Argo Workflows, MLflow, détection d'anomalies | `tp4-mlops/` |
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
| `tp/` | Source de l'énoncé et `build.py` qui régénère `tp1.html` |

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

Khlifi Houcem — Lead DevSecOps & Cloud

### Partie 8 — Pour aller plus loin

Six exercices guidés dans l'énoncé (alerte au niveau du Deployment, action `augmenter_cpu`, un email par panne, Gmail, métriques et tableau Grafana, API compatible OpenAI pour changer de moteur LLM). Corrections dans `corrections/` : `git apply corrections/08-agent.patch` applique tout le code et ses tests.
