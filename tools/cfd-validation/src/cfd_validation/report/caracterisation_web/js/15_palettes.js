/*
 * 15_palettes.js — les couleurs des courbes et des cartes, au choix, sans DOM.
 *
 * Les palettes viennent des données de la page (report/palettes.py, la même source que les figures) :
 *   { courbes: { cle: { nom, genre: 'auto' | 'liste' | 'degrade' | 'divergente', couleurs: ['#…'] } },
 *     cartes:  { cle: { nom, champ: ['#…'], signe: ['#…'] } }, defaut: { courbes, cartes } }
 * « auto » garde les couleurs d'origine du site.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, P = { courbes: {}, cartes: {}, defaut: {} };

  CFDI.chargerPalettes = function (p) { P = p || { courbes: {}, cartes: {}, defaut: {} }; };
  CFDI.palettes = function () { return P; };

  function deuxChiffres(v) { return ('0' + Math.floor(v + 0.5).toString(16)).slice(-2); }
  /** La couleur à la fraction t (0 à 1) d'une suite de teintes '#rrggbb'. */
  CFDI.entreCouleurs = function (c, t) {
    var u = Math.min(1, Math.max(0, t)) * (c.length - 1), i = Math.min(Math.floor(u), c.length - 2);
    return '#' + [1, 3, 5].map(function (k) {
      var a = parseInt(c[i].substr(k, 2), 16), b = parseInt(c[i + 1].substr(k, 2), 16);
      return deuxChiffres(a + (u - i) * (b - a));
    }).join('');
  };

  /** Une couleur par valeur de la condition superposée (triées) ; `cle` inconnue ou « auto » : celles du site. */
  CFDI.couleursPalette = function (cle, valeurs) {
    var p = P.courbes[cle], n = valeurs.length;
    if (!p || p.genre === 'auto') return valeurs.map(function (_, i) { return CFDI.couleurCourbe(i, n); });
    var c = p.couleurs;
    if (p.genre === 'liste') return valeurs.map(function (_, i) { return c[i % c.length]; });
    if (p.genre === 'divergente') {
      var neg = valeurs.filter(function (v) { return v < 0; }).length, pos = valeurs.filter(function (v) { return v > 0; }).length;
      if (neg && pos) {
        return valeurs.map(function (v, i) { return CFDI.entreCouleurs(c, v === 0 ? 0.5 : v < 0 ? 0.42 * i / neg : 1 - 0.42 * (n - 1 - i) / pos); });
      }
    }
    return valeurs.map(function (_, i) { return CFDI.entreCouleurs(c, n > 1 ? i / (n - 1) : 0); });
  };

  /** La couleur de la source i sur n (configuration ou modèle) : un dégradé prend ses extrêmes, pas deux voisines. */
  CFDI.couleurSource = function (cle, i, n) {
    var p = P.courbes[cle];
    if (!p || p.genre === 'auto') return CFDI.COULEURS[i % 7];
    if (p.genre === 'liste') return p.couleurs[i % p.couleurs.length];
    return CFDI.entreCouleurs(p.couleurs, n > 1 ? 0.1 + 0.8 * i / (n - 1) : 0.1);
  };

  /** La couleur de la bande k d'une carte dans la palette `cle`. */
  CFDI.couleurBandePalette = function (cle, N, k, signe) {
    var p = P.cartes[cle];
    if (!p || !p.champ.length) return CFDI.couleurBande(N, k, signe);
    if (signe) return CFDI.entreCouleurs(p.signe, 0.5 + (N[k] + N[k + 1]) / 4 / Math.max(Math.abs(N[0]), Math.abs(N[N.length - 1])));
    return CFDI.entreCouleurs(p.champ, N.length > 2 ? k / (N.length - 2) : 0.5);
  };

  /** Un échantillon de palette (dégradé CSS) pour le bouton qui la choisit. */
  CFDI.echantillon = function (couleurs) {
    var n = couleurs.length;
    return 'linear-gradient(90deg,' + couleurs.map(function (c, i) { return c + ' ' + (100 * i / n).toFixed(1) + '% ' + (100 * (i + 1) / n).toFixed(1) + '%'; }).join(',') + ')';
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
