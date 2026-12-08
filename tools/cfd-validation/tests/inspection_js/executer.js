#!/usr/bin/env node
/*
 * executer.js — tests node des scripts sans DOM de la page d'inspection.
 *
 *   node tests/inspection_js/executer.js            la suite
 *   node tests/inspection_js/executer.js --oracle   lit {table, points} sur stdin,
 *                                                   écrit les valeurs interpolées (JSON)
 *
 * Charge les fichiers mêmes que la page inline (report/inspection_web/js/00 à 40).
 */
'use strict';

var path = require('path');
var assert = require('assert');
var WEB = path.join(__dirname, '..', '..', 'src', 'cfd_validation', 'report', 'inspection_web', 'js');
['00_base', '10_table', '20_echelle', '30_dispersion', '40_svg'].forEach(function (m) {
  require(path.join(WEB, m + '.js'));
});
var CFDI = globalThis.CFDI;

if (process.argv.indexOf('--oracle') >= 0) {
  var entree = '';
  process.stdin.on('data', function (c) { entree += c; });
  process.stdin.on('end', function () {
    var d = JSON.parse(entree), T = CFDI.Table(d.table);
    process.stdout.write(JSON.stringify(d.points.map(function (p) { return T.interpoler(p); })));
  });
  return;
}

var tests = [];
function test(titre, f) { tests.push({ titre: titre, f: f }); }
function proche(a, b, tol, msg) {
  assert.ok(Math.abs(a - b) <= (tol || 1e-12) * Math.max(1, Math.abs(b)), (msg || '') + ' ' + a + ' ≠ ' + b);
}

/* ------------------------------------------------------------- 00_base */
test('fmt : chiffres significatifs, zéros ôtés, absents', function () {
  assert.strictEqual(CFDI.fmt(0.34780, 4), '0.3478');
  assert.strictEqual(CFDI.fmt(2, 4), '2');
  assert.strictEqual(CFDI.fmt(1.5e-12, 3), '1.5e-12');
  assert.strictEqual(CFDI.fmt(123456789, 3), '1.23e8');
  assert.strictEqual(CFDI.fmt(null), '—');
  assert.strictEqual(CFDI.fmt(NaN), '—');
  assert.strictEqual(CFDI.fmt(-Infinity), '−∞');
  assert.strictEqual(CFDI.fmt(0), '0');
});
test('exact : la valeur au plus court qui la relise', function () {
  assert.strictEqual(CFDI.exact(0.1 + 0.2), '0.30000000000000004');
  assert.strictEqual(CFDI.exact(0.3), '0.3');
});
test('échappement HTML', function () {
  assert.strictEqual(CFDI.echapper('<a href="x">&\'</a>'), '&lt;a href=&quot;x&quot;&gt;&amp;&#39;&lt;/a&gt;');
});
test('infini relu depuis ±1.797e308', function () {
  assert.strictEqual(CFDI.relireInfini(1.7976931348623157e308), Infinity);
  assert.strictEqual(CFDI.relireInfini(-1.7976931348623157e308), -Infinity);
  assert.ok(isNaN(CFDI.relireInfini(null)));
});
test('libellé HTML → SVG', function () {
  assert.strictEqual(CFDI.htmlVersSvg('C<sub>X</sub>'), 'C<tspan baseline-shift="sub" font-size="75%">X</tspan>');
});
test('couleurs : divergente blanche en 0, texte lisible', function () {
  assert.strictEqual(CFDI.couleurDivergente(0), 'rgb(247,247,247)');
  assert.strictEqual(CFDI.texteSur('rgb(20,20,20)'), '#fff');
  assert.strictEqual(CFDI.texteSur('rgb(250,250,250)'), '#000');
});

