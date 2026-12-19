# Runbook : pod bloqué en ImagePullBackOff ou ErrImagePull

## Symptômes
- Le pod reste en phase Pending ; le conteneur attend avec la raison ImagePullBackOff ou ErrImagePull.
- Les événements du pod contiennent « Failed to pull image » avec « not found », « manifest unknown » ou « unauthorized ».
- Alerte associée : PodImageIntrouvable.

## Causes fréquentes
- Faute de frappe dans le tag ou tag supprimé du registre après une mise à jour (cause la plus fréquente après un déploiement).
- Projet Harbor privé sans secret imagePullSecrets dans le namespace (message « unauthorized »).
- Registre injoignable depuis les nœuds (message « dial tcp » ou « i/o timeout »).

## Diagnostic
1. `kubectl -n <ns> describe pod <pod>` : lire le message exact de l'événement Failed.
2. `kubectl -n <ns> rollout history deploy/<deployment>` : une nouvelle révision vient-elle d'être déployée ?
3. Vérifier que le tag existe : `docker manifest inspect <image>` ou l'interface Harbor.

## Correction
- Mauvais tag après une mise à jour : revenir à la version précédente, `kubectl -n <ns> rollout undo deploy/<deployment>`. Action de l'agent : revenir_version_precedente.
- « unauthorized » : créer le secret docker-registry et l'ajouter au ServiceAccount ; un retour arrière ne corrige rien.
- Registre injoignable : problème réseau ou DNS des nœuds, escalader à l'équipe plateforme.

## Prévention
- Bloquer en CI le déploiement d'une image qui n'existe pas dans le registre.
- Utiliser des tags immuables (version ou empreinte sha256), jamais `latest`.
