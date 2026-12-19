// W4 · nœud « Mettre en page » — assemble l'email : chiffres calculés + résumé rédigé par le LLM.
const s = $('Statistiques').first().json;
const resume = ($input.first().json.text || '').trim();
const echapper = (t) => String(t ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const tableau = (obj) => Object.entries(obj).sort((a, b) => b[1] - a[1])
  .map(([k, v]) => `<tr><td>${echapper(k)}</td><td align="right">${v}</td></tr>`).join('') || '<tr><td>—</td><td></td></tr>';
const jour = new Date().toLocaleDateString('fr-FR', { timeZone: 'Europe/Paris', weekday: 'long', day: 'numeric', month: 'long' });

const html = `
<h2>Incidents Kubernetes — ${jour}</h2>
<p><b>${s.total}</b> incident(s) en 24 h · <b>${s.resolus}</b> résolu(s) · <b>${s.actions_appliquees}</b> action(s) appliquée(s)
 · temps moyen de résolution : <b>${s.mttr_min ?? '—'}</b> min</p>
<h3>Résumé (rédigé par le LLM, à relire)</h3>
<p>${echapper(resume).replace(/\n/g, '<br>')}</p>
<h3>Par alerte</h3><table cellpadding="4">${tableau(s.par_alerte)}</table>
<h3>Par état</h3><table cellpadding="4">${tableau(s.par_etat)}</table>
<p>Console : http://IP_NOEUD:30881</p>`;

return [{ json: { sujet: `Rapport incidents du ${jour} : ${s.total} incident(s)`, html } }];