/* ------------------------------------------------------------- 10_table */
/* table 3 × 2 en ordre Fortran : f(x, y) = 1 + 2x + 3y + 4xy, exacte en multilinéaire */
function f(x, y) { return 1 + 2 * x + 3 * y + 4 * x * y; }
var GX = [0, 1, 3], GY = [-1, 2];
function donnees(consX, consY) {
  var v = [];
  GY.forEach(function (y) { GX.forEach(function (x) { v.push(f(x, y)); }); });
  return { nom: 'T', forme: [3, 2], valeurs: v,
           axes: [{ nom: 'x', grille: GX, consignes: consX || ['extrapole', 'extrapole'] },
                  { nom: 'y', grille: GY, consignes: consY || ['extrapole', 'extrapole'] }] };
}
test('indices Fortran : premier indice le plus rapide', function () {
  var T = CFDI.Table(donnees());
  assert.strictEqual(T.indice([1, 0]), 1);
  assert.strictEqual(T.indice([0, 1]), 3);
  assert.deepStrictEqual(T.indices(5), [2, 1]);
  assert.strictEqual(T.valeur([2, 1]), f(3, 2));
});
test('nœuds rendus au bit près', function () {
  var T = CFDI.Table(donnees());
  GX.forEach(function (x) { GY.forEach(function (y) { assert.strictEqual(T.interpoler([x, y]), f(x, y)); }); });
});
test('multilinéaire exacte dedans et en extrapolation', function () {
  var T = CFDI.Table(donnees());
  [[0.5, 0], [2.2, 1.7], [-1, 0.5], [4, 3], [5, -3]].forEach(function (p) { proche(T.interpoler(p), f(p[0], p[1])); });
});
test('saturation par côté', function () {
  var T = CFDI.Table(donnees(['sature', 'extrapole'], ['sature', 'sature']));
  proche(T.interpoler([-2, 0.5]), f(0, 0.5), 1e-12, 'x sous la grille, saturé');
  proche(T.interpoler([4, 0.5]), f(4, 0.5), 1e-12, 'x au-dessus, extrapolé');
  proche(T.interpoler([1, 9]), f(1, 2), 1e-12, 'y saturé');
});
test('hors domaine : inatteignable et non déclarée', function () {
  var T = CFDI.Table(donnees(['inatteignable', null]));
  assert.strictEqual(T.horsDomaine(0, -1), 'inatteignable');
  assert.strictEqual(T.horsDomaine(0, 9), 'non déclarée');
  assert.strictEqual(T.horsDomaine(0, 1), null);
});
test('un coin de poids nul ne propage pas son NaN', function () {
  var d = donnees(); d.valeurs[5] = null;
  var T = CFDI.Table(d);
  assert.strictEqual(T.interpoler([0, -1]), f(0, -1));
  assert.ok(isNaN(T.interpoler([2, 1])));
});
test('abscisses : nœuds, subdivisions, prolongements calculables seulement', function () {
  var a = CFDI.abscisses([0, 10], 2, 0.1, ['extrapole', 'inatteignable']);
  assert.deepStrictEqual(a.x, [-1, -0.5, 0, 5, 10]);
  assert.deepStrictEqual(a.dedans, [false, false, true, true, true]);
  var b = CFDI.abscisses([0, 10, 20], 1, 0, [null, null]);
  assert.deepStrictEqual(b.x, [0, 10, 20]);
});
test('conditions de lecture', function () {
  assert.strictEqual(CFDI.condition({ operateur: '>', valeur: 0.8 }, 0.8), false);
  assert.strictEqual(CFDI.condition({ operateur: '>=', valeur: 0.8 }, 0.8), true);
  assert.strictEqual(CFDI.condition({ operateur: '!=', valeur: 1 }, 2), true);
});

/* ------------------------------------------------------------- 20_echelle */
test('graduations rondes, sans 0.30000000000000004', function () {
  assert.deepStrictEqual(CFDI.graduations(0, 1, 5), [0, 0.2, 0.4, 0.6, 0.8, 1]);
  assert.deepStrictEqual(CFDI.graduations(0.1, 0.35, 5), [0.1, 0.15, 0.2, 0.25, 0.3, 0.35]);
  assert.deepStrictEqual(CFDI.graduations(-20, 20, 4), [-20, -10, 0, 10, 20]);
});
test('étendue : nulle ouverte, valeurs non finies ignorées', function () {
  assert.deepStrictEqual(CFDI.etendue([2, 2, NaN, null], 0), [1.8, 2.2]);
  assert.deepStrictEqual(CFDI.etendue([0, 0], 0), [-1, 1]);
  var e = CFDI.echelle(0, 10, 100, 200);
  assert.strictEqual(e(5), 150);
  assert.strictEqual(e.inverse(150), 5);
});

