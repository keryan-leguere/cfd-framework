#!/usr/bin/env node
/*
 * executer.js — tests node des scripts sans DOM du site d'analyse (report/caracterisation_web/js/10 à 40).
 *
 *   node tests/caracterisation_js/executer.js
 */
'use strict';

var path = require('path');
var assert = require('assert');
var REPORT = path.join(__dirname, '..', '..', 'src', 'cfd_validation', 'report');
['00_base', '20_echelle'].forEach(function (m) { require(path.join(REPORT, 'inspection_web', 'js', m + '.js')); });
['10_donnees', '20_courbes', '30_carte', '40_silhouette'].forEach(function (m) { require(path.join(REPORT, 'caracterisation_web', 'js', m + '.js')); });
var CFDI = globalThis.CFDI;

var tests = [];
function test(titre, f) { tests.push({ titre: titre, f: f }); }
function proche(a, b, tol) { assert.ok(Math.abs(a - b) <= (tol || 1e-12) * Math.max(1, Math.abs(b)), a + ' ≠ ' + b); }

/* une grille 5 × 4 irrégulière de z = 2 + 3x − y, avec sa colonne d'état */
var X = [0, 0.5, 1, 2, 4], Y = [-1, 0, 1, 3];
function source(f, conf) {
  var c = { x: [], y: [], z: [], etat: [] };
  Y.forEach(function (y) { X.forEach(function (x) { c.x.push(x); c.y.push(y); c.z.push(f(x, y)); c.etat.push('OK'); }); });
  return { conf: conf || 'A', col: c };
}
var plan = function (x, y) { return 2 + 3 * x - y; };

/* ---------------------------------------------------------- 10_donnees */
test('nombres à la française', function () {
  assert.strictEqual(CFDI.nb(0.3478), '0,3478');
  assert.strictEqual(CFDI.nb(-15), '−15');
  assert.strictEqual(CFDI.nb(12500), '12 500'.replace(' ', CFDI.nb(12500)[2]));
  assert.strictEqual(CFDI.nb(-45387.4), CFDI.nb(-45390));
  assert.strictEqual(CFDI.nb(null), '—');
});
test('valeurs distinctes triées ; courbe filtrée dans l’ordre de la table', function () {
  var s = source(plan);
  assert.deepStrictEqual(CFDI.valeurs([s, s], 'x'), X);
  var c = CFDI.courbe(s, 'x', 'z', { y: 1 });
  assert.deepStrictEqual(c.x, X);
  assert.deepStrictEqual(c.y, X.map(function (x) { return plan(x, 1); }));
  assert.deepStrictEqual(CFDI.courbe(s, 'x', 'z', { y: 7 }), { x: [], y: [] });
});
test('écart de deux courbes : b − a, trou conservé', function () {
  var e = CFDI.ecart({ x: [0, 1, 2], y: [1, null, 3] }, { x: [2, 1, 0], y: [5, 5, 5] });
  assert.deepStrictEqual(e.y, [4, null, 2]);
});
test('lire : linéaire, exact aux nœuds, jamais hors plage ni sur un trou', function () {
  proche(CFDI.lire([0, 1, 3], [0, 10, 30], 2), 20);
  assert.strictEqual(CFDI.lire([0, 1, 3], [0, 10, null], 1), 10);
  assert.strictEqual(CFDI.lire([0, 1, 3], [0, 10, null], 2), null);
  assert.strictEqual(CFDI.lire([0, 1], [0, 1], 1.5), null);
});
test('bilinéaire : exact sur un plan, nul hors grille, trou jamais comblé', function () {
  var G = CFDI.grille(source(plan), 'x', 'y', 'z', {}, 'etat');
  proche(CFDI.bilineaire(G, 3.1, 2.2), plan(3.1, 2.2));
  proche(CFDI.bilineaire(G, 4, 3), plan(4, 3));
  assert.strictEqual(CFDI.bilineaire(G, 4.1, 0), null);
  assert.strictEqual(G.etat[0][0], 'OK');
  G.z[1][1] = null;
  assert.strictEqual(CFDI.bilineaire(G, 0.6, 0.1), null);
  proche(CFDI.bilineaire(G, 1, 0.1), plan(1, 0.1));
});
test('écart de grilles', function () {
  var a = CFDI.grille(source(plan), 'x', 'y', 'z'), b = CFDI.grille(source(function (x, y) { return plan(x, y) + x; }), 'x', 'y', 'z');
  CFDI.ecartGrilles(a, b).z.forEach(function (l) { l.forEach(function (v, i) { proche(v, X[i]); }); });
});
test('enveloppe : moyenne et écart-type empirique', function () {
  var e = CFDI.enveloppe([{ x: [0], y: [1] }, { x: [0], y: [3] }], 2);
  proche(e.moyenne[0], 2);
  proche(e.haut[0], 2 + 2 * Math.SQRT2);
});
test('export : union des abscisses, case vide, champ protégé', function () {
  var t = CFDI.texteCourbes('x', [{ nom: 'a,b', x: [0, 1], y: [1, 2] }, { nom: 'c', x: [1, 2], y: [5, null] }], ',');
  assert.strictEqual(t, 'x,"a,b",c\n0,1,\n1,2,5\n2,,\n');
});

