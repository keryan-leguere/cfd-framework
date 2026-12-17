/*
 * 20_courbes.js — un graphique de courbes en SVG, construit comme une chaîne (sans DOM).
 *
 * spec = {
 *   largeur, hauteur, compact,
 *   x: { titre, min, max, inverse },  y: { titre, min, max },     titres en HTML de libellé (<sub>…)
 *   zones:   [{ x0, x1 | y0, y1, texte, classe }],                domaines, au-delà d'une butée…
 *   bandes:  [{ x, bas, haut, couleur, opacite }],
 *   hlignes: [{ v, texte }], vlignes: [{ v, texte, couleur }],
 *   obliques: [{ pente, texte }],                                 droites par l'origine (iso-finesse)
 *   series:  [{ nom, couleur, tirets, largeur, opacite, x, y, muette }]   muette : hors lecture au curseur
 *   points:  [{ x, y, couleur, forme, info }]
 *   epingles: [{ x, y, n, texte }]                               annotations de l'utilisateur, numérotées
 * }
 * Retourne { svg, ex, ey, cadre: {x0, x1, y0, y1} }.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper, nClip = 0;

  /** Au plus tant de points : la courbe porte un rond blanc à chacun, comme les figures (cfd-plot). */
  CFDI.POINTS_MARQUES = 15;

  function r(v) { return Math.round(v * 10) / 10; }

  /** Libellé HTML → contenu SVG par décalages dy : Firefox n'a pas baseline-shift. */
  CFDI.libelleSvg = function (html) {
    var o = '', dy = 0, pose = 0;
    String(html).split(/(<\/?su[bp]>)/).forEach(function (m) {
      if (m === '<sub>') dy += 0.28; else if (m === '<sup>') dy -= 0.38;
      else if (m === '</sub>') dy -= 0.28; else if (m === '</sup>') dy += 0.38;
      else if (m) {
        var d = dy - pose;
        o += '<tspan dy="' + r(d * 12) + '"' + (Math.abs(dy) > 1e-9 ? ' font-size="75%"' : '') + '>' + m + '</tspan>';
        pose = dy;
      }
    });
    return o;
  };

  /** Étendue y des séries dont l'abscisse tombe dans [a, b]. */
  CFDI.etendueVisible = function (spec, a, b) {
    var ys = [], lo = Math.min(a, b) - 1e-12, hi = Math.max(a, b) + 1e-12;
    (spec.series || []).forEach(function (s) {
      s.x.forEach(function (x, i) { if (x !== null && x >= lo && x <= hi) ys.push(s.y[i]); });
    });
    (spec.bandes || []).forEach(function (s) {
      s.x.forEach(function (x, i) { if (x >= lo && x <= hi) ys.push(s.bas[i], s.haut[i]); });
    });
    (spec.points || []).forEach(function (p) { if (p.x >= lo && p.x <= hi) ys.push(p.y); });
    return CFDI.etendue(ys, 0.05);
  };

  CFDI.graphique = function (spec) {
    var L = spec.largeur || 800, H = spec.hauteur || 440, petit = !!spec.compact;
    var x0 = petit ? 58 : 76, x1 = L - 16, y1 = petit ? 10 : 14, y0 = H - (petit ? 38 : 50);
    var xs = [];
    (spec.series || []).forEach(function (s) { xs = xs.concat(s.x); });
    (spec.points || []).forEach(function (p) { xs.push(p.x); });
    var dx = CFDI.etendue(xs, 0);
    if (CFDI.fini(spec.x.min)) dx[0] = spec.x.min;
    if (CFDI.fini(spec.x.max)) dx[1] = spec.x.max;
    var dy = CFDI.etendueVisible(spec, dx[0], dx[1]);
    var force = spec.y && CFDI.fini(spec.y.min) && CFDI.fini(spec.y.max);
    if (force) dy = [spec.y.min, spec.y.max];
    else dy = CFDI.etendueRonde(dy[0], dy[1], petit ? 4 : 6);
    var ex = spec.x.inverse ? CFDI.echelle(dx[1], dx[0], x0, x1) : CFDI.echelle(dx[0], dx[1], x0, x1);
    var ey = CFDI.echelle(dy[0], dy[1], y0, y1);
    var id = 'decoupe' + (++nClip), o = [];
    o.push('<svg xmlns="http://www.w3.org/2000/svg" class="graphique" width="' + L + '" height="' + H + '" viewBox="0 0 ' + L + ' ' + H + '">');
    o.push('<defs><clipPath id="' + id + '"><rect x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/></clipPath></defs>');
    var borne = function (v, a, b) { return Math.max(Math.min(a, b), Math.min(Math.max(a, b), v)); };

    (spec.zones || []).forEach(function (z) {
      var a = x0, b = x1, c = y1, d = y0;
      if (z.x0 !== undefined) { a = borne(ex(z.x0), x0, x1); b = borne(ex(z.x1), x0, x1); }
      if (z.y0 !== undefined) { c = borne(ey(z.y1), y1, y0); d = borne(ey(z.y0), y1, y0); }
      if (a > b) { var t = a; a = b; b = t; }
      if (b - a < 0.5 || d - c < 0.5) return;
      o.push('<rect class="zone ' + E(z.classe || '') + '" x="' + r(a) + '" y="' + r(c) + '" width="' + r(b - a) + '" height="' + r(d - c) + '"/>');
      if (z.texte && !petit && b - a > 6.2 * z.texte.length) {
        o.push('<text class="zone-texte" x="' + r((a + b) / 2) + '" y="' + r(c + 13) + '" text-anchor="middle">' + E(z.texte) + '</text>');
      }
    });

    CFDI.graduations(dx[0], dx[1], Math.max(3, Math.round((x1 - x0) / (petit ? 70 : 95)))).forEach(function (v) {
      var p = r(ex(v));
      o.push('<line class="grille" x1="' + p + '" y1="' + y1 + '" x2="' + p + '" y2="' + y0 + '"/><text class="graduation" x="' + p +
             '" y="' + (y0 + 15) + '" text-anchor="middle">' + CFDI.nb(v, 6) + '</text>');
    });
    CFDI.graduations(dy[0], dy[1], petit ? 4 : 6).forEach(function (v) {
      var p = r(ey(v));
      o.push('<line class="grille" x1="' + x0 + '" y1="' + p + '" x2="' + x1 + '" y2="' + p + '"/><text class="graduation" x="' + (x0 - 6) +
             '" y="' + r(p + 4) + '" text-anchor="end">' + CFDI.nb(v, 6) + '</text>');
    });

    var ronds = [], dansCadre = function (a, b) { return a >= x0 - 0.5 && a <= x1 + 0.5 && b >= y1 - 0.5 && b <= y0 + 0.5; };
    var t = ['<g clip-path="url(#' + id + ')">'];
    if (dy[0] < 0 && dy[1] > 0) t.push('<line class="zero" x1="' + x0 + '" y1="' + r(ey(0)) + '" x2="' + x1 + '" y2="' + r(ey(0)) + '"/>');
    (spec.obliques || []).forEach(function (f) {
      t.push('<line class="repere" x1="' + r(ex(0)) + '" y1="' + r(ey(0)) + '" x2="' + r(ex(dx[1])) + '" y2="' + r(ey(f.pente * dx[1])) + '"/>');
      var bord = Math.min(dx[1], dy[1] / f.pente);
      t.push('<text class="repere-texte" x="' + r(ex(bord * 0.94) - 4) + '" y="' + r(ey(f.pente * bord * 0.94)) + '" text-anchor="end">' + E(f.texte) + '</text>');
    });
    (spec.bandes || []).forEach(function (b) {
      var haut = [], bas = [];
      b.x.forEach(function (x, i) {
        if (!CFDI.fini(b.bas[i]) || !CFDI.fini(b.haut[i])) return;
        haut.push(r(ex(x)) + ',' + r(ey(b.haut[i]))); bas.unshift(r(ex(x)) + ',' + r(ey(b.bas[i])));
      });
      if (haut.length > 1) t.push('<polygon points="' + haut.concat(bas).join(' ') + '" fill="' + E(b.couleur) + '" fill-opacity="' + (b.opacite || 0.15) + '"/>');
    });
    (spec.series || []).forEach(function (s) {
      var d = '', leve = true;
      for (var i = 0; i < s.x.length; i++) {
        if (!CFDI.fini(s.x[i]) || !CFDI.fini(s.y[i])) { leve = true; continue; }
        d += (leve ? 'M' : 'L') + r(ex(s.x[i])) + ' ' + r(ey(s.y[i]));
        leve = false;
      }
      if (d) t.push('<path class="courbe" d="' + d + '" stroke="' + E(s.couleur) + '" stroke-width="' + (s.largeur || (petit ? 1.6 : 2)) + '"' +
                    (s.tirets ? ' stroke-dasharray="' + E(s.tirets) + '"' : '') + (s.opacite ? ' stroke-opacity="' + s.opacite + '"' : '') + '/>');
      var finis = s.x.map(function (x, i) { return i; }).filter(function (i) { return CFDI.fini(s.x[i]) && CFDI.fini(s.y[i]); });
      if (!s.muette && finis.length <= CFDI.POINTS_MARQUES) {
        finis.forEach(function (i) {
          // hors du groupe découpé : un rond posé sur le cadre reste entier
          if (dansCadre(ex(s.x[i]), ey(s.y[i]))) ronds.push('<circle class="marqueur" cx="' + r(ex(s.x[i])) + '" cy="' + r(ey(s.y[i])) + '" r="' + (petit ? 2.2 : 3.2) + '" stroke="' + E(s.couleur) + '"' +
                 (s.opacite ? ' stroke-opacity="' + s.opacite + '"' : '') + '/>');
        });
      }
    });
    (spec.hlignes || []).forEach(function (h) {
      if (h.v < dy[0] || h.v > dy[1]) return;
      t.push('<line class="repere" x1="' + x0 + '" y1="' + r(ey(h.v)) + '" x2="' + x1 + '" y2="' + r(ey(h.v)) + '"/>');
      if (h.texte && !petit) t.push('<text class="repere-texte" x="' + (x1 - 5) + '" y="' + r(ey(h.v) - 4) + '" text-anchor="end">' + E(h.texte) + '</text>');
    });
    (spec.vlignes || []).forEach(function (v) {
      t.push('<line class="repere" x1="' + r(ex(v.v)) + '" y1="' + y1 + '" x2="' + r(ex(v.v)) + '" y2="' + y0 + '"' + (v.couleur ? ' style="stroke:' + E(v.couleur) + '"' : '') + '/>');
      /* près du bord droit, le texte passe à gauche du trait : il sortirait du cadre */
      var aDroite = ex(v.v) > x1 - 7 * String(v.texte || '').length - 8;
      if (v.texte && !petit) t.push('<text class="repere-texte" x="' + r(ex(v.v) + (aDroite ? -4 : 4)) + '" y="' + (y0 - 6) + '"' + (aDroite ? ' text-anchor="end"' : '') + '>' + E(v.texte) + '</text>');
    });
    (spec.points || []).forEach(function (p) {
      if (!CFDI.fini(p.x) || !CFDI.fini(p.y)) return;
      var a = r(ex(p.x)), b = r(ey(p.y)), st = ' fill="' + E(p.couleur) + '" stroke="#fff" stroke-width="0.8"';
      t.push(p.forme === 'triangle' ? '<path d="M' + a + ' ' + (b - 5) + 'l4.6 8h-9.2Z"' + st + '/>' : '<circle cx="' + a + '" cy="' + b + '" r="4"' + st + '/>');
    });
    t.push('</g>');
    o.push(t.join(''));
    o.push('<rect class="cadre" x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/>' + ronds.join(''));
    o.push(CFDI.dessinEpingles(spec.epingles, ex, ey, { x0: x0, x1: x1, y0: y0, y1: y1 }));
    o.push('<text class="titre-axe" x="' + r((x0 + x1) / 2) + '" y="' + (H - (petit ? 6 : 10)) + '" text-anchor="middle">' + CFDI.libelleSvg(spec.x.titre || '') + '</text>');
    o.push('<text class="titre-axe" transform="translate(' + (petit ? 12 : 16) + ' ' + r((y0 + y1) / 2) + ') rotate(-90)" text-anchor="middle">' +
           CFDI.libelleSvg((spec.y && spec.y.titre) || '') + '</text>');
    o.push('<g class="lecture"></g><rect class="cible" x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/></svg>');
    return { svg: o.join(''), ex: ex, ey: ey, dx: dx, dy: dy, cadre: { x0: x0, x1: x1, y0: y0, y1: y1 } };
  };

  /** Les épingles d'un graphique (courbes ou carte) : une pastille numérotée, son texte au survol. */
  CFDI.dessinEpingles = function (epingles, ex, ey, cadre) {
    var o = [];
    (epingles || []).forEach(function (p) {
      if (!CFDI.fini(p.x) || !CFDI.fini(p.y)) return;
      var a = ex(p.x), b = ey(p.y);
      if (a < cadre.x0 - 1 || a > cadre.x1 + 1 || b < cadre.y1 - 1 || b > cadre.y0 + 1) return;
      o.push('<g class="epingle" data-epingle="' + E(p.id || '') + '"><title>' + E(p.n + '. ' + (p.texte || '')) + '</title>' +
             '<line x1="' + r(a) + '" y1="' + r(b) + '" x2="' + r(a + 9) + '" y2="' + r(b - 13) + '"/>' +
             '<circle cx="' + r(a) + '" cy="' + r(b) + '" r="2.4"/>' +
             '<circle class="pastille" cx="' + r(a + 12) + '" cy="' + r(b - 16) + '" r="8.5"/>' +
             '<text x="' + r(a + 12) + '" y="' + r(b - 12.4) + '" text-anchor="middle">' + p.n + '</text></g>');
    });
    return o.join('');
  };

  /** Ce que valent les courbes à l'abscisse échantillonnée la plus proche de x : { x, lignes: [{ serie, y }] }. */
  CFDI.lectureEnX = function (series, x) {
    var utiles = series.filter(function (s) { return !s.muette; }), mieux = null;
    utiles.forEach(function (s) {
      s.x.forEach(function (v, i) {
        if (CFDI.fini(v) && CFDI.fini(s.y[i]) && (mieux === null || Math.abs(v - x) < Math.abs(mieux - x))) mieux = v;
      });
    });
    if (mieux === null) return null;
    return { x: mieux, lignes: utiles.map(function (s) { return { serie: s, y: CFDI.lire(s.x, s.y, mieux) }; }) };
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
