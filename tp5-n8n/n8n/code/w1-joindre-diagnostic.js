// W1 · nœud « Joindre le diagnostic » — associe chaque alerte à l'incident que l'agent du TP1 a ouvert.
// Entrée : la liste des incidents (GET /api/incidents). Les alertes viennent du nœud « Mettre en forme ».
const incidents = $input.all().map((i) => i.json).filter((i) => i.empreinte);
const echapper = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

return $('Mettre en forme').all()
  .filter(({ json: a }) => a.statut === 'firing')
  .map(({ json: a }) => {
    const inc = incidents.find((i) => i.empreinte === a.empreinte);
    const d = (inc && inc.diagnostic) || {};
    const etat = inc ? inc.etat : "pas encore vu par l'agent";
    const html = `
<h2 style="color:${a.grave ? '#b42318' : '#b54708'}">${echapper(a.alerte)} — ${echapper(a.namespace)}/${echapper(a.pod)}</h2>
<p>${echapper(a.resume)}</p>
<table cellpadding="6" style="border-collapse:collapse">
  <tr><td><b>Sévérité</b></td><td>${echapper(a.severite)}</td></tr>
  <tr><td><b>Début</b></td><td>${echapper(a.debut)}</td></tr>
  <tr><td><b>État côté agent</b></td><td>${echapper(etat)}</td></tr>
  <tr><td><b>Cause probable</b></td><td>${echapper(d.cause || '—')}</td></tr>
  <tr><td><b>Action proposée</b></td><td>${echapper(d.action || '—')}</td></tr>
</table>
<p>${echapper(d.explication || '')}</p>
<p>Validez l'action depuis l'email de l'agent ou la console : http://IP_NOEUD:30881</p>`;
    return { json: { ...a, etat_agent: etat, cause: d.cause || '', action: d.action || '', html } };
  });
