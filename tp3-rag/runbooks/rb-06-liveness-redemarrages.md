# Runbook : redémarrages répétés causés par la livenessProbe

## Symptômes
- Le compteur de redémarrages augmente sans OOMKilled ; dernier arrêt avec le code 137 ou 143 et la raison Error ou Completed.
- Événements « Liveness probe failed » suivis de « Container will be restarted ».

## Causes fréquentes
- Sonde trop agressive (timeoutSeconds 1 s) sur une application qui ralentit sous la charge.
- Application bloquée (interblocage, pool de connexions épuisé) : la sonde a raison de redémarrer.

## Diagnostic
1. `kubectl -n <ns> describe pod <pod>` : rechercher « Liveness probe failed » et le délai.
2. Comparer les redémarrages avec la charge (requêtes par seconde, CPU) dans Prometheus.

## Correction
- Sonde trop stricte : augmenter timeoutSeconds et failureThreshold.
- Blocage temporaire confirmé : un redémarrage contrôlé du Deployment rétablit le service. Action de l'agent : redemarrer, seulement si aucune version n'a été déployée récemment.
- Problème de charge : ajuster les réplicas. Action de l'agent : ajuster_replicas.

## Prévention
- La livenessProbe vérifie que le processus vit, pas ses dépendances.
