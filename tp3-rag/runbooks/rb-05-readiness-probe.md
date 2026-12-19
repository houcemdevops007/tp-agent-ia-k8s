# Runbook : pod Running mais jamais prêt (readinessProbe en échec)

## Symptômes
- Le pod est en phase Running mais READY reste à 0/1 ; il ne reçoit pas de trafic.
- Événements « Readiness probe failed: HTTP probe failed with statuscode: 404 » ou « connection refused ».
- Le Service n'a aucun endpoint, les utilisateurs reçoivent des erreurs 503.

## Causes fréquentes
- Chemin ou port de la sonde faux après une mise à jour (l'application a changé son endpoint de santé).
- Dépendance indisponible (base de données) que la sonde vérifie.
- Délai initial trop court pour une application lente à démarrer.

## Diagnostic
1. `kubectl -n <ns> describe pod <pod>` : message exact de la sonde.
2. `kubectl -n <ns> exec <pod> -- wget -qO- localhost:<port>/<chemin>` : la route répond-elle ?
3. `kubectl -n <ns> get endpoints <service>` : liste vide si aucun pod n'est prêt.

## Correction
- Sonde mal configurée après une mise à jour : revenir à la version précédente, puis corriger la sonde. Action de l'agent : revenir_version_precedente si une nouvelle révision vient d'être déployée.
- Démarrage lent : augmenter initialDelaySeconds ou ajouter une startupProbe.
- Dépendance indisponible : traiter la dépendance d'abord.

## Prévention
- Tester les sondes en recette avec les mêmes valeurs qu'en production.
