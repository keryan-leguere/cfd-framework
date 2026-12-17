/*
 * 10_donnees.js — les tables du site, sans DOM : filtrer, grouper, mettre en grille, interpoler, écrire.
 *
 * Une source = { conf, col: { mach: [...], alpha: [...], CN: [...] } } : des colonnes de même longueur,
 * null pour une valeur absente.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** Nombre à la française : « 0,348 », « −15 », « 12 500 ». */
  CFDI.nb = function (v, n) {
    if (typeof v === 'number' && isFinite(v) && Math.abs(v) >= 1e4 && Math.abs(v) < 1e9) {
      var r = Number(v.toPrecision(Math.max(n || 4, 4)));
      return String(Math.round(r)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ').replace('-', '−');
    }
    return CFDI.fmt(v, n || 4).replace('.', ',').replace(/-/g, '−');
  };

  /** Valeurs distinctes d'une liste de nombres, triées. */
  CFDI.unique = function (v) {
    return v.filter(function (x, i) { return v.indexOf(x) === i; }).sort(function (a, b) { return a - b; });
  };

  /**
   * La colonne col d'une table au point v, sur 1 à 3 axes : linéaire en chacun. Le troisième (l'altitude,
   * quand le modèle en dépend) se lit entre ses deux niveaux voisins, borné aux extrêmes.
   */
  CFDI.lireTable = function (s, axes, col, v) {
    if (axes.length === 1) return CFDI.lire(s.col[axes[0]], s.col[col], v[axes[0]]);
    if (axes.length === 2) return CFDI.bilineaire(CFDI.grille(s, axes[0], axes[1], col), v[axes[0]], v[axes[1]]);
    var niveaux = CFDI.unique(s.col[axes[2]]), z = Math.min(Math.max(v[axes[2]], niveaux[0]), niveaux[niveaux.length - 1]), i = 0;
    while (i < niveaux.length - 2 && niveaux[i + 1] <= z) i++;
    function a(niveau) {
      var lignes = [], c = {};
      s.col[axes[2]].forEach(function (x, k) { if (x === niveau) lignes.push(k); });
      [axes[0], axes[1], col].forEach(function (n) { c[n] = lignes.map(function (k) { return s.col[n][k]; }); });
      return CFDI.lireTable({ conf: s.conf, col: c }, axes.slice(0, 2), col, v);
    }
    if (niveaux.length === 1) return a(niveaux[0]);
    var f = (z - niveaux[i]) / (niveaux[i + 1] - niveaux[i]), bas = f < 1 ? a(niveaux[i]) : 0, haut = f > 0 ? a(niveaux[i + 1]) : 0;
    return CFDI.fini(bas) && CFDI.fini(haut) ? bas + f * (haut - bas) : null;
  };

  /** Valeurs distinctes et triées d'une colonne, toutes sources confondues. */
  CFDI.valeurs = function (sources, col) {
    var vus = {}, v = [];
    sources.forEach(function (s) {
      (s.col[col] || []).forEach(function (x) {
        if (x !== null && x !== undefined && !vus[x]) { vus[x] = 1; v.push(x); }
      });
    });
    return v.sort(function (a, b) { return typeof a === 'number' ? a - b : String(a).localeCompare(String(b)); });
  };

  function egal(a, b) {
    return a === b || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b)));
  }

  /** Rangs des lignes de la source où chaque colonne de `conditions` a la valeur demandée. */
  CFDI.lignes = function (source, conditions) {
    var cles = Object.keys(conditions || {}), n = source.col[Object.keys(source.col)[0]].length, r = [];
    for (var i = 0; i < n; i++) {
      var garde = true;
      for (var k = 0; k < cles.length && garde; k++) garde = egal(source.col[cles[k]][i], conditions[cles[k]]);
      if (garde) r.push(i);
    }
    return r;
  };

  /** Une courbe { x, y } de la source, dans l'ordre de la table (une polaire Cz(Cx) n'est pas triée). */
  CFDI.courbe = function (source, colx, coly, conditions) {
    var r = CFDI.lignes(source, conditions);
    return { x: r.map(function (i) { return source.col[colx][i]; }), y: r.map(function (i) { return source.col[coly][i]; }) };
  };

  /** b − a, aux abscisses de a qui existent dans b : l'écart de deux courbes d'un même plan. */
  CFDI.ecart = function (a, b) {
    var par = {};
    b.x.forEach(function (x, i) { par[x] = b.y[i]; });
    return { x: a.x, y: a.x.map(function (x, i) {
      var v = par[x];
      return CFDI.fini(v) && CFDI.fini(a.y[i]) ? v - a.y[i] : null;
    }) };
  };

  /** 0.0784 → « 7,84 % ». */
  CFDI.pourcent = function (r) { return CFDI.nb(100 * r, 3) + ' %'; };

  /** L'écart d'une valeur à sa référence : « +8,1 % », « = », ou en absolu quand la référence est nulle. */
  CFDI.texteEcart = function (ref, v) {
    var d = v - ref, e = Math.max(Math.abs(ref), Math.abs(v));
    if (Math.abs(d) <= Math.max(1e-6 * e, 1e-12)) return '=';
    var signe = d > 0 ? '+' : '';
    return Math.abs(ref) <= 1e-9 * e ? signe + CFDI.nb(d, 3) : signe + CFDI.nb(100 * d / Math.abs(ref), 3) + ' %';
  };

  /** Interpolation linéaire de y(x) (x croissants ou non) ; null hors de la plage ou sur un trou. */
  CFDI.lire = function (x, y, v) {
    for (var i = 0; i + 1 < x.length; i++) {
      var a = x[i], b = x[i + 1];
      if (a === null || b === null || (v - a) * (v - b) > 0) continue;
      if (egal(v, a)) return y[i];
      if (egal(v, b)) return y[i + 1];
      if (!CFDI.fini(y[i]) || !CFDI.fini(y[i + 1])) return null;
      return y[i] + (y[i + 1] - y[i]) * (v - a) / (b - a);
    }
    return x.length === 1 && egal(v, x[0]) ? y[0] : null;
  };

  /**
   * y au premier passage de x par x0, dans l'ordre des points (une courbe tracée le long de α : la plus
   * petite incidence) ; null si la courbe n'y passe pas. Un trou (null) coupe la courbe.
   */
  CFDI.premierPassage = function (x, y, x0) {
    for (var i = 0; i < x.length; i++) {
      if (CFDI.fini(x[i]) && CFDI.fini(y[i]) && x[i] === x0) return y[i];
      if (i + 1 < x.length && CFDI.fini(x[i]) && CFDI.fini(x[i + 1]) && CFDI.fini(y[i]) && CFDI.fini(y[i + 1]) && (x[i] - x0) * (x[i + 1] - x0) < 0) {
        return y[i] + (y[i + 1] - y[i]) * (x0 - x[i]) / (x[i + 1] - x[i]);
      }
    }
    return null;
  };

  /**
   * Les tronçons d'une courbe sans trou, dans l'ordre des points : [{ i0, i1, de, a }] (indices inclus, abscisses
   * extrêmes). Une courbe d'équilibre rompue entre deux plages d'incidence en a plusieurs.
   */
  CFDI.troncons = function (c) {
    var r = [], i0 = -1;
    function clore(i1) {
      var xs = c.x.slice(i0, i1 + 1);
      r.push({ i0: i0, i1: i1, de: Math.min.apply(null, xs), a: Math.max.apply(null, xs) });
      i0 = -1;
    }
    for (var i = 0; i < c.x.length; i++) {
      if (CFDI.fini(c.x[i]) && CFDI.fini(c.y[i])) { if (i0 < 0) i0 = i; }
      else if (i0 >= 0) clore(i - 1);
    }
    if (i0 >= 0) clore(c.x.length - 1);
    return r;
  };

  /**
   * Le tronçon principal : celui qui contient l'abscisse 0, sinon celui qui en passe le plus près — en incidence,
   * la plage d'équilibre que la fusée rejoint depuis le vol à incidence nulle. null si la courbe est vide.
   */
  CFDI.tronconPrincipal = function (c) {
    var m = null, d = Infinity;
    CFDI.troncons(c).forEach(function (t) {
      var e = t.de <= 0 && t.a >= 0 ? 0 : Math.min(Math.abs(t.de), Math.abs(t.a));
      if (e < d) { d = e; m = t; }
    });
    return m;
  };

  /** La courbe réduite à son tronçon principal (CFDI.tronconPrincipal). */
  CFDI.principale = function (c) {
    var t = CFDI.tronconPrincipal(c);
    return t ? { x: c.x.slice(t.i0, t.i1 + 1), y: c.y.slice(t.i0, t.i1 + 1) } : { x: [], y: [] };
  };

  /** Les points d'une courbe dont l'abscisse est dans [a, b] (bornes null : pas de borne), ordre gardé. */
  CFDI.couper = function (c, a, b) {
    var x = [], y = [];
    c.x.forEach(function (v, i) {
      if (v === null || v === undefined || ((a === null || v >= a - 1e-9) && (b === null || v <= b + 1e-9))) { x.push(v); y.push(c.y[i]); }
    });
    return { x: x, y: y };
  };

  /** Une grille de carte réduite à [xa, xb] × [ya, yb] (bornes null : pas de borne) ; nœuds gardés tels quels. */
  CFDI.couperGrille = function (G, xa, xb, ya, yb) {
    function dans(v, a, b) { return (a === null || v >= a - 1e-9) && (b === null || v <= b + 1e-9); }
    var ix = G.x.map(function (_, i) { return i; }).filter(function (i) { return dans(G.x[i], xa, xb); });
    var iy = G.y.map(function (_, j) { return j; }).filter(function (j) { return dans(G.y[j], ya, yb); });
    function sous(t) { return t ? iy.map(function (j) { return ix.map(function (i) { return t[j][i]; }); }) : t; }
    return Object.assign({}, G, { x: ix.map(function (i) { return G.x[i]; }), y: iy.map(function (j) { return G.y[j]; }), z: sous(G.z), etat: sous(G.etat) });
  };

  /** La colonne `col` en grille : { x, y, z: z[j][i], etat: etat[j][i] } ; null où rien n'est calculé. */
  CFDI.grille = function (source, colx, coly, col, conditions, coletat) {
    var r = CFDI.lignes(source, conditions), xs = {}, ys = {};
    r.forEach(function (i) { xs[source.col[colx][i]] = source.col[colx][i]; ys[source.col[coly][i]] = source.col[coly][i]; });
    function tri(o) { return Object.keys(o).map(function (k) { return o[k]; }).sort(function (a, b) { return a - b; }); }
    var x = tri(xs), y = tri(ys), ix = {}, iy = {};
    x.forEach(function (v, i) { ix[v] = i; });
    y.forEach(function (v, i) { iy[v] = i; });
    function vide() { return y.map(function () { return x.map(function () { return null; }); }); }
    var z = vide(), etat = vide();
    r.forEach(function (i) {
      var a = ix[source.col[colx][i]], b = iy[source.col[coly][i]], v = source.col[col][i];
      z[b][a] = v === undefined ? null : v;
      if (coletat && source.col[coletat]) etat[b][a] = source.col[coletat][i];
    });
    return { x: x, y: y, z: z, etat: etat };
  };

  function maille(g0, v) {
    if (v < g0[0] - 1e-9 || v > g0[g0.length - 1] + 1e-9) return null;
    for (var i = 0; i + 2 < g0.length && v > g0[i + 1]; i++) { /* avancer */ }
    if (g0.length < 2) return { i: 0, t: 0 };
    return { i: i, t: Math.max(0, Math.min(1, (v - g0[i]) / (g0[i + 1] - g0[i]))) };
  }

  /** Lecture bilinéaire d'une grille ; un nœud absent de poids non nul rend null (jamais comblé). */
  CFDI.bilineaire = function (G, x, y) {
    var a = maille(G.x, x), b = maille(G.y, y);
    if (!a || !b) return null;
    var s = 0;
    var coins = [[0, 0, (1 - a.t) * (1 - b.t)], [1, 0, a.t * (1 - b.t)], [0, 1, (1 - a.t) * b.t], [1, 1, a.t * b.t]];
    for (var k = 0; k < 4; k++) {
      if (coins[k][2] < 1e-12) continue;
      var v = G.z[b.i + coins[k][1]][a.i + coins[k][0]];
      if (!CFDI.fini(v)) return null;
      s += coins[k][2] * v;
    }
    return s;
  };

  /** Grille b − a sur les nœuds de a. */
  CFDI.ecartGrilles = function (a, b) {
    return { x: a.x, y: a.y, etat: a.etat, z: a.z.map(function (ligne, j) {
      return ligne.map(function (v, i) {
        var w = CFDI.bilineaire(b, a.x[i], a.y[j]);
        return CFDI.fini(v) && CFDI.fini(w) ? w - v : null;
      });
    }) };
  };

  /** [bas, haut, moyenne] à kσ d'un faisceau de courbes de même abscisse : Σ sur les tirages. */
  CFDI.enveloppe = function (courbes, k) {
    var x = courbes.length ? courbes[0].x : [], bas = [], haut = [], moy = [];
    x.forEach(function (_, i) {
      var v = courbes.map(function (c) { return c.y[i]; }).filter(CFDI.fini), n = v.length;
      if (!n) { bas.push(null); haut.push(null); moy.push(null); return; }
      var m = v.reduce(function (s, a) { return s + a; }, 0) / n;
      var e = n > 1 ? Math.sqrt(v.reduce(function (s, a) { return s + (a - m) * (a - m); }, 0) / (n - 1)) : 0;
      moy.push(m); bas.push(m - k * e); haut.push(m + k * e);
    });
    return { x: x, bas: bas, haut: haut, moyenne: moy };
  };

  /** Tableau de courbes → texte : une colonne d'abscisse (union), une par courbe. */
  CFDI.texteCourbes = function (titrex, courbes, sep) {
    var tous = CFDI.valeurs(courbes.map(function (c) { return { col: { x: c.x } }; }), 'x');
    var cherche = courbes.map(function (c) { var o = {}; c.x.forEach(function (x, i) { o[x] = c.y[i]; }); return o; });
    function champ(t) { t = String(t); return t.indexOf(sep) >= 0 || t.indexOf('"') >= 0 ? '"' + t.replace(/"/g, '""') + '"' : t; }
    var l = [[titrex].concat(courbes.map(function (c) { return c.nom; })).map(champ).join(sep)];
    tous.forEach(function (x) {
      l.push([x].concat(cherche.map(function (o) { var v = o[x]; return v === null || v === undefined ? '' : v; })).join(sep));
    });
    return l.join('\n') + '\n';
  };

  function centieme(v) { return Math.round(Number(v) * 100) / 100; }

  /**
   * Les figures du rapport qui montrent ce que montre la vue : même grandeur, mêmes conditions.
   * Les dossiers de batch_plot arrondissent les valeurs au centième (M_0.95), d'où la comparaison
   * au centième ; une planche superposée n'a pas la condition qu'elle superpose.
   */
  CFDI.figuresDeLaVue = function (liste, fixes, par, montrees) {
    return (liste || []).filter(function (f) {
      return Object.keys(f.cond || {}).every(function (k) {
        if (k === par) return (montrees || []).some(function (v) { return centieme(v) === centieme(f.cond[k]); });
        return fixes[k] === undefined || centieme(fixes[k]) === centieme(f.cond[k]);
      });
    }).sort(function (a, b) { return (b.superpose ? 2 : 0) - (a.superpose ? 2 : 0) + (a.zoom ? 1 : 0) - (b.zoom ? 1 : 0); });
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
