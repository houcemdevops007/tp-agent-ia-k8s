// W3 · nœud « Classement » — résume les runs MLflow d'une évaluation pour la demande d'approbation.
// Entrée : réponse de POST /api/2.0/mlflow/runs/search, déjà triée (meilleur taux, puis plus rapide).
const valeurs = (liste) => Object.fromEntries((liste || []).map((x) => [x.key, x.value]));
const runs = ($input.first().json.runs || []).map((r) => {
  const m = valeurs(r.data.metrics);
  const p = valeurs(r.data.params);
  const t = valeurs(r.data.tags);
  return {
    run_id: r.info.run_id,
    modele: p.modele || '?',
    variante: t.variante || p.variante || '?',
    taux: Number(m.taux_action_correcte ?? 0),
    duree: Number(m.duree_moyenne_s ?? 0),
    champion: t.champion === 'oui',
  };
});
if (!runs.length) {
  throw new Error("Aucun run MLflow pour ce workflow : vérifiez l'expérience tp4-CANDIDAT et le tag workflow");
}
const meilleure = runs[0];
const champion = runs.find((r) => r.champion) || null;
const lignes = runs.map((r) => `${r.modele} / ${r.variante} : ${(r.taux * 100).toFixed(0)} % en ${r.duree.toFixed(1)} s`);
const texte = [
  `Évaluation ${$('État du workflow').last().json.metadata.name}`,
  '',
  ...lignes,
  '',
  `Meilleure : ${meilleure.modele} / ${meilleure.variante} (${(meilleure.taux * 100).toFixed(0)} %).`,
  'La promotion ne se fera que si elle atteint le seuil (80 %) et bat le champion actuel.',
  'Détail dans MLflow : http://IP_VM_OUTILS:5000',
].join('\n');
return [{ json: { meilleure, champion, runs, texte } }];
