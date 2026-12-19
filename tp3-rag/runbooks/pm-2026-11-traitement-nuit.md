# Post-mortem : échec du traitement de nuit par manque de mémoire (novembre 2026)

## Résumé
Le traitement par lots de la nuit du 3 novembre a échoué six fois de suite (OOMKilled, code 137). La limite mémoire avait été portée de 256Mi à 320Mi la veille, une hausse insuffisante pour un fichier d'entrée deux fois plus gros que d'habitude.

## Chronologie
- 01:10 premier OOMKilled ; CrashLoopBackOff.
- 01:12 première correction : limite portée à 320Mi, nouvel échec.
- 02:05 limite portée à 1Gi ; traitement terminé à 02:40.

## Ce qui a ralenti la résolution
- Une hausse de 25 % a été choisie sans regarder la taille des données : deux interventions au lieu d'une.

## Actions décidées
- En cas d'OOMKilled, doubler au minimum la limite mémoire, puis réajuster le lendemain à partir des mesures.
- Ajouter une alerte à 85 % de la limite mémoire.
