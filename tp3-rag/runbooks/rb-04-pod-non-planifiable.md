# Runbook : pod impossible à placer sur un nœud (Pending, FailedScheduling)

## Symptômes
- Le pod reste en phase Pending sans conteneur créé.
- Événement FailedScheduling : « 0/3 nodes are available: 3 Insufficient cpu », « Insufficient memory », « node(s) didn't match Pod's node affinity/selector » ou « had untolerated taint ».
- Alerte associée : PodNonPlanifiable.

## Causes fréquentes
- Demande de ressources (requests) supérieure à ce qu'un nœud peut offrir : faute de frappe (cpu: 64 au lieu de 64m).
- Cluster plein : la somme des requests a atteint la capacité.
- nodeSelector, affinité ou taint qui exclut tous les nœuds.

## Diagnostic
1. `kubectl -n <ns> describe pod <pod>` : lire le message FailedScheduling, il donne la raison par nœud.
2. `kubectl describe nodes | grep -A6 "Allocated resources"` : capacité restante.
3. Comparer les requests du pod avec l'allocatable des nœuds.

## Correction
- Requests irréalistes : les ramener à une valeur cohérente, `kubectl -n <ns> set resources deploy/<deployment> --requests=cpu=100m`.
- Cluster plein : ajouter un nœud ou réduire les requests surdimensionnées des autres applications.
- Ajouter des réplicas aggraverait la situation. Action de l'agent : aucune ; donner la commande manuelle.

## Prévention
- LimitRange par namespace pour plafonner les requests.
- Revue des ressources demandées en même temps que le code.
