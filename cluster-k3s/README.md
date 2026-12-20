# Cluster k3s pour la formation (1 master + 2 workers)

Trois façons de faire, du plus réaliste au plus léger : **3 VM** (ci-dessous), **3 nœuds dans une seule VM avec k3d**, ou **un seul nœud** sur une VM.

Les TP1 à TP5 tournent sur **k3s** sans modification de code. Ce dossier monte un cluster de trois nœuds avec Ansible, puis indique les deux réglages propres à k3s.

## Pourquoi k3s plutôt que kind

| | k3s | kind |
|---|---|---|
| Nœuds | De vraies VM, comme en production | Des conteneurs Docker sur une seule machine |
| NodePorts (30880, 30882…) | Joignables par l'IP de n'importe quel nœud, comme dans les énoncés | Invisibles hors de la machine, sauf à déclarer chaque port dans `extraPortMappings` à la création |
| n8n et Alertmanager (TP5) | La VM outils joint les nœuds, Alertmanager joint la VM | Le réseau Docker de kind isole le cluster du réseau du lab |
| Ressources | Prometheus, Argo, pgvector et l'agent répartis sur 2 workers | Tout sur un poste : 16 Go de RAM au minimum |
| Usage conseillé | **La formation en classe** | Un candidat seul sur son poste, pour les TP1 à TP3 |

## Variante : 3 nœuds sur une seule VM (k3d)

Pour garder un vrai cluster de 3 nœuds sans 3 VM, **k3d** fait tourner chaque nœud k3s dans un conteneur Docker sur la même machine : 1 serveur + 2 agents, la même version de k3s que ci-dessus. Le fichier de configuration publie les NodePorts des TP (30300, 30746, 30825, 30826, 30880-30882, 30900, 30903) sur l'IP de la VM : le navigateur, la VM outils et n8n les joignent comme sur de vraies VM.

| | Valeur conseillée |
|---|---|
| VM | Debian 12 ou Ubuntu, 8 vCPU et 16 Go de RAM (4 vCPU et 12 Go au minimum), 80 Go de disque. Ollama reste sur sa propre VM |
| Fichiers | `une-vm/k3d.yml` (playbook), `une-vm/k3d-tp.yaml.j2` (configuration du cluster) |

```bash
cd ~/tp-agent-ia-k8s/cluster-k3s/une-vm
cp inventaire.exemple.ini inventaire.ini       # IP de la VM ; ou, depuis la VM elle-même :
                                               # vm-k3d ansible_host=<IP> ansible_connection=local
ansible-playbook -i inventaire.ini k3d.yml
# Harbor privé : ajouter -e registre_hote=registry.efi-academy.com -e 'registre_utilisateur=robot$…' -e registre_mot_de_passe=…
```

Le playbook installe Docker, k3d, kubectl et Helm, règle les limites du noyau (inotify : avec trois kubelets sur la même machine, sans cela les nœuds restent `NotReady` ou les pods échouent sur « too many open files »), puis crée le cluster `tp` et attend les 3 nœuds `Ready`.

```bash
kubectl get nodes        # k3d-tp-server-0 (control-plane), k3d-tp-agent-0 et k3d-tp-agent-1 (worker)
k3d cluster stop tp      # libère la RAM entre deux séances ; k3d cluster start tp pour reprendre
k3d cluster delete tp    # repartir de zéro
```

`IP_NOEUD` est l'IP de la VM. Un NodePort qui n'est pas dans la liste n'est pas joignable de l'extérieur : ajoutez-le au fichier de configuration et recréez le cluster. Les volumes (pgvector, Mailpit) vivent dans les conteneurs des nœuds : ils disparaissent avec `k3d cluster delete`.

## Variante : une seule VM, un seul nœud

k3s fonctionne très bien sur un seul nœud : le serveur accepte aussi les pods, il sert de master **et** de worker. Prévoyez **8 vCPU, 16 Go de RAM et 80 Go de disque**, car Prometheus, Argo Workflows, pgvector, l'agent, sa console et le serveur MCP tournent alors tous sur la même VM. Ollama et les outils partagés restent sur leurs propres VM.

```bash
cp inventaire.une-vm.ini inventaire.ini      # une seule IP, groupe [agents] vide
ansible-playbook -i inventaire.ini site.yml
```

Le même playbook s'en charge : la partie « agents » est simplement sautée, et la vérification attend un seul nœud `Ready`. `IP_NOEUD` est l'IP de cette VM. Le reste des étapes ci-dessous ne change pas.

## 1. Préparer les VM

Trois VM par candidat, en Debian 12 ou Ubuntu 22.04/24.04, avec une IP fixe chacune :

| Rôle | Nom | vCPU | RAM | Disque |
|---|---|---|---|---|
| master | `k3s-master` | 2 | 4 Go | 30 Go |
| worker | `k3s-worker1` | 4 | 8 Go | 50 Go |
| worker | `k3s-worker2` | 4 | 8 Go | 50 Go |

Sous Proxmox, le plus rapide est de cloner un template :

