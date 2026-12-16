/*
 * 70_calcul.js — les calculs demandés au modèle depuis le site, sans DOM.
 *
 * Le modèle ne tourne pas dans le navigateur : c'est `caracteriser.py --servir` qui l'appelle
 * (POST api/calcul). Ce module prépare les requêtes et verse les réponses dans les familles.
 *
 * Deux sortes d'ajouts, gardés dans l'état utilisateur (50_notes) :
 *   - « valeur » : une valeur de condition de plus (un Mach, une incidence…), calculée sur toute la
 *     grille de la famille, pour chaque configuration ; elle devient un bouton comme les autres ;
 *   - « courbe » : le balayage de la famille avec des entrées du modèle données à la main, une
 *     courbe de plus sur chaque grandeur.
 *
 * Requête : { conf, fixes: { col: v }, points: { col: [..] }, colonnes: [..] } ; noms courts
 * (mach, altitude, alpha, beta, dl, dm, dn, p, q, r, alpha_point, beta_point, xcdg, ycdg, zcdg,
 * ipropu, pp1, pp2, pp3). Réponse : { colonnes: { col: [..] } }, une valeur par point.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** « 0,87 » ou « 0.87 » → 0.87 ; NaN si ce n'est pas un nombre. */
  CFDI.lireNombre = function (texte) {
    var t = String(texte === undefined || texte === null ? '' : texte).trim().replace(/\s/g, '').replace(',', '.').replace('−', '-');
    return t === '' ? NaN : Number(t);
  };

  /** Produit croisé de colonnes, le dernier axe variant le plus vite : { col: [..] }. */
  CFDI.produit = function (axes) {
    var noms = Object.keys(axes), cols = {}, n = 1;
    noms.forEach(function (k) { cols[k] = []; n *= axes[k].length; });
    for (var i = 0; i < n; i++) {
      var reste = i;
      for (var j = noms.length - 1; j >= 0; j--) {
        var v = axes[noms[j]];
        cols[noms[j]].push(v[reste % v.length]);
        reste = Math.floor(reste / v.length);
      }
    }
    return cols;
  };

  /**
   * Une famille se recalcule-t-elle ? Il faut sa recette (les entrées constantes de chaque source,
   * `source.recette`) et que l'abscisse et les conditions soient des entrées du modèle.
   */
  CFDI.recalculable = function (F, parametres) {
    if (!F.recette || F.genre !== 'courbes' || !F.sources.every(function (s) { return s.recette; })) return false;
    var p = {};
    (parametres || []).forEach(function (x) { p[x.col] = 1; });
    return !!p[F.x.col] && F.dims.every(function (d) { return p[d.col]; });
  };

  /** Les colonnes que portent les sources d'une famille. */
  CFDI.colonnesFamille = function (F) {
    var c = {};
    F.sources.forEach(function (s) { Object.keys(s.col).forEach(function (k) { c[k] = 1; }); });
    return Object.keys(c);
  };

  /**
   * Les requêtes qui ajoutent la valeur `valeur` de la condition `dim` à la famille : la grille de
   * la famille (abscisse et autres conditions, toutes leurs valeurs) à cette valeur, une par configuration.
   */
  CFDI.requetesValeur = function (F, dim, valeur) {
    var axes = {};
    F.dims.forEach(function (d) { axes[d.col] = d.col === dim ? [valeur] : CFDI.valeurs(F.sources, d.col); });
    axes[F.x.col] = CFDI.valeurs(F.sources, F.x.col);
    var points = CFDI.produit(axes), colonnes = CFDI.colonnesFamille(F);
    return F.sources.map(function (s) {
      return { conf: s.conf, fixes: Object.assign({}, s.recette), points: points, colonnes: colonnes };
    });
  };

  /**
   * La requête d'une courbe à entrées données : l'abscisse de la famille balayée, le reste tel quel.
   * `conf` ne sert qu'à dire quel modèle appeler (comparaison) : toutes les entrées sont données.
   */
  CFDI.requeteCourbe = function (F, entrees, abscisses, conf) {
    var fixes = {};
    Object.keys(entrees).forEach(function (k) { if (k !== F.x.col) fixes[k] = entrees[k]; });
    var points = {};
    points[F.x.col] = abscisses || CFDI.valeurs(F.sources, F.x.col);
    return { conf: conf || null, fixes: fixes, points: points, colonnes: CFDI.colonnesFamille(F) };
  };

  /** Verse les réponses d'un ajout « valeur » dans les sources : chaque colonne reçoit ses lignes (null si absente). */
  CFDI.verserValeur = function (F, ajout) {
    ajout.sources.forEach(function (r) {
      var s = F.sources.filter(function (x) { return x.conf === r.conf; })[0];
      if (!s) return;
      var n = r.col[Object.keys(r.col)[0]].length;
      Object.keys(s.col).forEach(function (k) {
        var v = r.col[k];
        for (var i = 0; i < n; i++) s.col[k].push(v && v[i] !== undefined ? v[i] : null);
      });
    });
    return F;
  };

  /** Les valeurs d'une condition qui viennent d'un ajout (pour les marquer d'un astérisque). */
  CFDI.valeursAjoutees = function (ajouts, dim) {
    return (ajouts || []).filter(function (a) { return a.genre === 'valeur' && a.dim === dim; }).map(function (a) { return a.valeur; });
  };

  /**
   * Le nom d'une courbe calculée : les entrées qui diffèrent de la référence, « M = 0,87 · β = 2° ».
   * `libelles` : { col: { symbole, unite } } ; une entrée sans libellé garde son nom.
   */
  CFDI.nomCalcul = function (entrees, reference, libelles, sauf) {
    var o = [];
    Object.keys(entrees).forEach(function (k) {
      if (k === sauf) return;
      var v = entrees[k], r = reference ? reference[k] : undefined;
      if (r !== undefined && Math.abs(v - r) <= 1e-12 * Math.max(1, Math.abs(r))) return;
      var l = (libelles || {})[k] || { symbole: k, unite: '' }, u = l.unite && l.unite !== '-' ? (l.unite === '°' ? '°' : ' ' + l.unite) : '';
      o.push(l.symbole + ' = ' + CFDI.nb(v) + u);
    });
    return o.length ? o.join(' · ') : 'entrées de référence';
  };

  /** La courbe d'un ajout « courbe » pour une grandeur : { x, y } (vide si la colonne n'est pas calculée). */
  CFDI.courbeAjout = function (ajout, colx, coly) {
    var c = ajout.col || {};
    if (!c[colx] || !c[coly]) return { x: [], y: [] };
    return { x: c[colx].slice(), y: c[coly].slice() };
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
