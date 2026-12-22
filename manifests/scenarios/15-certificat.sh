#!/usr/bin/env bash
# Certificats — un site HTTPS dont le certificat autosigné expire dans N jours.  Usage : ./15-certificat.sh [jours, 5 par défaut]
# Relancer avec 365 pour le renouveler.
set -euo pipefail
jours="${1:-5}"
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days "$jours" -subj "/CN=vitrine.demo.svc" \
  -addext "subjectAltName=DNS:vitrine.demo.svc" -keyout "$d/tls.key" -out "$d/tls.crt" 2>/dev/null
kubectl -n demo create secret tls vitrine-tls --cert="$d/tls.crt" --key="$d/tls.key" --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f - <<'YAML'
apiVersion: v1
kind: ConfigMap
metadata: {name: vitrine, namespace: demo}
data:
  default.conf: |
    server {
      listen 443 ssl;
      ssl_certificate     /etc/tls/tls.crt;
      ssl_certificate_key /etc/tls/tls.key;
      location / { return 200 "vitrine\n"; }
    }
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: vitrine, namespace: demo}
spec:
  replicas: 1
  selector:
    matchLabels: {app: vitrine}
  template:
    metadata:
      labels: {app: vitrine}
    spec:
      containers:
        - name: vitrine
          image: nginx:1.27
          ports: [{containerPort: 443}]
          volumeMounts:
            - {name: conf, mountPath: /etc/nginx/conf.d}
            - {name: tls, mountPath: /etc/tls, readOnly: true}
          resources:
            requests: {cpu: 10m, memory: 16Mi}
            limits: {memory: 64Mi}
      volumes:
        - name: conf
          configMap: {name: vitrine}
        - name: tls
          secret: {secretName: vitrine-tls}
---
apiVersion: v1
kind: Service
metadata: {name: vitrine, namespace: demo}
spec:
  selector: {app: vitrine}
  ports: [{name: https, port: 443, targetPort: 443}]
---
# Le label release=monitoring est celui du chart (nom donné à « helm install ») : sans lui, Prometheus ignore la Probe.
apiVersion: monitoring.coreos.com/v1
kind: Probe
metadata:
  name: vitrine
  namespace: demo
  labels: {release: monitoring}
spec:
  jobName: tp-services
  interval: 15s
  module: http
  prober: {url: blackbox.monitoring.svc:9115}
  targets:
    staticConfig:
      static: ["https://vitrine.demo.svc/"]
      labels: {namespace: demo, service: vitrine}
YAML
kubectl -n demo rollout restart deploy/vitrine      # nginx ne relit pas son certificat tout seul
kubectl -n demo rollout status deploy/vitrine --timeout=${ATTENTE:-120s}
echo "Certificat de vitrine.demo.svc : valable $jours jour(s)"
