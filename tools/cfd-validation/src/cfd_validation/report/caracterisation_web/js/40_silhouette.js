/*
 * 40_silhouette.js — l'engin de profil, nez à gauche, avec ses CDG, ses foyers et ses centres de poussée.
 *
 * x en mètres depuis le nez, vers l'avant (négatif le long du corps) : dessiné vers la gauche.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper;
  function r(v) { return Math.round(v * 10) / 10; }

  CFDI.symbole = {
    cdg: function (x, y, R) {
      var o = '<circle cx="' + r(x) + '" cy="' + r(y) + '" r="' + R + '" fill="#fff" stroke="#111"/>';
      return o + '<path d="M' + r(x) + ' ' + r(y) + 'v' + (-R) + 'a' + R + ' ' + R + ' 0 0 1 ' + R + ' ' + R + 'ZM' + r(x) + ' ' + r(y) + 'v' + R +
             'a' + R + ' ' + R + ' 0 0 1 ' + (-R) + ' ' + (-R) + 'Z" fill="#111"/>';
    },
    foyer: function (x, y, R, c) {
      return '<circle cx="' + r(x) + '" cy="' + r(y) + '" r="' + R + '" fill="#fff" stroke="' + E(c) + '" stroke-width="1.6"/><path d="M' +
             r(x - R) + ' ' + r(y) + 'h' + 2 * R + 'M' + r(x) + ' ' + r(y - R) + 'v' + 2 * R + '" stroke="' + E(c) + '" stroke-width="1.3"/>';
    },
    poussee: function (x, y, R, c) {
      return '<path d="M' + r(x) + ' ' + r(y - R) + 'L' + r(x + R) + ' ' + r(y) + 'L' + r(x) + ' ' + r(y + R) + 'L' + r(x - R) + ' ' + r(y) +
             'Z" fill="#fff" stroke="' + E(c) + '" stroke-width="1.8"/>';
    }
  };

  /** Positions d'étiquettes écartées d'au moins `pas`, au plus près de leurs symboles, dans [a, b]. */
  CFDI.etaler = function (xs, pas, a, b) {
    var ordre = xs.map(function (x, i) { return i; }).sort(function (i, j) { return xs[i] - xs[j]; }), p = [];
    ordre.forEach(function (i, k) { p.push(Math.max(xs[i], k ? p[k - 1] + pas : a)); });
    var trop = p.length ? (p[p.length - 1] + p[0]) / 2 - xs.reduce(function (s, v) { return s + v; }, 0) / xs.length : 0;
    p = p.map(function (v) { return v - trop; });
    if (p.length && p[p.length - 1] > b) { var d = p[p.length - 1] - b; p = p.map(function (v) { return v - d; }); }
    if (p.length && p[0] < a) { var e = a - p[0]; p = p.map(function (v) { return v + e; }); }
    var o = [];
    ordre.forEach(function (i, k) { o[i] = p[k]; });
    return o;
  };

  /** S = { image, x0, x1, z0, z1 } (m) ; marques = [{ x, genre: cdg|foyer|poussee, texte, couleur }]. */
  CFDI.silhouette = function (S, marques, largeur) {
    var L = largeur || 900, xs = marques.map(function (m) { return m.x; });
    var xmax = S ? S.x1 : Math.max.apply(null, xs) + 0.2, xmin = S ? S.x0 : Math.min.apply(null, xs) - 0.2;
    var m = 24, e = (L - 2 * m) / (xmax - xmin), haut = S ? Math.max(S.z1, -S.z0) * e : 20, H = 2 * haut + 92, yc = H / 2;
    var ex = function (x) { return m + (xmax - x) * e; }, o = [];
    o.push('<svg xmlns="http://www.w3.org/2000/svg" class="graphique silhouette" width="' + L + '" height="' + r(H) + '" viewBox="0 0 ' + L + ' ' + r(H) + '">');
    if (S) o.push('<image href="' + S.image + '" x="' + r(ex(S.x1)) + '" y="' + r(yc - S.z1 * e) + '" width="' + r((S.x1 - S.x0) * e) + '" height="' + r((S.z1 - S.z0) * e) + '" preserveAspectRatio="none"/>');
    o.push('<line class="axe-corps" x1="' + r(ex(xmax)) + '" y1="' + r(yc) + '" x2="' + r(ex(xmin)) + '" y2="' + r(yc) + '"/>');
    if (S) o.push('<text class="graduation" x="4" y="' + r(yc + haut + 14) + '">nez, x = 0</text><text class="graduation" x="' + (L - 4) + '" y="' + r(yc + haut + 14) +
                  '" text-anchor="end">culot, x = ' + CFDI.nb(S.x0, 4) + ' m</text>');
    [true, false].forEach(function (dessus) {
      var lot = marques.filter(function (k) { return (k.genre === 'cdg') === dessus && CFDI.fini(k.x); });
      var larg = lot.reduce(function (s, k) { return Math.max(s, 6.4 * k.texte.length + 14); }, 0);
      var p = CFDI.etaler(lot.map(function (k) { return ex(k.x); }), larg, larg / 2, L - larg / 2);
      lot.forEach(function (k, i) {
        var y = dessus ? yc - haut - 22 : yc + haut + 34, c = k.couleur || '#111';
        o.push('<path d="M' + r(ex(k.x)) + ' ' + r(yc) + 'L' + r(p[i]) + ' ' + r(dessus ? y + 5 : y - 12) + '" stroke="' + E(c) + '" stroke-width="1" fill="none"/>');
        o.push('<text class="etiquette" x="' + r(p[i]) + '" y="' + r(y) + '" text-anchor="middle">' + E(k.texte) + '</text>');
      });
    });
    marques.forEach(function (k) { if (CFDI.fini(k.x)) o.push(CFDI.symbole[k.genre](ex(k.x), yc, 8, k.couleur || '#111')); });
    o.push('</svg>');
    return o.join('');
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