/* ------------------------------------------------------------- 30_dispersion */
var LOI = { biais: { moyenne: 0, sigma: 0.01, support: [-0.03, 0.03] },
            facteur: { moyenne: 1, sigma: 0.05, support: [0.9, 1.1] } };
test('bande : moyenne, σ quadratique, support', function () {
  var b = CFDI.bandeDispersion(2, LOI);
  proche(b.moyenne, 2);
  proche(b.sigma, Math.sqrt(0.01 * 0.01 + 0.05 * 0.05 * 4));
  proche(b.bas, -0.03 + 1.8); proche(b.haut, 0.03 + 2.2);
  var n = CFDI.bandeDispersion(-2, LOI);  /* c négatif : F_max·c est le bas */
  proche(n.bas, -0.03 - 2.2); proche(n.haut, 0.03 - 1.8);
  var k = CFDI.bornesBande(b, '2');
  proche(k[0], 2 - 2 * b.sigma); proche(k[1], 2 + 2 * b.sigma);
});
test('bande : gaussienne non tronquée → support infini ; c nul', function () {
  var loi = { biais: { moyenne: 0, sigma: 0.01, support: [-1.7976931348623157e308, 1.7976931348623157e308] },
              facteur: { moyenne: 1, sigma: 0.05, support: [-1.7976931348623157e308, 1.7976931348623157e308] } };
  var b = CFDI.bandeDispersion(1, loi);
  assert.strictEqual(b.bas, -Infinity); assert.strictEqual(b.haut, Infinity);
  var z = CFDI.bandeDispersion(0, LOI);
  proche(z.bas, -0.03); proche(z.haut, 0.03); proche(z.sigma, 0.01);
});

/* ------------------------------------------------------------- 40_svg */
test('graphique : SVG bien formé, pas de NaN, texte échappé, cibles', function () {
  var g = CFDI.svgCourbes({
    largeur: 600, hauteur: 300, x: { titre: 'α', min: 0, max: 10 }, y: { titre: 'C<sub>X</sub>' },
    zones: [{ x0: 8, x1: 10, texte: '<Saturé>' }],
    bandes: [{ x: [0, 5, 10], bas: [-Infinity, 0, NaN], haut: [1, 2, 3], couleur: '#000' }],
    series: [{ couleur: '#0072B2', morceaux: [{ x: [0, 5, 10], y: [0, NaN, 1] }],
               points: [{ x: 0, y: 0, forme: 'plein', info: 'a' }, { x: 5, y: NaN, info: 'b' },
                        { x: 10, y: 1, forme: 'creux', info: 'c' }] }]
  });
  assert.ok(g.svg.indexOf('NaN') < 0, 'NaN dans le SVG');
  assert.ok(g.svg.indexOf('&lt;Saturé&gt;') > 0);
  assert.ok(g.svg.indexOf('<Saturé>') < 0);
  assert.ok(/<path class="courbe" d="M[\d.]+ [\d.]+M[\d.]+ [\d.]+"/.test(g.svg), 'le NaN coupe la courbe');
  assert.strictEqual(g.cibles.length, 2);
  var c = CFDI.plusProche(g.cibles, g.cibles[1].px + 3, g.cibles[1].py, 10);
  assert.strictEqual(c.info, 'c');
  assert.strictEqual(CFDI.plusProche(g.cibles, -100, -100, 10), null);
});
test('graphique : chaque id de découpe est unique', function () {
  var s = { x: { min: 0, max: 1 }, y: {}, series: [] };
  var a = CFDI.svgCourbes(s).svg.match(/clipPath id="([^"]+)"/)[1];
  var b = CFDI.svgCourbes(s).svg.match(/clipPath id="([^"]+)"/)[1];
  assert.notStrictEqual(a, b);
});

/* ------------------------------------------------------------- exécution */
var echecs = 0;
tests.forEach(function (t) {
  try { t.f(); console.log('  ok    ' + t.titre); } catch (e) { echecs++; console.log('  ECHEC ' + t.titre + '\n        ' + e.message); }
});
console.log('\n' + (tests.length - echecs) + '/' + tests.length + ' tests passés');
process.exit(echecs ? 1 : 0);
