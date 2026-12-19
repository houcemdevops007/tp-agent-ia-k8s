# Post-mortem : panne du site web après la mise à jour v2.4 (octobre 2026)

## Résumé
Le 14 octobre, la mise à jour du Deployment web vers l'image nginx v2.4.1 a rendu le site indisponible pendant 38 minutes. Le tag v2.4.1 n'avait jamais été poussé dans Harbor : tous les nouveaux pods sont restés en ImagePullBackOff.

## Chronologie
- 14:02 déploiement de la révision 7 (image v2.4.1).
- 14:05 alerte PodImageIntrouvable, l'astreinte est prévenue.
- 14:31 cause trouvée en lisant les événements du pod.
- 14:40 `kubectl rollout undo` vers la révision 6 ; service rétabli.

## Ce qui a ralenti la résolution
- L'astreinte a d'abord redémarré les pods, ce qui ne pouvait rien changer : l'image n'existait pas.
- Le message de l'événement « manifest unknown » n'a été lu qu'au bout de 25 minutes.

## Actions décidées
- Un tag introuvable après un déploiement se corrige par un retour à la révision précédente, pas par un redémarrage.
- La CI vérifie la présence de l'image dans Harbor avant de modifier le Deployment.
