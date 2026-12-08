/*
 * 20_echelle.js — étendues, échelles linéaires et graduations « rondes ».
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** [min, max] des valeurs finies, élargi de marge × étendue ; une étendue nulle est ouverte. */
  CFDI.etendue = function (valeurs, marge) {
    var lo = Infinity, hi = -Infinity;
    valeurs.forEach(function (v) {
      if (CFDI.fini(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    });
    if (lo === Infinity) return [0, 1];
    if (hi === lo) {
      var d = lo === 0 ? 1 : Math.abs(lo) * 0.1;
      return [lo - d, hi + d];
    }
    var e = (hi - lo) * (marge || 0);
    return [lo - e, hi + e];
  };

  /** Échelle linéaire [d0, d1] → [r0, r1], avec son inverse. */
  CFDI.echelle = function (d0, d1, r0, r1) {
    var f = function (v) { return r0 + (v - d0) * (r1 - r0) / (d1 - d0); };
    f.inverse = function (p) { return d0 + (p - r0) * (d1 - d0) / (r1 - r0); };
    f.domaine = [d0, d1];
    return f;
  };

  /** Pas « rond » (1, 2, 2.5, 5 × 10^k) donnant environ n intervalles sur [a, b]. */
  CFDI.pasRond = function (a, b, n) {
    var brut = (b - a) / Math.max(n || 6, 1);
    if (!(brut > 0)) return 1;
    var p = Math.pow(10, Math.floor(Math.log(brut) / Math.LN10));
    var r = brut / p;
    var m = r <= 1 ? 1 : r <= 2 ? 2 : r <= 2.5 ? 2.5 : r <= 5 ? 5 : 10;
    return m * p;
  };

  /** Graduations rondes dans [a, b] (bornes comprises si elles tombent sur le pas). */
  CFDI.graduations = function (a, b, n) {
    var pas = CFDI.pasRond(a, b, n);
    var debut = Math.ceil(a / pas - 1e-9), fin = Math.floor(b / pas + 1e-9);
    var v = [];
    for (var i = debut; i <= fin && v.length < 200; i++) {
      var x = i * pas;
      /* éviter 0.30000000000000004 : arrondir au nombre de décimales du pas */
      var dec = Math.max(0, -Math.floor(Math.log(pas) / Math.LN10) + 2);
      v.push(Number(x.toFixed(Math.min(dec, 15))));
    }
    return v;
  };

  /** Étendue arrondie aux graduations qui l'encadrent : [a', b']. */
  CFDI.etendueRonde = function (a, b, n) {
    var pas = CFDI.pasRond(a, b, n);
    return [Math.floor(a / pas + 1e-9) * pas, Math.ceil(b / pas - 1e-9) * pas];
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