/* ----------------------------------------------------------- 20_courbes */
test('libellé SVG : les décalages se compensent', function () {
  var s = CFDI.libelleSvg('C<sub>m<sub>q</sub></sub> + a<sup>2</sup>b'), somme = 0;
  s.replace(/dy="([-\d.]+)"/g, function (_, v) { somme += Number(v); });
  assert.ok(Math.abs(somme) < 0.11, 'somme des dy ' + somme);
  assert.strictEqual(CFDI.libelleSvg('M'), CFDI.libelleSvg('M'));
});
test('graphique : une courbe se coupe sur un trou ; texte échappé', function () {
  var g = CFDI.graphique({ x: { titre: 'x' }, y: { titre: 'y' }, hlignes: [{ v: 1, texte: '<b>&' }],
                           series: [{ nom: 'a', couleur: '#000', x: [0, 1, 2, 3, 4], y: [0, 1, null, 1, 2] }] });
  var d = /class="courbe" d="([^"]+)"/.exec(g.svg)[1];
  assert.strictEqual(d.split('M').length - 1, 2);
  assert.ok(g.svg.indexOf('&lt;b&gt;&amp;') > 0 && g.svg.indexOf('NaN') < 0);
  proche(g.ex.inverse(g.ex(1.7)), 1.7, 1e-9);
});
test('graphique vide : pas de NaN', function () {
  assert.ok(CFDI.graphique({ x: {}, y: {}, series: [{ nom: 'a', couleur: '#000', x: [0, 1], y: [null, null] }] }).svg.indexOf('NaN') < 0);
});
test('lecture au curseur : abscisse échantillonnée la plus proche, toutes les courbes utiles', function () {
  var l = CFDI.lectureEnX([{ x: [0, 1], y: [0, 10] }, { x: [0, 2], y: [0, 4] }, { x: [0.9], y: [1], muette: true }], 0.9);
  assert.strictEqual(l.x, 1);
  assert.deepStrictEqual(l.lignes.map(function (k) { return k.y; }), [10, 2]);
});

