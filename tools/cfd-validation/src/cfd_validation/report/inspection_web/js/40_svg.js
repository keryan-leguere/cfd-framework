/*
 * 40_svg.js — un graphique de courbes en SVG, construit comme une chaîne (sans DOM).
 *
 * spec = {
 *   largeur, hauteur,
 *   x: { titre, min, max },            titre en HTML de libellé (<sub>…)
 *   y: { titre, min?, max? },          min/max : forcés, sinon tirés des données
 *   zones:  [{ x0, x1, texte, classe }],            bandes verticales (hors bornes, miroir…)
 *   bandes: [{ x: [], bas: [], haut: [], couleur, opacite }],
 *   series: [{ couleur, nom, estompee, morceaux: [{ x: [], y: [], tirets }],
 *              points: [{ x, y, forme, info }] }],  forme : plein | creux | echec | singulier
 *   verticales: [{ x, texte, classe }]
 * }
 * Retourne { svg, ex, ey, cibles } : les échelles, et les points survolables
 * en pixels (cibles), que l'interface relie à l'infobulle.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;
  var E = function (s) { return CFDI.echapper(s); };
  var MARGE = { g: 74, d: 18, h: 22, b: 52 };
  var nClip = 0;

  function r(v) { return Math.round(v * 10) / 10; }

  function chemin(xs, ys, ex, ey) {
    var d = '', leve = true;
    for (var i = 0; i < xs.length; i++) {
      if (!CFDI.fini(ys[i]) || !CFDI.fini(xs[i])) { leve = true; continue; }
      d += (leve ? 'M' : 'L') + r(ex(xs[i])) + ' ' + r(ey(ys[i]));
      leve = false;
    }
    return d;
  }

  function borner(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  CFDI.svgCourbes = function (spec) {
    var L = spec.largeur || 800, H = spec.hauteur || 420;
    var x0 = MARGE.g, x1 = L - MARGE.d, y0 = H - MARGE.b, y1 = MARGE.h;

    /* domaine y : données finies, bandes finies */
    var ys = [];
    (spec.series || []).forEach(function (s) {
      (s.morceaux || []).forEach(function (m) { ys = ys.concat(m.y); });
      (s.points || []).forEach(function (p) { ys.push(p.y); });
    });
    (spec.bandes || []).forEach(function (b) { ys = ys.concat(b.bas, b.haut); });
    var dy = CFDI.etendue(ys, 0.04);
    if (spec.y && CFDI.fini(spec.y.min)) dy[0] = spec.y.min;
    if (spec.y && CFDI.fini(spec.y.max)) dy[1] = spec.y.max;
    dy = CFDI.etendueRonde(dy[0], dy[1], 6);
    var dx = [spec.x.min, spec.x.max];
    if (!(dx[1] > dx[0])) dx = [dx[0] - 1, dx[0] + 1];

    var ex = CFDI.echelle(dx[0], dx[1], x0, x1);
    var ey = CFDI.echelle(dy[0], dy[1], y0, y1);
    var id = 'clip' + (++nClip);
    var o = [];
    o.push('<svg xmlns="http://www.w3.org/2000/svg" class="graphique" width="' + L + '" height="' + H +
           '" viewBox="0 0 ' + L + ' ' + H + '">');
    o.push('<defs><clipPath id="' + id + '"><rect x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) +
           '" height="' + (y0 - y1) + '"/></clipPath></defs>');

    /* zones */
    (spec.zones || []).forEach(function (z) {
      var a = borner(ex(Math.min(z.x0, z.x1)), x0, x1), b = borner(ex(Math.max(z.x0, z.x1)), x0, x1);
      if (b - a < 0.5) return;
      o.push('<rect class="zone ' + E(z.classe || '') + '" x="' + r(a) + '" y="' + y1 + '" width="' + r(b - a) +
             '" height="' + (y0 - y1) + '"/>');
      if (z.texte) o.push('<text class="zone-texte" x="' + r((a + b) / 2) + '" y="' + (y1 + 13) +
                          '" text-anchor="middle">' + E(z.texte) + '</text>');
    });

    /* grille et graduations */
    var gx = CFDI.graduations(dx[0], dx[1], Math.max(3, Math.round((x1 - x0) / 90)));
    var gy = CFDI.graduations(dy[0], dy[1], 6);
    gx.forEach(function (v) {
      var p = r(ex(v));
      o.push('<line class="grille" x1="' + p + '" y1="' + y1 + '" x2="' + p + '" y2="' + y0 + '"/>');
      o.push('<text class="graduation" x="' + p + '" y="' + (y0 + 16) + '" text-anchor="middle">' + E(CFDI.fmt(v, 6)) + '</text>');
    });
    gy.forEach(function (v) {
      var p = r(ey(v));
      o.push('<line class="grille" x1="' + x0 + '" y1="' + p + '" x2="' + x1 + '" y2="' + p + '"/>');
      o.push('<text class="graduation" x="' + (x0 - 6) + '" y="' + (p + 4) + '" text-anchor="end">' + E(CFDI.fmt(v, 6)) + '</text>');
    });
    if (dy[0] < 0 && dy[1] > 0) {
      o.push('<line class="zero" x1="' + x0 + '" y1="' + r(ey(0)) + '" x2="' + x1 + '" y2="' + r(ey(0)) + '"/>');
    }
    o.push('<rect class="cadre" x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/>');

    var trace = ['<g clip-path="url(#' + id + ')">'];
    /* bandes : un polygone haut → bas ; ±∞ ramené au bord du cadre */
    (spec.bandes || []).forEach(function (b) {
      var haut = [], bas = [];
      for (var i = 0; i < b.x.length; i++) {
        if (!CFDI.fini(b.x[i]) || isNaN(b.bas[i]) || isNaN(b.haut[i])) continue;
        var ph = b.haut[i] === Infinity ? y1 - 2 : ey(b.haut[i]);
        var pb = b.bas[i] === -Infinity ? y0 + 2 : ey(b.bas[i]);
        haut.push(r(ex(b.x[i])) + ',' + r(ph));
        bas.unshift(r(ex(b.x[i])) + ',' + r(pb));
      }
      if (haut.length > 1) {
        trace.push('<polygon class="bande" points="' + haut.concat(bas).join(' ') + '" fill="' + E(b.couleur) +
                   '" fill-opacity="' + (b.opacite || 0.15) + '"/>');
      }
    });
    (spec.verticales || []).forEach(function (v) {
      var p = r(ex(v.x));
      trace.push('<line class="verticale ' + E(v.classe || '') + '" x1="' + p + '" y1="' + y1 + '" x2="' + p + '" y2="' + y0 + '"/>');
      if (v.texte) trace.push('<text class="verticale-texte" x="' + (p + 3) + '" y="' + (y0 - 6) + '">' + E(v.texte) + '</text>');
    });
    (spec.series || []).forEach(function (s) {
      (s.morceaux || []).forEach(function (m) {
        var d = chemin(m.x, m.y, ex, ey);
        if (d) trace.push('<path class="courbe' + (m.tirets ? ' tirets' : '') + (s.estompee ? ' estompee' : '') +
                          '" d="' + d + '" stroke="' + E(s.couleur) + '"/>');
      });
    });
    trace.push('</g>');
    o.push(trace.join(''));

    /* points, par-dessus le cadre ; cibles de survol */
    var cibles = [];
    (spec.series || []).forEach(function (s, is) {
      (s.points || []).forEach(function (p) {
        if (!CFDI.fini(p.x) || !CFDI.fini(p.y)) return;
        var px = r(ex(p.x)), py = r(ey(p.y));
        if (px < x0 - 1 || px > x1 + 1 || py < y1 - 1 || py > y0 + 1) return;
        var c = E(s.couleur);
        if (p.forme === 'creux') {
          o.push('<circle class="point-creux" cx="' + px + '" cy="' + py + '" r="3.2" style="stroke:' + c + '"/>');
        } else if (p.forme === 'echec') {
          o.push('<circle class="point-echec" cx="' + px + '" cy="' + py + '" r="7"/>');
        } else if (p.forme === 'singulier') {
          o.push('<path class="point-singulier" d="M' + px + ' ' + (py - 8) + 'L' + (px + 8) + ' ' + py + 'L' + px +
                 ' ' + (py + 8) + 'L' + (px - 8) + ' ' + py + 'Z"/>');
        } else {
          o.push('<circle class="point" cx="' + px + '" cy="' + py + '" r="3.4" fill="' + c + '"/>');
        }
        if (p.info) cibles.push({ px: px, py: py, serie: is, x: p.x, y: p.y, info: p.info, couleur: s.couleur });
      });
    });

    /* titres d'axes */
    o.push('<text class="titre-axe" x="' + r((x0 + x1) / 2) + '" y="' + (H - 10) + '" text-anchor="middle">' +
           CFDI.htmlVersSvg(spec.x.titre || '') + '</text>');
    o.push('<text class="titre-axe" transform="translate(16 ' + r((y0 + y1) / 2) + ') rotate(-90)" text-anchor="middle">' +
           CFDI.htmlVersSvg((spec.y && spec.y.titre) || '') + '</text>');
    o.push('<circle id="survol-' + id + '" class="survol" r="6" cx="-20" cy="-20"/>');
    o.push('</svg>');
    return { svg: o.join(''), ex: ex, ey: ey, cibles: cibles, idSurvol: 'survol-' + id };
  };

  /** La cible la plus proche de (px, py), à moins de rayon pixels ; null sinon. */
  CFDI.plusProche = function (cibles, px, py, rayon) {
    var best = null, d2min = (rayon || 30) * (rayon || 30);
    cibles.forEach(function (c) {
      var d2 = (c.px - px) * (c.px - px) + (c.py - py) * (c.py - py);
      if (d2 < d2min) { d2min = d2; best = c; }
    });
    return best;
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
