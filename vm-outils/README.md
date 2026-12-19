# VM « outils partagés » de la formation agent IA

Une VM hors des clusters, installée une fois par le formateur, qui héberge pour toute la classe :

| Outil | Rôle dans la formation | Port |
|---|---|---|
| **Langfuse** | Traces de chaque appel de l'agent au modèle (prompt, réponse, durée, outils appelés), évaluations | 3000 |
| **MLflow** | Suivi des expériences, comparaison des prompts et modèles, registre de modèles (TP4) | 5000 |
| **n8n** | Workflows d'automatisation du TP5 (alertes, assistant MCP, approbations, rapports) | 5678 |
| MinIO de Langfuse | Pièces jointes des traces, utilisé par les navigateurs | 9090 |

Ollama reste sur sa propre VM (172.16.3.60). Argo Workflows, pgvector et les agents restent dans le cluster de chaque candidat.

```
 Cluster candidat 1 ─┐
 Cluster candidat 2 ─┼──► VM outils partagés ── :3000 Langfuse (web, worker, Postgres, ClickHouse, Redis, MinIO)
 Cluster candidat N ─┘                       ├─ :5000 MLflow    (serveur, Postgres, fichiers)
                                             └─ :5678 n8n       (n8n, Postgres) — appelle aussi les NodePorts des clusters
```

## Prérequis

| | Minimum conseillé |
|---|---|
| Système | Ubuntu 22.04 / 24.04 ou Debian 12 |
| vCPU | 6 |
| RAM | 24 Go (Langfuse seul en demande 16 ; ClickHouse plante en dessous) ; 26 Go avec n8n |
| Disque | 150 Go |
| Réseau | IP fixe sur le réseau du lab, joignable par les nœuds de tous les clusters ; accès Internet pour télécharger les images |

## Installation (environ 20 minutes)

```bash
git clone https://github.com/houcemdevops007/tp-agent-ia-k8s.git
cd tp-agent-ia-k8s/vm-outils

sudo ./01-preparer-vm.sh        # Docker + Compose, rotation des journaux ; vérifie CPU, RAM, disque
                                # se déconnecter / reconnecter (groupe docker)
./02-configurer.sh              # demande l'IP de la VM et l'email formateur, génère tous les secrets dans .env
./03-demarrer.sh                # télécharge, démarre, attend que Langfuse et MLflow répondent
cp candidats.exemple.txt candidats.txt && nano candidats.txt
./04-candidats.sh candidats.txt # expériences MLflow + une fiche de connexion par candidat dans fiches/
./05-verifier.sh                # santé des services, clés Langfuse, mémoire, disque
```

### Ajouter n8n (TP5)

Une installation faite avec la version actuelle de `02-configurer.sh` contient déjà les secrets de n8n, et `03-demarrer.sh` le démarre. Sur une VM installée avant le TP5 :

```bash
git pull
./06-n8n.sh                     # ajoute N8N_ENCRYPTION_KEY et le mot de passe de sa base à .env, démarre n8n
```

Puis :

1. ouvrir `http://IP_VM:5678` et créer le compte **propriétaire** (formateur) ;
2. Settings → n8n API → **Create an API key** ;
3. `N8N_API_KEY=<clé> ./07-n8n-candidats.sh candidats.txt` : un compte membre par candidat, le lien d'invitation est ajouté à sa fiche (`<identifiant>@formation.local` si la ligne n'a pas d'email).

`N8N_ENCRYPTION_KEY` chiffre les identifiants enregistrés dans n8n : sans elle, une sauvegarde de la base est inutilisable. `sauvegarder.sh` copie `.env` avec la base.

n8n doit joindre, dans chaque cluster, les NodePorts 30880 (agent), 30882 (serveur MCP), 30746 (Argo) et 30826 (SMTP de Mailpit), et Alertmanager doit joindre n8n sur 5678 : ouvrez ces flux entre la VM et les nœuds.

`02-configurer.sh` affiche le mot de passe du compte formateur Langfuse : notez-le. Il est aussi dans `.env` (`LANGFUSE_INIT_USER_PASSWORD`).

## Ce que reçoit chaque candidat

`04-candidats.sh` écrit `fiches/<candidat>.txt` avec :

- l'URL de MLflow et ses deux expériences : `tp4-<candidat>` et `tp4-<candidat>-anomalies` ;
- l'URL de Langfuse et les clés du **projet partagé** « Formation agent IA » ;
- la commande de test à lancer depuis son cluster.

**Pourquoi un projet Langfuse partagé ?** Créer automatiquement un projet par personne passe par l'API d'administration de Langfuse, réservée à l'édition Entreprise. Ici, chaque candidat crée son compte (« Sign up ») et rejoint automatiquement le projet partagé (variables `LANGFUSE_DEFAULT_*`). Il envoie `user_id=<candidat>` dans ses traces et filtre l'interface sur son identifiant.

