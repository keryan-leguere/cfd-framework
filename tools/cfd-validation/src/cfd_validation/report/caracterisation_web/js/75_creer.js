/*
 * 75_creer.js — les figures que l'utilisateur compose lui-même, sans DOM.
 *
 * Une création est une famille comme les autres (mêmes boutons, mêmes écarts, même rapport) : seules
 * changent son origine, le serveur de `caracteriser.py --servir`, et sa place, l'état utilisateur
 * (`u.creations`, 50_notes) :
 *
 *   { id, section, titre, x: axe, dims: [axe], grandeurs: [{ cle, col, nom, symbole, unite, groupe }],
 *     sources: [{ conf, col: { … }, recette: { … } }], butee_x, domaines }
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** « 0 ; 5 ; 10 », « 0 5 10 » ou « -20:20:2 » (de:à:pas) → nombres triés sans doublon ; null si illisible. */
  CFDI.lireListe = function (texte) {
    var t = String(texte || '').trim();
    if (!t) return [];
    if (t.indexOf(':') > 0) {
      var b = t.split(':').map(CFDI.lireNombre);
      return b.length === 3 ? CFDI.plage(b[0], b[1], b[2]) : null;
    }
    // la virgule est décimale ; point-virgule ou espace séparent
    var v = t.split(/[;\s]+/).filter(Boolean).map(CFDI.lireNombre);
    return v.every(isFinite) ? CFDI.unique(v).sort(function (a, c) { return a - c; }) : null;
  };

  /** de, à, pas (bornes comprises) → valeurs rondes ; null si la plage est impossible. */
  CFDI.plage = function (de, a, pas) {
    if (!isFinite(de) || !isFinite(a) || !isFinite(pas) || pas <= 0 || a < de) return null;
    var n = Math.floor((a - de) / pas + 1e-9) + 1, v = [];
    if (n > 5000) return null;
    for (var i = 0; i < n; i++) v.push(Number((de + i * pas).toPrecision(10)));
    return v;
  };

  /** Un pas rond (1, 2, 5 × 10ⁿ) pour une quarantaine de points entre a et b. */
  CFDI.pasDeBalayage = function (a, b) {
    var brut = Math.abs(b - a) / 40;
    if (!(brut > 0)) return 1;
    var e = Math.pow(10, Math.floor(Math.log(brut) / Math.LN10 + 1e-9)), m = brut / e;
    return Number(((m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10) * e).toPrecision(3));
  };

  /** Pourquoi une grandeur est grise : elle est nulle, ou sans valeur, sur toutes les lignes de toutes les sources. */
  CFDI.motifVide = function (sources, col) {
    var fini = false, nul = true;
    sources.forEach(function (s) {
      (s.col[col] || []).forEach(function (v) { if (CFDI.fini(v)) { fini = true; if (v !== 0) nul = false; } });
    });
    return !fini ? 'aucune valeur' : nul ? 'identiquement nul' : '';
  };

  /**
   * Les requêtes d'une création : une par configuration, sur le produit abscisse × conditions.
   * d = { x: { col, valeurs }, dims: [{ col, valeurs }], fixes: { col: v }, confs: [nom] }
   */
  CFDI.requetesCreation = function (d, colonnes) {
    var axes = {};
    d.dims.forEach(function (k) { axes[k.col] = k.valeurs; });
    axes[d.x.col] = d.x.valeurs;
    var points = CFDI.produit(axes);
    return d.confs.map(function (c) { return { conf: c, fixes: d.fixes, points: points, colonnes: colonnes }; });
  };

  /** Les réponses du modèle → la création. `entrees` : les 19 entrées ; celles qui ne varient pas font la recette. */
  CFDI.assemblerCreation = function (tete, d, reponses, grandeurs, entrees) {
    var variables = {};
    [d.x].concat(d.dims).forEach(function (k) { variables[k.col] = 1; });
    function arrondi(v) { return CFDI.fini(v) ? Number(v.toPrecision(7)) : v === undefined ? null : v; }
    var sources = reponses.map(function (r, i) {
      var col = {}, recette = {};
      Object.keys(variables).forEach(function (k) { col[k] = r.colonnes[k].map(arrondi); });
      grandeurs.forEach(function (q) { if (r.colonnes[q.col]) col[q.col] = r.colonnes[q.col].map(arrondi); });
      entrees.forEach(function (k) { if (!variables[k] && r.colonnes[k]) recette[k] = r.colonnes[k][0]; });
      return { conf: d.confs[i], col: col, recette: recette };
    });
    return Object.assign({ sources: sources, grandeurs: grandeurs }, tete);
  };

  /** Une création → la famille que le site montre (copie : un calcul ajouté ne doit pas la modifier). */
  CFDI.familleDeCreation = function (c) {
    return {
      id: c.id, section: c.section, titre: c.titre, genre: 'courbes', cree: true, recette: true, fichiers: {},
      x: c.x, dims: c.dims || [], domaines: c.domaines, butee_x: c.butee_x,
      grandeurs: c.grandeurs.map(function (q) { return Object.assign({ note: '', reperes: [], isos: [] }, q, { vide: CFDI.motifVide(c.sources, q.col) }); }),
      sources: c.sources.map(function (s) {
        var col = {};
        Object.keys(s.col).forEach(function (k) { col[k] = s.col[k].slice(); });
        return { conf: s.conf, col: col, recette: Object.assign({}, s.recette) };
      })
    };
  };

  CFDI.ajouterCreation = function (u, c) {
    u.creations = (u.creations || []).filter(function (x) { return x.id !== c.id; }).concat([c]);
    return CFDI.toucher(u);
  };

  /** Retire une création, avec ses calculs ajoutés, ses notes et ses vues du rapport : elles ne montreraient plus rien. */
  CFDI.retirerCreation = function (u, id) {
    var motif = new RegExp('(^|[#&])f=' + encodeURIComponent(id).replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(&|$)');
    u.creations = (u.creations || []).filter(function (x) { return x.id !== id; });
    delete u.ajouts[id];
    u.rapport.elements = u.rapport.elements.filter(function (x) { return !motif.test(x.hash); });
    Object.keys(u.vues).forEach(function (k) { if (motif.test(u.vues[k].hash)) delete u.vues[k]; });
    return CFDI.toucher(u);
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
