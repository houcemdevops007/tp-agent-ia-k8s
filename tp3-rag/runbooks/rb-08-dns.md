# Runbook : erreurs de résolution DNS dans les pods

## Symptômes
- Logs applicatifs « Name or service not known », « no such host », « Temporary failure in name resolution ».
- Plusieurs applications touchées en même temps.

## Causes fréquentes
- Pods CoreDNS arrêtés ou saturés dans kube-system.
- Nom de Service mal écrit, ou appel d'un Service d'un autre namespace sans le suffixe <service>.<namespace>.svc.
- NetworkPolicy qui bloque le port 53 vers kube-system.

## Diagnostic
1. `kubectl -n kube-system get pods -l k8s-app=kube-dns` : CoreDNS est-il prêt ?
2. `kubectl run test-dns --rm -it --image=busybox:1.36 --restart=Never -- nslookup <service>.<ns>.svc`
3. Vérifier les NetworkPolicy du namespace.

## Correction
- Nom mal écrit : corriger la variable de configuration (voir le runbook « configuration manquante »).
- CoreDNS en panne : incident plateforme, escalader ; ne pas redémarrer les applications.
- Action de l'agent : aucune.

## Prévention
- Tester la résolution DNS dans la sonde de démarrage des applications critiques.
