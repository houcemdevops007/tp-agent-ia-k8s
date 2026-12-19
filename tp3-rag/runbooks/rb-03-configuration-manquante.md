# Runbook : CrashLoopBackOff dû à une configuration manquante

## Symptômes
- Le conteneur démarre puis s'arrête aussitôt avec un code de sortie 1 ; le pod passe en CrashLoopBackOff.
- Les logs du conteneur précédent (`kubectl logs --previous`) contiennent une erreur explicite : variable d'environnement absente, fichier de configuration introuvable, secret manquant.
- Alerte associée : PodCrashLoop.

## Causes fréquentes
- Variable d'environnement oubliée dans le Deployment (par exemple DB_HOST, DATABASE_URL).
- ConfigMap ou Secret supprimé, renommé, ou créé dans un autre namespace.
- Clé absente dans la ConfigMap référencée par configMapKeyRef.

## Diagnostic
1. `kubectl -n <ns> logs <pod> --previous` : lire la dernière ligne d'erreur avant l'arrêt.
2. `kubectl -n <ns> get deploy <deployment> -o yaml | grep -A20 env:` : la variable est-elle déclarée ?
3. `kubectl -n <ns> get configmap,secret` : les objets référencés existent-ils ?

## Correction
- Ajouter la variable manquante : `kubectl -n <ns> set env deploy/<deployment> DB_HOST=<valeur>`, puis corriger le manifeste dans Git.
- Recréer le ConfigMap ou le Secret manquant.
- Redémarrer, augmenter la mémoire ou revenir en arrière ne corrige pas une configuration absente. Action de l'agent : aucune ; donner la commande manuelle.

## Prévention
- Valider au démarrage toutes les variables obligatoires avec un message clair.
- Gérer la configuration en GitOps : un oubli se voit dans la revue de code.
