// Exécute le code d'un nœud Code n8n hors de n8n, avec $input et $('Nœud') simulés.
// Usage : node executer_code.js fichier.js '<json {entree: [...], noeuds: {nom: [...]}}>'
const fs = require('fs');
const [fichier, contexte] = process.argv.slice(2);
const { entree, noeuds } = JSON.parse(contexte);
const elements = (liste) => (liste || []).map((json) => ({ json }));
const $input = { all: () => elements(entree), first: () => elements(entree)[0] };
const $ = (nom) => {
  const l = elements(noeuds[nom]);
  return { all: () => l, first: () => l[0], last: () => l[l.length - 1] };
};
const resultat = new Function('$input', '$', fs.readFileSync(fichier, 'utf8'))($input, $);
process.stdout.write(JSON.stringify(resultat.map((e) => e.json)));
