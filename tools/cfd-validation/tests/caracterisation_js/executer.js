#!/usr/bin/env node
/*
 * executer.js — tests node des scripts sans DOM du site d'analyse (report/caracterisation_web/js/10 à 70).
 *
 *   node tests/caracterisation_js/executer.js
 */
'use strict';

var path = require('path');
var assert = require('assert');
var REPORT = path.join(__dirname, '..', '..', 'src', 'cfd_validation', 'report');
['00_base', '20_echelle'].forEach(function (m) { require(path.join(REPORT, 'inspection_web', 'js', m + '.js')); });
['10_donnees', '15_palettes', '20_courbes', '25_pied', '30_carte', '40_silhouette', '50_notes', '55_orthographe', '60_rapport', '70_calcul', '75_creer', '80_description'].forEach(function (m) { require(path.join(REPORT, 'caracterisation_web', 'js', m + '.js')); });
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
test('lireTable à 3 axes : linéaire en altitude, bornée aux extrêmes, trou conservé', function () {
  var c = { x: [], y: [], h: [], z: [] };
  [0, 10, 30].forEach(function (h) { [0, 1].forEach(function (x) { [0, 2].forEach(function (y) { c.x.push(x); c.y.push(y); c.h.push(h); c.z.push(x + 2 * y + 3 * h); }); }); });
  var s = { conf: 'A', col: c }, lire = function (x, y, h) { return CFDI.lireTable(s, ['x', 'y', 'h'], 'z', { x: x, y: y, h: h }); };
  proche(lire(0.5, 1, 20), 0.5 + 2 + 60);
  proche(lire(1, 2, 10), 5 + 30);
  proche(lire(1, 2, 99), 5 + 90);
  c.z[8] = null;
  assert.strictEqual(lire(0.5, 1, 20), null);
  proche(lire(0.5, 1, 10), 2.5 + 30);
});
test('marqueurs : au plus 15 points, jamais sur une série muette', function () {
  function ronds(n, muette) {
    var x = []; for (var i = 0; i < n; i++) x.push(i);
    return (CFDI.graphique({ x: {}, y: {}, series: [{ nom: 's', couleur: '#000', x: x, y: x, muette: muette }] }).svg.match(/class="marqueur"/g) || []).length;
  }
  assert.strictEqual(ronds(15), 15);
  assert.strictEqual(ronds(16), 0);
  assert.strictEqual(ronds(5, true), 0);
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

/* ------------------------------------------------- figures du rapport par vue */
test('figures de la vue : conditions au centième, planche superposée sans sa condition', function () {
  var l = [
    { chemin: 'a/M_0.5/ALPHA_5/CN_vs_dm.svg', cond: { mach: 0.5, alpha: 5 }, superpose: false, zoom: false },
    { chemin: 'a/M_0.95/ALPHA_5/CN_vs_dm.svg', cond: { mach: 0.95, alpha: 5 }, superpose: false, zoom: false },
    { chemin: 'a/SUPERPOSITION/M_0.95/CN_vs_dm_by_ALPHA.svg', cond: { mach: 0.95 }, superpose: true, zoom: false },
    { chemin: 'a/M_0.95/ALPHA_10/CN_vs_dm.svg', cond: { mach: 0.95, alpha: 10 }, superpose: false, zoom: false }
  ];
  /* 0.9500000001 : une valeur relue, les dossiers sont au centième */
  var v = CFDI.figuresDeLaVue(l, { mach: 0.9500000001, alpha: 5 }, null, []);
  assert.deepStrictEqual(v.map(function (f) { return f.chemin; }), ['a/SUPERPOSITION/M_0.95/CN_vs_dm_by_ALPHA.svg', 'a/M_0.95/ALPHA_5/CN_vs_dm.svg']);
  var s = CFDI.figuresDeLaVue(l, { mach: 0.95 }, 'alpha', [5, 10]);
  assert.strictEqual(s.length, 3);
  assert.ok(s[0].superpose, 'la planche superposée d’abord');
  assert.strictEqual(CFDI.figuresDeLaVue(l, { mach: 0.8, alpha: 5 }, null, []).length, 0);
  assert.deepStrictEqual(CFDI.figuresDeLaVue(l, {}, null, []).length, 4, 'une famille sans condition montre tout');
});

/* --------------------------------------------------------------- 50_notes */
test('clé de vue : sans le cadrage, ordre du hash indifférent', function () {
  var a = CFDI.cleVue({ page: 'famille', f: 'B/01', g: 'CN', zx: '0,5', cx: 3, d: { mach: '0.8' } });
  var b = CFDI.cleVue({ d: { mach: '0.8' }, g: 'CN', f: 'B/01', page: 'famille', zy: '1,2' });
  assert.strictEqual(a, b);
  assert.notStrictEqual(a, CFDI.cleVue({ page: 'famille', f: 'B/01', g: 'CN', d: { mach: '0.9' } }));
});
test('commentaires et épingles : poser, numéroter, retirer, nettoyer', function () {
  var u = CFDI.etatVide(), k = 'page=famille';
  CFDI.commenter(u, k, { titre: 'T', hash: '#h' }, 'Bosse transsonique');
  var id1 = CFDI.epingler(u, k, null, 0.95, -12, 'pic');
  var id2 = CFDI.epingler(u, k, null, 1.2, -10, '');
  assert.notStrictEqual(id1, id2);
  assert.deepStrictEqual(CFDI.epinglesDe(u, k).map(function (p) { return p.n; }), [1, 2]);
  CFDI.retirerEpingle(u, k, id1);
  assert.deepStrictEqual(CFDI.epinglesDe(u, k).map(function (p) { return [p.n, p.id]; }), [[1, id2]]);
  /* une épingle posée après un retrait ne reprend pas un identifiant vivant */
  assert.notStrictEqual(CFDI.epingler(u, k, null, 1, 1, 'x'), id2);
  CFDI.commenter(u, k, null, '  ');
  CFDI.retirerEpingle(u, k, id2);
  assert.ok(u.vues[k], 'il reste une épingle');
  CFDI.epinglesDe(u, k).forEach(function (p) { CFDI.retirerEpingle(u, k, p.id); });
  assert.strictEqual(u.vues[k], undefined, 'vide et sans épingle : la vue disparaît');
  assert.ok(u.modifie.length > 10);
});
test('état utilisateur : relu, refusé si étranger, fusionné', function () {
  var u = CFDI.etatVide();
  CFDI.commenter(u, 'a', { titre: 'A' }, 'un');
  CFDI.basculerRapport(u, { cle: 'a', hash: '#a', titre: 'A', section: 'B' });
  var lu = CFDI.lireEtatUtilisateur(JSON.stringify(u));
  assert.strictEqual(lu.vues.a.commentaire, 'un');
  assert.throws(function () { CFDI.lireEtatUtilisateur('[1]'); }, /objet/);
  assert.throws(function () { CFDI.lireEtatUtilisateur({ version: 99 }); }, /version 99/);
  var v = CFDI.etatVide();
  CFDI.commenter(v, 'b', { titre: 'B' }, 'deux');
  CFDI.basculerRapport(v, { cle: 'a', hash: '#a', titre: 'A', section: 'B' });
  CFDI.ajouterCalcul(v, 'F', { id: 'v-mach-0.87', genre: 'valeur' });
  var f = CFDI.fusionner(u, v);
  assert.deepStrictEqual(Object.keys(f.vues).sort(), ['a', 'b']);
  assert.strictEqual(f.rapport.elements.length, 1, 'pas de doublon');
  assert.strictEqual(f.ajouts.F.length, 1);
  u.modifie = '2000-01-01T00:00:00.000Z';
  assert.strictEqual(CFDI.plusRecent(u, f), f);
  assert.strictEqual(CFDI.plusRecent(f, u), f);
});
test('rapport : bascule, déplacement borné', function () {
  var u = CFDI.etatVide();
  assert.strictEqual(CFDI.basculerRapport(u, { cle: 'a' }), true);
  CFDI.basculerRapport(u, { cle: 'b' });
  assert.strictEqual(CFDI.basculerRapport(u, { cle: 'a' }), false);
  CFDI.basculerRapport(u, { cle: 'c' });
  CFDI.deplacerRapport(u, 1, -1);
  assert.deepStrictEqual(u.rapport.elements.map(function (x) { return x.cle; }), ['c', 'b']);
  CFDI.deplacerRapport(u, 0, -1);
  assert.deepStrictEqual(u.rapport.elements.map(function (x) { return x.cle; }), ['c', 'b']);
});

/* ------------------------------------------------------------- 60_rapport */
test('document du rapport : garde, sommaire, transitions par section, texte échappé', function () {
  var u = CFDI.etatVide();
  u.rapport.garde.titre = 'Revue <aéro>';
  u.rapport.garde.resume = 'Premier.\n\nSecond.';
  u.rapport.elements = [{ cle: '1', titre: 'Carte', section: 'D' }, { cle: '2', titre: 'Polaire', section: 'B' }, { cle: '3', titre: 'CN', section: 'B' }];
  var vus = [];
  var h = CFDI.documentRapport(u, { titre: 'défaut', sections: [{ cle: 'B', titre: 'Polaires' }, { cle: 'D', titre: 'Stabilité' }] },
                               function (x, n) { vus.push(n + ':' + x.titre); return '<svg></svg>'; });
  assert.ok(h.indexOf('Revue &lt;aéro&gt;') > 0 && h.indexOf('<aéro>') < 0);
  assert.ok(h.indexOf('<p>Premier.</p><p>Second.</p>') > 0);
  assert.deepStrictEqual(vus, ['1:Polaire', '2:CN', '3:Carte'], 'rangées dans l’ordre des sections');
  assert.strictEqual((h.match(/class="page transition"/g) || []).length, 2);
  assert.ok(h.indexOf('1.2 CN') > 0 && h.indexOf('2.1 Carte') > 0);
  assert.strictEqual((h.match(/class="page /g) || []).length, 2 + 2 + 3);
  // sommaire cliquable une fois imprimé : chaque entrée vise l'identifiant de sa page
  assert.ok(h.indexOf('href="#rapport-1"') > 0 && h.indexOf('id="rapport-1"') > 0);
  assert.ok(h.indexOf('href="#rapport-2-1"') > 0 && h.indexOf('id="rapport-2-1"') > 0);
});
test('garde imprimée : l’isométrie, puis la mise en plan cotée quand elle existe', function () {
  var u = CFDI.etatVide();
  u.rapport.elements = [{ cle: '1', titre: 'Carte', section: 'D' }];
  function rendre() { return ''; }
  var avec = CFDI.documentRapport(u, { titre: 't', isometrie: 'data:image/png;base64,AA', plans: 'data:image/png;base64,BB', sections: [{ cle: 'D', titre: 'S' }] }, rendre);
  assert.ok(avec.indexOf('garde-engin avec-plans') > 0 && avec.indexOf('class="garde-plans"><img') > 0);
  assert.ok(avec.indexOf('base64,AA') < avec.indexOf('base64,BB'));
  var sans = CFDI.documentRapport(u, { titre: 't', isometrie: 'data:image/png;base64,AA', sections: [{ cle: 'D', titre: 'S' }] }, rendre);
  assert.ok(sans.indexOf('garde-plans') < 0 && sans.indexOf('avec-plans') < 0);
});

/* -------------------------------------------------------------- 70_calcul */
var FAM = { genre: 'courbes', recette: true, x: { col: 'alpha' }, dims: [{ col: 'mach' }],
            sources: [{ conf: 'A', recette: { xcdg: -3.6, ipropu: 1 }, col: { alpha: [0, 5, 0, 5], mach: [0.5, 0.5, 2, 2], CN: [0, 1, 0, 2] } },
                      { conf: 'B', recette: { xcdg: -3.4, ipropu: 0 }, col: { alpha: [0, 5, 0, 5], mach: [0.5, 0.5, 2, 2], CN: [0, 1.1, 0, 2.1] } }] };
test('nombres saisis : virgule, moins typographique, espaces', function () {
  assert.strictEqual(CFDI.lireNombre('0,87'), 0.87);
  assert.strictEqual(CFDI.lireNombre(' −1 500,5 '), -1500.5);
  assert.ok(isNaN(CFDI.lireNombre('')) && isNaN(CFDI.lireNombre('abc')));
});
test('produit croisé : le dernier axe varie le plus vite', function () {
  assert.deepStrictEqual(CFDI.produit({ a: [1, 2], b: [10, 20, 30] }), { a: [1, 1, 1, 2, 2, 2], b: [10, 20, 30, 10, 20, 30] });
});
test('recalculable : recette, abscisse et conditions parmi les entrées', function () {
  var P = [{ col: 'alpha' }, { col: 'mach' }];
  assert.ok(CFDI.recalculable(FAM, P));
  assert.ok(!CFDI.recalculable(FAM, [{ col: 'alpha' }]));
  assert.ok(!CFDI.recalculable(Object.assign({}, FAM, { recette: false }), P));
  assert.ok(!CFDI.recalculable(Object.assign({}, FAM, { genre: 'carte' }), P));
});
test('valeur ajoutée : une requête par configuration, sa recette, toute la grille', function () {
  var r = CFDI.requetesValeur(FAM, 'mach', 0.87);
  assert.strictEqual(r.length, 2);
  assert.deepStrictEqual(r[1].fixes, { xcdg: -3.4, ipropu: 0 });
  assert.deepStrictEqual(r[0].points, { mach: [0.87, 0.87], alpha: [0, 5] });
  assert.deepStrictEqual(r[0].colonnes.sort(), ['CN', 'alpha', 'mach']);
  var F = JSON.parse(JSON.stringify(FAM));
  CFDI.verserValeur(F, { sources: [{ conf: 'A', col: { alpha: [0, 5], mach: [0.87, 0.87], CN: [0, 1.5] } }, { conf: 'Z', col: {} }] });
  assert.deepStrictEqual(CFDI.valeurs(F.sources, 'mach'), [0.5, 0.87, 2]);
  assert.deepStrictEqual(F.sources[0].col.CN, [0, 1, 0, 2, 0, 1.5]);
  assert.strictEqual(F.sources[1].col.CN.length, 4, 'configuration absente de la réponse : rien');
});
test('courbe à entrées données : abscisse balayée, nom par différence', function () {
  var r = CFDI.requeteCourbe(FAM, { alpha: 99, mach: 0.87, xcdg: -3.6 });
  assert.deepStrictEqual(r.points, { alpha: [0, 5] });
  assert.deepStrictEqual(r.fixes, { mach: 0.87, xcdg: -3.6 });
  var nom = CFDI.nomCalcul({ mach: 0.87, alpha: 3, beta: 2, xcdg: -3.6 }, { mach: 0.8, alpha: 0, beta: 0, xcdg: -3.6 },
                           { mach: { symbole: 'M', unite: '-' }, beta: { symbole: 'β', unite: '°' } }, 'alpha');
  assert.strictEqual(nom, 'M = 0,87 · β = 2°');
  assert.strictEqual(CFDI.nomCalcul({ mach: 1 }, { mach: 1 }, {}), 'entrées de référence');
  assert.deepStrictEqual(CFDI.courbeAjout({ col: { alpha: [0, 1], CN: [2, 3] } }, 'alpha', 'CN'), { x: [0, 1], y: [2, 3] });
  assert.deepStrictEqual(CFDI.courbeAjout({ col: { alpha: [0, 1] } }, 'alpha', 'Cm'), { x: [], y: [] });
});
test('épingles dessinées sur courbes et carte, celles hors cadre omises', function () {
  var spec = { largeur: 400, hauteur: 300, x: { titre: 'x' }, y: { titre: 'y' }, series: [{ nom: 'a', couleur: '#000', x: [0, 1], y: [0, 1] }],
               epingles: [{ id: 'e-1', n: 1, x: 0.5, y: 0.5, texte: '<b>' }, { id: 'e-2', n: 2, x: 9, y: 9, texte: 'loin' }] };
  var s = CFDI.graphique(spec).svg;
  assert.strictEqual((s.match(/class="epingle"/g) || []).length, 1);
  assert.ok(s.indexOf('&lt;b&gt;') > 0 && s.indexOf('<b>') < 0);
  var G = CFDI.grille(source(plan), 'x', 'y', 'z', {}, 'etat');
  var c = CFDI.carte({ G: G, niveaux: CFDI.niveaux([].concat.apply([], G.z), false), x: { titre: 'x' }, y: { titre: 'y' },
                       epingles: [{ id: 'e-1', n: 1, x: 2, y: 1, texte: 't' }] }).svg;
  assert.strictEqual((c.match(/class="epingle"/g) || []).length, 1);
});

test('comparaison : écart écrit à côté d’une valeur', function () {
  assert.strictEqual(CFDI.texteEcart(2, 2.2), '+10 %');
  assert.strictEqual(CFDI.texteEcart(-2, -2.2), '−10 %');  /* signe de l’écart, pas du module */
  assert.strictEqual(CFDI.texteEcart(5, 5 + 1e-9), '=');
  assert.strictEqual(CFDI.texteEcart(0, 0), '=');
  assert.strictEqual(CFDI.texteEcart(0, 0.25), '+0,25');
});
test('comparaison : la requête dit quel modèle appeler', function () {
  var F = { x: { col: 'alpha' }, dims: [], sources: [{ conf: 'P · V2', col: { alpha: [0, 1], CN: [0, 1] } }], grandeurs: [{ col: 'CN' }], recette: { 'P · V2': { mach: 0.5 } } };
  assert.strictEqual(CFDI.requeteCourbe(F, { mach: 0.9, alpha: 0 }, null, 'P · V2').conf, 'P · V2');
  assert.strictEqual(CFDI.requeteCourbe(F, { mach: 0.9, alpha: 0 }).conf, null);
});

/* ------------------------------------------------ 15_palettes, 75_creer, 80_description */
var PAL = {
  courbes: { auto: { genre: 'auto', couleurs: [] }, d: { genre: 'degrade', couleurs: ['#000000', '#808080', '#ffffff'] },
             l: { genre: 'liste', couleurs: ['#111111', '#222222'] }, s: { genre: 'divergente', couleurs: ['#0000ff', '#444444', '#ff0000'] } },
  cartes: { auto: { champ: [], signe: [] }, c: { champ: ['#000000', '#ffffff'], signe: ['#0000ff', '#ffffff', '#ff0000'] } }, defaut: {}
};
test('palettes : dégradé par rang, liste qui recommence, zéro au milieu d’une divergente', function () {
  CFDI.chargerPalettes(PAL);
  assert.deepStrictEqual(CFDI.couleursPalette('d', [0, 1, 50]), ['#000000', '#808080', '#ffffff']);
  assert.deepStrictEqual(CFDI.couleursPalette('l', [1, 2, 3]), ['#111111', '#222222', '#111111']);
  var c = CFDI.couleursPalette('s', [-5, 0, 10, 20]);
  assert.strictEqual(c[0], '#0000ff'); assert.strictEqual(c[1], '#444444'); assert.strictEqual(c[3], '#ff0000');
  assert.deepStrictEqual(CFDI.couleursPalette('auto', [1, 2]), [CFDI.couleurCourbe(0, 2), CFDI.couleurCourbe(1, 2)]);
  assert.strictEqual(CFDI.couleurBandePalette('auto', [0, 1, 2], 0, false), CFDI.couleurBande([0, 1, 2], 0, false));
  assert.strictEqual(CFDI.couleurBandePalette('c', [0, 1, 2], 1, false), '#ffffff');
});
test('créer : listes et plages tapées à la main', function () {
  assert.deepStrictEqual(CFDI.lireListe('5 ; 0 ; 2,5 ; 5'), [0, 2.5, 5]);
  assert.deepStrictEqual(CFDI.lireListe('-10:10:5'), [-10, -5, 0, 5, 10]);
  assert.deepStrictEqual(CFDI.lireListe(''), []);
  assert.strictEqual(CFDI.lireListe('a ; 2'), null);
  assert.strictEqual(CFDI.plage(0, 1, 0), null);
  assert.strictEqual(CFDI.plage(1, 0, 0.1), null);
  assert.deepStrictEqual(CFDI.plage(0, 0.3, 0.1), [0, 0.1, 0.2, 0.3]);  /* pas de 0.30000000000000004 */
  assert.strictEqual(CFDI.pasDeBalayage(-20, 20), 1);
});
test('créer : requêtes, famille montrée, grandeur nulle grisée, retrait avec ses vues', function () {
  var d = { x: { col: 'alpha', valeurs: [0, 1] }, dims: [{ col: 'q', valeurs: [0, 10] }], fixes: { mach: 0.8 }, confs: ['A', 'B'] };
  var r = CFDI.requetesCreation(d, ['CN']);
  assert.strictEqual(r.length, 2); assert.strictEqual(r[1].conf, 'B'); assert.strictEqual(r[0].points.alpha.length, 4);
  var rep = { colonnes: { alpha: r[0].points.alpha, q: r[0].points.q, mach: [0.8, 0.8, 0.8, 0.8], CN: [0, 1, 0, 1], CY: [0, 0, 0, 0] } };
  var c = CFDI.assemblerCreation({ id: 'perso-1', section: 'B', titre: 't', x: { col: 'alpha' }, dims: [{ col: 'q' }] }, d, [rep, rep],
                                 [{ cle: 'CN', col: 'CN' }, { cle: 'CY', col: 'CY' }], ['mach', 'alpha', 'q']);
  assert.deepStrictEqual(c.sources[0].recette, { mach: 0.8 });
  var F = CFDI.familleDeCreation(c);
  assert.strictEqual(F.grandeurs[0].vide, ''); assert.strictEqual(F.grandeurs[1].vide, 'identiquement nul');
  F.sources[0].col.CN.push(9); assert.strictEqual(c.sources[0].col.CN.length, 4);  /* la création n’est pas touchée */
  var u = { creations: [], ajouts: { 'perso-1': 1 }, vues: { a: { hash: '#page=famille&f=perso-1&g=CN' }, b: { hash: '#page=famille&f=perso-12' } },
            rapport: { elements: [{ hash: '#page=famille&f=perso-1' }, { hash: '#page=accueil' }] } };
  CFDI.ajouterCreation(u, c); CFDI.ajouterCreation(u, c); assert.strictEqual(u.creations.length, 1);
  CFDI.retirerCreation(u, 'perso-1');
  assert.strictEqual(u.creations.length, 0); assert.deepStrictEqual(Object.keys(u.vues), ['b']);
  assert.deepStrictEqual(u.rapport.elements, [{ hash: '#page=accueil' }]); assert.deepStrictEqual(u.ajouts, {});
});
test('description : une carte a une couleur par bande, et son tableau se colle', function () {
  var G = CFDI.grille(source(plan), 'x', 'y', 'z', {}), N = [-5, 0, 5, 10, 15];
  var b = CFDI.blocCarte({ G: G, niveaux: N, signe: false, palette: 'c', x: { titre: 'x' }, y: { titre: 'y' } });
  assert.strictEqual(b.couleurs.length, 4); assert.strictEqual(b.couleurs[0], '#000000');
  var l = CFDI.texteCarte(G, 'x', 'y', '\t').trim().split('\n');
  assert.strictEqual(l.length, 1 + Y.length); assert.strictEqual(l[0].split('\t').length, 1 + X.length);
});

/* --------------------------------------- plages, coupe, lecture à nz = 1 */
test('tronçons : coupés aux trous ; principal = celui qui contient 0, sinon le plus proche', function () {
  var c = { x: [0, 2, 4, null, 20, 25, 30], y: [0, 1, 2, null, 5, 6, 7] };
  var t = CFDI.troncons(c);
  assert.deepStrictEqual(t.map(function (k) { return [k.i0, k.i1, k.de, k.a]; }), [[0, 2, 0, 4], [4, 6, 20, 30]]);
  assert.deepStrictEqual(CFDI.principale(c), { x: [0, 2, 4], y: [0, 1, 2] });
  /* sans 0 dans aucun tronçon : celui qui en passe le plus près, quel que soit son ordre dans la table */
  var d = { x: [20, 25, null, 3, 6], y: [1, 2, null, 3, 4] };
  assert.deepStrictEqual(CFDI.principale(d), { x: [3, 6], y: [3, 4] });
  /* un trou dans y seul coupe aussi */
  assert.strictEqual(CFDI.troncons({ x: [0, 1, 2], y: [1, null, 3] }).length, 2);
  assert.deepStrictEqual(CFDI.principale({ x: [], y: [] }), { x: [], y: [] });
});
test('couper : bornes incluses, borne nulle ouverte, trous gardés', function () {
  var c = { x: [-2, 0, null, 5, 10], y: [1, 2, null, 3, 4] };
  assert.deepStrictEqual(CFDI.couper(c, 0, 5), { x: [0, null, 5], y: [2, null, 3] });
  assert.deepStrictEqual(CFDI.couper(c, null, 0), { x: [-2, 0, null], y: [1, 2, null] });
  assert.deepStrictEqual(CFDI.couper(c, 6, null), { x: [null, 10], y: [null, 4] });
});
test('premier passage : interpolé, exact sur un nœud, premier dans l’ordre, rien à travers un trou', function () {
  proche(CFDI.premierPassage([0, 2], [10, 20], 1), 15);
  assert.strictEqual(CFDI.premierPassage([0, 1, 2], [5, 7, 9], 1), 7);
  /* une courbe qui repasse par x0 : la première lecture, dans l'ordre des points */
  proche(CFDI.premierPassage([0, 2, 0.5, 3], [0, 2, 10, 12], 1), 1);
  assert.strictEqual(CFDI.premierPassage([0, null, 2], [0, null, 2], 1), null);
  assert.strictEqual(CFDI.premierPassage([2, 3], [0, 1], 1), null);
});
test('couper une grille de carte : nœuds gardés, état suivi', function () {
  var G = CFDI.grille(source(plan), 'x', 'y', 'z', {}, 'etat'), k = CFDI.couperGrille(G, 0.5, 2, null, 1);
  assert.deepStrictEqual(k.x, [0.5, 1, 2]); assert.deepStrictEqual(k.y, [-1, 0, 1]);
  assert.strictEqual(k.z[2][1], plan(1, 1)); assert.strictEqual(k.etat[0][0], 'OK');
  assert.deepStrictEqual(G.x, X);  /* la grille de départ n'est pas touchée */
});
test('carte : les iso-lignes d’un autre champ (iso-q∞) sont tracées et légendées', function () {
  var G = CFDI.grille(source(plan), 'x', 'y', 'z', {}), Q = CFDI.grille(source(function (x) { return 1000 * x; }), 'x', 'y', 'z', {});
  var c = CFDI.carte({ G: G, niveaux: CFDI.niveaux([-5, 15]), x: { titre: 'x' }, y: { titre: 'y' },
                       champs: [{ G: Q, niveaux: [1000, 2000], textes: ['q = 1 kPa', 'q = 2 kPa'], classe: 'iso-q' }] });
  assert.strictEqual((c.svg.match(/class="iso-q"/g) || []).length, 2);
  assert.ok(c.svg.indexOf('q = 2 kPa') > 0);
  var b = CFDI.blocCarte({ G: G, niveaux: [0, 5, 10], signe: false, palette: 'c', x: { titre: 'x' }, y: { titre: 'y' },
                           champs: [{ G: Q, niveaux: [1000], textes: ['q = 1 kPa'] }] });
  assert.deepStrictEqual(b.champs[0].niveaux, [1000]); assert.deepStrictEqual(b.champs[0].grille.x, X);
});

/* ---------------------------------------------------------- 25_pied */
test('pied : point d’application d’abord, entrées constantes ensuite ; une grandeur hors moment dit seulement le CDG', function () {
  var p = { communes: 'Z = 0 m', equilibre: '', roles: { Cm: 'Moments réduits au CDG', CN: 'CDG' },
            sources: [{ conf: 'A', nom: 'Plein', cdg: '(x ; y ; z) = (−1 ; 0 ; 0) mm', propres: 'iPropu = 1' }, { conf: 'B', nom: 'Vide', cdg: '(x ; y ; z) = (−2 ; 0 ; 0) mm', propres: 'iPropu = 0' }] };
  var l = CFDI.pied(p, ['CN', 'Cm']);
  assert.strictEqual(l[0], 'Moments réduits au CDG — Plein : (x ; y ; z) = (−1 ; 0 ; 0) mm · Vide : (x ; y ; z) = (−2 ; 0 ; 0) mm, depuis le nez, axes FRD');
  assert.strictEqual(l[1], 'Entrées constantes — Z = 0 m · Plein : iPropu = 1 · Vide : iPropu = 0');
  assert.strictEqual(CFDI.pied(p, 'CN', ['B'])[0], 'CDG — (x ; y ; z) = (−2 ; 0 ; 0) mm, depuis le nez, axes FRD');
  assert.strictEqual(CFDI.pied(p, 'CN', ['B'])[1], 'Entrées constantes — Z = 0 m · iPropu = 0');
  assert.deepStrictEqual(CFDI.pied(null, 'Cm'), []);
});
test('pied refait depuis les entrées d’une figure composée', function () {
  var r = { mach: 0.8, altitude: 0, alpha: 1, beta: 0, dm: 0, xcdg: -1.25, ycdg: 0, zcdg: 0 };
  var F = { x: { col: 'alpha' }, dims: [{ col: 'mach' }], grandeurs: [{ cle: 'Cm', col: 'Cm' }], sources: [{ conf: 'A', recette: r }, { conf: 'B', recette: Object.assign({}, r, { dm: 5 }) }] };
  var l = CFDI.pied(CFDI.piedDeRecettes(F, function (c) { return c; }), 'Cm');
  assert.strictEqual(l[0].replace(/\s/g, ' '), 'Moments réduits au CDG — (x ; y ; z) = (−1250 ; 0 ; 0) mm, depuis le nez, axes FRD'.replace('1250', CFDI.nb(1250, 5).replace(/\s/g, ' ')));
  assert.strictEqual(l[1], 'Entrées constantes — Z = 0 m · β = 0° · A : δm = 0° · B : δm = 5°');
  F.sources[0].recette = null;
  assert.strictEqual(CFDI.piedDeRecettes(F, String), null);
});

/* ---------------------------------------------------------- échelle, iso-lignes et points sur les cartes */
test('échelle d’une carte : bornes imposées tenues, débordement dit, iso-ligne parmi les niveaux', function () {
  var v = [0, 1, 2, 3, 7, null], e = CFDI.echelleCarte(v, { bas: 0.5, haut: 4, isos: [1.23, 9] });
  assert.strictEqual(e.niveaux[0], 0.5); assert.strictEqual(e.niveaux[e.niveaux.length - 1], 4);
  assert.ok(e.niveaux.indexOf(1.23) > 0 && e.niveaux.indexOf(9) < 0);
  assert.ok(e.niveaux.every(function (n, i) { return !i || n > e.niveaux[i - 1]; }));
  assert.deepStrictEqual(e.deborde, [true, true]);
  var libre = CFDI.echelleCarte(v, {});
  assert.deepStrictEqual(libre.niveaux, CFDI.niveaux(v, false)); assert.deepStrictEqual(libre.deborde, [false, false]);
  assert.deepStrictEqual(CFDI.echelleCarte(v, { bas: 4, haut: 1 }).niveaux, libre.niveaux);
  assert.strictEqual(CFDI.echelleCarte([-2, 3], { signe: true, bas: -1, haut: 3 }).signe, false);
  assert.strictEqual(CFDI.echelleCarte([-2, 3], { signe: true, bas: -3, haut: 3 }).signe, true);
});
test('points de vol : étoile sur M × Z, trait de Mach sur M × α, rien ailleurs', function () {
  var P = [{ nom: 'a', mach: 0.8, altitude: 1000 }, { nom: 'b', mach: 0.8, altitude: 5000 }];
  assert.deepStrictEqual(CFDI.pointsSurCarte(P, 'mach', 'altitude')[1], { nom: 'b', x: 0.8, y: 5000 });
  assert.deepStrictEqual(CFDI.pointsSurCarte(P, 'mach', 'alpha'), [{ nom: 'a, b', x: 0.8 }]);
  assert.deepStrictEqual(CFDI.pointsSurCarte(P, 'alpha', 'beta'), []);
  assert.deepStrictEqual(CFDI.pointsSurCarte(undefined, 'mach', 'altitude'), []);
});

/* ---------------------------------------------------------- rapport rangé par section */
var SECTIONS = [{ cle: 'A', titre: 'Un', legende: 'l' }, { cle: 'B', titre: 'Deux' }, { cle: 'C', titre: 'Trois' }];
function cles(u) { return CFDI.groupesRapport(u.rapport.elements, SECTIONS, u.rapport.sections).map(function (x) { return x.cle + ':' + x.elements.map(function (e) { return e.cle; }).join(''); }).join(' '); }
test('rapport : ajouté dans le désordre, rangé par section ; réordonné à la main, puis remis en ordre', function () {
  var u = CFDI.etatVide(), rang = function (x) { return x.r; };
  [['z', '', 99], ['c', 'C', 30], ['b', 'A', 2], ['a', 'A', 1], ['k', 'B', 10]].forEach(function (t) { CFDI.basculerRapport(u, { cle: t[0], section: t[1], r: t[2] }, rang); });
  assert.strictEqual(cles(u), 'A:ab B:k C:c :z');
  CFDI.deplacerSection(u, SECTIONS, 'C', -1); assert.strictEqual(cles(u), 'A:ab C:c B:k :z');
  CFDI.deplacerSection(u, SECTIONS, 'A', -1); assert.strictEqual(cles(u), 'A:ab C:c B:k :z');
  var i = u.rapport.elements.map(function (x) { return x.cle; }).indexOf('a');
  CFDI.deplacerRapport(u, i, 1); assert.strictEqual(cles(u), 'A:ba C:c B:k :z');
  CFDI.changerSection(u, u.rapport.elements.map(function (x) { return x.cle; }).indexOf('k'), 'C');
  assert.ok(/^A:ba C:(ck|kc) :z$/.test(cles(u)));
  CFDI.rangerRapport(u, rang); assert.strictEqual(cles(u).slice(0, 4), 'A:ab'); assert.deepStrictEqual(u.rapport.sections, []);
  assert.strictEqual(CFDI.basculerRapport(u, { cle: 'a', section: 'A' }, rang), false);
  var relu = CFDI.lireEtatUtilisateur(JSON.stringify(u));
  assert.strictEqual(cles(relu), cles(u));
});

/* ---------------------------------------------------------- 55_orthographe */
test('orthographe : accents, doublons, typographie ; rien sur un texte juste, ni sur ce qui est refusé', function () {
  assert.strictEqual(CFDI.toutCorriger('La stabilite est est bonne...'), 'La stabilité est bonne…');
  var juste = 'Le foyer recule de 0,12 cal entre M = 0,8 et M = 1,2\u202f; la marge reste positive.';
  assert.deepStrictEqual(CFDI.corrections(juste), []);
  ['CNα', 'C_m', 'http://x.y:80', 'dm_eq', 'nous nous équilibrons', 'a) b)', '12:30'].forEach(function (t) { assert.strictEqual(CFDI.toutCorriger(t), t); });
  var c = CFDI.corrections('La stabilite')[0];
  assert.deepStrictEqual(CFDI.corrections('La stabilite', [CFDI.cleCorrection(c)]), []);
  assert.strictEqual(CFDI.corriger('La stabilite', c), 'La stabilité');
  var t = 'a  stabilite .', une = CFDI.toutCorriger(t);
  assert.strictEqual(CFDI.toutCorriger(une), une);
});

var rates = 0;
tests.forEach(function (t) {
  try { t.f(); console.log('✓ ' + t.titre); } catch (e) { rates += 1; console.log('✗ ' + t.titre + '\n  ' + e.message); }
});
console.log(tests.length - rates + '/' + tests.length);
process.exit(rates ? 1 : 0);
