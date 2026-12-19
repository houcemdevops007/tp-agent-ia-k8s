// W1 · nœud « Mettre en forme » — une alerte Alertmanager par élément (après « Séparer les alertes »).
// On ne garde que ce qui sert à la suite, avec des noms français et des dates lisibles.
const date = (iso) => (!iso || iso.startsWith('0001') ? '—'
  : new Date(iso).toLocaleString('fr-FR', { timeZone: 'Europe/Paris' }));

return $input.all().map(({ json: a }) => {
  const l = a.labels || {};
  const an = a.annotations || {};
  return {
    json: {
      statut: a.status,                         // firing ou resolved
      empreinte: a.fingerprint,                 // même identifiant que l'incident de l'agent
      alerte: l.alertname,
      namespace: l.namespace || '-',
      pod: l.pod || '-',
      severite: l.severity || 'info',
      grave: l.severity === 'critical',
      resume: an.summary || an.description || '',
      debut: date(a.startsAt),
      fin: date(a.endsAt),
    },
  };
});
