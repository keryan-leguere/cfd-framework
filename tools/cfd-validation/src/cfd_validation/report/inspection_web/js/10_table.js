/*
 * 10_table.js — une table à N dimensions : indices, interpolation multilinéaire, coupes.
 *
 * Les valeurs arrivent à plat dans l'ordre Fortran (premier indice le plus
 * rapide), celui de TableReference.table_plate et de la colonne « noeud » des
 * résultats de lecture. L'interpolation est celle de l'oracle Python
 * (core/bornes.interpoler) : Σ Π (1 − t | t)·V sur les 2^d coins de la maille,
 * t borné à [0, 1] du côté où la consigne est « sature », laissé libre sinon.
 * Une comparaison à l'oracle sur des points tirés est faite par la suite pytest.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  var SATURE = 'sature', EXTRAPOLE = 'extrapole';

  /** Maille i et poids t de x : x = (1 − t)·g[i] + t·g[i+1] ; regles = [min, max]. */
  function poids(grille, x, regles) {
    var n = grille.length;
    var i = 0;
    if (x >= grille[n - 1]) {
      i = n - 2;
    } else {
      /* le dernier i tel que grille[i] <= x (searchsorted « right » − 1), borné à [0, n − 2] */
      var lo = 0, hi = n;
      while (lo < hi) {
        var m = (lo + hi) >> 1;
        if (grille[m] <= x) lo = m + 1; else hi = m;
      }
      i = Math.min(Math.max(lo - 1, 0), n - 2);
    }
    var t = (x - grille[i]) / (grille[i + 1] - grille[i]);
    if (x === grille[n - 1]) t = 1;
    if (x === grille[i]) t = 0;
    if (x < grille[0] && regles && regles[0] === SATURE) t = 0;
    if (x > grille[n - 1] && regles && regles[1] === SATURE) t = 1;
    return { i: i, t: t };
  }
  CFDI.poids = poids;

  /** Le rang du nœud x dans la grille (égalité exacte), ou −1. */
  CFDI.rangNoeud = function (grille, x) {
    for (var i = 0; i < grille.length; i++) if (grille[i] === x) return i;
    return -1;
  };

  function Table(d) {
    if (!(this instanceof Table)) return new Table(d);
    this.d = d;
    this.nom = d.nom;
    this.axes = d.axes;
    this.forme = d.forme;
    this.dim = d.forme.length;
    this.pas = [];
    var p = 1;
    for (var k = 0; k < this.dim; k++) { this.pas.push(p); p *= this.forme[k]; }
    this.valeurs = d.valeurs.map(function (v) { return v === null ? NaN : v; });
  }

  Table.prototype.indice = function (idx) {
    var s = 0;
    for (var k = 0; k < this.dim; k++) s += idx[k] * this.pas[k];
    return s;
  };

  Table.prototype.indices = function (plat) {
    var idx = [];
    for (var k = 0; k < this.dim; k++) { idx.push(plat % this.forme[k]); plat = Math.floor(plat / this.forme[k]); }
    return idx;
  };

  Table.prototype.valeur = function (idx) { return this.valeurs[this.indice(idx)]; };

  Table.prototype.coordonnees = function (idx) {
    var a = this.axes;
    return idx.map(function (i, k) { return a[k].grille[i]; });
  };

  Table.prototype.rangAxe = function (nom) {
    for (var k = 0; k < this.dim; k++) if (this.axes[k].nom === nom) return k;
    return -1;
  };

  /** [consigne min, consigne max] de l'axe k (null : non déclarée). */
  Table.prototype.consignes = function (k) { return this.axes[k].consignes; };

  /** Vrai si la consigne permet de calculer une valeur de ce côté (sature ou extrapole). */
  CFDI.calculable = function (consigne) { return consigne === SATURE || consigne === EXTRAPOLE; };

  /**
   * Pourquoi x n'est pas calculable sur l'axe k (consigne inatteignable ou non
   * déclarée du côté franchi), ou null s'il l'est.
   */
  Table.prototype.horsDomaine = function (k, x) {
    var gr = this.axes[k].grille, c = this.consignes(k);
    if (x < gr[0] && !CFDI.calculable(c[0])) return c[0] || 'non déclarée';
    if (x > gr[gr.length - 1] && !CFDI.calculable(c[1])) return c[1] || 'non déclarée';
    return null;
  };

  /** Valeur multilinéaire au point coords (une coordonnée par axe), consignes de bord appliquées. */
  Table.prototype.interpoler = function (coords) {
    var d = this.dim, mailles = [];
    for (var k = 0; k < d; k++) mailles.push(poids(this.axes[k].grille, coords[k], this.consignes(k)));
    var somme = 0, coin = 0, n = 1 << d;
    for (coin = 0; coin < n; coin++) {
      var w = 1, plat = 0;
      for (k = 0; k < d; k++) {
        var b = (coin >> k) & 1, m = mailles[k];
        w *= b ? m.t : (1 - m.t);
        plat += (m.i + b) * this.pas[k];
      }
      /* un coin de poids nul ne propage pas son NaN (l'oracle Python, lui, le propage) */
      if (w !== 0) somme += w * this.valeurs[plat];
    }
    return somme;
  };

  /** Valeurs le long de l'axe kx aux abscisses xs, les autres axes à coords. */
  Table.prototype.coupe = function (kx, coords, xs) {
    var c = coords.slice(), self = this;
    return xs.map(function (x) { c[kx] = x; return self.interpoler(c); });
  };

  /**
   * Abscisses d'une coupe : les nœuds, n points par maille si n > 0 (pour les
   * bandes, qui ne sont pas linéaires entre nœuds), et les prolongements hors
   * bornes demandés (fraction de l'étendue de chaque côté calculable).
   * Retourne { x: [...], dedans: [bool] }.
   */
  CFDI.abscisses = function (grille, parMaille, prolongement, consignes) {
    var x = [], dedans = [];
    var n = grille.length, etendue = grille[n - 1] - grille[0];
    function hors(a, b, cote) {
      var m = Math.max(parMaille, 1);
      for (var j = 0; j <= m; j++) {
        var v = a + (b - a) * j / m;
        if (cote === 'min' && j === m) continue;
        if (cote === 'max' && j === 0) continue;
        x.push(v); dedans.push(false);
      }
    }
    if (prolongement > 0 && CFDI.calculable(consignes[0])) hors(grille[0] - prolongement * etendue, grille[0], 'min');
    for (var i = 0; i < n; i++) {
      x.push(grille[i]); dedans.push(true);
      if (i < n - 1) for (var j = 1; j < parMaille; j++) {
        x.push(grille[i] + (grille[i + 1] - grille[i]) * j / parMaille); dedans.push(true);
      }
    }
    if (prolongement > 0 && CFDI.calculable(consignes[1])) hors(grille[n - 1], grille[n - 1] + prolongement * etendue, 'max');
    return { x: x, dedans: dedans };
  };

  /** Une condition de lecture { entree, operateur, valeur } évaluée en x. */
  CFDI.condition = function (c, x) {
    switch (c.operateur) {
      case '>': return x > c.valeur;
      case '>=': return x >= c.valeur;
      case '<': return x < c.valeur;
      case '<=': return x <= c.valeur;
      case '==': return x === c.valeur;
      case '!=': return x !== c.valeur;
    }
    return true;
  };

  CFDI.Table = Table;
})(typeof globalThis !== 'undefined' ? globalThis : this);