```bash
# sur l'hôte Proxmox (template Debian 12 avec cloud-init, ici le VMID 224 ; adapter stockage, pont et IP)
for i in 0 1 2; do
  qm clone 224 $((700+i)) --name k3s-$([ $i = 0 ] && echo master || echo worker$i) --full 1 --storage <stockage>
  qm set $((700+i)) --net0 virtio,bridge=<pont> --ipconfig0 ip=172.16.40.$((10+i))/16,gw=<passerelle> \
    --ciuser efi --sshkeys ~/.ssh/id_ed25519.pub --agent enabled=1
done
qm set 700 --cores 2 --memory 4096; qm set 701 --cores 4 --memory 8192; qm set 702 --cores 4 --memory 8192
qm disk resize 701 scsi0 50G; qm disk resize 702 scsi0 50G
for i in 700 701 702; do qm start $i; done
```

Chaque VM doit avoir :

- un compte avec `sudo` et votre clé SSH ;
- un accès à Internet (téléchargement de k3s et des images) ;
- une heure exacte (le playbook installe chrony) ;
- un `machine-id` différent des autres. Après un clonage sans cloud-init, régénérez-le : `rm /etc/machine-id && systemd-machine-id-setup`.

## 2. Préparer le poste Ansible

Votre poste ou la VM de travail :

```bash
python3 -m venv ~/.venv-ansible && . ~/.venv-ansible/bin/activate
pip install ansible-core
ssh-copy-id efi@172.16.40.10; ssh-copy-id efi@172.16.40.11; ssh-copy-id efi@172.16.40.12

cd ~/tp-agent-ia-k8s/cluster-k3s
cp inventaire.exemple.ini inventaire.ini       # adapter les IP et l'utilisateur
ansible -i inventaire.ini k3s -m ping          # trois « pong »
```

Le playbook n'utilise que les modules intégrés d'Ansible : aucune collection à installer.

## 3. Lancer le playbook

```bash
ansible-playbook -i inventaire.ini site.yml
# registre Harbor privé déclaré sur les nœuds (compte robot en lecture seule) :
ansible-playbook -i inventaire.ini site.yml \
  -e registre_hote=registry.efi-academy.com -e 'registre_utilisateur=robot$candidat20+pull' -e registre_mot_de_passe=…
```

Ce que fait le playbook :

| Étape | Sur | Détail |
|---|---|---|
| Vérifications | tous | Système Debian/Ubuntu, 2 vCPU, 4 Go de RAM au minimum |
| Préparation | tous | Nom d'hôte, `/etc/hosts`, chrony, fuseau horaire, swap désactivé, modules `overlay` et `br_netfilter`, `ip_forward`, limites inotify, ports ufw (6443, 10250, 8472/udp, 30000-32767) si ufw est actif |
| Registre privé | tous | `/etc/rancher/k3s/registries.yaml` : les nœuds tirent les images de Harbor sans `imagePullSecrets` |
| Serveur | master | k3s `v1.35.10+k3s1` figé, sans Traefik (les TP utilisent des NodePorts), jeton généré une fois dans `.k3s-token` |
| Agents | workers | Rejoignent le master avec le jeton |
| Vérification | master | Attend les 3 nœuds `Ready`, ajoute le rôle `worker`, récupère `kubeconfig` avec l'IP du master |

Le playbook est relançable sans risque : k3s n'est réinstallé que si la version change.

## 4. Vérifier

```bash
export KUBECONFIG=~/tp-agent-ia-k8s/cluster-k3s/kubeconfig
kubectl get nodes -o wide            # k3s-master control-plane, k3s-worker1 et 2 worker, tous Ready
kubectl get storageclass             # local-path (default) : les PVC de pgvector et Mailpit fonctionnent
kubectl run test --rm -it --image=busybox --restart=Never -- nslookup kubernetes.default
```

## 5. Ce qui change dans les TP sur k3s

| TP | Réglage |
|---|---|
| Tous | `IP_NOEUD` = l'IP de n'importe quel nœud : les NodePorts répondent sur les trois |
| Tous | Avec `registre_hote`, plus besoin du secret `harbor` ni du `patch sa` de la partie 2 du TP2 |
| TP1 | Installer Prometheus avec les valeurs du TP1 **et** `prometheus-values-k3s.yaml` (ci-dessous) |
| TP3 | pgvector utilise la StorageClass `local-path` : le volume reste sur le worker où le pod a démarré |
| TP4 | Argo Workflows fonctionne tel quel (exécuteur emissary, compatible containerd) |

```bash
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace \
  -f manifests/01-prometheus-values.yaml -f cluster-k3s/prometheus-values-k3s.yaml
```

k3s fait tourner le scheduler, le controller-manager et kube-proxy dans son propre processus, et remplace etcd par SQLite quand il n'y a qu'un serveur. Sans `prometheus-values-k3s.yaml`, le chart cherche ces composants et déclenche en permanence des alertes du type `KubeSchedulerInstanceUnreachable`, `etcdMembersDown` ou `TargetDown`. Ces fausses alertes encombrent aussi l'outil `alertes_actives` de l'agent.

## Repartir de zéro

```bash
ansible -i inventaire.ini agents  -b -m command -a /usr/local/bin/k3s-agent-uninstall.sh
ansible -i inventaire.ini serveur -b -m command -a /usr/local/bin/k3s-uninstall.sh
rm -f kubeconfig .k3s-token
```
