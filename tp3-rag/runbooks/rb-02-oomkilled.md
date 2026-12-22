# Runbook : conteneur tué par manque de mémoire (OOMKilled)

## Symptômes
- Le dernier arrêt du conteneur a la raison OOMKilled et le code de sortie 137.
- Le pod redémarre en boucle et passe en CrashLoopBackOff.
- Alerte associée : PodOOMKilled.

## Causes fréquentes
- Limite mémoire (resources.limits.memory) trop basse pour la charge réelle.
- Fuite mémoire introduite par une nouvelle version : la consommation monte jusqu'à la limite.
- Pic ponctuel (gros fichier, gros lot) non prévu au dimensionnement.

## Diagnostic
1. `kubectl -n <ns> describe pod <pod>` : Last State Terminated, Reason OOMKilled, Exit Code 137.
2. Comparer la limite avec la consommation : `container_memory_working_set_bytes` dans Prometheus sur 24 h.
3. Si la consommation augmente régulièrement depuis la dernière version, suspecter une fuite plutôt qu'une limite trop basse.

## Correction
- Limite trop basse : augmenter la limite mémoire avec une marge. Règle de l'équipe : nouvelle limite = le double de la limite actuelle + 64Mi de marge (32Mi → 128Mi, 128Mi → 320Mi), sans dépasser 1Gi sans validation. Action de l'agent : augmenter_memoire.
- Une limite égale à la consommation mesurée ne suffit pas : le processus a besoin de mémoire en plus de ses données.
- Fuite mémoire après une mise à jour : revenir à la version précédente et ouvrir un ticket à l'équipe de développement.

## Prévention
- Fixer request et limit à partir de mesures réelles (p95 de la consommation + 30 %).
- Alerter quand la consommation dépasse 85 % de la limite, avant l'OOM.
