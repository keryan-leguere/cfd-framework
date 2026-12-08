/*
 * 00_base.js — espace de noms CFDI, formatage des nombres, échappement, couleurs.
 *
 * Scripts classiques (pas de modules ES) : la page s'ouvre en file://, où
 * Firefox refuse import. Chaque fichier ajoute ses fonctions à CFDI ; les
 * fichiers 00 à 40 n'utilisent pas le DOM et sont testés sous node.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI || (g.CFDI = {});

  /* Couleurs Okabe-Ito, lisibles par les daltoniens (celles des figures du paquet). */
  CFDI.COULEURS = ['#0072B2', '#D55E00', '#009E73', '#E69F00', '#CC79A7', '#56B4E9', '#555555', '#F0E442'];

  /** Vrai pour un nombre fini (null, NaN et ±inf exclus). */
  CFDI.fini = function (v) {
    return typeof v === 'number' && isFinite(v);
  };

  /* JSON n'a pas d'infini : le Python écrit ±1.797e308, relu ici comme ±Infinity. */
  CFDI.relireInfini = function (v) {
    if (v === null || v === undefined) return NaN;
    if (v >= 1e308) return Infinity;
    if (v <= -1e308) return -Infinity;
    return v;
  };

  function sansZeros(texte) {
    if (texte.indexOf('e') >= 0) {
      var p = texte.split('e');
      return sansZeros(p[0]) + 'e' + (p[1][0] === '+' ? p[1].slice(1) : p[1]);
    }
    if (texte.indexOf('.') < 0) return texte;
    return texte.replace(/0+$/, '').replace(/\.$/, '');
  }

  /** Un nombre lisible à n chiffres significatifs : « 0.3478 », « 1.2e-12 », « — ». */
  CFDI.fmt = function (v, n) {
    n = n || 4;
    if (v === null || v === undefined || (typeof v === 'number' && isNaN(v))) return '—';
    if (v === Infinity) return '+∞';
    if (v === -Infinity) return '−∞';
    if (v === 0) return '0';
    var a = Math.abs(v);
    if (a >= 1e-3 && a < 1e6) {
      var t = v.toPrecision(n);
      if (t.indexOf('e') < 0) return sansZeros(t);
    }
    return sansZeros(v.toExponential(Math.max(n - 1, 0)));
  };

  /** La valeur exacte, au plus court qui la relise (comme repr en Python). */
  CFDI.exact = function (v) {
    if (v === null || v === undefined || (typeof v === 'number' && isNaN(v))) return '—';
    return String(v);
  };

  CFDI.echapper = function (s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  /* Interpolation de couleurs entre des arrêts [t, r, g, b]. */
  function degrade(arrets, t) {
    t = Math.max(0, Math.min(1, t));
    for (var i = 1; i < arrets.length; i++) {
      if (t <= arrets[i][0] || i === arrets.length - 1) {
        var a = arrets[i - 1], b = arrets[i];
        var u = (t - a[0]) / (b[0] - a[0] || 1);
        var c = [1, 2, 3].map(function (k) { return Math.round(a[k] + u * (b[k] - a[k])); });
        return 'rgb(' + c.join(',') + ')';
      }
    }
    return 'rgb(0,0,0)';
  }

  /* Séquentielle, clair → sombre (viridis éclairci, pour garder le texte lisible). */
  var SEQ = [[0, 253, 231, 37], [0.25, 122, 209, 81], [0.5, 34, 168, 132], [0.75, 42, 120, 142], [1, 65, 68, 135]];
  /* Divergente bleu — blanc — rouge, centrée sur 0. */
  var DIV = [[0, 33, 102, 172], [0.25, 103, 169, 207], [0.5, 247, 247, 247], [0.75, 239, 138, 98], [1, 178, 24, 43]];

  CFDI.couleurSequentielle = function (t) { return degrade(SEQ, t); };
  CFDI.couleurDivergente = function (t) { return degrade(DIV, (t + 1) / 2); };

  /** Texte noir ou blanc selon la luminance du fond rgb(r,g,b). */
  CFDI.texteSur = function (rgb) {
    var m = /rgb\((\d+),(\d+),(\d+)\)/.exec(rgb);
    if (!m) return '#000';
    var l = 0.2126 * m[1] + 0.7152 * m[2] + 0.0722 * m[3];
    return l < 128 ? '#fff' : '#000';
  };

  /** Couleur de la courbe i sur n : Okabe-Ito jusqu'à 7 courbes, dégradé au-delà. */
  CFDI.couleurCourbe = function (i, n) {
    if (n <= 7) return CFDI.COULEURS[i];
    return degrade([[0, 68, 1, 84], [0.33, 49, 104, 142], [0.66, 53, 183, 121], [1, 220, 200, 30]], i / (n - 1));
  };

  /** HTML de libellé (<sub>, <sup>) → contenu SVG (<tspan>). */
  CFDI.htmlVersSvg = function (html) {
    return String(html)
      .replace(/<sub>/g, '<tspan baseline-shift="sub" font-size="75%">')
      .replace(/<sup>/g, '<tspan baseline-shift="super" font-size="75%">')
      .replace(/<\/su[bp]>/g, '</tspan>');
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
