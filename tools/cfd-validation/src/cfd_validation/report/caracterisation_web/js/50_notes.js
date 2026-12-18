/*
 * 50_notes.js — ce que l'utilisateur ajoute au site, sans DOM : commentaires, épingles, rapport, calculs.
 *
 * Un seul objet, « l'état utilisateur », gardé dans le navigateur (localStorage) et, quand le site
 * est servi par `caracteriser.py --servir`, dans SORTIE/ANNOTATIONS.json :
 *
 *   { version: 1, modifie: 'AAAA-MM-JJTHH:MM:SS…',
 *     vues:    { cle: { titre, hash, commentaire, epingles: [{ id, x, y, texte }], modifie } },
 *     rapport: { garde: { titre, sous_titre, auteur, reference, date, resume },
 *                elements: [{ cle, hash, titre, section }], sections: [clé : leur ordre, s'il n'est pas celui du site] },
 *     ajouts:  { idFamille: [{ id, genre: 'valeur' | 'courbe', nom, … }] },
 *     creations: [figure composée par l'utilisateur, 75_creer], palettes: { courbes, cartes },
 *     refus: [correction d'orthographe refusée, « avant→après »] }
 *
 * La clé d'une vue ne retient que ce qui change ce qu'elle montre (page, famille, grandeur,
 * conditions, configurations) : ni le zoom, ni les couleurs, ni le curseur d'une carte. Un commentaire suit donc
 * la vue, quel que soit le cadrage.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  CFDI.ETAT_VERSION = 1;
  /** Ce qui, dans le hash, ne change pas ce que montre la vue. */
  var CADRAGE = { zx: 1, zy: 1, cx: 1, cy: 1, iso: 1, isoc: 1, ecb: 1, ech: 1, eca: 1, bandes: 1, pv: 1, pal: 1, pac: 1 };

  function maintenant() { return new Date().toISOString(); }

  CFDI.etatVide = function () {
    return { version: CFDI.ETAT_VERSION, modifie: '', vues: {},
             rapport: { garde: { titre: '', sous_titre: '', auteur: '', reference: '', date: '', resume: '' }, elements: [], sections: [] },
             ajouts: {}, creations: [], palettes: { courbes: '', cartes: '' }, refus: [] };
  };

  /** La clé d'une vue : l'état du hash (lireEtat) sans le cadrage, clés triées. */
  CFDI.cleVue = function (e) {
    var o = [];
    Object.keys(e).sort().forEach(function (k) {
      if (k === 'd' || CADRAGE[k] || e[k] === undefined || e[k] === null || e[k] === '') return;
      o.push(k + '=' + e[k]);
    });
    Object.keys(e.d || {}).sort().forEach(function (k) { if (e.d[k] !== null && e.d[k] !== undefined) o.push('d.' + k + '=' + e.d[k]); });
    return o.join('&');
  };

  /** Un état lu (fichier, localStorage, import) remis en forme ; refuse ce qui n'en est pas un. */
  CFDI.lireEtatUtilisateur = function (brut) {
    var e = typeof brut === 'string' ? JSON.parse(brut) : brut;
    if (!e || typeof e !== 'object' || Array.isArray(e)) throw new Error('annotations : un objet JSON est attendu');
    if (e.version !== CFDI.ETAT_VERSION) throw new Error('annotations : version ' + e.version + ' inconnue (attendue : ' + CFDI.ETAT_VERSION + ')');
    var v = CFDI.etatVide();
    v.modifie = String(e.modifie || '');
    Object.keys(e.vues || {}).forEach(function (k) {
      var x = e.vues[k] || {};
      v.vues[k] = { titre: String(x.titre || ''), hash: String(x.hash || ''), commentaire: String(x.commentaire || ''),
                    modifie: String(x.modifie || ''),
                    epingles: (x.epingles || []).filter(function (p) { return CFDI.fini(p.x) && CFDI.fini(p.y); }).map(function (p) {
                      return { id: String(p.id), x: p.x, y: p.y, texte: String(p.texte || '') };
                    }) };
    });
    var r = e.rapport || {};
    Object.keys(v.rapport.garde).forEach(function (k) { v.rapport.garde[k] = String((r.garde || {})[k] || ''); });
    v.rapport.elements = (r.elements || []).map(function (x) {
      return { cle: String(x.cle), hash: String(x.hash || ''), titre: String(x.titre || ''), section: String(x.section || '') };
    });
    v.rapport.sections = (r.sections || []).map(String);
    Object.keys(e.ajouts || {}).forEach(function (f) { v.ajouts[f] = (e.ajouts[f] || []).filter(function (a) { return a && a.id; }); });
    v.creations = (e.creations || []).filter(function (c) { return c && c.id && c.x && Array.isArray(c.grandeurs) && Array.isArray(c.sources); });
    ['courbes', 'cartes'].forEach(function (k) { v.palettes[k] = String((e.palettes || {})[k] || ''); });
    v.refus = (e.refus || []).map(String);
    return v;
  };

  /** Le plus récent de deux états (horodatage ISO, comparable comme texte) ; `a` à égalité. */
  CFDI.plusRecent = function (a, b) {
    if (!a) return b;
    if (!b) return a;
    return String(b.modifie) > String(a.modifie) ? b : a;
  };

  /**
   * `b` (un import) versé dans `a` : vues réunies (la plus récemment modifiée l'emporte), éléments du
   * rapport et calculs ajoutés réunis sans doublon, page de garde de `b` si `a` n'en a pas.
   */
  CFDI.fusionner = function (a, b) {
    var r = CFDI.lireEtatUtilisateur(JSON.parse(JSON.stringify(a)));
    Object.keys(b.vues).forEach(function (k) {
      if (!r.vues[k] || String(b.vues[k].modifie) > String(r.vues[k].modifie)) r.vues[k] = b.vues[k];
    });
    var vus = {};
    r.rapport.elements.forEach(function (x) { vus[x.cle] = 1; });
    b.rapport.elements.forEach(function (x) { if (!vus[x.cle]) { vus[x.cle] = 1; r.rapport.elements.push(x); } });
    if (!Object.keys(r.rapport.garde).some(function (k) { return r.rapport.garde[k]; })) r.rapport.garde = b.rapport.garde;
    if (!r.rapport.sections.length) r.rapport.sections = b.rapport.sections;
    Object.keys(b.ajouts).forEach(function (f) {
      var ids = {};
      (r.ajouts[f] = r.ajouts[f] || []).forEach(function (x) { ids[x.id] = 1; });
      b.ajouts[f].forEach(function (x) { if (!ids[x.id]) r.ajouts[f].push(x); });
    });
    var crees = {};
    r.creations.forEach(function (c) { crees[c.id] = 1; });
    b.creations.forEach(function (c) { if (!crees[c.id]) r.creations.push(c); });
    ['courbes', 'cartes'].forEach(function (k) { r.palettes[k] = r.palettes[k] || b.palettes[k]; });
    b.refus.forEach(function (k) { if (r.refus.indexOf(k) < 0) r.refus.push(k); });
    r.modifie = maintenant();
    return r;
  };

  CFDI.toucher = function (u) { u.modifie = maintenant(); return u; };

  function vue(u, cle, meta) {
    if (!u.vues[cle]) u.vues[cle] = { titre: '', hash: '', commentaire: '', epingles: [], modifie: '' };
    var v = u.vues[cle];
    if (meta) { v.titre = meta.titre || v.titre; v.hash = meta.hash || v.hash; }
    v.modifie = maintenant();
    CFDI.toucher(u);
    return v;
  }
  function nettoyer(u, cle) {
    var v = u.vues[cle];
    if (v && !v.commentaire.trim() && !v.epingles.length) delete u.vues[cle];
  }

  /** Le commentaire d'une vue ; vide et sans épingle, la vue disparaît de la liste. */
  CFDI.commenter = function (u, cle, meta, texte) {
    vue(u, cle, meta).commentaire = String(texte || '');
    nettoyer(u, cle);
    return u;
  };

  /** Épingle un texte au point (x, y) d'une vue (unités des données) ; rend son identifiant. */
  CFDI.epingler = function (u, cle, meta, x, y, texte) {
    var v = vue(u, cle, meta), n = 1;
    v.epingles.forEach(function (p) { n = Math.max(n, Number(String(p.id).split('-').pop()) + 1 || n); });
    var id = 'e-' + n;
    v.epingles.push({ id: id, x: x, y: y, texte: String(texte || '') });
    return id;
  };

  CFDI.retirerEpingle = function (u, cle, id) {
    var v = u.vues[cle];
    if (!v) return u;
    v.epingles = v.epingles.filter(function (p) { return p.id !== id; });
    v.modifie = maintenant();
    CFDI.toucher(u);
    nettoyer(u, cle);
    return u;
  };

  /** Les épingles d'une vue, numérotées dans l'ordre de pose, pour un graphique. */
  CFDI.epinglesDe = function (u, cle) {
    var v = u && u.vues[cle];
    return v ? v.epingles.map(function (p, i) { return { id: p.id, n: i + 1, x: p.x, y: p.y, texte: p.texte }; }) : [];
  };

  /** Les vues commentées ou épinglées, les plus récentes d'abord. */
  CFDI.vuesAnnotees = function (u) {
    return Object.keys(u.vues).map(function (k) { return Object.assign({ cle: k }, u.vues[k]); })
      .sort(function (a, b) { return String(b.modifie).localeCompare(String(a.modifie)); });
  };

  CFDI.elementRapport = function (u, cle) { return u.rapport.elements.filter(function (x) { return x.cle === cle; })[0]; };

  CFDI.dansRapport = function (u, cle) { return u.rapport.elements.some(function (x) { return x.cle === cle; }); };

  /**
   * Ajoute la vue au rapport, ou l'en retire si elle y est ; rend vrai si elle y est désormais.
   * `rang(element)` : sa place dans le site. La vue s'insère alors dans sa section à cette place — avant la
   * première qui vient après elle —, sans rien changer à un ordre remanié à la main.
   */
  CFDI.basculerRapport = function (u, element, rang) {
    var avant = u.rapport.elements.length;
    u.rapport.elements = u.rapport.elements.filter(function (x) { return x.cle !== element.cle; });
    if (u.rapport.elements.length === avant) {
      var e = u.rapport.elements, i = -1;
      if (rang) e.forEach(function (x, k) { if (i < 0 && x.section === element.section && rang(x) > rang(element)) i = k; });
      if (i < 0) e.push(element); else e.splice(i, 0, element);
    }
    CFDI.toucher(u);
    return u.rapport.elements.length > avant;
  };

  /** Échange l'élément i avec son voisin de la même section (sens = −1 : plus haut). */
  CFDI.deplacerRapport = function (u, i, sens) {
    var e = u.rapport.elements, j = i + sens;
    if (!e[i]) return u;
    while (e[j] && e[j].section !== e[i].section) j += sens;
    if (!e[j]) return u;
    var t = e[i]; e[i] = e[j]; e[j] = t;
    CFDI.toucher(u);
    return u;
  };

  /** Monte ou descend toute une section ; `sections` : celles du site, dans son ordre. */
  CFDI.deplacerSection = function (u, sections, cle, sens) {
    var cles = CFDI.groupesRapport(u.rapport.elements, sections, u.rapport.sections).map(function (x) { return x.cle; }), i = cles.indexOf(cle), j = i + sens;
    if (i < 0 || j < 0 || j >= cles.length) return u;
    cles[i] = cles[j]; cles[j] = cle;
    u.rapport.sections = cles;
    CFDI.toucher(u);
    return u;
  };

  /** Range une vue sous une autre section. */
  CFDI.changerSection = function (u, i, section) {
    if (u.rapport.elements[i]) { u.rapport.elements[i].section = section; CFDI.toucher(u); }
    return u;
  };

  /** Oublie l'ordre choisi à la main : sections et vues reprennent celui du site. */
  CFDI.rangerRapport = function (u, rang) {
    u.rapport.sections = [];
    u.rapport.elements = u.rapport.elements.map(function (x, i) { return [rang(x), i, x]; })
      .sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).map(function (t) { return t[2]; });
    CFDI.toucher(u);
    return u;
  };

  /** Un calcul ajouté à une famille ; un identifiant déjà pris le remplace. */
  CFDI.ajouterCalcul = function (u, famille, ajout) {
    var l = (u.ajouts[famille] || []).filter(function (a) { return a.id !== ajout.id; });
    l.push(ajout);
    u.ajouts[famille] = l;
    CFDI.toucher(u);
    return u;
  };

  CFDI.retirerCalcul = function (u, famille, id) {
    u.ajouts[famille] = (u.ajouts[famille] || []).filter(function (a) { return a.id !== id; });
    if (!u.ajouts[famille].length) delete u.ajouts[famille];
    CFDI.toucher(u);
    return u;
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