/* ------------------------------------------------------------- 30_carte */
test('isobandes : elles pavent le domaine, chacune dans ses niveaux', function () {
  var G = CFDI.grille(source(function (x, y) { return Math.sin(x) + y * y; }), 'x', 'y', 'z'), N = [-2, 0, 1, 2, 5, 12], s = 0;
  CFDI.isobandes(G, N).forEach(function (b, k) {
    b.forEach(function (p) {
      var a = 0;
      p.forEach(function (q, i) {
        var t = p[(i + 1) % p.length];
        a += q[0] * t[1] - t[0] * q[1];
        assert.ok(q[2] >= N[k] - 1e-9 && q[2] <= N[k + 1] + 1e-9);
      });
      s += Math.abs(a) / 2;
    });
  });
  proche(s, 4 * 4, 1e-9);
});
test('isobandes : une maille à coin absent reste vide, un champ constant est peint une fois', function () {
  var G = CFDI.grille(source(plan), 'x', 'y', 'z');
  G.z[0][0] = null;
  var aire = 0;
  function somme(p) { var a = 0; p.forEach(function (q, i) { var t = p[(i + 1) % p.length]; a += q[0] * t[1] - t[0] * q[1]; }); aire += Math.abs(a) / 2; }
  CFDI.isobandes(G, [-10, 30]).forEach(function (b) { b.forEach(somme); });
  proche(aire, 16 - 0.5);
  aire = 0;
  CFDI.isobandes(CFDI.grille(source(function () { return 1; }), 'x', 'y', 'z'), [0, 1, 2]).forEach(function (b) { b.forEach(somme); });
  proche(aire, 16);
});
test('isoligne : un plan donne une seule ligne, exactement sur le niveau', function () {
  var l = CFDI.isolignes(CFDI.grille(source(plan), 'x', 'y', 'z'), 5.3);
  assert.strictEqual(l.length, 1);
  l[0].forEach(function (p) { proche(plan(p[0], p[1]), 5.3, 1e-9); });
});
test('niveaux : ronds, couvrants, symétriques si demandé', function () {
  var n = CFDI.niveaux([-3.2, 7.9], true);
  assert.ok(n[0] <= -7.9 && n[n.length - 1] >= 7.9);
  proche(n[0], -n[n.length - 1]);
  assert.ok(CFDI.niveaux([0.2, 0.9]).length > 3);
});
test('carte : zones non équilibrables hachurées, pas de NaN', function () {
  var s = source(plan);
  s.col.etat[0] = 'NON'; s.col.z[0] = null;
  var G = CFDI.grille(s, 'x', 'y', 'z', {}, 'etat'), c = CFDI.carte({ G: G, niveaux: CFDI.niveaux(s.col.z.slice(1)), x: { titre: 'x' }, y: { titre: 'y' }, isos: [{ v: 5, texte: 'cinq' }], curseur: { x: 1, y: 1 } });
  assert.ok(/fill="url\(#carte\d+h\)"/.test(c.svg) && c.svg.indexOf('iso-remarquable') > 0 && c.svg.indexOf('NaN') < 0);
});

/* -------------------------------------------------------- 40_silhouette */
test('étiquettes écartées, ordre conservé, dans la figure', function () {
  var p = CFDI.etaler([500, 505, 100], 80, 40, 560);
  assert.ok(p[1] - p[0] >= 80 - 1e-9 && p[0] - p[2] >= 80 - 1e-9);
  assert.ok(Math.min.apply(null, p) >= 40 - 1e-9 && Math.max.apply(null, p) <= 560 + 1e-9);
});
test('silhouette : nez à gauche, avec ou sans image', function () {
  var m = [{ x: -1, genre: 'cdg', texte: 'CDG' }, { x: -2, genre: 'foyer', texte: 'F & co', couleur: '#f00' }];
  var s = CFDI.silhouette({ image: 'data:,', x0: -4, x1: 0, z0: -0.5, z1: 0.5 }, m, 800);
  assert.ok(s.indexOf('F &amp; co') > 0 && s.indexOf('NaN') < 0);
  assert.ok(CFDI.silhouette(null, m, 800).indexOf('NaN') < 0);
});

var rates = 0;
tests.forEach(function (t) {
  try { t.f(); console.log('✓ ' + t.titre); } catch (e) { rates += 1; console.log('✗ ' + t.titre + '\n  ' + e.message); }
});
console.log(tests.length - rates + '/' + tests.length);
process.exit(rates ? 1 : 0);
