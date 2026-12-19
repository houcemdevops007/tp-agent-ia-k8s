# Runbook : volume persistant en attente (PVC Pending)

## Symptômes
- Le pod reste Pending avec l'événement « pod has unbound immediate PersistentVolumeClaims ».
- `kubectl get pvc` affiche le statut Pending.

## Causes fréquentes
- Pas de StorageClass par défaut, ou storageClassName inexistant.
- Provisionneur (NFS, Longhorn, Ceph) arrêté ou plein.
- Volume en mode ReadWriteOnce déjà monté par un pod sur un autre nœud.

## Diagnostic
1. `kubectl -n <ns> describe pvc <pvc>` : message du provisionneur.
2. `kubectl get storageclass` : une classe marquée (default) existe-t-elle ?
3. Journaux du provisionneur dans son namespace.

## Correction
- Définir la bonne storageClassName ou marquer une classe par défaut.
- Redémarrer le provisionneur s'il est arrêté.
- Les actions de l'agent sur le Deployment ne corrigent pas le stockage. Action de l'agent : aucune.

## Prévention
- Superviser l'espace libre du stockage et l'état du provisionneur.
