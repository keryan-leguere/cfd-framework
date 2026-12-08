/*
 * 30_dispersion.js — la bande d'un coefficient dispersé, c' = biais + facteur·c.
 *
 * Le Python a déjà ramené la composante FE au facteur qui multiplie c selon la
 * convention (lineaire : FE ; pourcentage : 1 + FE/100 ; relatif : 1 + FE).
 * Biais et facteur supposés indépendants :
 *   moyenne(c') = μ_B + μ_F·c
 *   σ(c')       = √(σ_B² + σ_F²·c²)
 *   support     = [B_min + min(F_min·c, F_max·c), B_max + max(F_min·c, F_max·c)]
 * Le support est infini dès qu'une composante est gaussienne non tronquée.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  function support(s) { return [CFDI.relireInfini(s[0]), CFDI.relireInfini(s[1])]; }

  /** Moyenne, σ et support du coefficient dispersé dont la valeur nominale est c. */
  CFDI.bandeDispersion = function (c, loi) {
    var b = loi.biais, f = loi.facteur;
    var sb = support(b.support), sf = support(f.support);
    var p1 = sf[0] * c, p2 = sf[1] * c;
    if (c === 0) { p1 = 0; p2 = 0; } /* 0 × ∞ : un facteur ne déplace pas un nominal nul */
    return {
      moyenne: b.moyenne + f.moyenne * c,
      sigma: Math.sqrt(b.sigma * b.sigma + f.sigma * f.sigma * c * c),
      bas: sb[0] + Math.min(p1, p2),
      haut: sb[1] + Math.max(p1, p2)
    };
  };

  /**
   * Bornes de la bande demandée : mode « 1 », « 2 », « 3 » (± k σ autour de la
   * moyenne) ou « support ». Retourne [bas, haut] ; ±∞ quand le support l'est.
   */
  CFDI.bornesBande = function (bande, mode) {
    if (mode === 'support') return [bande.bas, bande.haut];
    var k = Number(mode);
    return [bande.moyenne - k * bande.sigma, bande.moyenne + k * bande.sigma];
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
