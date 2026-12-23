// W3 · nœud « Classement » — résume les runs MLflow d'une évaluation pour la demande d'approbation.
// Entrée : réponse de POST /api/2.0/mlflow/runs/search, déjà triée (meilleure note, puis plus rapide).
// Le tag « verdict » vient de l'étape choisir du TP4 : possible, ou la raison qui empêche la mise en service.
const valeurs = (liste) => Object.fromEntries((liste || []).map((x) => [x.key, x.value]));
const runs = ($input.first().json.runs || []).map((r) => {
  const m = valeurs(r.data.metrics);
  const p = valeurs(r.data.params);
  const t = valeurs(r.data.tags);
  return {
    run_id: r.info.run_id,
    modele: p.modele || '?',
    variante: p.variante || '?',
    note: Number(m.note ?? 0),
    duree: Number(m.duree_moyenne_s ?? 0),
    verdict: t.verdict || 'non jugé',
  };
});
if (!runs.length) {
  throw new Error("Aucun run MLflow pour ce workflow : vérifiez l'expérience tp4-CANDIDAT et le tag workflow");
}
const meilleure = runs.find((r) => r.verdict === 'possible');
if (!meilleure) return [];      // rien à valider : l'agent garde sa configuration, personne n'est dérangé
const lignes = runs.map((r) => `${r.modele} / ${r.variante} : ${r.note.toFixed(0)} % en ${r.duree.toFixed(1)} s — ${r.verdict}`);
const texte = [
  `Évaluation ${$('État du workflow').last().json.metadata.name}`,
  '',
  ...lignes,
  '',
  `À valider : ${meilleure.modele} / ${meilleure.variante} (${meilleure.note.toFixed(0)} %).`,
  'Elle fait mieux que la configuration en service, sans action bloquée par les garde-fous.',
  'Détail dans MLflow : http://IP_VM_OUTILS:5000',
].join('\n');
return [{ json: { meilleure, runs, texte } }];
