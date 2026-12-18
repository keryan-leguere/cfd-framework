/*
 * 25_pied.js — le pied des figures : où les moments sont pris, et toutes les entrées qui ne bougent pas ; sans DOM.
 *
 * Mêmes lignes que les figures de SORTIE/ (`carac/parametres.py::lignes`), à partir du même `famille.pied` :
 *   { communes, equilibre, sources: [{ conf, nom, cdg, propres }], roles: { grandeur: texte } }
 * Une figure composée depuis le site n'en a pas : `piedDeRecettes` le refait depuis ses entrées.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** [colonne, symbole, unité] : l'ordre et l'écriture de parametres.py (un test les compare). */
  CFDI.ENTREES = [['mach', 'M', ''], ['altitude', 'Z', ' m'], ['alpha', 'α', '°'], ['beta', 'β', '°'], ['dl', 'δl', '°'], ['dm', 'δm', '°'], ['dn', 'δn', '°'],
    ['p', 'P', ' °/s'], ['q', 'Q', ' °/s'], ['r', 'R', ' °/s'], ['alpha_point', 'dα/dt', ' °/s'], ['beta_point', 'dβ/dt', ' °/s'],
    ['ipropu', 'iPropu', ''], ['pp1', 'PP1', ''], ['pp2', 'PP2', ''], ['pp3', 'PP3', '']];
  var CDG = ['xcdg', 'ycdg', 'zcdg'];
  CFDI.MOMENTS = ['Cl', 'Cm', 'Cn', 'Clp', 'Cmq', 'Cnr', 'Cmap', 'Cnbp'];

  /**
   * Les lignes du pied pour les grandeurs `cles` (une seule, ou celles d'une mosaïque) et les
   * configurations montrées `confs` (toutes si absent).
   */
  CFDI.pied = function (p, cles, confs) {
    if (!p) return [];
    var S = p.sources.filter(function (s) { return !confs || confs.indexOf(s.conf) >= 0; }), o = [];
    if (!S.length) S = p.sources;
    var role = [].concat(cles || []).map(function (c) { return p.roles[c] || 'CDG'; });
    role = role.filter(function (r) { return r !== 'CDG'; })[0] || 'CDG';
    var places = S.filter(function (s) { return s.cdg; }), seul = S.length === 1;
    if (places.length) {
      var un = places.every(function (s) { return s.cdg === places[0].cdg; });
      o.push(role + ' — ' + (un ? places[0].cdg : places.map(function (s) { return s.nom + ' : ' + s.cdg; }).join(' · ')) + ', depuis le nez, axes FRD');
    }
    var t = [p.communes].concat(S.filter(function (s) { return s.propres; }).map(function (s) { return seul ? s.propres : s.nom + ' : ' + s.propres; })).filter(Boolean).join(' · ');
    if (t) o.push('Entrées constantes — ' + t);
    if (p.equilibre) o.push('À l\'équilibre (calculés) — ' + p.equilibre);
    return o;
  };

  function ecrire(v, sep) {
    var groupes = [];
    CFDI.ENTREES.forEach(function (e) {
      if (!CFDI.fini(v[e[0]])) return;
      var t = CFDI.nb(v[e[0]]) + e[2], d = groupes[groupes.length - 1];
      if (d && d.texte === t) d.symboles.push(e[1]); else groupes.push({ symboles: [e[1]], texte: t });
    });
    return groupes.map(function (x) { return x.symboles.join(' = ') + ' = ' + x.texte; }).join(sep);
  }

  /** Le pied d'une famille dont les sources disent leurs entrées constantes (`recette`). `nom(conf)` : son libellé. */
  CFDI.piedDeRecettes = function (F, nom) {
    if (!F.sources.length || !F.sources.every(function (s) { return s.recette; })) return null;
    var axes = {};
    axes[F.x.col] = 1;
    (F.dims || []).forEach(function (d) { axes[d.col] = 1; });
    var lues = F.sources.map(function (s) {
      var v = {};
      Object.keys(s.recette).forEach(function (k) { if (!axes[k]) v[k] = s.recette[k]; });
      return v;
    }), communes = {}, roles = {};
    CFDI.ENTREES.forEach(function (e) {
      var k = e[0];
      if (CFDI.fini(lues[0][k]) && lues.every(function (v) { return v[k] === lues[0][k]; })) communes[k] = lues[0][k];
    });
    F.grandeurs.forEach(function (q) { roles[q.cle] = CFDI.MOMENTS.indexOf(q.col) >= 0 ? 'Moments réduits au CDG' : 'CDG'; });
    return { communes: ecrire(communes, ' · '), equilibre: '', roles: roles, sources: F.sources.map(function (s, i) {
      var v = lues[i], propres = {};
      Object.keys(v).forEach(function (k) { if (communes[k] === undefined) propres[k] = v[k]; });
      return { conf: s.conf, nom: nom(s.conf), propres: ecrire(propres, ', '),
               cdg: CDG.every(function (k) { return CFDI.fini(v[k]); }) ? '(x ; y ; z) = (' + CDG.map(function (k) { return CFDI.nb(1000 * v[k], 5); }).join(' ; ') + ') mm' : '' };
    }) };
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