**MLflow n'a pas d'authentification** dans cette installation : la règle est que chacun n'écrit que dans ses expériences. Pour un groupe moins discipliné, MLflow propose une authentification par utilisateur (`mlflow server --app-name basic-auth`).

## Test depuis un cluster

```bash
kubectl run test-outils --rm -it --image=curlimages/curl --restart=Never -- \
  sh -c 'curl -s http://IP_VM:5000/health; echo; curl -s http://IP_VM:3000/api/public/health; echo'
```

Réponse attendue : `OK`, puis un JSON contenant `"status":"OK"`.

## Exploitation

| Besoin | Commande |
|---|---|
| État et ressources | `./05-verifier.sh` |
| Journaux Langfuse | `docker compose --env-file .env -p langfuse -f langfuse/docker-compose.yml logs -f langfuse-web langfuse-worker` |
| Journaux MLflow | `docker compose --env-file .env -p mlflow -f mlflow/docker-compose.yml logs -f mlflow` |
| Journaux n8n | `docker compose --env-file .env -p n8n -f n8n/docker-compose.yml logs -f n8n` |
| Mettre à jour n8n | changer `N8N_IMAGE_TAG` dans `.env`, puis `./06-n8n.sh` |
| Arrêter / relancer | `docker compose … stop` / `./03-demarrer.sh` |
| Sauvegarder | `./sauvegarder.sh` (bases PostgreSQL, fichiers MLflow, `.env`) |
| Nouvelle session de formation | `./reinitialiser.sh` puis reprendre à l'étape 2 |
| Mettre à jour Langfuse | changer `LANGFUSE_IMAGE_TAG` dans `.env`, puis `./03-demarrer.sh` |

## Sécurité

- `.env` contient tous les secrets : il est créé en droits `600` et ignoré par Git. Ne le copiez pas dans un dépôt.
- Docker publie ses ports **en contournant ufw**. Filtrez au niveau de Proxmox (pare-feu de la VM) ou du réseau : seuls 3000, 5000, 5678 et 9090 doivent être joignables, et seulement depuis le réseau du lab. Les bases (5432, 8123, 9000, 6379) sont déjà limitées à `127.0.0.1`.
- MLflow 3.5+ refuse les requêtes dont l'en-tête `Host` n'est pas autorisé (protection contre le DNS rebinding). L'IP de la VM est autorisée par `mlflow/docker-compose.yml`. Si vous ajoutez un nom DNS, ajoutez-le à `MLFLOW_SERVER_ALLOWED_HOSTS`.
- Pour fermer les inscriptions Langfuse une fois la classe inscrite : `AUTH_DISABLE_SIGNUP=true` dans `.env`, puis `./03-demarrer.sh`.

## Dépannage

| Symptôme | Cause probable | Correction |
|---|---|---|
| `03-demarrer.sh` : Langfuse « ÉCHEC » après 7 minutes | Migrations encore en cours, ou ClickHouse à court de mémoire | `docker logs langfuse-langfuse-web-1` ; `docker logs langfuse-clickhouse-1 \| grep -i memory` |
| ClickHouse redémarre en boucle | Moins de 8 Go disponibles pour lui | Augmenter la RAM de la VM |
| MLflow : « Invalid Host header - possible DNS rebinding attack detected » | Adresse utilisée absente de `MLFLOW_SERVER_ALLOWED_HOSTS` | L'ajouter dans `mlflow/docker-compose.yml`, puis `./03-demarrer.sh` |
| Les candidats ne joignent pas la VM | Pare-feu Proxmox ou routage entre réseaux | Test `curl` depuis un nœud du cluster, puis règles du pare-feu |
| Un candidat ne voit pas le projet après inscription | Compte créé avant le démarrage avec `LANGFUSE_DEFAULT_*` | Le formateur l'invite : Settings → Members dans le projet |
| Changer l'IP de la VM | `NEXTAUTH_URL` et les URL S3 contiennent l'IP | Remplacer l'IP dans `.env`, puis `./03-demarrer.sh` et `./04-candidats.sh` |

## Fichiers

| Fichier | Contenu |
|---|---|
| `01-preparer-vm.sh` … `05-verifier.sh` | Installation pas à pas |
| `langfuse/docker-compose.yml` | Compose officiel de Langfuse (commit 8c2cdc7), passerelle IA retirée, inscription vers le projet partagé |
| `mlflow/docker-compose.yml`, `mlflow/Dockerfile` | MLflow 3.18.2 avec PostgreSQL ; fichiers servis par MLflow |
| `sauvegarder.sh`, `reinitialiser.sh` | Sauvegarde et remise à zéro |
| `candidats.exemple.txt` | Modèle de liste des candidats |

Khlifi Houcem — Lead DevSecOps & Cloud
