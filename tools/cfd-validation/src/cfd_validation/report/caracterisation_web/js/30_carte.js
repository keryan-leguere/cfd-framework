/*
 * 30_carte.js — cartes z(x, y) en SVG, sans DOM : bandes de couleur, iso-lignes, zones sans valeur.
 *
 * Chaque maille complète est coupée en quatre triangles par son centre ; bandes et iso-lignes
 * sortent des mêmes triangles, donc coïncident exactement. Une maille dont un coin manque reste
 * vide : rien n'est extrapolé, et la zone hachurée dit pourquoi.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper, nId = 0;
  function r(v) { return Math.round(v * 10) / 10; }

  /* Séquentielle à une teinte, clair → sombre. */
  var BLEUS = [[0, 239, 246, 253], [0.25, 189, 215, 238], [0.5, 117, 172, 214], [0.75, 47, 117, 177], [1, 12, 55, 105]];
  CFDI.couleurChamp = function (t) {
    t = Math.max(0, Math.min(1, t));
    for (var i = 1; i < BLEUS.length; i++) if (t <= BLEUS[i][0]) break;
    var a = BLEUS[i - 1], b = BLEUS[i], u = (t - a[0]) / (b[0] - a[0]);
    return 'rgb(' + [1, 2, 3].map(function (k) { return Math.round(a[k] + u * (b[k] - a[k])); }).join(',') + ')';
  };

  /** Niveaux ronds couvrant les valeurs ; symétriques autour de 0 si `signe`. */
  CFDI.niveaux = function (valeurs, signe, n) {
    var e = CFDI.etendue(valeurs, 0);
    if (signe) { var m = Math.max(Math.abs(e[0]), Math.abs(e[1])); e = [-m, m]; }
    var pas = CFDI.pasRond(e[0], e[1], n || 10), a = Math.floor(e[0] / pas + 1e-9), b = Math.ceil(e[1] / pas - 1e-9), v = [];
    for (var i = a; i <= b; i++) v.push(Number((i * pas).toPrecision(12)));
    return v;
  };

  function triangles(G, f) {
    for (var j = 0; j + 1 < G.y.length; j++) {
      for (var i = 0; i + 1 < G.x.length; i++) {
        var c = [[G.x[i], G.y[j], G.z[j][i]], [G.x[i + 1], G.y[j], G.z[j][i + 1]],
                 [G.x[i + 1], G.y[j + 1], G.z[j + 1][i + 1]], [G.x[i], G.y[j + 1], G.z[j + 1][i]]];
        if (!c.every(function (p) { return CFDI.fini(p[2]); })) continue;
        var m = [(c[0][0] + c[1][0]) / 2, (c[0][1] + c[3][1]) / 2, (c[0][2] + c[1][2] + c[2][2] + c[3][2]) / 4];
        for (var k = 0; k < 4; k++) f([c[k], c[(k + 1) % 4], m]);
      }
    }
  }

  function couper(poly, niveau, dessus) {
    var o = [];
    poly.forEach(function (p, i) {
      var q = poly[(i + 1) % poly.length], dp = dessus ? p[2] >= niveau : p[2] <= niveau, dq = dessus ? q[2] >= niveau : q[2] <= niveau;
      if (dp) o.push(p);
      if (dp !== dq) { var t = (niveau - p[2]) / (q[2] - p[2]); o.push([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), niveau]); }
    });
    return o;
  }

  /** Un tableau de polygones par bande [niveaux[k], niveaux[k+1]]. */
  CFDI.isobandes = function (G, niveaux) {
    var b = niveaux.slice(1).map(function () { return []; });
    triangles(G, function (t) {
      var lo = Math.min(t[0][2], t[1][2], t[2][2]), hi = Math.max(t[0][2], t[1][2], t[2][2]);
      for (var k = 0; k + 1 < niveaux.length; k++) {
        if (hi < niveaux[k] || lo > niveaux[k + 1] || (lo === niveaux[k + 1] && hi > lo)) continue;
        if (lo === hi && lo === niveaux[k] && k > 0) continue;
        var p = lo >= niveaux[k] && hi <= niveaux[k + 1] ? t : couper(couper(t, niveaux[k], true), niveaux[k + 1], false);
        if (p.length > 2) b[k].push(p);
      }
    });
    return b;
  };

  /** Iso-lignes d'un niveau : segments des triangles mis bout à bout en lignes brisées. */
  CFDI.isolignes = function (G, niveau) {
    var seg = [];
    triangles(G, function (t) {
      var p = [];
      for (var k = 0; k < 3; k++) {
        var a = t[k], b = t[(k + 1) % 3], da = a[2] >= niveau, db = b[2] >= niveau;
        if (da !== db) { var u = (niveau - a[2]) / (b[2] - a[2]); p.push([a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])]); }
      }
      if (p.length === 2) seg.push(p);
    });
    var ech = [(G.x[G.x.length - 1] - G.x[0]) || 1, (G.y[G.y.length - 1] - G.y[0]) || 1];
    function cle(p) { return Math.round(p[0] / ech[0] * 1e7) + ':' + Math.round(p[1] / ech[1] * 1e7); }
    var bouts = {}, pris = [];
    seg.forEach(function (s, i) { s.forEach(function (p) { var c = cle(p); (bouts[c] = bouts[c] || []).push(i); }); });
    function suivre(ligne, finale) {
      for (;;) {
        var p = finale ? ligne[ligne.length - 1] : ligne[0], c = cle(p);
        var i = (bouts[c] || []).filter(function (k) { return !pris[k]; })[0];
        if (i === undefined) return;
        pris[i] = true;
        var q = cle(seg[i][0]) === c ? seg[i][1] : seg[i][0];
        if (finale) ligne.push(q); else ligne.unshift(q);
      }
    }
    var lignes = [];
    seg.forEach(function (s, i) {
      if (pris[i]) return;
      pris[i] = true;
      var l = [s[0], s[1]];
      suivre(l, true); suivre(l, false);
      lignes.push(l);
    });
    return lignes;
  };

  /**
   * spec = { largeur, hauteur, G, niveaux, signe, palette, x: {titre}, y: {titre}, isos: [{ v, texte }],
   *          champs: [{ G, niveaux, textes, classe }],   iso-lignes d'un AUTRE champ sur les mêmes axes (iso-q∞)
   *          curseur: { x, y }, zones: [{ x0, x1, texte }], hors: 'texte', epingles: [{ x, y, n, texte }] }
   */
  CFDI.carte = function (spec) {
    var L = spec.largeur || 520, H = spec.hauteur || 420, G = spec.G, N = spec.niveaux;
    var x0 = 66, x1 = L - 12, y1 = 10, y0 = H - 46, id = 'carte' + (++nId);
    var ex = CFDI.echelle(G.x[0], G.x[G.x.length - 1], x0, x1), ey = CFDI.echelle(G.y[0], G.y[G.y.length - 1], y0, y1), o = [];
    o.push('<svg xmlns="http://www.w3.org/2000/svg" class="graphique carte" width="' + L + '" height="' + H + '" viewBox="0 0 ' + L + ' ' + H + '"><defs>' +
           '<clipPath id="' + id + '"><rect x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/></clipPath>' +
           '<pattern id="' + id + 'h" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="7" fill="#f1f2f5"/><line x1="0" y1="0" x2="0" y2="7" stroke="#aab0bd" stroke-width="1.2"/><line x1="0" y1="0" x2="7" y2="0" stroke="#aab0bd" stroke-width="1.2"/></pattern>' +
           '<pattern id="' + id + 'p" width="7" height="7" patternUnits="userSpaceOnUse"><rect width="7" height="7" fill="#f7f8fa"/><circle cx="3.5" cy="3.5" r="0.9" fill="#aab0bd"/></pattern></defs>');
    o.push('<g clip-path="url(#' + id + ')"><rect x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '" fill="url(#' + id + 'p)"/>');
    /* non équilibrable : toute maille non peinte dont un nœud est « NON », pas de liseré inexpliqué */
    for (var j = 0; j + 1 < G.y.length; j++) {
      for (var i = 0; i + 1 < G.x.length; i++) {
        var coins = [[j, i], [j, i + 1], [j + 1, i + 1], [j + 1, i]];
        if (!coins.some(function (c) { return G.etat[c[0]][c[1]] === 'NON'; })) continue;
        o.push('<rect x="' + r(ex(G.x[i])) + '" y="' + r(ey(G.y[j + 1])) + '" width="' + r(ex(G.x[i + 1]) - ex(G.x[i]) + 0.1) + '" height="' +
               r(ey(G.y[j]) - ey(G.y[j + 1]) + 0.1) + '" fill="url(#' + id + 'h)"/>');
      }
    }
    var n = N.length - 1;
    CFDI.isobandes(G, N).forEach(function (polys, k) {
      if (!polys.length) return;
      var d = polys.map(function (p) { return 'M' + p.map(function (q) { return r(ex(q[0])) + ' ' + r(ey(q[1])); }).join('L') + 'Z'; }).join('');
      var c = CFDI.couleurBandePalette(spec.palette, N, k, spec.signe);
      o.push('<path d="' + d + '" fill="' + c + '" stroke="' + c + '" stroke-width="0.7"/>');
    });
    var poses = [];
    function tracer(niveau, classe, texte, grille) {
      CFDI.isolignes(grille || G, niveau).forEach(function (l) {
        var p = l.map(function (q) { return [r(ex(q[0])), r(ey(q[1]))]; }), s = 0;
        o.push('<path class="' + classe + '" d="M' + p.map(function (q) { return q.join(' '); }).join('L') + '"/>');
        for (var i = 1; i < p.length; i++) s += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
        if (s < 55) return;
        var ordre = [0.5, 0.35, 0.65, 0.2, 0.8].map(function (f) { return p[Math.floor(f * (p.length - 1))]; });
        var lib = ordre.filter(function (q) {
          return q[0] > x0 + 18 && q[0] < x1 - 18 && q[1] > y1 + 10 && q[1] < y0 - 8 &&
                 poses.every(function (a) { return Math.abs(a[0] - q[0]) > 34 || Math.abs(a[1] - q[1]) > 14; });
        })[0];
        if (!lib) return;
        poses.push(lib);
        o.push('<text class="iso-texte ' + classe + '-texte" x="' + lib[0] + '" y="' + (lib[1] + 4) + '" text-anchor="middle">' + E(texte) + '</text>');
      });
    }
    (spec.isos || []).forEach(function (i) { tracer(i.v, 'iso-remarquable', i.texte || CFDI.nb(i.v)); });
    N.slice(1, n).forEach(function (v) { tracer(v, 'iso', CFDI.nb(v)); });
    (spec.champs || []).forEach(function (c) {
      c.niveaux.forEach(function (v, k) { tracer(v, c.classe || 'iso-champ', (c.textes || [])[k] || CFDI.nb(v), c.G); });
    });
    if (spec.curseur) {
      o.push('<line class="curseur" x1="' + r(ex(spec.curseur.x)) + '" y1="' + y1 + '" x2="' + r(ex(spec.curseur.x)) + '" y2="' + y0 + '"/>' +
             '<line class="curseur" x1="' + x0 + '" y1="' + r(ey(spec.curseur.y)) + '" x2="' + x1 + '" y2="' + r(ey(spec.curseur.y)) + '"/>');
    }
    o.push('</g>');
    o.push(CFDI.dessinEpingles(spec.epingles, ex, ey, { x0: x0, x1: x1, y0: y0, y1: y1 }));
    CFDI.graduations(G.x[0], G.x[G.x.length - 1], Math.max(3, Math.round((x1 - x0) / 75))).forEach(function (v) {
      o.push('<text class="graduation" x="' + r(ex(v)) + '" y="' + (y0 + 15) + '" text-anchor="middle">' + CFDI.nb(v, 6) + '</text>');
    });
    CFDI.graduations(G.y[0], G.y[G.y.length - 1], 7).forEach(function (v) {
      o.push('<text class="graduation" x="' + (x0 - 6) + '" y="' + r(ey(v) + 4) + '" text-anchor="end">' + CFDI.nb(v, 6) + '</text>');
    });
    o.push('<rect class="cadre" x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/>');
    o.push('<text class="titre-axe" x="' + r((x0 + x1) / 2) + '" y="' + (H - 9) + '" text-anchor="middle">' + CFDI.libelleSvg(spec.x.titre) + '</text>');
    o.push('<text class="titre-axe" transform="translate(13 ' + r((y0 + y1) / 2) + ') rotate(-90)" text-anchor="middle">' + CFDI.libelleSvg(spec.y.titre) + '</text>');
    o.push('<rect class="cible" x="' + x0 + '" y="' + y1 + '" width="' + (x1 - x0) + '" height="' + (y0 - y1) + '"/></svg>');
    return { svg: o.join(''), ex: ex, ey: ey, cadre: { x0: x0, x1: x1, y0: y0, y1: y1 } };
  };

  /** Couleur de la bande k : séquentielle (sombre = grande amplitude), ou divergente centrée sur 0. */
  CFDI.couleurBande = function (N, k, signe) {
    var m = (N[k] + N[k + 1]) / 2;
    if (signe) return CFDI.couleurDivergente(m / Math.max(Math.abs(N[0]), Math.abs(N[N.length - 1])));
    var u = N.length > 2 ? k / (N.length - 2) : 0.5;
    return CFDI.couleurChamp(N[N.length - 1] <= 0 ? 1 - u : u);
  };

  /** L'échelle de couleurs commune aux panneaux, en paliers. */
  CFDI.echelleCouleurs = function (N, signe, titre, largeur, palette) {
    var n = N.length - 1, L = largeur || 560, w = (L - 40) / n, o = ['<svg class="graphique" width="' + L + '" height="50" viewBox="0 0 ' + L + ' 50">'];
    for (var k = 0; k < n; k++) o.push('<rect x="' + r(20 + k * w) + '" y="18" width="' + r(w + 0.3) + '" height="12" fill="' + CFDI.couleurBandePalette(palette, N, k, signe) + '"/>');
    var saut = Math.ceil(46 / w);
    N.forEach(function (v, i) { if (i % saut === 0) o.push('<text class="graduation" x="' + r(20 + i * w) + '" y="44" text-anchor="middle">' + CFDI.nb(v) + '</text>'); });
    o.push('<text class="titre-axe" x="20" y="12">' + CFDI.libelleSvg(titre) + '</text></svg>');
    return o.join('');
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
