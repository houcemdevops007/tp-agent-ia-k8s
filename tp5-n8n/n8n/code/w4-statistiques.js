// W4 · nœud « Statistiques » — chiffres des 24 dernières heures, à partir de GET /api/incidents de l'agent.
// Le nœud HTTP a « Always Output Data » : sans incident, il renvoie un élément vide, qu'on filtre ici.
const maintenant = Date.now() / 1000;
const incidents = $input.all().map((i) => i.json)
  .filter((i) => i.empreinte && i.debut > maintenant - 86400)
  .sort((a, b) => a.debut - b.debut);

const compter = (cle) => incidents.reduce((acc, i) => ({ ...acc, [i[cle]]: (acc[i[cle]] || 0) + 1 }), {});
const resolus = incidents.filter((i) => i.fin > 0);
const mttr = resolus.length
  ? Math.round(resolus.reduce((s, i) => s + (i.fin - i.debut), 0) / resolus.length / 60)
  : null;
const lignes = incidents.map((i) => `- ${i.alerte} sur ${i.namespace}/${i.pod} : ${i.etat}, `
  + `cause « ${(i.diagnostic || {}).cause || '?'} », action ${i.action_appliquee || 'aucune'}`).join('\n');

return [{
  json: {
    total: incidents.length,
    par_etat: compter('etat'),
    par_alerte: compter('alerte'),
    resolus: resolus.length,
    actions_appliquees: incidents.filter((i) => i.action_appliquee).length,
    mttr_min: mttr,
    lignes: lignes || '(aucun incident)',
  },
}];
