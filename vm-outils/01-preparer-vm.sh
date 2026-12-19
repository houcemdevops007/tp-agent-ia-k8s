#!/usr/bin/env bash
# Étape 1 — installer Docker Engine et le plugin Compose sur Ubuntu 22.04 / 24.04 ou Debian 12.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Lancer avec sudo : sudo ./01-preparer-vm.sh"; exit 1; }

cpus=$(nproc); ram_go=$(( $(awk '/MemTotal/ {print $2}' /proc/meminfo) / 1024 / 1024 ))
disque_go=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
echo "Ressources : ${cpus} vCPU, ${ram_go} Go de RAM, ${disque_go} Go libres sur /"
[ "$cpus" -ge 6 ]   || echo "ATTENTION : 6 vCPU recommandés (Langfuse + MLflow)."
[ "$ram_go" -ge 22 ] || echo "ATTENTION : 24 Go de RAM recommandés ; ClickHouse plante sous la barre des 8 Go qui lui reviennent."
[ "$disque_go" -ge 100 ] || echo "ATTENTION : 150 Go de disque recommandés (traces ClickHouse)."

if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  echo "Docker et Compose sont déjà installés : $(docker --version)"
else
  . /etc/os-release
  apt-get update -q
  apt-get install -yq ca-certificates curl openssl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/${ID}/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${ID} ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
fi

# utilisateur courant dans le groupe docker (prend effet à la prochaine connexion)
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
  usermod -aG docker "$SUDO_USER" && echo "$SUDO_USER ajouté au groupe docker : se déconnecter puis se reconnecter."
fi

# rotation des journaux Docker : sans elle, les logs de ClickHouse remplissent le disque en quelques semaines
if [ ! -f /etc/docker/daemon.json ]; then
  cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "3" } }
JSON
  systemctl restart docker
fi
docker run --rm hello-world >/dev/null && echo "Docker fonctionne. Étape suivante : ./02-configurer.sh"
