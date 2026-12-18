/*
 * 90_main.js — l'interface du site : menu, pages, commandes, lecture au curseur.
 *
 * Tout l'état de la vue est dans le hash de l'URL (#page=…&f=…&g=…&d.mach=0.8) : un lien montre
 * exactement ce qu'on a regardé, « Précédent » défait la dernière action.
 *
 * Ce que l'utilisateur ajoute (commentaires, épingles, rapport, calculs) est « l'état utilisateur »
 * de 50_notes.js : gardé dans le navigateur, et dans SORTIE/ANNOTATIONS.json quand le site est servi
 * par `caracteriser.py --servir` — qui, seul, peut aussi appeler le modèle (70_calcul.js).
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper, nb = CFDI.nb;
  var D, etat, CONFS = {}, FAMILLES = {}, graphes = [];
  /* état utilisateur, serveur (api/etat) ou null, largeur imposée pendant l'impression */
  var U, SERVEUR = null, IMPRESSION = null, CLE_LOCALE = '', attenteEnvoi = null, MODE_EPINGLE = false, VUE = {};
  /* saisies en cours du formulaire de calcul, par famille ; message du dernier calcul */
  var SAISIE = {}, MESSAGE = {};
  var COULEURS_AJOUT = ['#111111', '#8E44AD', '#16A085', '#C0392B', '#2C3E50', '#B7950B'];
  /* le trait porte la configuration quand la couleur porte la condition */
  var TRAITS = ['', '7 4', '2 3', '9 3 2 3', '12 4', '4 2'];

  /* ------------------------------------------------------------------ état */

  function lireEtat(hash) {
    var e = { d: {} };
    (hash === undefined ? location.hash : hash).replace(/^#/, '').split('&').forEach(function (kv) {
      var i = kv.indexOf('=');
      if (i < 0) return;
      var k = decodeURIComponent(kv.slice(0, i)), v = decodeURIComponent(kv.slice(i + 1));
      if (k.slice(0, 2) === 'd.') e.d[k.slice(2)] = v; else e[k] = v;
    });
    return e;
  }
  function chaine(e) {
    var o = [];
    Object.keys(e).forEach(function (k) {
      if (k === 'd' || e[k] === undefined || e[k] === null || e[k] === '') return;
      o.push(encodeURIComponent(k) + '=' + encodeURIComponent(e[k]));
    });
    Object.keys(e.d || {}).forEach(function (k) { if (e.d[k] !== null) o.push('d.' + encodeURIComponent(k) + '=' + encodeURIComponent(e.d[k])); });
    return '#' + o.join('&');
  }
  function avec(modif) { return Object.assign({}, etat, modif, { d: Object.assign({}, etat.d, modif.d || {}) }); }
  function changer(modif, remplace) {
    var h = chaine(avec(modif));
    if (remplace) { history.replaceState(null, '', h); rendre(); } else location.hash = h;
  }
  function el(id) { return document.getElementById(id); }

  /* ------------------------------------------------------------- libellés */

  function unite(u) { return u && u !== '-' ? ' (' + E(u) + ')' : ''; }
  function titreAxe(a) { return E(a.nom) + ', ' + a.symbole + unite(a.unite); }
  function nomValeur(d, v) { return d.noms ? E(d.noms[v] || nb(v)) : nb(v); }
  function valeurDim(d, v) { return d.noms ? nomValeur(d, v) : d.symbole + ' = ' + nb(v) + (d.unite && d.unite !== '-' ? (d.unite === '°' ? '°' : ' ' + E(d.unite)) : ''); }
  /* comparaison de modèles : une source est « configuration · modèle » ; on regarde une configuration à la fois,
     la couleur (ou le trait) porte le modèle */
  function CMP() { return D.comparaison || null; }
  function etatMasse() {
    var e = CMP().etats;
    var F = etat.page === 'famille' ? FAMILLES[etat.f] : null;
    return e.filter(function (x) { return x.nom === etat.etat; })[0] ||
      /* sans choix : la première configuration que la famille montre (« … — VIDE » n'a rien pour l'état plein) */
      e.filter(function (x) { return F && F.sources.some(function (s) { return (CONFS[s.conf] || {}).etat === x.nom; }); })[0] || e[0];
  }
  function modelesVus() {
    var v = (etat.mod || '').split(',').filter(function (m) { return CMP().modeles.indexOf(m) >= 0; });
    return v.length ? v : CMP().modeles;
  }
  function deMasse(c) { return !CMP() || (CONFS[c] || {}).etat === etatMasse().nom; }
  function nomConf(c) { return CMP() ? (CONFS[c] || {}).modele || c : (CONFS[c] || {}).libelle || c; }
  function rangConf(c) { return CMP() ? Math.max(0, CMP().modeles.indexOf((CONFS[c] || {}).modele)) : (CONFS[c] || { rang: 0 }).rang; }
  /* la source à laquelle les autres se comparent : le modèle de référence, sinon la première */
  function confRef(F) {
    var s = F.sources.filter(function (x) { return deMasse(x.conf) && (!CMP() || (CONFS[x.conf] || {}).modele === CMP().reference); })[0];
    return s ? s.conf : null;
  }
  function ecartPossible(F) {
    if (F.iso_finesse || F.sans_ecart || !confRef(F)) return false;
    return CMP() ? F.sources.filter(function (s) { return deMasse(s.conf); }).length > 1 : F.sources.length === 2;
  }
  function confsDe(F) { return F.sources.map(function (s) { return s.conf; }); }
  function confsVues(F) {
    if (CMP()) {
      var m = modelesVus(), la = confsDe(F).filter(deMasse), choisis = la.filter(function (c) { return m.indexOf((CONFS[c] || {}).modele) >= 0; });
      return choisis.length ? choisis : la;
    }
    var v = (etat.conf || '').split(',').filter(function (c) { return confsDe(F).indexOf(c) >= 0; });
    return v.length ? v : confsDe(F);
  }
  /* palette des courbes, des cartes : celle de la vue (hash), sinon celle choisie pour tout le site, sinon celle du YAML */
  function palette(genre) {
    var P = CFDI.palettes(), k = genre === 'cartes' ? etat.pac : etat.pal;
    return [k, U && U.palettes[genre], P.defaut[genre], 'auto'].filter(function (c) { return c && P[genre][c]; })[0] || 'auto';
  }
  function couleurConf(c) { return CFDI.couleurSource(palette('courbes'), rangConf(c), CMP() ? CMP().modeles.length : (D.configurations || []).length); }
  function choixPalette(genre) {
    var P = CFDI.palettes()[genre], cles = Object.keys(P), vue = palette(genre), h = genre === 'cartes' ? 'pac' : 'pal';
    if (cles.length < 2 || IMPRESSION) return '';
    var partout = (U.palettes[genre] || CFDI.palettes().defaut[genre] || 'auto') === vue;
    return groupe('Couleurs', cles.map(function (k) {
      var c = P[k].couleurs || P[k].champ, m = {};
      m[h] = k;
      return bouton(c.length ? '<span class="echantillon" style="background:' + CFDI.echantillon(c) + '"></span>' : E(P[k].nom), m, k === vue, P[k].nom)
        .replace('<a ', '<a aria-label="' + E(P[k].nom) + '" ');
    }).concat(partout ? [] : ['<button class="petit" data-action="palette-partout" data-genre="' + genre + '">garder pour tout le site</button>']));
  }
  function bouton(texte, modif, actif, titre) {
    return '<a class="puce' + (actif ? ' actif' : '') + '" href="' + E(chaine(avec(modif))) + '"' + (titre ? ' title="' + E(titre) + '"' : '') +
           (actif ? ' aria-current="true"' : '') + '>' + texte + '</a>';
  }
  /** Les boutons d'une comparaison : la configuration de masse, les modèles montrés, l'écart à la référence. */
  function groupesComparaison(F, avecEcart) {
    var C = CMP(), vus = modelesVus(), o = [], m0 = etatMasse().nom;
    if (C.etats.length > 1) o.push(groupe('Configuration', C.etats.map(function (e) { return bouton(E(e.libelle), { etat: e.nom, zy: null }, e.nom === m0); })));
    var la = F ? F.sources.filter(function (s) { return deMasse(s.conf); }).map(function (s) { return CONFS[s.conf].modele; }) : C.modeles;
    var b = C.modeles.filter(function (m) { return la.indexOf(m) >= 0; }).map(function (m) {
      var vu = vus.indexOf(m) >= 0, suite = vu ? vus.filter(function (x) { return x !== m; }) : C.modeles.filter(function (x) { return x === m || vus.indexOf(x) >= 0; });
      return bouton(E(m), { mod: suite.length && suite.length < C.modeles.length ? suite.join(',') : null }, vu, m === C.reference ? 'Modèle de référence' : '');
    });
    if (avecEcart && F && ecartPossible(F)) b.push(bouton('Écart à ' + E(C.reference), { ecart: etat.ecart ? null : '1', zy: null }, !!etat.ecart, 'Chaque modèle moins la référence'));
    o.push(groupe('Modèles', b));
    return o;
  }
  function groupe(titre, boutons) { return '<div class="commande"><span class="nom-commande">' + titre + '</span>' + boutons.join('') + '</div>'; }

  /* ------------------------------------------------------------------ menu */

  function rendreMenu() {
    var o = [];
    function lien(h, texte, actif, classe) { o.push('<a class="' + (classe || '') + (actif ? ' actif' : '') + '" href="' + E(h) + '">' + texte + '</a>'); }
    lien('#page=accueil', 'Vue d’ensemble', etat.page === 'accueil');
    (D.liens || []).forEach(function (l) { lien(l.href, E(l.texte), false, 'lien-site'); });
    if (D.point) lien('#page=point', 'Point de vol', etat.page === 'point');
    var nn = CFDI.vuesAnnotees(U).length, nr = U.rapport.elements.length;
    lien('#page=notes', 'Commentaires' + (nn ? ' <span class="compte">' + nn + '</span>' : ''), etat.page === 'notes');
    lien('#page=rapport', 'Rapport' + (nr ? ' <span class="compte">' + nr + '</span>' : ''), etat.page === 'rapport');
    (D.sections || []).forEach(function (s) {
      var f = D.familles.filter(function (x) { return x.section === s.cle; });
      if (!f.length) return;
      o.push('<div class="menu-titre">' + E(s.titre) + '</div>');
      f.forEach(function (x) { lien('#page=famille&f=' + encodeURIComponent(x.id), E(x.titre), etat.page === 'famille' && etat.f === x.id, x.cree ? 'cree' : ''); });
      if (f.some(function (x) { return x.genre === 'courbes'; })) lien('#page=creer&s=' + encodeURIComponent(s.cle), '＋ Créer une figure', etat.page === 'creer' && etat.s === s.cle, 'creer');
    });
    el('menu').innerHTML = o.join('');
    var a = el('menu').querySelector('.actif');
    if (a && a.scrollIntoView) a.scrollIntoView({ block: 'nearest' });
  }

  /* --------------------------------------------------------------- accueil */

  function marquesConf() {
    if (CMP()) {  /* les CDG des modèles montrés ; un seul repère s'ils sont au même endroit */
      var vus = modelesVus(), l = D.configurations.filter(function (c) { return c.etat === etatMasse().nom && vus.indexOf(c.modele) >= 0; });
      return CFDI.unique(l.map(function (c) { return c.xg; })).map(function (x) {
        var ici = l.filter(function (c) { return c.xg === x; });
        return { x: x, genre: 'cdg', texte: 'CDG' + (ici.length < l.length ? ' ' + ici.map(function (c) { return c.modele; }).join(', ') : '') };
      });
    }
    return (D.configurations || []).map(function (c) { return { x: c.xg, genre: 'cdg', texte: 'CDG ' + c.libelle }; });
  }

  /** L'accueil d'une comparaison : ce qui diffère, les plus grands écarts (chacun mène à sa courbe), les chiffres clés. */
  function pageComparaison() {
    var C = CMP(), m0 = etatMasse().nom, vus = modelesVus(), n = C.modeles.length, o = ['<h2>Comparaison de modèles</h2>'];
    VUE = { titre: 'Comparaison de modèles — ' + etatMasse().libelle, section: '' };
    o.push('<p class="sous">Référence : ' + E(C.reference) + ' · même grille et même type de trajectoire pour tous, coefficients rapportés à ses lref et sref · ' +
           (C.donnees === 'reference' ? 'masses, CDG et butées de la référence' : 'masses, CDG et butées de chaque modèle') + (IMPRESSION ? ' · ' + E(etatMasse().libelle) : '') + '</p>');
    if (!IMPRESSION) o.push('<div class="commandes">' + groupesComparaison(null, false).join('') + '</div>');
    if (D.silhouette) o.push(engin(marquesConf(), largeur(1200)));
    if ((D.avertissements || []).length) {
      o.push('<div class="alerte"><b>À savoir (' + D.avertissements.length + ')</b><ul>' + D.avertissements.map(function (a) {
        return '<li><span class="discret">' + E(a[0]) + ' :</span> ' + E(a[1]) + '</li>';
      }).join('') + '</ul></div>');
    }
    var diff = C.differences.filter(function (d) { return d.differe; }), memes = C.differences.filter(function (d) { return !d.differe; });
    function lignes(l) {
      return l.map(function (d) { return '<tr><th>' + E(d.libelle) + '</th>' + d.valeurs.map(function (v) { return '<td>' + E(v) + '</td>'; }).join('') + '</tr>'; }).join('');
    }
    var tete = '<tr><th></th>' + C.modeles.map(function (m) { return '<th>' + E(m) + '</th>'; }).join('') + '</tr>';
    o.push('<h3>Ce qui diffère avant tout calcul</h3>' + (diff.length ? '<div class="defile"><table class="liste">' + tete + lignes(diff) + '</table></div>' : '<p class="sous">Rien : mêmes références, mêmes masses, mêmes butées.</p>'));
    if (memes.length && !IMPRESSION) o.push('<details class="valeurs"><summary>Ce qui est commun (' + memes.length + ')</summary><div class="defile"><table class="liste">' + tete + lignes(memes) + '</table></div></details>');
    var ici = C.ecarts.filter(function (e) { return e.etat === m0 && vus.indexOf(e.modele) >= 0; }), grands = ici.filter(function (e) { return !e.identique; }), egaux = ici.filter(function (e) { return e.identique; });
    o.push('<h3>Écarts à la référence</h3><p class="note">Par grandeur, le plus grand écart de toutes les courbes et cartes, aux points que les deux modèles calculent. ' +
           'Relatif : à la plus grande valeur de la référence. Cliquer mène à la courbe.</p>');
    if (grands.length) {
      o.push('<div class="defile"><table class="liste ecarts"><tr><th>Grandeur</th>' + (n > 2 ? '<th>Modèle</th>' : '') + '<th>Écart max</th><th>Relatif</th><th></th><th>Référence</th><th>Modèle</th><th>Où</th></tr>' +
        (IMPRESSION ? grands.slice(0, 25) : grands).map(function (e) {
          var h = { page: 'famille', f: e.famille, g: e.grandeur, etat: e.etat, d: e.d, mod: etat.mod }, p = CFDI.fini(e.relatif) ? Math.min(1, e.relatif) : 1;
          return '<tr><td><a href="' + E(chaine(h)) + '">' + e.symbole + '</a> <span class="discret">' + E(e.nom) + '</span></td>' + (n > 2 ? '<td>' + E(e.modele) + '</td>' : '') +
            '<td class="nombre">' + (e.max > 0 ? '+' : '') + nb(e.max) + (e.unite && e.unite !== '-' ? ' ' + E(e.unite) : '') + '</td><td class="nombre">' + (CFDI.fini(e.relatif) ? CFDI.pourcent(e.relatif) : 'réf. nulle') +
            '</td><td><span class="jauge"><i style="width:' + (100 * p).toFixed(1) + '%"></i></span></td><td class="nombre">' + nb(e.reference) + '</td><td class="nombre">' + nb(e.valeur) + '</td><td>' + E(e.ou) + '</td></tr>';
        }).join('') + '</table></div>');
    } else o.push('<p class="sous">Aucun écart : les modèles sont identiques dans cette configuration.</p>');
    CFDI.unique(egaux.map(function (e) { return e.modele; })).forEach(function (m) {
      o.push('<p class="sous">Identiques' + (n > 2 ? ' chez ' + E(m) : '') + ' : ' + egaux.filter(function (e) { return e.modele === m; }).map(function (e) { return e.symbole; }).join(', ') + '.</p>');
    });
    var seuls = (C.seuls || []).filter(function (s) { return s.configuration === m0 && vus.indexOf(s.modele) >= 0; });
    if (seuls.length) {
      o.push('<h3>Points valides chez un seul modèle</h3><p class="note">Équilibrés, ou dans le domaine, chez l’un et pas chez l’autre : ils n’entrent pas dans les écarts ci-dessus.</p>' +
        '<div class="defile"><table class="liste"><tr><th>Famille</th><th>Modèle</th><th>Communs</th><th>Référence seule</th><th>Modèle seul</th></tr>' + seuls.map(function (s) {
          var f = FAMILLES[s.id];
          return '<tr><td><a href="' + E(chaine({ page: 'famille', f: s.id, etat: m0, d: {} })) + '">' + E(f ? f.titre : s.famille) + '</a></td><td>' + E(s.modele) + '</td><td class="nombre">' + s.communs +
            '</td><td class="nombre">' + s.seule_reference + '</td><td class="nombre">' + s.seul_modele + '</td></tr>';
        }).join('') + '</table></div>');
    }
    o.push('<h3>Chiffres clés</h3>');
    (D.sections || []).forEach(function (s) {
      var c = C.chiffres.filter(function (x) { return x.section === s.cle; });
      if (c.length) o.push('<h4>' + E(s.titre) + '</h4><div class="defile"><table class="liste">' + tete + lignes(c) + '</table></div>');
    });
    return o.join('');
  }

  function pageAccueil() {
    if (CMP()) return pageComparaison();
    var o = ['<h2>Vue d’ensemble</h2>'];
    VUE = { titre: 'Vue d’ensemble', section: '' };
    var F = D.familles.filter(function (f) { return f.genre === 'diagramme'; })[0];
    if (D.silhouette || F) o.push(engin(marquesConf().concat(F ? marquesFoyer(F, 0.8) : []), largeur(1200)));
    if ((D.avertissements || []).length) {
      o.push('<div class="alerte"><b>À savoir (' + D.avertissements.length + ')</b><ul>' +
             D.avertissements.map(function (a) { return '<li><span class="discret">' + E(a[0]) + ' :</span> ' + E(a[1]) + '</li>'; }).join('') + '</ul></div>');
    }
    o.push('<h3>Chiffres clés</h3><div class="cartes">');
    (D.sections || []).forEach(function (s) {
      var c = (D.chiffres || []).filter(function (x) { return x.section === s.cle; });
      if (!c.length) return;
      var f = D.familles.filter(function (x) { return x.section === s.cle; })[0];
      o.push('<section class="bloc"><h4>' + E(s.titre) + '</h4><table class="cles">' + c.map(function (x) {
        return '<tr><th>' + E(x.libelle) + '</th><td>' + E(x.valeur) + '</td></tr>';
      }).join('') + '</table>' + (f ? '<a class="suite" href="#page=famille&f=' + encodeURIComponent(f.id) + '">Voir les courbes</a>' : '') + '</section>');
    });
    o.push('</div><h3>Le modèle et le véhicule</h3><div class="cartes">');
    (D.identite || []).forEach(function (b) {
      o.push('<section class="bloc"><h4>' + E(b.titre) + '</h4><table class="cles">' + b.lignes.map(function (l) {
        return '<tr><th>' + E(l[0]) + '</th><td>' + E(l[1]) + '</td></tr>';
      }).join('') + '</table></section>');
    });
    o.push('</div>');
    return o.join('');
  }

  /* --------------------------------------------------------------- courbes */

  function largeur(max) {
    if (IMPRESSION) return Math.min(max || 1100, IMPRESSION);
    return Math.max(360, Math.min(max || 1100, el('vue').clientWidth - 70));
  }

  /** Les conditions fixées d'une famille : la valeur du hash, sinon le milieu de la liste. */
  function conditions(F, sauf) {
    var c = {};
    F.dims.forEach(function (d) {
      if (d.col === sauf) return;
      var v = CFDI.valeurs(F.sources, d.col), dem = Number(etat.d[d.col]);
      var defaut = v.indexOf(0) >= 0 && d.col !== 'altitude' ? 0 : v[d.col === 'altitude' ? 0 : Math.floor((v.length - 1) / 2)];
      c[d.col] = etat.d[d.col] === undefined || !isFinite(dem) ? defaut
        : v.reduce(function (m, x) { return Math.abs(x - dem) < Math.abs(m - dem) ? x : m; }, v[0]);
    });
    return c;
  }

  function zonesX(F, marge) {
    var z = [];
    if (F.domaines && D.domaines && F.x.col === 'mach') {
      var m = D.domaines.mach, t = D.domaines.idomai, i0 = 0;
      for (var i = 1; i <= m.length; i++) {
        if (i < m.length && t[i] === t[i0]) continue;
        z.push({ x0: i0 ? (m[i0 - 1] + m[i0]) / 2 : m[0], x1: i < m.length ? (m[i - 1] + m[i]) / 2 : m[m.length - 1],
                 texte: D.domaines.noms[t[i0]] || '', classe: classeDomaine(t[i0]) });
        i0 = i;
      }
    }
    if (F.butee_x && marge) {
      z.push({ x0: marge[0], x1: -F.butee_x, texte: 'au-delà de la butée', classe: 'butee' }, { x0: F.butee_x, x1: marge[1], texte: 'au-delà de la butée', classe: 'butee' });
    }
    return z;
  }

  /** La spec de graphique d'une grandeur : séries, repères, faisceau de tirages. */
  function specCourbes(F, G, opt) {
    if (!ecartPossible(F)) opt.ecart = null;  /* Cz(Cx), δm_eq en abscisse : des courbes sans abscisse commune */
    var par = opt.par, fix = Object.assign({}, conditions(F, par), opt.fixe || {}), confs = confsVues(F), series = [], bandes = [], ref = opt.ecart ? confRef(F) : null;
    if (ref && confs.indexOf(ref) < 0) confs = [ref].concat(confs);
    var dim = F.dims.filter(function (d) { return d.col === par; })[0];
    var vals = dim ? CFDI.valeurs(F.sources, par) : [null];
    if (dim && etat['v.' + par]) {
      var garde = etat['v.' + par].split(',').map(Number);
      vals = vals.filter(function (v) { return garde.indexOf(v) >= 0; });
    }
    var toutes = dim ? CFDI.valeurs(F.sources, par) : [], teintes = CFDI.couleursPalette(palette('courbes'), toutes);
    vals.forEach(function (v) {
      var cond = Object.assign({}, fix);
      if (dim) cond[par] = v;
      var lot = F.sources.filter(function (s) { return confs.indexOf(s.conf) >= 0; }).map(function (s) {
        var c = CFDI.courbe(s, F.x.col, G.col, cond), i = rangConf(s.conf);
        return { x: c.x, y: c.y, conf: s.conf, nom: (confs.length > 1 || !dim ? nomConf(s.conf) : '') + (dim ? (confs.length > 1 ? ' · ' : '') + valeurDim(dim, v) : ''),
                 couleur: dim ? teintes[toutes.indexOf(v)] : couleurConf(s.conf), tirets: TRAITS[i % TRAITS.length] };
      });
      if (opt.ecart && ref) {
        var base = lot.filter(function (s) { return s.conf === ref; })[0], seul = lot.length === 2 && !CMP();
        lot = lot.filter(function (s) { return s !== base; }).map(function (s) {
          var e = CFDI.ecart(base, s);
          return { x: e.x, y: e.y, conf: s.conf, nom: nomConf(s.conf) + ' − ' + nomConf(ref) + (dim ? ' · ' + valeurDim(dim, v) : ''),
                   couleur: dim ? s.couleur : seul ? '#333' : s.couleur, tirets: seul ? undefined : s.tirets };
        });
      }
      var nominaux = {};
      lot.forEach(function (s) {
        nominaux[s.conf] = { x: s.x, y: s.y };
        if (opt.nominal) s.y = s.y.map(function (y) { return CFDI.fini(y) ? 0 : null; });
        series.push(s);
      });
      (F.tirages || []).forEach(function (T) {
        if (opt.ecart || confs.indexOf(T.conf) < 0 || !T.col[G.col]) return;
        var c = CFDI.valeurs([T], 'tirage').map(function (n) { return CFDI.courbe(T, F.x.col, G.col, Object.assign({ tirage: n }, cond)); });
        if (opt.nominal) c = c.map(function (k) { return CFDI.ecart(nominaux[T.conf], k); });
        var b = CFDI.enveloppe(c, 2), coul = dim ? teintes[toutes.indexOf(v)] : couleurConf(T.conf);
        c.forEach(function (k) { series.unshift({ x: k.x, y: k.y, couleur: coul, largeur: 0.7, opacite: 0.28, muette: true, nom: '' }); });
        bandes.push({ x: b.x, bas: b.bas, haut: b.haut, couleur: coul, opacite: 0.16 });
      });
    });
    if (!opt.ecart && !opt.nominal) {
      ajoutsDe(F, 'courbe').forEach(function (a, k) {
        var c = CFDI.courbeAjout(a, F.x.col, G.col);
        if (c.x.length) series.push({ x: c.x, y: c.y, nom: '✚ ' + E(a.nom), couleur: COULEURS_AJOUT[k % COULEURS_AJOUT.length], tirets: '6 3', largeur: 2.4 });
      });
    }
    /* la coupe de l'abscisse, puis le tronçon principal de chaque courbe : sur les courbes, les faisceaux, les bandes */
    var k = coupeDe('cde', 'ca'), principale = etat.pp === '1';
    if (k || principale) {
      series = series.map(function (s) {
        var c = k ? CFDI.couper(s, k[0], k[1]) : { x: s.x, y: s.y };
        return Object.assign({}, s, principale ? CFDI.principale(c) : c);
      });
      bandes = bandes.map(function (b) {
        var i = b.x.map(function (_, j) { return j; }).filter(function (j) { return !k || ((k[0] === null || b.x[j] >= k[0] - 1e-9) && (k[1] === null || b.x[j] <= k[1] + 1e-9)); });
        return Object.assign({}, b, { x: i.map(function (j) { return b.x[j]; }), bas: i.map(function (j) { return b.bas[j]; }), haut: i.map(function (j) { return b.haut[j]; }) });
      });
    }
    /* la valeur de chaque courbe en x0 (nz = 1) : un point sur la courbe, et le tableau sous le graphique */
    var lus = [], points = [];
    if (F.valeur_x && !opt.ecart && !opt.nominal) {
      series.forEach(function (s) {
        if (s.muette) return;
        var v = CFDI.premierPassage(s.x, s.y, F.valeur_x[0]);
        lus.push({ nom: s.nom, couleur: s.couleur, tirets: s.tirets, v: v });
        if (v !== null) points.push({ x: F.valeur_x[0], y: v, couleur: s.couleur });
      });
    }
    var xs = [];
    series.forEach(function (s) { xs = xs.concat(s.x); });
    /* un repère vertical (nz = 1) reste dans le cadre, même hors de portée des courbes */
    var reperesX = F.reperes_x || [], bords = xs.length ? CFDI.etendue(xs, 0) : null;
    if (bords && reperesX.some(function (r) { return r[0] < bords[0] || r[0] > bords[1]; })) {
      xs = xs.concat(reperesX.map(function (r) { return r[0]; }));
      if (!opt.zx) opt.zx = CFDI.etendue(xs, 0.03);
    }
    var ext = CFDI.etendue(xs, F.iso_finesse ? 0.03 : 0), ecart = !!opt.ecart || !!opt.nominal;
    if (F.iso_finesse && !opt.zx) opt.zx = ext;
    return {
      largeur: opt.largeur, hauteur: opt.hauteur, compact: opt.compact,
      x: { titre: opt.compact ? F.x.symbole + unite(F.x.unite) : titreAxe(F.x), min: opt.zx ? opt.zx[0] : undefined, max: opt.zx ? opt.zx[1] : undefined },
      y: { titre: (opt.nominal ? 'Écart au nominal, ' : ecart ? 'Écart de ' : '') + (opt.compact ? G.symbole + unite(G.unite) : titreAxe(G)), min: opt.zy ? opt.zy[0] : undefined, max: opt.zy ? opt.zy[1] : undefined },
      series: series, bandes: bandes, zones: zonesX(F, ext).concat(!ecart && F.butees_y && F.butees_y[G.cle] ?
        [{ y0: F.butees_y[G.cle], y1: 1e6, texte: 'au-delà de la butée', classe: 'butee' }, { y0: -1e6, y1: -F.butees_y[G.cle], texte: 'au-delà de la butée', classe: 'butee' }] : []),
      hlignes: ecart ? [] : (G.reperes || []).filter(function (r) { return r[0] !== 0 && (!CMP() || r[2] === etatMasse().nom); }).map(function (r) { return { v: r[0], texte: r[1] }; }),
      obliques: F.iso_finesse && !ecart ? [1, 2, 3, 4, 6, 8, 10].map(function (f) { return { pente: f, texte: 'f = ' + f }; }) : [],
      vlignes: reperesX.map(function (r) { return { v: r[0], texte: r[1] }; }), epingles: opt.epingles || [],
      points: points, lus: lus, troncons: series.some(function (s) { return !s.muette && CFDI.troncons(s).length > 1; })
    };
  }

  /** Une coupe [bas, haut] lue dans le hash (`de`, `a`) ; une borne vide n'en est pas une ; null sans coupe. */
  function coupeDe(de, a) {
    function lu(k) { var v = CFDI.lireNombre(etat[k] || ''); return etat[k] && isFinite(v) ? v : null; }
    var c = [lu(de), lu(a)];
    return c[0] === null && c[1] === null ? null : c;
  }

  /** « Couper X de … à … » : deux cases du hash, et le retour à toute l'étendue. */
  function commandeCoupe(d, de, a, titre) {
    var actif = coupeDe(de, a), r = {};
    r[de] = null; r[a] = null;
    return '<div class="commande"><span class="nom-commande">' + E(titre || 'Couper') + ' ' + d.symbole + '</span> de <input data-hash="' + de + '" type="text" inputmode="decimal" size="5" value="' +
      E(etat[de] || '') + '"> à <input data-hash="' + a + '" type="text" inputmode="decimal" size="5" value="' + E(etat[a] || '') + '"> ' + E(d.unite && d.unite !== '-' ? d.unite : '') +
      (actif ? ' ' + bouton('tout', r, false, 'Toute l’étendue') : '') + '</div>';
  }

  /** Les valeurs d'une dimension montrées en panneaux : celles du hash, sinon quatre réparties sur la grille. */
  function valeursPanneaux(F, col) {
    var v = CFDI.valeurs(F.sources, col);
    if (etat['v.' + col]) {
      var garde = etat['v.' + col].split(',').map(Number);
      return v.filter(function (x) { return garde.indexOf(x) >= 0; });
    }
    if (v.length <= 4) return v;
    return CFDI.unique([0, 1, 2, 3].map(function (k) { return v[Math.round(k * (v.length - 1) / 3)]; }));
  }

  /** Le tableau des valeurs lues en x0 (nz = 1) : une ligne par courbe, l'écart à la première. */
  function tableauLu(F, lus, unite_) {
    var vus = lus.filter(function (l) { return l.v !== null; });
    if (!vus.length) return '<p class="note">Aucune courbe n’atteint ' + E(F.valeur_x[1]) + '.</p>';
    var ref = vus[0].v;
    return '<table class="liste lu-x0"><tr><th>Courbe</th><th>À ' + E(F.valeur_x[1]) + '</th>' + (vus.length > 1 ? '<th>Écart à « ' + vus[0].nom.replace(/<[^>]*>/g, '') + ' »</th>' : '') + '</tr>' +
      lus.map(function (l) {
        return '<tr><td><span class="pastille" style="background:' + E(l.couleur) + '"></span> ' + (l.nom || '—') + '</td><td class="nombre">' +
          (l.v === null ? '<span class="discret">non atteint</span>' : nb(l.v, 4) + (unite_ && unite_ !== '-' ? ' ' + E(unite_) : '')) + '</td>' +
          (vus.length > 1 ? '<td class="nombre">' + (l.v === null ? '' : CFDI.texteEcart(ref, l.v)) + '</td>' : '') + '</tr>';
      }).join('') + '</table>';
  }

  function ajoutsDe(F, genre) { return ((U && U.ajouts[F.id]) || []).filter(function (a) { return a.genre === genre; }); }

  /**
   * Les boutons des grandeurs, une ligne par groupe (coefficients statiques, amortissements…) ;
   * une grandeur identiquement nulle reste choisissable, grisée, son motif au survol.
   */
  function boutonsGrandeurs(F, G, tous, effacer) {
    var groupes = [], par = {};
    F.grandeurs.forEach(function (x) {
      var k = x.groupe || '';
      if (!par[k]) { par[k] = []; groupes.push(k); }
      par[k].push(x);
    });
    function puce(x) {
      var m = Object.assign({ g: x.cle, gg: null }, effacer);
      return bouton(x.symbole, m, G && G.cle === x.cle, x.nom + (x.vide ? ' — ' + x.vide : '')).replace('class="puce', 'class="puce' + (x.vide ? ' vide' : ''));
    }
    if (groupes.length < 2) {
      return [groupe('Grandeur', (tous ? [bouton('Toutes', Object.assign({ g: null, gg: null, zx: null, zy: null }, effacer), !G)] : []).concat(F.grandeurs.map(puce)))];
    }
    var o = tous ? [groupe('Grandeurs', [bouton('Toutes', Object.assign({ g: null, gg: null, zx: null, zy: null }, effacer), !G && !etat.gg)].concat(groupes.map(function (k) {
      return bouton(E(k || 'Autres'), Object.assign({ g: null, gg: k, zx: null, zy: null }, effacer), !G && etat.gg === k, 'Toutes les grandeurs du groupe');
    })))] : [];
    groupes.forEach(function (k) { o.push(groupe(E(k || 'Autres'), par[k].map(puce))); });
    return o;
  }

  function legende(series) {
    var u = series.filter(function (s) { return !s.muette; });
    if (u.length < 2) return u.length && u[0].nom ? '<div class="legende"><span class="cle">' + u[0].nom + '</span></div>' : '';
    return '<div class="legende">' + u.map(function (s) {
      return '<span class="cle"><svg width="28" height="8"><line x1="0" y1="4" x2="28" y2="4" stroke="' + E(s.couleur) + '" stroke-width="2.4" stroke-dasharray="' + E(s.tirets || '') + '"/></svg><span>' + s.nom + '</span></span>';  /* un bloc : un <sub> ne devient pas un élément du flex */
    }).join('') + '</div>';
  }

  /** Place un graphique dans la page ; sa lecture au curseur est branchée après l'écriture du HTML. */
  function poser(spec, options) {
    var gr = CFDI.graphique(spec);
    graphes.push({ gr: gr, spec: spec, options: options || {} });
    return '<div class="trace" data-graphe="' + (graphes.length - 1) + '">' + gr.svg + '</div>';
  }

  /** L'engin de profil et ses repères, dans sa boîte. */
  function engin(marques, L) {
    var svg = CFDI.silhouette(D.silhouette, marques, L);
    graphes.push({ image: svg, marques: marques });
    return '<div class="boite"><div class="trace" data-graphe="' + (graphes.length - 1) + '">' + svg + '</div></div>';
  }

  function texteConditions(F, sauf, aussi) {
    var c = conditions(F, sauf);
    return (CMP() ? [E(etatMasse().libelle)] : []).concat(F.dims.filter(function (d) { return d.col !== sauf && d.col !== aussi; }).map(function (d) { return valeurDim(d, c[d.col]); })).join(' · ');
  }

  /** Une famille dont des courbes sont rompues (plusieurs plages d'équilibre) : des abscisses vides dans ses tables. */
  function rompue(F) {
    return F.sources.some(function (s) { return (s.col[F.x.col] || []).some(function (v) { return v === null; }); });
  }

  function cleV(col) { var m = {}; m['v.' + col] = null; return m; }

  function noteCoupe(F) {
    var k = coupeDe('cde', 'ca'), t = [];
    if (k) t.push('Coupée à ' + F.x.symbole + (k[0] !== null ? ' ≥ ' + nb(k[0]) : '') + (k[0] !== null && k[1] !== null ? ' et' : '') + (k[1] !== null ? ' ≤ ' + nb(k[1]) : '') + '.');
    if (etat.pp === '1') t.push('Plage principale seule : de chaque courbe, le tronçon continu qui contient ' + F.x.symbole + ' = 0 ou en passe le plus près.');
    return t.length ? '<p class="note">' + t.join(' ') + '</p>' : '';
  }

  /** Une grandeur, un panneau par valeur d'une condition (quatre Mach, par exemple), échelle verticale commune. */
  function vuePanneaux(F, G, par, d, cond, zx, zy) {
    var vals = valeursPanneaux(F, d.col), L = largeur(1500), n = IMPRESSION ? 2 : L > 1080 ? Math.min(vals.length, 3) : L > 680 ? 2 : 1;
    var w = Math.floor((L - 14 * (n - 1)) / n) - 14, o = [];
    var specs = vals.map(function (v) {
      var f = {};
      f[d.col] = v;
      return specCourbes(F, G, { par: par, fixe: f, ecart: etat.ecart, nominal: F.tirages && etat.nominal, compact: true, largeur: w, hauteur: Math.round(w * 0.66), zx: zx, zy: zy });
    });
    /* une échelle commune : sans elle, deux panneaux voisins ne se comparent pas */
    var ys = [], xs = [];
    specs.forEach(function (sp) {
      sp.series.forEach(function (t) { ys = ys.concat(t.y); xs = xs.concat(t.x); });
      sp.points.forEach(function (q) { ys.push(q.y); });
    });
    var ey = zy || (ys.some(CFDI.fini) ? CFDI.etendue(ys, 0.04) : null), ex = zx || (xs.some(CFDI.fini) ? CFDI.etendue(xs, 0) : null);
    specs.forEach(function (sp) {
      if (ey) { sp.y.min = ey[0]; sp.y.max = ey[1]; }
      if (ex && sp.x.min === undefined) { sp.x.min = ex[0]; sp.x.max = ex[1]; }
    });
    VUE.figure.sous = cond;
    o.push('<p class="sous">' + [cond, E(G.note || '')].filter(Boolean).join(' · ') + '</p>' + legende(specs[0].series));
    o.push('<div class="mosaique">' + specs.map(function (sp, i) {
      var t = valeurDim(d, vals[i]);
      return '<section class="vignette"><h4>' + t + '</h4>' + poser(sp, { F: F, titre: t }) + '</section>';
    }).join('') + '</div>' + piedHTML(F, G.cle, confsVues(F)));
    if (F.valeur_x) {
      var lus = [];
      specs.forEach(function (sp, i) { sp.lus.forEach(function (l) { lus.push(Object.assign({}, l, { nom: valeurDim(d, vals[i]) + (l.nom ? ' · ' + l.nom : '') })); }); });
      if (lus.length) o.push('<h3>À ' + E(F.valeur_x[1]) + '</h3>' + tableauLu(F, lus, G.unite));
    }
    o.push('<p class="note">Une échelle verticale pour tous les panneaux.' + '</p>' + noteCoupe(F));
    exporter = { nom: F.id + '_' + G.cle + '_' + d.col, texte: function (sep) {
      return specs.map(function (sp, i) {
        return '# ' + texteNu(valeurDim(d, vals[i])) + '\n' + CFDI.texteCourbes(F.x.col, sp.series.filter(function (t) { return !t.muette; }).map(function (t) { return { x: t.x, y: t.y, nom: texteNu(t.nom) }; }), sep);
      }).join('\n');
    } };
    o.push(fichiersVus(F, G, par));
    return o.join('');
  }

  /** « Toutes les grandeurs » d'une famille lue en x0 : une ligne par grandeur, une colonne par courbe. */
  function tableauToutesLu(F, grandeurs, par, w) {
    var lignes = grandeurs.map(function (x) {
      return { G: x, lus: specCourbes(F, x, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, compact: true, largeur: w, hauteur: 100 }).lus };
    }).filter(function (l) { return l.lus.some(function (k) { return k.v !== null; }); });
    if (!lignes.length) return '';
    var noms = lignes[0].lus.map(function (k) { return k.nom; });
    return '<h3>À ' + E(F.valeur_x[1]) + '</h3><div class="defile"><table class="liste lu-x0"><tr><th>Grandeur</th>' + noms.map(function (k) { return '<th>' + (k || '—') + '</th>'; }).join('') +
      (noms.length > 1 ? '<th>Écart</th>' : '') + '</tr>' + lignes.map(function (l) {
        var v = l.lus.map(function (k) { return k.v; }), u = l.G.unite && l.G.unite !== '-' ? ' ' + E(l.G.unite) : '';
        return '<tr><td>' + l.G.symbole + '</td>' + v.map(function (x) { return '<td class="nombre">' + (x === null ? '<span class="discret">—</span>' : nb(x, 4) + u) + '</td>'; }).join('') +
          (noms.length > 1 ? '<td class="nombre">' + (v[0] !== null && v[v.length - 1] !== null ? CFDI.texteEcart(v[0], v[v.length - 1]) : '') + '</td>' : '') + '</tr>';
      }).join('') + '</table></div>' + (noms.length > 1 ? '<p class="note">Écart : dernière courbe par rapport à la première.</p>' : '');
  }

  function commandes(F, G) {
    var o = [], confs = confsVues(F), ajoutees = {};
    if (F.grandeurs.length > 1) o.push('<div class="grandeurs">' + boutonsGrandeurs(F, G, true, { zy: null }).join('') + '</div>');
    ajoutsDe(F, 'valeur').forEach(function (a) { ajoutees[a.dim + '=' + a.valeur] = 1; });
    function libelleValeur(d, x) { return nomValeur(d, x) + (ajoutees[d.col + '=' + x] ? '*' : ''); }
    var par = etat.par && F.dims.some(function (d) { return d.col === etat.par; }) ? etat.par : 'conf';
    F.dims.forEach(function (d) {
      var v = CFDI.valeurs(F.sources, d.col);
      if (v.length < 2) return;
      if (G && etat.pan === d.col && par !== d.col) {
        var montre = valeursPanneaux(F, d.col);
        o.push(groupe(d.symbole + unite(d.unite) + ' · panneaux', v.map(function (x) {
          var m = {}, suite = montre.indexOf(x) >= 0 ? montre.filter(function (y) { return y !== x; }) : montre.concat([x]).sort(function (a, b) { return a - b; });
          m['v.' + d.col] = suite.length ? suite.join(',') : null;
          return bouton(libelleValeur(d, x), m, montre.indexOf(x) >= 0, ajoutees[d.col + '=' + x] ? 'Calculé depuis le site' : '');
        }).concat([bouton('un seul panneau', Object.assign({ pan: null }, cleV(d.col)), false, 'Fixer ' + d.col)])));
        return;
      }
      if (par === d.col) {
        var garde = etat['v.' + d.col] ? etat['v.' + d.col].split(',').map(Number) : v;
        o.push(groupe(d.symbole + unite(d.unite), v.map(function (x) {
          var m = {}, suite = garde.indexOf(x) >= 0 ? garde.filter(function (y) { return y !== x; }) : garde.concat([x]);
          m['v.' + d.col] = suite.length && suite.length < v.length ? suite.join(',') : null;
          return bouton(libelleValeur(d, x), m, garde.indexOf(x) >= 0, ajoutees[d.col + '=' + x] ? 'Calculé depuis le site' : '');
        }).concat([bouton('une seule valeur', { par: null, zy: null }, false, 'Fixer ' + d.col)])));
      } else {
        var c = conditions(F, par)[d.col];
        o.push(groupe(d.symbole + unite(d.unite), v.map(function (x) { var m = {}; m[d.col] = x; return bouton(libelleValeur(d, x), { d: m }, x === c, ajoutees[d.col + '=' + x] ? 'Calculé depuis le site' : ''); })
          .concat([bouton('superposer', Object.assign({ par: d.col, zy: null }, etat.pan === d.col ? { pan: null } : {}), false, 'Une courbe par valeur')])
          .concat(G ? [bouton('panneaux', Object.assign({ pan: d.col, zy: null }, cleV(d.col)), false, 'Un graphique par valeur, côte à côte, même échelle')] : [])));
      }
    });
    if (CMP()) o = o.concat(groupesComparaison(F, true));
    else if (F.sources.length > 1) {
      var b = F.sources.map(function (s) {
        var vu = confs.indexOf(s.conf) >= 0, suite = vu ? confs.filter(function (c) { return c !== s.conf; }) : confs.concat([s.conf]);
        return bouton(E(nomConf(s.conf)), { conf: suite.length && suite.length < F.sources.length ? suite.join(',') : null }, vu);
      });
      if (ecartPossible(F)) b.push(bouton('Écart', { ecart: etat.ecart ? null : '1', conf: null, zy: null }, !!etat.ecart, nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf)));
      o.push(groupe('Configuration', b));
    }
    if (F.tirages) o.push(groupe('Tirages', [bouton('Valeurs', { nominal: null, zy: null }, !etat.nominal), bouton('Écarts au nominal', { nominal: '1', zy: null }, !!etat.nominal)]));
    o.push(commandeCoupe(F.x, 'cde', 'ca'));
    if (rompue(F) || etat.pp === '1') {
      o.push(groupe('Plages', [bouton('Toutes', { pp: null }, etat.pp !== '1'), bouton('Plage principale', { pp: '1', zy: null }, etat.pp === '1',
        'De chaque courbe, le tronçon continu qui contient ' + texteNu(F.x.symbole) + ' = 0 ou en passe le plus près')]));
    }
    o.push(choixPalette('courbes'));
    return '<div class="commandes">' + o.join('') + '</div>';
  }

  function enTete(F, G) {
    var s = (D.sections || []).filter(function (x) { return x.cle === F.section; })[0];
    return '<p class="fil">' + E(s ? s.titre : '') + '</p><h2>' + E(F.titre) + (G && F.grandeurs.length > 1 ? ' : ' + E(G.nom) : '') + '</h2>' +
      (F.cree && !IMPRESSION ? '<p class="sous ecran">Figure composée depuis le site. <a href="#page=creer&s=' + encodeURIComponent(F.section) + '&modele=' + encodeURIComponent(F.id) + '">En composer une autre à partir d’elle</a> · ' +
        '<button class="petit" data-action="retirer-creation" data-id="' + E(F.id) + '">retirer</button></p>' : '');
  }

  /** Le pied d'une figure : CDG et entrées constantes ; noté dans VUE pour l'image, le PDF et Word. */
  function piedHTML(F, cles, confs) {
    if (!F.pied && !F._pied) F._pied = CFDI.piedDeRecettes(F, nomConf);
    VUE.pied = CFDI.pied(F.pied || F._pied, cles, confs);
    return VUE.pied.length ? '<p class="pied">' + VUE.pied.map(E).join('<br>') + '</p>' : '';
  }

  function zoom(cle) {
    var v = (etat[cle] || '').split(',').map(Number);
    return v.length === 2 && v[0] < v[1] ? v : null;
  }

  function vueCourbes(F) {
    var G = F.grandeurs.length === 1 ? F.grandeurs[0] : F.grandeurs.filter(function (x) { return x.cle === etat.g; })[0];
    var par = etat.par && F.dims.some(function (d) { return d.col === etat.par; }) ? etat.par : null;
    var dimPan = G && etat.pan !== par ? F.dims.filter(function (d) { return d.col === etat.pan && CFDI.valeurs(F.sources, d.col).length > 1; })[0] : null;
    var o = [enTete(F, G), commandes(F, G)], cond = texteConditions(F, par, dimPan ? dimPan.col : null);
    VUE = { titre: F.titre + (G ? ' : ' + G.nom : etat.gg ? ' : ' + etat.gg : '') + (cond ? ' — ' + cond.replace(/<[^>]*>/g, '') : ''), section: F.section,
            epinglable: !!G, figure: { titre: G ? G.symbole + ' vs. ' + F.x.symbole : E(F.titre + (etat.gg ? ' : ' + etat.gg : '')), sous: cond } };
    o.push(panneauCalcul(F));
    if (!G) {
      var L = largeur(1500), n = L > 1080 ? 3 : L > 680 ? 2 : 1, w = Math.floor((L - 14 * (n - 1)) / n) - 14, premiere = null;
      var choisies = F.grandeurs.filter(function (x) { return !etat.gg || (x.groupe || '') === etat.gg; });
      var nulles = choisies.filter(function (x) { return x.vide; });
      var h = choisies.filter(function (x) { return !x.vide; }).map(function (x) {
        var sp = specCourbes(F, x, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, compact: true, largeur: w, hauteur: Math.round(w * 0.66) });
        premiere = premiere || sp;
        return '<section class="vignette"><h4><a href="' + E(chaine(avec({ g: x.cle }))) + '">' + E(x.nom) + '</a></h4>' + poser(sp, { F: F, titre: E(x.nom) }) + '</section>';
      });
      o.push((cond ? '<p class="sous">' + cond + '</p>' : '') + (premiere ? legende(premiere.series) : '') + '<div class="mosaique">' + h.join('') + '</div>' + piedHTML(F, choisies.filter(function (x) { return !x.vide; }).map(function (x) { return x.cle; }), confsVues(F)));
      if (F.valeur_x && premiere && premiere.lus.length) o.push(tableauToutesLu(F, choisies.filter(function (x) { return !x.vide; }), par, w));
      if (nulles.length) {
        o.push('<p class="note">Sans courbe ici : ' + nulles.map(function (x) {
          return '<a href="' + E(chaine(avec({ g: x.cle, gg: null }))) + '">' + x.symbole + '</a> (' + E(x.vide) + ')';
        }).join(', ') + '.</p>');
      }
      exporter = { nom: F.id + (etat.gg ? '_' + etat.gg : ''), texte: function (sep) {
        return graphes.filter(function (k) { return k.spec && k.spec.series; }).map(function (k) {
          return '# ' + texteNu(k.options.titre) + '\n' + CFDI.texteCourbes(F.x.col, k.spec.series.filter(function (t) { return !t.muette; }).map(function (t) { return { x: t.x, y: t.y, nom: texteNu(t.nom) }; }), sep);
        }).join('\n');
      } };
      o.push('<p class="note ecran">Cliquer sur un titre agrandit la courbe et donne ses valeurs.</p>');
      return o.join('');
    }
    var zx = zoom('zx'), zy = zoom('zy'), W = largeur(1100);
    if (dimPan) return o.join('') + vuePanneaux(F, G, par, dimPan, cond, zx, zy);
    var spec = specCourbes(F, G, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, largeur: W, hauteur: Math.round(Math.min(560, W * 0.52)), zx: zx, zy: zy,
                                   epingles: CFDI.epinglesDe(U, CFDI.cleVue(etat)) });
    var utiles = spec.series.filter(function (s) { return !s.muette; });
    if (G.vide) {
      o.push('<p class="alerte">' + G.symbole + ' : ' + E(G.vide) + ' dans cette famille — le modèle ne le calcule pas, ou il ne dépend pas de ces entrées.</p>');
    } else if (!utiles.some(function (s) { return s.y.some(CFDI.fini); })) {
      o.push('<p class="alerte">Aucune valeur ici : ce point n’est pas calculable (hors domaine, ou sans équilibre).</p>');
    }
    o.push('<p class="sous">' + [cond, E(G.note || '')].filter(Boolean).join(' · ') + '</p>' + legende(spec.series));
    o.push('<div class="boite">' + poser(spec, { F: F, zoom: true }) + '</div>' + piedHTML(F, G.cle, confsVues(F)));
    if (F.valeur_x && spec.lus.length) o.push('<h3>À ' + E(F.valeur_x[1]) + '</h3>' + tableauLu(F, spec.lus, G.unite));
    o.push('<p class="note"><span class="ecran">Glisser sur la courbe pour zoomer' + (zx || zy ? ' · <a href="' + E(chaine(avec({ zx: null, zy: null }))) + '">revenir à la vue entière</a>' : '') + '</span>' +
           (F.tirages && !etat.ecart ? '<span class="ecran"> · </span>Traits fins : un tirage chacun ; bande : moyenne ± 2 écarts-types des tirages.' : '') + '</p>' + noteCoupe(F));
    var nue = utiles.map(function (s) { return { x: s.x, y: s.y, nom: s.nom.replace(/<[^>]*>/g, '') }; });
    o.push(valeurs(F.x.col, F.x.symbole, utiles, nue, F.id + '_' + G.cle));
    o.push(fichiersVus(F, G, par));
    return o.join('');
  }

  var exporter = null;
  function texteNu(h) { var z = document.createElement('i'); z.innerHTML = String(h || ''); return z.textContent; }
  function valeurs(colx, symx, series, nue, nom) {
    exporter = { texte: function (sep) { return CFDI.texteCourbes(colx, nue, sep); }, nom: nom };
    var xs = CFDI.valeurs(series.map(function (s) { return { col: { x: s.x } }; }), 'x');
    if (xs.length > 400 || series.length > 24) return '';
    var rangs = series.map(function (s) { var o = {}; s.x.forEach(function (x, i) { o[x] = s.y[i]; }); return o; });
    return '<details class="valeurs"><summary>Valeurs</summary><div class="defile"><table class="liste"><tr><th>' + symx + '</th>' +
      series.map(function (s) { return '<th>' + s.nom + '</th>'; }).join('') + '</tr>' + xs.map(function (x) {
        return '<tr><td class="nombre">' + nb(x, 6) + '</td>' + rangs.map(function (o) { return '<td class="nombre">' + nb(o[x], 5) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</table></div></details>';
  }
/** Copier ou enregistrer ce que montre la vue : ses valeurs, son image (celle du site, ou retracée par cfd-plot). */
  function barreFigure() {
    if (IMPRESSION || !graphes.length) return '';
    var o = ['<div class="outils barre-figure">'];
    if (exporter) o.push('<button data-action="copier">Copier les valeurs</button> <button data-action="csv">Enregistrer en CSV</button><span class="separe"></span>');
    o.push('<button data-action="copier-image">Copier l’image</button> <button data-action="png">PNG</button> <button data-action="svg">SVG</button>');
    if (SERVEUR) {
      o.push('<span class="separe"></span><span class="nom-commande">Format cfd-plot :</span><button data-action="cp-copier">Copier l’image</button> ' +
             '<button data-action="cp-png">PNG</button> <button data-action="cp-svg">SVG</button> <button data-action="cp-pdf">PDF</button>');
    }
    return o.join('') + '</div>';
  }

  function fichiersVus(F, G, par) {
    var liste = ((F.fichiers || {})[G.cle] || []).filter(function (f) { return !CMP() || f.etat === etatMasse().nom; });
    if (!liste.length || IMPRESSION) return '';
    var dim = F.dims.filter(function (d) { return d.col === par; })[0], montrees = dim ? CFDI.valeurs(F.sources, par) : [];
    if (dim && etat['v.' + par]) montrees = etat['v.' + par].split(',').map(Number);
    var vues = CFDI.figuresDeLaVue(liste, conditions(F, par), par, montrees);
    function nature(f) { return f.superpose ? 'planche superposée' : f.zoom ? 'zoom' : 'figure'; }
    return '<details class="valeurs figures"><summary>Figures du rapport pour cette vue (' + vues.length + (vues.length < liste.length ? ' sur ' + liste.length : '') + ')</summary>' +
      (vues.length ? '<div class="vignettes-figures">' + vues.slice(0, 12).map(function (f) {
        var u = E(encodeURI(f.chemin));
        return '<a class="figure-rapport" href="' + u + '" target="_blank" rel="noopener"><img src="' + u + '" alt="" loading="lazy"><span>' + E(nature(f)) + ' · ' +
               E(f.chemin.split('/').pop()) + '</span></a>';
      }).join('') + '</div>' + (vues.length > 12 ? '<p class="note">… et ' + (vues.length - 12) + ' autres.</p>' : '')
        : '<p class="note">Aucune figure du rapport à ces conditions (valeur ajoutée depuis le site, ou condition non tracée).</p>') +
      '<ul class="fichiers">' + vues.map(function (f) { return '<li><a href="' + E(encodeURI(f.chemin)) + '">' + E(f.chemin) + '</a></li>'; }).join('') + '</ul></details>';
  }

  /* ---------------------------------------------------------------- cartes */

  function vueCarte(F) {
    var G = F.grandeurs.filter(function (x) { return x.cle === etat.g; })[0] || F.grandeurs.filter(function (x) { return !x.vide; })[0] || F.grandeurs[0];
    var o = [enTete(F, G)], b = [];
    VUE = { titre: F.titre + ' : ' + G.nom, section: F.section, epinglable: true, figure: { titre: E(G.nom) + ', ' + G.symbole, sous: CMP() ? E(etatMasse().libelle) : '' } };
    if (F.grandeurs.length > 1) b.push('<div class="grandeurs">' + boutonsGrandeurs(F, G, false, { iso: null, ecb: null, ech: null, eca: null }).join('') + '</div>');
    var S = F.sources, ref = confRef(F), ecart = ecartPossible(F) && etat.ecart === '1';
    if (CMP()) {
      var vus = confsVues(F);
      if (ecart && vus.indexOf(ref) < 0) vus = vus.concat([ref]);
      S = S.filter(function (s) { return vus.indexOf(s.conf) >= 0; });
      VUE.titre += ' — ' + etatMasse().libelle;
      b = b.concat(groupesComparaison(F, true));
    } else if (ecartPossible(F)) b.push(groupe('Panneau d’écart', [bouton('Afficher', { ecart: ecart ? null : '1' }, ecart, nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf))]));
    b.push('<div class="commande"><label class="nom-commande" for="iso">Iso-lignes à</label><input id="iso" data-hash="iso" type="text" size="12" placeholder="1 ; 2,5 ; 5" title="Une ou plusieurs valeurs, séparées par un point-virgule ou une espace" value="' + E(etat.iso || '') + '"> ' + E(G.unite === '-' ? '' : G.unite) +
      (etat.iso ? ' ' + bouton('couleurs calées dessus', { isoc: etat.isoc === '1' ? null : '1' }, etat.isoc === '1', 'La couleur change exactement à ces valeurs') + ' ' + bouton('aucune', { iso: null, isoc: null }, false, 'Retirer ces iso-lignes') : '') + '</div>');
    var duVehicule = G.echelle && etat.eca !== '1' ? G.echelle : [null, null], voulue = coupeDe('ecb', 'ech') || [null, null];
    b.push('<div class="commande"><span class="nom-commande">Échelle de couleurs</span> de <input data-hash="ecb" aria-label="Bas de l’échelle de couleurs" type="text" inputmode="decimal" size="5" placeholder="auto" value="' + E(etat.ecb || (duVehicule[0] === null ? '' : String(duVehicule[0]).replace('.', ','))) +
      '"> à <input data-hash="ech" aria-label="Haut de l’échelle de couleurs" type="text" inputmode="decimal" size="5" placeholder="auto" value="' + E(etat.ech || (duVehicule[1] === null ? '' : String(duVehicule[1]).replace('.', ','))) + '"> ' + E(G.unite === '-' ? '' : G.unite) +
      (etat.ecb || etat.ech || (G.echelle && etat.eca !== '1') ? ' ' + bouton('ajuster aux valeurs montrées', { ecb: null, ech: null, eca: G.echelle ? '1' : null }, false, 'L’échelle couvre ce que la carte montre, coupes comprises') : '') +
      (G.echelle && (etat.eca === '1' || etat.ecb || etat.ech) ? ' ' + bouton('celle de vehicule.yaml', { ecb: null, ech: null, eca: null }, false, 'figures.echelles') : '') + '</div>');
    b.push(groupe('Bandes', [5, 10, 15, 20].map(function (n) { return bouton(String(n), { bandes: n === 10 ? null : String(n) }, String(n) === (etat.bandes || '10'), 'Environ ' + n + ' bandes de couleur'); })));
    var avecPoints = F.sources.some(function (s) { return CFDI.pointsSurCarte((CONFS[s.conf] || {}).points, F.x.col, F.y.col).length; });
    if (avecPoints) b.push(groupe('Points de vol', [bouton('Montrer', { pv: etat.pv === '0' ? null : '0' }, etat.pv !== '0', 'Les points déclarés par configuration dans vehicule.yaml')]));
    var champQ = isoQ(F, G);
    b.push(commandeCoupe(F.x, 'cde', 'ca'));
    b.push(commandeCoupe(F.y, 'cyde', 'cya'));
    if (champQ) b.push(groupe('Pression dynamique', [bouton('Iso-q∞', { q: etat.q === '0' ? null : '0' }, etat.q !== '0', 'Lignes d’égale pression dynamique, en tirets')]));
    b.push(choixPalette('cartes'));
    o.push('<div class="commandes">' + b.join('') + '</div>' + (CMP() ? '<p class="sous">' + E(etatMasse().libelle) + '</p>' : ''));

    var kx = coupeDe('cde', 'ca') || [null, null], ky = coupeDe('cyde', 'cya') || [null, null];
    var grilles = S.map(function (s) { return CFDI.couperGrille(CFDI.grille(s, F.x.col, F.y.col, G.col, {}, 'Equilibre'), kx[0], kx[1], ky[0], ky[1]); });
    if (grilles.some(function (q) { return q.x.length < 2 || q.y.length < 2; })) {
      o.push('<p class="alerte">La coupe ne laisse pas deux nœuds sur chaque axe : rien à tracer.</p>');
      return o.join('');
    }
    var z = [];
    grilles.forEach(function (q) { q.z.forEach(function (l) { z = z.concat(l); }); });
    var fin = z.filter(CFDI.fini), change = fin.some(function (v) { return v < 0; }) && fin.some(function (v) { return v > 0; });
    var isosLues = CFDI.lireListe(etat.iso), bornes = [0, 1].map(function (i) { return voulue[i] !== null ? voulue[i] : duVehicule[i]; });
    if (etat.iso && !isosLues) o.push('<p class="alerte ecran">Iso-lignes illisibles : « ' + E(etat.iso) + ' ». Donner des nombres, par exemple « 1 ; 2,5 ; 5 ».</p>');
    if (bornes[0] !== null && bornes[1] !== null && bornes[0] >= bornes[1]) o.push('<p class="alerte ecran">Échelle de couleurs : le bas doit être inférieur au haut ; l’échelle automatique est gardée.</p>');
    var ech = CFDI.echelleCarte(z, { signe: !!G.signe && change, bas: bornes[0], haut: bornes[1], bandes: Number(etat.bandes) || 10, isos: etat.isoc === '1' ? isosLues || [] : [] });
    var signe = ech.signe, N = ech.niveaux, L = largeur(1500), np = S.length + (ecart ? S.length - 1 : 0);
    var cols = IMPRESSION ? Math.min(np, 2) : L > 1250 ? Math.min(np, 3) : L > 720 ? Math.min(np, 2) : 1, w = Math.min(620, Math.floor((L - 14 * (cols - 1)) / cols) - 14);
    var Q = grilles[0], cx = etat.cx === undefined ? Q.x[Math.floor(Q.x.length / 2)] : Number(etat.cx), cy = etat.cy === undefined ? Q.y[Math.floor(Q.y.length / 3)] : Number(etat.cy);
    function borne(v, t) { return Math.max(t[0], Math.min(t[t.length - 1], v)); }
    cx = borne(cx, Q.x); cy = borne(cy, Q.y);  /* une coupe peut laisser le curseur dehors */
    /* en comparaison, une limite (nz admissible, butée) est celle d'un modèle : i[2] */
    var remarquables = G.isos || [], accord = remarquables.every(function (i) { return i[0] === remarquables[0][0]; });
    if (!accord) remarquables = remarquables.filter(function (i) { return !i[2] || S.some(function (s) { return nomConf(s.conf) === i[2]; }); });
    function texteIso(i) { return i[1] + (i[2] && !accord ? ' (' + i[2] + ')' : ''); }
    var isos = remarquables.map(function (i) { return { v: i[0], texte: i[1], modele: i[2] }; });
    (isosLues || []).slice().reverse().forEach(function (v) { isos.unshift({ v: v, texte: nb(v) }); });
    var epingles = CFDI.epinglesDe(U, CFDI.cleVue(etat));
    function panneau(q, niv, sg, titre, iso2, lire, points) {
      var spec = { largeur: w, hauteur: Math.round(w * 0.78), G: q, niveaux: niv, signe: sg, palette: palette('cartes'), isos: iso2, curseur: { x: cx, y: cy }, epingles: epingles, points: points || [], deborde: points ? ech.deborde : null,
                   champs: champQ && etat.q !== '0' && !/^Écart/.test(titre) ? [champQ] : [],
                   x: { titre: F.x.symbole + unite(F.x.unite) }, y: { titre: F.y.symbole + unite(F.y.unite) }, barre: titreAxe(G) };
      var c = CFDI.carte(spec);
      graphes.push({ carte: c, spec: spec, q: q, F: F, G: G, titre: E(titre) });
      return '<section class="vignette"><h4>' + E(titre) + '</h4><div class="trace" data-graphe="' + (graphes.length - 1) + '">' + c.svg + '</div><p class="lu">' +
             nb(lire) + (CFDI.fini(lire) && G.unite !== '-' ? ' ' + E(G.unite) : '') + ' <span class="discret">au curseur</span></p></section>';
    }
    if (!fin.length) {
      o.push('<p class="alerte">' + (G.vide ? G.symbole + ' : ' + E(G.vide) + ' sur cette carte.' : 'Aucune valeur calculable sur cette carte.') + '</p>');
      return o.join('');
    }
    var echelle = CFDI.echelleCouleurs(N, signe, titreAxe(G), Math.min(640, L), palette('cartes'), ech.deborde);
    graphes.push({ image: echelle });
    o.push(echelle);
    o.push('<div class="mosaique cartes-' + cols + '">' + S.map(function (s, i) {
      return panneau(grilles[i], N, signe, nomConf(s.conf), isos.filter(function (l) { return !l.modele || l.modele === nomConf(s.conf); }), CFDI.bilineaire(grilles[i], cx, cy),
                     etat.pv === '0' ? [] : CFDI.pointsSurCarte((CONFS[s.conf] || {}).points, F.x.col, F.y.col));
    }).join('') + (ecart ? (function () {
      /* chaque autre source moins la référence, tous les écarts sur la même échelle */
      var i0 = S.map(function (s) { return s.conf; }).indexOf(ref), autres = S.map(function (_, i) { return i; }).filter(function (i) { return i !== i0; }), ze = [];
      var e = autres.map(function (i) { return CFDI.ecartGrilles(grilles[i0], grilles[i]); });
      e.forEach(function (g1) { g1.z.forEach(function (l) { ze = ze.concat(l); }); });
      return autres.map(function (i, k) {
        return panneau(e[k], CFDI.niveaux(ze, true), true, 'Écart : ' + nomConf(S[i].conf) + ' − ' + nomConf(ref), [], CFDI.bilineaire(e[k], cx, cy));
      }).join('');
    })() : '') + '</div>');
    o.push('<p class="note">' + [F.manquant ? 'Pointillés : ' + E(F.manquant) : '', F.non_equilibre ? 'croisillons : ' + E(F.non_equilibre) : '',
      isos.length && remarquables.length ? 'trait épais : ' + CFDI.unique(remarquables.map(function (i) { return E(texteIso(i)); })).join(', ') : '',
      champQ && etat.q !== '0' ? 'tirets : iso-pression dynamique q∞ (nz max = q∞·S·C<sub>z,max</sub>/(m·g<sub>0</sub>) : les iso-n<sub>z</sub> les suivent)' : '',
      avecPoints && etat.pv !== '0' ? (F.y.col === 'altitude' || F.x.col === 'altitude' ? 'étoiles jaunes : points de vol de la configuration' : 'traits jaunes : Mach des points de vol') : '',
      ech.deborde[0] || ech.deborde[1] ? 'au-delà de l’échelle : la couleur du bord' : ''
      ].filter(Boolean).join(' · ') + '</p><p class="note ecran">Cliquer sur une carte place le curseur des coupes.</p>' + piedHTML(F, G.cle, S.map(function (s) { return s.conf; })));

    exporter = { nom: F.id + '_' + G.cle, texte: function (sep) {
      return graphes.filter(function (k) { return k.carte; }).map(function (k) { return '# ' + texteNu(k.titre) + '\n' + CFDI.texteCarte(k.q, F.x.col, F.y.col, sep); }).join('\n');
    } };

    /* coupes par le curseur */
    function coupe(horizontale) {
      var axe = horizontale ? F.x : F.y, series = S.map(function (s, i) {
        var q = grilles[i], a = horizontale ? q.x : q.y, k = rangConf(s.conf);
        return { x: a, y: a.map(function (v) { return horizontale ? CFDI.bilineaire(q, v, cy) : CFDI.bilineaire(q, cx, v); }), nom: nomConf(s.conf), couleur: couleurConf(s.conf), tirets: TRAITS[k % TRAITS.length] };
      });
      var fixe = horizontale ? valeurDim(F.y, cy) : valeurDim(F.x, cx), wl = Math.min(640, Math.floor(L / (L > 720 || IMPRESSION ? 2 : 1)) - 28);
      return '<section class="vignette"><h4>Coupe à ' + fixe + '</h4>' + poser({ largeur: wl, hauteur: Math.round(wl * 0.6), compact: true,
        x: { titre: axe.symbole + unite(axe.unite) }, y: { titre: G.symbole + unite(G.unite) }, series: series, vlignes: [{ v: horizontale ? cx : cy }],
        hlignes: remarquables.filter(function (i, k) { return remarquables.map(texteIso).indexOf(texteIso(i)) === k; }).map(function (i) { return { v: i[0], texte: texteIso(i) }; }) }, { titre: 'Coupe à ' + fixe }) + '</section>';
    }
    o.push('<h3>Coupes</h3>' + legende(S.map(function (s) { var k = rangConf(s.conf); return { nom: E(nomConf(s.conf)), couleur: couleurConf(s.conf), tirets: TRAITS[k % TRAITS.length] }; })) +
           '<div class="mosaique">' + coupe(true) + coupe(false) + '</div>');
    o.push(fichiersVus(F, G, null));
    return o.join('');
  }

  /** Les iso-q∞ d'une carte Mach × altitude, orientées comme elle ; null si la famille n'en porte pas. */
  function isoQ(F, G) {
    var Q = F.iso_q;
    if (!Q || (Q.grandeurs.length && Q.grandeurs.indexOf(G.cle) < 0)) return null;
    var ax = [F.x.col, F.y.col].join(',');
    if (ax === 'mach,altitude') return { G: { x: Q.x, y: Q.y, z: Q.z }, niveaux: Q.niveaux, textes: Q.textes, classe: 'iso-q' };
    if (ax !== 'altitude,mach') return null;
    return { G: { x: Q.y, y: Q.x, z: Q.x.map(function (_, i) { return Q.y.map(function (_, j) { return Q.z[j][i]; }); }) }, niveaux: Q.niveaux, textes: Q.textes, classe: 'iso-q' };
  }

  /* ------------------------------------------- contrôle de l'équilibrage */

  /**
   * Cm(α) par braquage et ses zéros, CN(α) avec CN_eq, δm_eq(α) avec les braquages : trois graphiques sur le même α.
   * Chaque zéro de Cm (α_k, δm) doit tomber sur δm_eq(α), et CN au zéro sur CN_eq(α) — sinon l'équilibrage se trompe.
   */
  function vueControle(F) {
    var confs = F.sources.map(function (s) { return s.conf; }), conf = confs.indexOf(etat.conf) >= 0 ? etat.conf : confs[0];
    var src = F.sources[confs.indexOf(conf)], machs = CFDI.valeurs([src], 'mach');
    var mach = etat.d.mach !== undefined && machs.indexOf(Number(etat.d.mach)) >= 0 ? Number(etat.d.mach) : machs[0];
    var o = [enTete(F)], b = [];
    if (confs.length > 1) b.push(groupe('Configuration', confs.map(function (c) { return bouton(E(nomConf(c)), { conf: c }, c === conf); })));
    if (machs.length > 1) b.push(groupe('M', machs.map(function (m) { return bouton(nb(m), { d: { mach: m } }, m === mach); })));
    b.push(commandeCoupe(F.x, 'cde', 'ca'));
    b.push(choixPalette('courbes'));
    o.push('<div class="commandes">' + b.join('') + '</div>');
    var titre = 'Contrôle de l’équilibrage — ' + nomConf(conf) + ' · M = ' + nb(mach);
    VUE = { titre: titre, section: F.section, epinglable: false, figure: { titre: E(titre), sous: 'Les passages de C<sub>m</sub> par zéro (ronds) tombent sur C<sub>N,eq</sub> et δ<sub>m,eq</sub>' } };
    var niveaux = CFDI.valeurs([src], 'dm'), teintes = CFDI.couleursPalette(palette('courbes'), niveaux);
    function teinte(v) { return teintes ? teintes[niveaux.indexOf(v)] : CFDI.couleurDivergente(v / (Math.max.apply(null, niveaux.map(Math.abs)) || 1)); }
    var k = coupeDe('cde', 'ca') || [null, null];
    function coupee(c) { return CFDI.couper(c, k[0], k[1]); }
    var eqS = (F.equilibre || []).filter(function (e) { return e.conf === conf; })[0], crS = (F.croisements || []).filter(function (e) { return e.conf === conf; })[0];
    var eq = eqS ? coupee(CFDI.courbe(eqS, 'alpha', 'dm_eq', { mach: mach })) : { x: [], y: [] };
    var cnEq = eqS ? coupee(CFDI.courbe(eqS, 'alpha', 'CN_eq', { mach: mach })) : { x: [], y: [] };
    var etats = eqS ? CFDI.courbe(eqS, 'alpha', 'Equilibre', { mach: mach }) : { x: [], y: [] };
    /* une valeur non tenue ne se trace pas : un trou dans la courbe */
    var tenu = {};
    etats.x.forEach(function (a, i) { tenu[a] = etats.y[i] === 'OUI'; });
    [eq, cnEq].forEach(function (c) { c.y = c.y.map(function (v, i) { return tenu[c.x[i]] ? v : null; }); });
    var zones = [], ax = etats.x;
    ax.forEach(function (a, i) {
      if (tenu[a] || (k[0] !== null && a < k[0]) || (k[1] !== null && a > k[1])) return;
      zones.push({ x0: i > 0 ? (ax[i - 1] + a) / 2 : a, x1: i + 1 < ax.length ? (a + ax[i + 1]) / 2 : a, texte: '', classe: 'sans-equilibre' });
    });
    var crois = [];
    if (crS) CFDI.lignes(crS, { mach: mach }).forEach(function (i) {
      var a = crS.col.alpha[i];
      if ((k[0] === null || a >= k[0] - 1e-9) && (k[1] === null || a <= k[1] + 1e-9)) crois.push({ alpha: a, dm: crS.col.dm[i], CN: crS.col.CN[i] });
    });
    var L = largeur(1100), W = Math.min(L, 980), H = Math.round(Math.min(300, W * 0.32)), xs = [];
    var courbes = { Cm: [], CN: [] };
    niveaux.forEach(function (v) {
      ['Cm', 'CN'].forEach(function (col) {
        var c = coupee(CFDI.courbe(src, 'alpha', col, { mach: mach, dm: v }));
        xs = xs.concat(c.x);
        courbes[col].push({ x: c.x, y: c.y, nom: 'δ<sub>m</sub> = ' + nb(v) + '°', couleur: teinte(v) });
      });
    });
    /* l'axe des incidences est celui de l'équilibrage : un passage hors de sa grille n'aurait rien à rejoindre */
    var ex = CFDI.etendue(eq.x.length ? eq.x : xs, 0);
    crois = crois.filter(function (c) { return c.alpha >= ex[0] - 1e-9 && c.alpha <= ex[1] + 1e-9; });
    var vl = crois.map(function (c) { return { v: c.alpha, couleur: teinte(c.dm) }; });
    function spec(titreY, series, points, extra) {
      return Object.assign({ largeur: W, hauteur: H, x: { titre: titreAxe(F.x), min: ex[0], max: ex[1] }, y: { titre: titreY }, series: series, points: points, zones: zones.slice(), vlignes: vl }, extra || {});
    }
    var butee = F.butee, zb = butee ? [{ y0: butee, y1: 1e6, texte: 'au-delà de la butée', classe: 'butee' }, { y0: -1e6, y1: -butee, texte: 'au-delà de la butée', classe: 'butee' }] : [];
    var s1 = spec('Moment de tangage, C<sub>m</sub> (-)', courbes.Cm, crois.map(function (c) { return { x: c.alpha, y: 0, couleur: teinte(c.dm) }; }), { hlignes: [{ v: 0, texte: 'C<sub>m</sub> = 0'.replace(/<[^>]*>/g, '') }] });
    var s2 = spec('Force normale, C<sub>N</sub> (-)', courbes.CN.concat([{ x: cnEq.x, y: cnEq.y, nom: 'équilibre calculé', couleur: '#111', largeur: 3.2 }]),
                  crois.map(function (c) { return { x: c.alpha, y: c.CN, couleur: teinte(c.dm) }; }));
    var ys = eq.y.filter(CFDI.fini).concat(niveaux), lim = Math.max.apply(null, ys.map(Math.abs).concat([butee ? 1.15 * butee : 1]));
    var s3 = spec('Braquage d’équilibre, δ<sub>m,eq</sub> (°)', niveaux.map(function (v) {
      return { x: [ex[0], ex[1]], y: [v, v], nom: '', couleur: teinte(v), tirets: '4 2', largeur: 0.8, muette: true };
    }).concat([{ x: eq.x, y: eq.y, nom: 'équilibre calculé', couleur: '#111', largeur: 3.2 }]), crois.map(function (c) { return { x: c.alpha, y: c.dm, couleur: teinte(c.dm) }; }));
    s3.zones = s3.zones.concat(zb); s3.y.min = -lim; s3.y.max = lim;
    o.push('<p class="sous">' + VUE.figure.sous + '</p>' + legende(courbes.Cm.concat([{ nom: 'équilibre calculé', couleur: '#111' }])));
    [s1, s2, s3].forEach(function (sp) { o.push('<div class="boite">' + poser(sp, { F: F }) + '</div>'); });
    o.push(piedHTML(F, 'Cm', [conf]));
    var multiples = {};
    crois.forEach(function (c) { multiples[c.dm] = (multiples[c.dm] || 0) + 1; });
    var plusieurs = Object.keys(multiples).filter(function (d) { return multiples[d] > 1; });
    o.push('<p class="note">Grisé : incidences sans équilibre (hors butée, hors domaine' + (D.plage_principale ? ', hors de la plage principale' : '') + '). ' +
      (plusieurs.length ? 'C<sub>m</sub> s’annule plusieurs fois à δ<sub>m</sub> = ' + plusieurs.map(function (d) { return nb(Number(d)) + '°'; }).join(', ') + ' : plusieurs incidences d’équilibre pour un même braquage.'
        : 'Chaque courbe C<sub>m</sub>(α) s’annule au plus une fois.') + '</p>' + noteCoupe(F));
    if (crois.length) {
      o.push('<h3>Passages par C<sub>m</sub> = 0</h3><table class="liste"><tr><th>δ<sub>m</sub> (°)</th><th>α (°)</th><th>C<sub>N</sub></th></tr>' + crois.map(function (c) {
        return '<tr><td class="nombre">' + nb(c.dm) + '</td><td class="nombre">' + nb(c.alpha, 4) + '</td><td class="nombre">' + nb(c.CN, 4) + '</td></tr>';
      }).join('') + '</table>');
    }
    exporter = { nom: 'controle_equilibre_' + conf + '_M' + mach, texte: function (sep) {
      return ['mach', 'dm', 'alpha', 'CN'].join(sep) + '\n' + crois.map(function (c) { return [mach, c.dm, c.alpha, c.CN].join(sep); }).join('\n') + '\n';
    } };
    return o.join('');
  }

  /* ------------------------------------------------------ stabilité, pôles */

  function foyerA(F, conf, col, mach) {
    var s = F.sources.filter(function (x) { return x.conf === conf; })[0] || F.sources[0];
    return CFDI.lire(s.col.mach, s.col[col], mach);
  }
  /* le foyer de route n'est dans les données que si la trajectoire consomme la force latérale et le lacet */
  function route(F) { return F.sources.some(function (s) { return s.col.x_foyer_route !== undefined; }); }
  function marquesFoyer(F, mach) {
    var c = confsVues(F)[0] || F.sources[0].conf;
    return [{ x: foyerA(F, c, 'x_foyer', mach), genre: 'foyer', texte: 'Foyer en tangage', couleur: '#C0392B' },
            { x: route(F) ? foyerA(F, c, 'x_foyer_route', mach) : NaN, genre: 'foyer', texte: 'Foyer de route', couleur: '#7D3C98' }]
      .filter(function (m) { return CFDI.fini(m.x); });
  }
  function curseur(cle, titre, liste, valeur, u) {
    var i = liste.reduce(function (m, x, k) { return Math.abs(x - valeur) < Math.abs(liste[m] - valeur) ? k : m; }, 0);
    return '<div class="commande"><label class="nom-commande" for="c-' + E(cle) + '">' + titre + '</label><input type="range" id="c-' + E(cle) + '" data-curseur="' + E(cle) + '" min="0" max="' +
           (liste.length - 1) + '" value="' + i + '" data-liste="' + E(JSON.stringify(liste)) + '"><output>' + nb(liste[i]) + (u ? (u === '°' ? '' : ' ') + u : '') + '</output></div>';
  }
  function proche(liste, v, defaut) {
    var d = v === undefined || !isFinite(Number(v)) ? defaut : Number(v);
    return liste.reduce(function (m, x) { return Math.abs(x - d) < Math.abs(m - d) ? x : m; }, liste[0]);
  }

  function vueDiagramme(F) {
    var machs = CFDI.valeurs(F.sources, 'mach'), M = proche(machs, etat.d.mach, 0.8), s0 = F.sources[0], L = largeur(1100);
    var vues = confsVues(F), S = F.sources.filter(function (s) { return vues.indexOf(s.conf) >= 0; });
    var o = [enTete(F), '<div class="commandes">' + (CMP() ? groupesComparaison(F, false).join('') : '') + curseur('mach', 'Mach', machs, M) + '</div>'];
    VUE = { titre: F.titre + (CMP() ? ' — ' + etatMasse().libelle : '') + ' — M = ' + nb(M), section: F.section };
    o.push(engin(marquesConf().concat(CMP() && S.length > 1 ? [] : marquesFoyer(F, M)), L));
    var vl = (D.configurations || []).map(function (c, i) { return { v: c.xg, texte: 'CDG ' + c.libelle, couleur: CFDI.COULEURS[i % 7] }; });
    var R = route(F);
    var series = [{ nom: 'Foyer en tangage', couleur: '#C0392B', x: s0.col.x_foyer, y: s0.col.mach }]
      .concat(R ? [{ nom: 'Foyer de route', couleur: '#7D3C98', tirets: '7 4', x: s0.col.x_foyer_route, y: s0.col.mach }] : []);
    if (CMP()) {  /* un foyer par modèle : la couleur dit le modèle, le tireté la route */
      vl = marquesConf().map(function (m) { return { v: m.x, texte: m.texte, couleur: '#333' }; });
      series = [];
      S.forEach(function (s) {
        var coul = couleurConf(s.conf);
        series.push({ nom: 'Foyer en tangage, ' + E(nomConf(s.conf)), couleur: coul, x: s.col.x_foyer, y: s.col.mach });
        if (R) series.push({ nom: 'Foyer de route, ' + E(nomConf(s.conf)), couleur: coul, tirets: '7 4', x: s.col.x_foyer_route, y: s.col.mach });
      });
    }
    var xs = CMP() ? [].concat.apply(vl.map(function (v) { return v.v; }), series.map(function (s) { return s.x; })) : s0.col.x_foyer.concat(R ? s0.col.x_foyer_route : [], vl.map(function (v) { return v.v; })), e = CFDI.etendue(xs, 0.12);
    o.push(legende(series) + '<div class="boite">' + poser({ largeur: L, hauteur: Math.round(Math.min(480, L * 0.45)), x: { titre: 'Position depuis le nez, x (m), nez à gauche', min: e[0], max: e[1], inverse: true },
      y: { titre: 'Nombre de Mach', min: machs[0], max: machs[machs.length - 1] }, series: series, vlignes: vl, hlignes: [{ v: M, texte: 'M = ' + nb(M) }] }, { muet: true }) + '</div>' + piedHTML(F, F.grandeurs.map(function (q) { return q.cle; }), vues));
    o.push('<table class="liste"><tr><th>À M = ' + nb(M) + '</th><th>CDG (m)</th><th>Foyer (m)</th><th>Marge statique à α = 0 (cal)</th>' + (R ? '<th>Foyer de route (m)</th><th>Marge de route (cal)</th>' : '') + '</tr>' +
      S.map(function (s) {
        function v(c) { return CFDI.lire(s.col.mach, s.col[c], M); }
        return '<tr><th>' + E(nomConf(s.conf)) + '</th>' + ['x_g', 'x_foyer', 'marge'].concat(R ? ['x_foyer_route', 'marge_route'] : []).map(function (c) { return '<td class="nombre' + (c.indexOf('marge') === 0 && v(c) <= 0 ? ' mauvais' : '') + '">' + nb(v(c)) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</table><p class="note">Stable tant que le CDG est devant le foyer, vers le nez : marge positive.</p>');
    return o.join('');
  }

  function vuePoles(F) {
    var alt = CFDI.valeurs(F.sources, 'altitude'), Z = proche(alt, etat.d.altitude, alt[0]), machs = CFDI.valeurs(F.sources, 'mach');
    var vues = confsVues(F), S = F.sources.filter(function (s) { return vues.indexOf(s.conf) >= 0; });
    var o = [enTete(F), '<div class="commandes">' + (CMP() ? groupesComparaison(F, false).join('') : '') + groupe('Altitude (m)', alt.map(function (a) { return bouton(nb(a), { d: { altitude: a } }, a === Z); })) + '</div>'];
    VUE = { titre: F.titre + (CMP() ? ' — ' + etatMasse().libelle : '') + ' — Z = ' + nb(Z) + ' m', section: F.section };
    var L = largeur(1400), n = L > 760 ? Math.min(2, S.length) : 1, w = Math.min(680, Math.floor(L / n) - 28), re = [0], im = [0];
    F.sources.forEach(function (s) { CFDI.lignes(s, {}).forEach(function (i) { ['tangage', 'lacet'].forEach(function (m) { re.push(s.col[m + '_re1'][i], s.col[m + '_re2'][i]); im.push(Math.abs(s.col[m + '_im1'][i])); }); }); });
    var r0 = CFDI.etendue(re, 0.05), i1 = CFDI.etendue(im, 0.06)[1];
    o.push('<div class="legende" data-texte="Ronds : oscillation d’incidence ; triangles : oscillation de lacet ; teinte : Mach, de ' + nb(machs[0]) + ' (claire) à ' + nb(machs[machs.length - 1]) + ' (foncée)."><span class="cle">● oscillation d’incidence</span><span class="cle">▲ oscillation de lacet</span><span class="cle">Mach ' + nb(machs[0]) +
      ' <span class="rampe" style="background:linear-gradient(90deg,' + [0.15, 0.4, 0.7, 1].map(CFDI.couleurChamp).join(',') + ')"></span> ' + nb(machs[machs.length - 1]) + '</span></div><div class="mosaique">');
    S.forEach(function (s) {
      var pts = [];
      CFDI.lignes(s, { altitude: Z }).forEach(function (i) {
        ['tangage', 'lacet'].forEach(function (m) {
          [1, 2].forEach(function (k) {
            var x = s.col[m + '_re' + k][i], y = s.col[m + '_im' + k][i], M = s.col.mach[i];
            pts.push({ x: x, y: y, forme: m === 'lacet' ? 'triangle' : 'rond', couleur: CFDI.couleurChamp(0.15 + 0.85 * (M - machs[0]) / ((machs[machs.length - 1] - machs[0]) || 1)),
              info: '<b>' + (m === 'lacet' ? 'Lacet' : 'Incidence') + '</b>, M = ' + nb(M) + '<br>σ = ' + nb(x) + ' 1/s, ω = ' + nb(y) + ' rad/s<br>ζ = ' + nb(-x / Math.hypot(x, y)) });
          });
        });
      });
      o.push('<section class="vignette"><h4>' + E(nomConf(s.conf)) + '</h4>' + poser({ largeur: w, hauteur: Math.round(w * 0.78), x: { titre: 'Partie réelle (1/s)', min: r0[0], max: Math.max(r0[1], -0.12 * r0[0]) },
        y: { titre: 'Partie imaginaire (rad/s)', min: -i1, max: i1 }, zones: [{ x0: 0, x1: 1e6, texte: 'instable', classe: 'butee' }], series: [], points: pts }, { titre: E(nomConf(s.conf)) }) + '</section>');
    });
    return o.join('') + '</div>' + piedHTML(F, null, vues) + '<p class="note">Plus un pôle est à gauche, plus l’oscillation s’éteint vite ; à droite de zéro, elle grandit.</p>';
  }

  /* ---------------------------------------------------------- point de vol */

  function pagePoint() {
    var P = D.point, T = {}, o = ['<h2>Point de vol</h2><p class="sous">Tout ce que le modèle dit d’un point, interpolé dans les tables de la carte d’identité.</p>'];
    P.tables.forEach(function (t) { T[t.nom] = t; });
    var m = P.curseurs, v = {};
    o.push('<div class="commandes">' + m.map(function (c) {
      v[c.col] = proche(c.valeurs, etat.d[c.col], c.defaut);
      return curseur(c.col, c.symbole, c.valeurs, v[c.col], c.unite === '-' ? '' : E(c.unite));
    }).join('') + '</div>');
    VUE = { titre: 'Point de vol — ' + m.map(function (c) { return c.symbole + ' = ' + nb(v[c.col]) + (c.unite && c.unite !== '-' ? (c.unite === '°' ? '°' : ' ' + c.unite) : ''); }).join(', '), section: '' };
    function lire(q, conf) {
      var t = T[q.table], s = t && t.sources.filter(function (x) { return x.conf === conf || x.conf === '*'; })[0];
      if (!s || !s.col[q.col]) return null;
      var r = CFDI.lireTable(s, s.axes || t.axes, q.col, v);
      if (q.produit && CFDI.fini(r)) { var f = lire(q.produit, conf); return CFDI.fini(f) ? r * f * q.produit.echelle[conf] : null; }
      return r;
    }
    var confs = (D.configurations || []).map(function (c) { return c.nom; }), marques = marquesConf(), rf = null;
    if (CMP()) {
      var mv = modelesVus();
      confs = confs.filter(function (c) { return deMasse(c) && mv.indexOf(CONFS[c].modele) >= 0; });
      rf = confs.filter(function (c) { return CONFS[c].modele === CMP().reference; })[0] || null;
      o.push('<div class="commandes">' + groupesComparaison(null, false).join('') + '</div><p class="sous">' + E(etatMasse().libelle) + (rf && confs.length > 1 ? ' · en gris, l’écart à ' + E(CMP().reference) : '') + '</p>');
      VUE.titre += ' — ' + etatMasse().libelle;
    }
    if (P.foyer) marques.push({ x: lire(P.foyer, confs[0]), genre: 'foyer', texte: 'Foyer', couleur: '#C0392B' });
    if (P.poussee) marques.push({ x: lire(P.poussee, confs[0]), genre: 'poussee', texte: 'Centre de poussée', couleur: '#0072B2' });
    if (D.silhouette) o.push(engin(marques.filter(function (k) { return CFDI.fini(k.x); }), largeur(1100)));
    var par = {}, ordre = [];
    P.grandeurs.forEach(function (q) { if (!par[q.groupe]) { par[q.groupe] = []; ordre.push(q.groupe); } par[q.groupe].push(q); });
    o.push('<div class="cartes">' + ordre.map(function (k) {
      return '<section class="bloc"><h4>' + E(k) + '</h4><table class="cles point"><tr><td></td>' + confs.map(function (c) { return '<td class="discret">' + E(nomConf(c)) + '</td>'; }).join('') + '</tr>' +
        par[k].map(function (q) {
          var f = q.famille && FAMILLES[q.famille] ? '<a href="#page=famille&f=' + encodeURIComponent(q.famille) + '&g=' + encodeURIComponent(q.grandeur || '') + '">' + E(q.nom) + '</a>' : E(q.nom);
          return '<tr><th>' + f + ' <span class="discret">' + q.symbole + unite(q.unite) + '</span></th>' + confs.map(function (c) {
            var x = lire(q, c), x0 = rf && c !== rf ? lire(q, rf) : null;
            return '<td class="nombre' + (q.positif && CFDI.fini(x) && x <= 0 ? ' mauvais' : '') + '">' + nb(x) + (CFDI.fini(x) && CFDI.fini(x0) ? ' <span class="discret delta">' + CFDI.texteEcart(x0, x) + '</span>' : '') + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</table></section>';
    }).join('') + '</div>');
    o.push('<p class="note">« — » : hors du domaine du modèle, sans équilibre, ou donnée absente de vehicule.yaml. ' + E(P.note || '') + '</p>');
    return o.join('');
  }

  /* ------------------------------------------------- calculs depuis le site */

  function appeler(chemin, corps) {
    return fetch(chemin, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps) })
      .then(function (r) {
        return r.json().then(function (j) { if (!r.ok) throw new Error(j.erreur || 'HTTP ' + r.status); return j; },
                             function () { throw new Error('HTTP ' + r.status); });
      });
  }
  function parametre(col) { return ((SERVEUR && SERVEUR.parametres) || []).filter(function (p) { return p.col === col; })[0]; }
  function libellesParametres() {
    var l = {};
    ((SERVEUR && SERVEUR.parametres) || []).forEach(function (p) { l[p.col] = { symbole: p.symbole, unite: p.unite }; });
    return l;
  }

  /** Les 19 entrées de ce que montre la vue : neutre du modèle, puis la recette de la configuration, puis les conditions. */
  function entreesDeLaVue(F) {
    var conf = confsVues(F)[0], s = F.sources.filter(function (x) { return x.conf === conf; })[0] || F.sources[0], e = {};
    SERVEUR.parametres.forEach(function (p) { e[p.col] = p.defaut; });
    return Object.assign(e, s.recette || {}, conditions(F, null));
  }

  function dire(F, texte, alerte) { MESSAGE[F.id] = { texte: texte, alerte: !!alerte }; rendre(); }

  function panneauCalcul(F) {
    if (IMPRESSION || F.genre !== 'courbes' || !F.recette) return '';
    if (!SERVEUR) {
      return '<details class="calcul"><summary>Calculer d’autres points</summary><p class="note">Ouvert comme fichier, le site montre ce qui a été calculé, ' +
             'sans pouvoir appeler le modèle. Pour une valeur de Mach à soi, ou des entrées données à la main : <code>python caracteriser.py --servir</code> ' +
             '(ou <code>--servir-seul</code>, qui sert la SORTIE déjà écrite), puis ouvrir l’adresse affichée.</p></details>';
    }
    if (!CFDI.recalculable(F, SERVEUR.parametres)) return '';
    var s = SAISIE[F.id] || {}, base = entreesDeLaVue(F), msg = MESSAGE[F.id], o = [];
    o.push('<details class="calcul"' + (s.ouvert ? ' open' : '') + '><summary>Calculer d’autres points</summary>');
    if (F.dims.length) {
      o.push('<div class="ligne-calcul"><span class="nom-commande">Ajouter une valeur de</span>' + F.dims.map(function (d) {
        return '<label>' + d.symbole + unite(d.unite) + ' <input type="text" inputmode="decimal" size="7" data-ajout-dim="' + E(d.col) + '"></label>';
      }).join(' ') + ' <button data-action="ajouter-valeur">Calculer et ajouter</button></div>' +
        '<p class="note">Calculée sur toute la grille de la famille (' + E(F.x.nom.toLowerCase()) + ' et autres conditions), pour chaque configuration ; ' +
        'elle devient un bouton comme les autres, marqué d’un astérisque.</p>');
    }
    o.push('<h4>Courbe à entrées données</h4><p class="note">Pré-remplies avec la vue (' + E(nomConf(confsVues(F)[0])) + ', conditions affichées) ; ' +
           F.x.symbole + ' est balayé sur les valeurs de la famille.</p><div class="formulaire">' + SERVEUR.parametres.map(function (p) {
      var balaye = p.col === F.x.col, v = balaye ? '' : s[p.col] !== undefined ? s[p.col] : String(base[p.col]);
      var bornes = CFDI.fini(p.min) && CFDI.fini(p.max) ? ' — de ' + nb(p.min) + ' à ' + nb(p.max) : '';
      return '<label title="' + E(p.nom + bornes) + '"><span>' + E(p.symbole) + (p.unite && p.unite !== '-' ? ' <span class="discret">' + E(p.unite) + '</span>' : '') +
             '</span><input type="text" inputmode="decimal" data-entree="' + E(p.col) + '" value="' + E(v) + '"' + (balaye ? ' disabled placeholder="balayé"' : '') +
             (s[p.col] !== undefined && String(base[p.col]) !== s[p.col] ? ' class="modifie"' : '') + '></label>';
    }).join('') + '</div><div class="outils"><button data-action="calculer-courbe">Calculer la courbe</button> ' +
           '<button data-action="reinitialiser">Reprendre les entrées de la vue</button></div>');
    if (msg) o.push('<p class="' + (msg.alerte ? 'alerte' : 'note') + '">' + E(msg.texte) + '</p>');
    var aj = U.ajouts[F.id] || [];
    if (aj.length) {
      o.push('<h4>Calculs ajoutés</h4><ul class="ajouts">' + aj.map(function (a) {
        var d = F.dims.filter(function (x) { return x.col === a.dim; })[0];
        return '<li>' + (a.genre === 'valeur' ? (d ? valeurDim(d, a.valeur) : E(a.dim) + ' = ' + nb(a.valeur)) + ' <span class="discret">(valeur ajoutée)</span>'
          : '✚ ' + E(a.nom) + ' <span class="discret">(courbe)</span>') + ' <button class="petit" data-action="retirer-calcul" data-id="' + E(a.id) + '">retirer</button></li>';
      }).join('') + '</ul>');
    }
    o.push('</details>');
    return o.join('');
  }

  function ajouterValeur(F, dim, texte) {
    var v = CFDI.lireNombre(texte), d = F.dims.filter(function (x) { return x.col === dim; })[0];
    if (!isFinite(v)) return dire(F, 'Valeur illisible : « ' + texte + ' ».', true);
    var m = {};
    m[dim] = v;
    if (CFDI.valeurs(F.sources, dim).some(function (x) { return Math.abs(x - v) <= 1e-12 * Math.max(1, Math.abs(v)); })) {
      MESSAGE[F.id] = { texte: valeurDim(d, v).replace(/<[^>]*>/g, '') + ' est déjà calculé.' };
      return changer({ d: m });
    }
    var p = parametre(dim), hors = p && CFDI.fini(p.min) && CFDI.fini(p.max) && (v < p.min || v > p.max);
    var reqs = CFDI.requetesValeur(F, dim, v);
    MESSAGE[F.id] = { texte: 'Calcul en cours (' + reqs.length * reqs[0].points[F.x.col].length + ' points)…' };
    rendre();
    Promise.all(reqs.map(function (r) { return appeler('api/calcul', r); })).then(function (reps) {
      CFDI.ajouterCalcul(U, F.id, { id: 'v-' + dim + '-' + v, genre: 'valeur', dim: dim, valeur: v,
                                    sources: reps.map(function (r, i) { return { conf: reqs[i].conf, col: r.colonnes }; }) });
      appliquerAjouts();
      sauver();
      MESSAGE[F.id] = { texte: valeurDim(d, v).replace(/<[^>]*>/g, '') + ' ajouté' + (hors ? ', hors des bornes déclarées du modèle (' + nb(p.min) + ' à ' + nb(p.max) + ')' : '') + '.',
                        alerte: !!hors };
      changer({ d: m });
    }, function (e) { dire(F, 'Calcul refusé : ' + e.message, true); });
  }

  function calculerCourbe(F) {
    var entrees = {}, faux = [];
    Array.prototype.forEach.call(el('vue').querySelectorAll('input[data-entree]'), function (n) {
      var c = n.getAttribute('data-entree');
      if (c === F.x.col) return;
      var v = CFDI.lireNombre(n.value);
      if (!isFinite(v)) faux.push(c); else entrees[c] = (parametre(c) || {}).entier ? Math.round(v) : v;
    });
    if (faux.length) return dire(F, 'Entrée(s) illisible(s) : ' + faux.join(', ') + '.', true);
    var base = entreesDeLaVue(F), req = CFDI.requeteCourbe(F, entrees, null, confsVues(F)[0]);
    MESSAGE[F.id] = { texte: 'Calcul en cours…' };
    rendre();
    appeler('api/calcul', req).then(function (r) {
      var nom = nomConf(confsVues(F)[0]) + ' · ' + CFDI.nomCalcul(entrees, base, libellesParametres(), F.x.col);
      CFDI.ajouterCalcul(U, F.id, { id: 'c-' + Date.now(), genre: 'courbe', nom: nom, entrees: entrees, col: r.colonnes });
      sauver();
      dire(F, 'Courbe ajoutée : ' + nom + '.');
    }, function (e) { dire(F, 'Calcul refusé : ' + e.message, true); });
  }

  /** Les figures composées par l'utilisateur deviennent des familles, à la fin de leur section. */
  function installerCreations() {
    D.familles = D.familles.filter(function (f) { if (f.cree) delete FAMILLES[f.id]; return !f.cree; });
    ((U && U.creations) || []).forEach(function (c) {
      var f = CFDI.familleDeCreation(c);
      f.sources = f.sources.filter(function (s) { return CONFS[s.conf]; });  /* une configuration renommée depuis */
      if (!f.sources.length || FAMILLES[f.id]) return;
      f.sources.forEach(function (s) { s._n = s.col[f.x.col].length; });
      D.familles.push(f);
      FAMILLES[f.id] = f;
    });
  }

  /* ----------------------------------------------------- créer une figure */

  /** L'axe d'une entrée du modèle, libellé comme dans les familles du site quand l'une la balaie. */
  function axeDe(col) {
    var f = D.familles.filter(function (x) { return x.genre === 'courbes' && x.x.col === col && !x.cree; })[0], p = parametre(col);
    if (f) return Object.assign({}, f.x);
    return { col: col, nom: p.nom, symbole: E(p.symbole), unite: p.unite };
  }
  /** Les valeurs proposées pour une entrée : celles que le site balaie déjà, sinon les bornes du modèle. */
  function plageDe(col) {
    var v = [], p = parametre(col);
    D.familles.forEach(function (f) { if (f.genre === 'courbes' && f.x.col === col && !f.cree) v = v.concat(CFDI.valeurs(f.sources, col)); });
    if (!v.length && CFDI.fini(p.min) && CFDI.fini(p.max)) v = [p.min, p.max];
    if (!v.length) return ['', '', ''];
    var a = Math.min.apply(null, v), b = Math.max.apply(null, v);
    return [a, b, b > a ? CFDI.pasDeBalayage(a, b) : 1];
  }
  function listeDe(col) {
    var v = [];
    D.familles.forEach(function (f) { if (!v.length && !f.cree && f.dims.some(function (d) { return d.col === col; })) v = CFDI.valeurs(f.sources, col); });
    if (!v.length) { var b = plageDe(col); v = b[0] === '' ? [] : b[0] < 0 && b[1] > 0 ? [b[0], 0, b[1]] : [b[0], b[1]]; }
    return v.slice(0, 12).map(function (x) { return String(x).replace('.', ','); }).join(' ; ');
  }
  /** Les grandeurs que le modèle rend, grisées quand aucune famille du site ne les montre autrement que nulles. */
  function grandeursModele() {
    return SERVEUR.grandeurs.map(function (q) {
      var vues = [];
      D.familles.forEach(function (f) { if (!f.cree && f.genre === 'courbes') f.grandeurs.forEach(function (x) { if (x.col === q.col) vues.push(x.vide || ''); }); });
      return Object.assign({}, q, { vide: vues.length && vues.every(function (v) { return v; }) ? vues[0] : '' });
    });
  }
  function saisieCreation() {
    var s = SAISIE.creer, prop = etat.modele && FAMILLES[etat.modele];
    if (s && s.section === etat.s && s.de === (etat.modele || '')) return s;
    s = SAISIE.creer = { section: etat.s, de: etat.modele || '', titre: '', x: 'alpha', xv: null, d1: '', v1: '', d2: '', v2: '', confs: null, fixes: {} };
    /* un Mach nul ne dit rien : celui du milieu de l'étude */
    var machs = []; D.familles.forEach(function (f) { if (!machs.length && f.dims.some(function (q) { return q.col === 'mach'; })) machs = CFDI.valeurs(f.sources, 'mach'); });
    if (machs.length) s.fixes.mach = String(machs[Math.floor((machs.length - 1) / 2)]).replace('.', ',');
    if (prop) {  /* repartir d'une figure déjà composée */
      var xs = CFDI.valeurs(prop.sources, prop.x.col);
      s.x = prop.x.col;
      s.xv = [xs[0], xs[xs.length - 1], xs.length > 1 ? Number((xs[1] - xs[0]).toPrecision(6)) : 1];
      prop.dims.filter(function (d) { return !d.noms; }).slice(0, 2).forEach(function (d, i) { s['d' + (i + 1)] = d.col; s['v' + (i + 1)] = CFDI.valeurs(prop.sources, d.col).join(' ; ').replace(/\./g, ','); });
      s.confs = confsDe(prop);
    }
    return s;
  }

  function pageCreer() {
    var sec = (D.sections || []).filter(function (x) { return x.cle === etat.s; })[0] || { titre: '' };
    VUE = { titre: '' };
    var o = ['<p class="fil">' + E(sec.titre) + '</p><h2>Créer une figure</h2>'];
    if (!SERVEUR || !SERVEUR.grandeurs) {
      o.push('<p class="alerte">Créer une figure demande d’appeler le modèle : un fichier ouvert seul ne le peut pas.</p><p>Lancer <code>python caracteriser.py --site-seul --servir</code>, ' +
             'ou <code>--servir-seul</code> si SORTIE/ est déjà écrite, puis ouvrir l’adresse affichée. Les figures créées sont gardées avec les notes.</p>');
      return o.join('');
    }
    var s = saisieCreation(), P = SERVEUR.parametres, m = MESSAGE.creer, Q = grandeursModele(), groupes = [], par = {};
    s.xv = s.xv || plageDe(s.x);
    if (!s.confs) s.confs = (D.configurations || []).filter(function (c) { return deMasse(c.nom); }).map(function (c) { return c.nom; });
    function choix(cle, vide, sauf) {
      return '<select data-creer="' + cle + '">' + (vide ? '<option value="">' + vide + '</option>' : '') + P.filter(function (p) { return sauf.indexOf(p.col) < 0; }).map(function (p) {
        return '<option value="' + E(p.col) + '"' + (s[cle] === p.col ? ' selected' : '') + '>' + E(p.symbole + ' — ' + p.nom) + (p.unite && p.unite !== '-' ? ' (' + E(p.unite) + ')' : '') + '</option>';
      }).join('') + '</select>';
    }
    function champ(cle, v, t, libelle) { return '<input type="text" inputmode="decimal" size="' + (t || 7) + '" data-creer="' + cle + '" aria-label="' + E(libelle) + '" value="' + E(String(v === undefined ? '' : v).replace('.', ',')) + '">'; }
    o.push('<p class="sous">Une abscisse, une famille de courbes si on veut, et tous les coefficients du modèle en ordonnée. La figure rejoint cette section, avec les mêmes commandes que les autres.</p>');
    Q.forEach(function (q) { if (!par[q.groupe]) { par[q.groupe] = []; groupes.push(q.groupe); } par[q.groupe].push(q); });
    o.push('<h3>Ordonnée</h3><div class="commandes"><div class="grandeurs">' + groupe('Montrer d’abord', [bouton('Toutes', { g: null }, !etat.g)]) + groupes.map(function (k) {
      return groupe(E(k || 'Autres'), par[k].map(function (q) {
        return bouton(q.symbole, { g: q.cle }, etat.g === q.cle, q.nom + (q.vide ? ' — ' + q.vide + ' dans les figures du site' : '')).replace('class="puce', 'class="puce' + (q.vide ? ' vide' : ''));
      }));
    }).join('') + '</div></div><p class="note">Toutes sont calculées : on passe de l’une à l’autre ensuite. En gris, celles que le modèle rend nulles.</p>');
    o.push('<h3>Balayage</h3><div class="creer-grille"><label>Abscisse ' + choix('x', '', [s.d1, s.d2].filter(Boolean)) + '</label><span class="ligne-calcul">de ' + champ('xv0', s.xv[0], 7, 'Début du balayage') + ' à ' + champ('xv1', s.xv[1], 7, 'Fin du balayage') +
           ' par pas de ' + champ('xv2', s.xv[2], 7, 'Pas du balayage') + '</span>' +
           '<label>Une courbe par ' + choix('d1', 'aucune', [s.x, s.d2].filter(Boolean)) + '</label>' + (s.d1 ? '<span class="ligne-calcul">valeurs ' + champ('v1', s.v1, 34, 'Valeurs de la famille de courbes') + '</span>' : '<span></span>') +
           (s.d1 ? '<label>Autre condition ' + choix('d2', 'aucune', [s.x, s.d1]) + '</label>' + (s.d2 ? '<span class="ligne-calcul">valeurs ' + champ('v2', s.v2, 34, 'Valeurs de l’autre condition') + '</span>' : '<span></span>') : '') + '</div>' +
           '<p class="note">Valeurs séparées par un point-virgule (<code>0 ; 2,5 ; 5</code>), ou <code>de:à:pas</code> (<code>-10:10:2</code>).</p>');
    o.push('<h3>Configurations</h3><div class="commandes"><div class="commande">' + (D.configurations || []).map(function (c) {
      return '<label class="coche"><input type="checkbox" data-creer-conf="' + E(c.nom) + '"' + (s.confs.indexOf(c.nom) >= 0 ? ' checked' : '') + '> ' + E(c.libelle) + '</label>';
    }).join(' ') + '</div></div>');
    var pris = [s.x, s.d1, s.d2], conf0 = (SERVEUR.configurations || []).filter(function (c) { return c.nom === s.confs[0]; })[0] || {};
    o.push('<h3>Autres entrées</h3><p class="note">Laissée vide, une entrée vaut ce que dit la configuration (CDG, propulsion), sinon la valeur nulle du modèle : celle écrite en gris.</p><div class="formulaire">' + P.filter(function (p) { return pris.indexOf(p.col) < 0; }).map(function (p) {
      var d = conf0[p.col] !== undefined && conf0[p.col] !== null ? conf0[p.col] : p.defaut;
      return '<label title="' + E(p.nom) + '"><span>' + E(p.symbole) + (p.unite && p.unite !== '-' ? ' <span class="discret">' + E(p.unite) + '</span>' : '') + '</span><input type="text" inputmode="decimal" data-creer-fixe="' + E(p.col) + '" value="' + E(s.fixes[p.col] || '') + '" placeholder="' + nb(d) + '"></label>';
    }).join('') + '</div>');
    o.push('<h3>Nom</h3>' + '<input type="text" class="large" data-creer="titre" aria-label="Nom de la figure" value="' + E(s.titre) + '" placeholder="' + E(titreCreation(s)) + '">');
    o.push('<div class="outils"><button class="principal" data-action="creer-figure"' + (m && m.attente ? ' disabled' : '') + '>Calculer et créer la figure</button></div>');
    if (m) o.push('<p class="' + (m.alerte ? 'alerte' : 'sous') + '" role="status">' + E(m.texte) + '</p>');
    var faites = D.familles.filter(function (f) { return f.cree && f.section === etat.s; });
    if (faites.length) {
      o.push('<h3>Déjà créées dans cette section</h3><ul class="ajouts">' + faites.map(function (f) {
        return '<li><a href="#page=famille&f=' + encodeURIComponent(f.id) + '">' + E(f.titre) + '</a> <button class="petit" data-action="retirer-creation" data-id="' + E(f.id) + '">retirer</button></li>';
      }).join('') + '</ul>');
    }
    return o.join('');
  }

  function titreCreation(s) {
    function sy(c) { var p = parametre(c); return p ? p.symbole : c; }
    var fixes = Object.keys(s.fixes).filter(function (k) { return String(s.fixes[k]).trim() && [s.x, s.d1, s.d2].indexOf(k) < 0; });
    return 'En ' + sy(s.x) + (s.d1 ? ', par ' + sy(s.d1) : '') + (s.d1 && s.d2 ? ' et ' + sy(s.d2) : '') + (fixes.length ? ' (' + fixes.map(function (k) { return sy(k) + ' = ' + String(s.fixes[k]).trim(); }).join(', ') + ')' : '');
  }

  function creerFigure() {
    var s = saisieCreation(), d, faux = '', fixes = {}, section = etat.s, grandeur = etat.g;
    function direCreer(t, alerte, attente) { MESSAGE.creer = { texte: t, alerte: !!alerte, attente: !!attente }; if (etat.page === 'creer') rendre(); }
    var xs = CFDI.plage(CFDI.lireNombre(s.xv[0]), CFDI.lireNombre(s.xv[1]), CFDI.lireNombre(s.xv[2]));
    if (!xs || xs.length < 2) return direCreer('Abscisse : « de » inférieur à « à », un pas positif, et au moins deux valeurs.', true);
    var dims = [1, 2].filter(function (i) { return s['d' + i] && (i === 1 || s.d1); }).map(function (i) {
      var v = CFDI.lireListe(s['v' + i]);
      if (!v || !v.length) faux = parametre(s['d' + i]).symbole;
      return { col: s['d' + i], valeurs: v };
    });
    if (faux) return direCreer(faux + ' : donner des valeurs, par exemple « 0 ; 5 ; 10 ».', true);
    Object.keys(s.fixes).forEach(function (k) {
      if (!String(s.fixes[k]).trim() || k === s.x || dims.some(function (q) { return q.col === k; })) return;
      fixes[k] = CFDI.lireNombre(s.fixes[k]);
      if (!isFinite(fixes[k])) faux = parametre(k).symbole;
    });
    if (faux) return direCreer(faux + ' : valeur illisible.', true);
    if (!s.confs.length) return direCreer('Choisir au moins une configuration.', true);
    d = { x: { col: s.x, valeurs: xs }, dims: dims, fixes: fixes, confs: s.confs.slice() };
    var Q = SERVEUR.grandeurs, reqs = CFDI.requetesCreation(d, Q.map(function (q) { return q.col; })), n = reqs[0].points[s.x].length;
    if (SERVEUR.max_points && n > SERVEUR.max_points) return direCreer(nb(n, 9) + ' points par configuration, ' + nb(SERVEUR.max_points, 9) + ' au plus : élargir le pas ou retirer des valeurs.', true);
    var axe = axeDe(s.x), voisine = D.familles.filter(function (f) { return f.butee_x && f.x.col === s.x; })[0];
    var tete = { id: 'perso-' + Date.now().toString(36), section: section, titre: s.titre.trim() || titreCreation(s), x: axe, domaines: s.x === 'mach' && !!D.domaines, butee_x: voisine ? voisine.butee_x : undefined,
                 dims: dims.map(function (q) { var a = parametre(q.col); return { col: q.col, symbole: E(a.symbole), unite: a.unite }; }) };
    direCreer('Calcul en cours (' + nb(n * reqs.length, 9) + ' points)…', false, true);
    Promise.all(reqs.map(function (r) { return appeler('api/calcul', r); })).then(function (reps) {
      var c = CFDI.assemblerCreation(tete, d, reps, Q, SERVEUR.parametres.map(function (p) { return p.col; }));
      CFDI.ajouterCreation(U, c);
      appliquerAjouts(); sauver();
      delete MESSAGE.creer; delete SAISIE.creer;
      var e = { page: 'famille', f: tete.id, g: grandeur, d: {} };
      if (dims.length && dims[0].valeurs.length > 1) e.par = dims[0].col;
      if (etat.page === 'creer') location.hash = chaine(e); else rendre();
    }, function (e) { direCreer('Calcul refusé : ' + e.message, true); });
  }

  /** Le rapport (PDF ou Word), tracé par cfd-plot côté serveur : aucun recours à l'impression du navigateur. */
  function creerRapport(b, genre) {
    var nom = genre === 'word' ? 'document Word' : 'PDF', corps, t0 = Date.now(), n = U.rapport.elements.length;
    function direPdf(html, alerte) { MESSAGE.rapport = { html: html, alerte: !!alerte }; if (etat.page === 'rapport') rendre(); }
    b.disabled = true;
    try { corps = decrireRapport(); } catch (e) { return direPdf('Description impossible : ' + E(e.message), true); }
    direPdf('Création du ' + nom + ' en cours (' + n + ' vue' + (n > 1 ? 's' : '') + ')… L’avancement s’affiche dans le terminal.');
    appeler(genre === 'word' ? 'api/word' : 'api/rapport', corps).then(function (r) {
      direPdf((genre === 'word' ? 'Document Word' : 'PDF') + ' écrit : <a href="' + E(r.adresse) + '?' + t0 + '" target="_blank" rel="noopener">' + E(r.fichier) + '</a> (' + (genre === 'word' ? r.figures + ' figures). À l’ouverture, Word propose de mettre à jour les champs : accepter remplit les numéros de page du sommaire.' : r.pages + ' pages).'));
    }, function (e) { direPdf((genre === 'word' ? 'Document Word' : 'PDF') + ' non créé : ' + E(e.message), true); });
  }

  /** Les sources reprennent leurs lignes d'origine, puis reçoivent les valeurs ajoutées de l'état utilisateur. */
  function appliquerAjouts() {
    installerCreations();
    D.familles.forEach(function (F) {
      F.sources.forEach(function (s) { Object.keys(s.col).forEach(function (k) { s.col[k].length = s._n; }); });
      ((U && U.ajouts[F.id]) || []).forEach(function (a) { if (a.genre === 'valeur') CFDI.verserValeur(F, a); });
    });
  }

  /* --------------------------------------------- notes, épingles, rapport */

  function statut(texte, alerte) {
    var s = el('etat-notes');
    if (s) { s.textContent = texte; s.className = alerte ? 'alerte-notes' : ''; }
  }
  function envoyer() {
    appeler('api/annotations', U).then(function () { statut('notes enregistrées dans ' + (SERVEUR.fichier || 'ANNOTATIONS.json')); },
                                       function (e) { statut('notes non enregistrées sur le serveur : ' + e.message, true); });
  }
  function sauver() {
    CFDI.toucher(U);
    try { localStorage.setItem(CLE_LOCALE, JSON.stringify(U)); } catch (e) { if (!SERVEUR) statut('stockage du navigateur refusé : exporter les notes pour les garder', true); }
    if (SERVEUR) { clearTimeout(attenteEnvoi); attenteEnvoi = setTimeout(envoyer, 400); }
  }
  function metaVue() { return { titre: VUE.titre || '', hash: chaine(etat) }; }

  function panneauNotes() {
    var cle = CFDI.cleVue(etat), v = U.vues[cle] || { commentaire: '', epingles: [] }, dans = CFDI.dansRapport(U, cle);
    return '<section class="notes"><h3>Notes sur cette vue</h3><div class="outils">' +
      '<button data-action="rapport"' + (dans ? ' class="actif"' : '') + '>' + (dans ? '✓ Dans le rapport — retirer' : 'Ajouter au rapport') + '</button> ' +
      (dans && CFDI.elementRapport(U, cle).hash !== chaine(etat) ? '<button data-action="rapport-cadrage" title="Zoom, couleurs et curseurs de cette vue">Reprendre ce cadrage et ces couleurs dans le rapport</button> ' : '') +
      (VUE.epinglable ? '<button data-action="epingler"' + (MODE_EPINGLE ? ' class="actif"' : '') + '>' +
        (MODE_EPINGLE ? 'Cliquer sur le graphique… (Échap : annuler)' : 'Épingler un point du graphique') + '</button>' : '') + '</div>' +
      '<textarea data-commentaire spellcheck="true" lang="fr" rows="3" placeholder="Commentaire : il suit cette vue (grandeur, conditions, configurations) et part avec elle dans le rapport.">' +
      E(v.commentaire) + '</textarea><div id="orthographe">' + propositions([{ ou: '', cle: 'vue:' + cle, texte: v.commentaire }]) + '</div>' + (v.epingles.length ? '<ol class="liste-epingles">' + CFDI.epinglesDe(U, cle).map(function (p) {
        return '<li value="' + p.n + '">' + E(p.texte || '(sans texte)') + ' <span class="discret">(' + nb(p.x) + ' ; ' + nb(p.y) + ')</span> ' +
               '<button class="petit" data-action="retirer-epingle" data-id="' + E(p.id) + '">retirer</button></li>';
      }).join('') + '</ol>' : '') + '</section>';
  }

  /* ------------------------------------------------------ orthographe */

  /** Les textes que l'utilisateur a écrits dans le rapport : où ils sont, et la clé qui permet de les récrire. */
  function textesDuRapport() {
    var G = U.rapport.garde, o = [['titre', 'Titre'], ['sous_titre', 'Sous-titre'], ['resume', 'Résumé']].map(function (k) { return { ou: k[1], cle: 'garde:' + k[0], texte: G[k[0]] }; });
    U.rapport.elements.forEach(function (x) {
      o.push({ ou: 'Titre de « ' + x.titre + ' »', cle: 'titre:' + x.cle, texte: x.titre, titre: true });
      var v = U.vues[x.cle];
      if (!v) return;
      o.push({ ou: 'Commentaire de « ' + x.titre + ' »', cle: 'vue:' + x.cle, texte: v.commentaire });
      v.epingles.forEach(function (p, i) { o.push({ ou: 'Épingle ' + (i + 1) + ' de « ' + x.titre + ' »', cle: 'epingle:' + p.id + ':' + x.cle, texte: p.texte }); });
    });
    return o;
  }
  function recrire(cle, f) {
    var m = /^(garde|titre|vue|epingle):([\s\S]*)$/.exec(cle), k = m[2];
    if (m[1] === 'garde') U.rapport.garde[k] = f(U.rapport.garde[k]);
    else if (m[1] === 'titre') { var x = CFDI.elementRapport(U, k); if (x) x.titre = f(x.titre); }
    else if (m[1] === 'vue') { var v = U.vues[k]; if (v) CFDI.commenter(U, k, { titre: v.titre, hash: v.hash }, f(v.commentaire)); }
    else {
      var i = k.indexOf(':'), w = U.vues[k.slice(i + 1)];
      (w ? w.epingles : []).forEach(function (p) { if (p.id === k.slice(0, i)) p.texte = f(p.texte); });
    }
  }
  /** Les corrections proposées pour ces textes : accepter, refuser (pour de bon), tout accepter. */
  function propositions(textes) {
    var n = 0, l = textes.map(function (t) {
      /* les titres viennent du site : leur typographie n'est pas à relire */
      var c = CFDI.corrections(t.texte, U.refus).filter(function (x) { return !t.titre || x.motif !== 'espace insécable'; });
      /* les espaces insécables manquantes d'un texte : une seule ligne, pas une par ponctuation */
      var insecables = c.filter(function (x) { return x.motif === 'espace insécable'; });
      if (insecables.length > 1) {
        c = c.filter(function (x) { return insecables.indexOf(x) < 0; }).concat([{ motif: 'espace insécable', lot: insecables.map(CFDI.cleCorrection).filter(function (k, i, l) { return l.indexOf(k) === i; }), avant: insecables.length + ' fois', apres: 'une espace insécable avant ; : ! ?' }]);
      }
      n += c.length;
      return c.length ? (t.ou ? '<h4>' + E(t.ou) + '</h4>' : '') + '<ul class="corrections">' + c.map(function (x) {
        function vu(s) { return x.lot ? E(s) : E(s).replace(/ /g, '<span class="espace">·</span>').replace(/\u00a0/g, '<span class="espace">⍽</span>'); }
        var a = ' data-texte="' + E(t.cle) + '" data-correction="' + E(JSON.stringify(x)) + '"';
        return '<li><del>' + vu(x.avant) + '</del> → <ins>' + vu(x.apres) + '</ins> <span class="discret">' + E(x.motif) + '</span> <button class="petit" data-action="corriger"' + a + '>corriger</button> ' +
               '<button class="petit" data-action="refuser-correction"' + a + ' title="Ne plus la proposer">ignorer</button></li>';
      }).join('') + '</ul>' : '';
    }).join('');
    if (!n) return '';
    return '<details class="orthographe" open><summary>' + n + ' correction' + (n > 1 ? 's' : '') + ' proposée' + (n > 1 ? 's' : '') + '</summary>' + l +
      '<button data-action="tout-corriger" data-textes="' + E(JSON.stringify(textes.map(function (t) { return t.cle; }))) + '">Tout corriger</button></details>';
  }

  function poserEpingle(x, y) {
    var texte = window.prompt('Texte de l’épingle (' + nb(x) + ' ; ' + nb(y) + ') :', '');
    MODE_EPINGLE = false;
    if (texte !== null) { CFDI.epingler(U, CFDI.cleVue(etat), metaVue(), Number(x.toPrecision(6)), Number(y.toPrecision(6)), texte); sauver(); }
    rendre();
  }

  function pageNotes() {
    VUE = { titre: '' };
    var l = CFDI.vuesAnnotees(U), o = ['<h2>Commentaires</h2><p class="sous">' + (SERVEUR ? 'Enregistrés dans SORTIE/ANNOTATIONS.json, et dans ce navigateur.'
      : 'Gardés dans ce navigateur : les exporter pour les transmettre. Servis par caracteriser.py --servir, ils vont dans SORTIE/ANNOTATIONS.json.') + '</p>'];
    o.push('<div class="outils"><button data-action="exporter-notes">Exporter (JSON)</button> <label class="bouton-fichier">Importer et fusionner… ' +
           '<input type="file" accept=".json,application/json" data-importer></label> <button data-action="effacer-notes">Tout effacer</button></div>');
    if (!l.length) o.push('<p class="note">Aucun commentaire. Chaque vue a, en bas de page, une zone « Notes sur cette vue » ; un graphique reçoit aussi des épingles.</p>');
    else {
      o.push('<table class="liste"><tr><th>Vue</th><th>Commentaire</th><th>Épingles</th><th>Rapport</th><th>Modifié</th></tr>' + l.map(function (v) {
        var c = v.commentaire.length > 240 ? v.commentaire.slice(0, 240) + '…' : v.commentaire;
        return '<tr><td><a href="' + E(v.hash || '#') + '">' + E(v.titre || v.cle) + '</a></td><td>' + E(c) + '</td><td class="nombre">' + v.epingles.length +
               '</td><td>' + (CFDI.dansRapport(U, v.cle) ? '✓' : '') + '</td><td class="nombre">' + E(String(v.modifie).slice(0, 16).replace('T', ' ')) + '</td></tr>';
      }).join('') + '</table>');
    }
    var aj = Object.keys(U.ajouts).filter(function (f) { return FAMILLES[f]; });
    if (aj.length) {
      o.push('<h3>Calculs ajoutés</h3><ul>' + aj.map(function (f) {
        return '<li><a href="#page=famille&f=' + encodeURIComponent(f) + '">' + E(FAMILLES[f].titre) + '</a> : ' + U.ajouts[f].length + ' calcul(s)</li>';
      }).join('') + '</ul>');
    }
    return o.join('');
  }

  /** Teinte d'un domaine du modèle : gris s'il est hors domaine, sinon son rang parmi les domaines valides. */
  function classeDomaine(n) {
    var hors = D.domaines.hors || [0];
    if (hors.indexOf(n) >= 0) return 'domaine-hors';
    var valides = CFDI.unique(D.domaines.idomai.concat(Object.keys(D.domaines.noms).map(Number))).filter(function (i) { return hors.indexOf(i) < 0; });
    return 'domaine-' + (1 + valides.indexOf(n) % 4);
  }

  function metaRapport() {
    return { titre: D.titre, sous_titre: D.sous_titre || '', date: D.date || '', modele: String(D.sous_titre || '').replace(/^modèle /, ''),
             generateur: 'cfd-validation · caracteriser.py · données du ' + (D.date || ''), sections: D.sections || [],
             isometrie: D.isometrie || '', plans: D.plans || '' };
  }

  function contenuVue() {
    return etat.page === 'famille' ? rendreFamille() : etat.page === 'point' && D.point ? pagePoint() : pageAccueil();
  }
  /** Une vue rendue sans toucher à l'écran, à la largeur d'une page et sans commandes : { html, graphes, vue }. */
  function horsEcran(hash) {
    var avant = { etat: etat, graphes: graphes, vue: VUE, mode: MODE_EPINGLE, largeur: IMPRESSION, exporter: exporter };
    etat = lireEtat(hash);
    etat.page = etat.page || 'accueil';
    IMPRESSION = IMPRESSION || 700;
    MODE_EPINGLE = false;
    graphes = [];
    VUE = { titre: '' };
    try {
      var h = contenuVue();
      return { html: h, graphes: graphes, vue: VUE };
    } finally {
      etat = avant.etat; graphes = avant.graphes; VUE = avant.vue; MODE_EPINGLE = avant.mode; IMPRESSION = avant.largeur; exporter = avant.exporter;
    }
  }

  function blocDe(G, titre) {
    if (G.carte) return CFDI.blocCarte(G.spec, titre);
    if (G.marques) return CFDI.blocSilhouette(D.silhouette, G.marques);
    return CFDI.blocCourbes(G.spec, G.gr, titre);
  }
  /** Le texte d'un nœud, dont les indices et exposants restent des balises (rendu.py en fait du mathtext). */
  function libelle(n) {
    return Array.prototype.map.call(n.childNodes, function (c) {
      if (c.nodeType === 3) return E(c.nodeValue.replace(/\s+/g, ' '));
      if (c.nodeType !== 1 || c.classList.contains('ecran') || /^(svg|button|input|script)$/i.test(c.tagName)) return '';
      var t = c.tagName.toLowerCase(), h = libelle(c);
      return t === 'sub' || t === 'sup' ? '<' + t + '>' + h + '</' + t + '>' : h;
    }).join('');
  }
  function blocTableau(t) {
    var lignes = Array.prototype.map.call(t.rows, function (l) { return Array.prototype.map.call(l.cells, function (c) { return libelle(c).trim(); }); });
    var entete = lignes.length && t.rows[0].cells.length && Array.prototype.every.call(t.rows[0].cells, function (c, i) { return c.tagName === 'TH' || (t.classList.contains('point') && !!c); }) ? lignes.shift() : [];
    // une colonne sans un mot (la jauge d'un écart) ne dit rien sur le papier
    var n = lignes.reduce(function (m, l) { return Math.max(m, l.length); }, entete.length), utiles = [];
    for (var i = 0; i < n; i++) if ((entete[i] || '') || lignes.some(function (l) { return l[i]; })) utiles.push(i);
    function garder(l) { return utiles.map(function (k) { return l[k] || ''; }); }
    return { genre: 'tableau', entetes: garder(entete), lignes: lignes.map(garder) };
  }
  /** Une vue en blocs, dans l'ordre de la page : ce que la page montre, le rapport le montre. */
  function decrireVue(hash) {
    var r = horsEcran(hash), racine = new DOMParser().parseFromString('<body>' + r.html + '</body>', 'text/html').body, blocs = [];
    function graphe(n) { return r.graphes[Number(n.getAttribute('data-graphe'))]; }
    function parcourir(noeud) {
      Array.prototype.forEach.call(noeud.children, function (n) {
        var c = n.classList, t = n.tagName;
        if (c.contains('commandes') || c.contains('outils') || c.contains('fil') || c.contains('suite') || c.contains('ecran') || c.contains('pied') || /^(H2|DETAILS|BUTTON|SCRIPT|svg)$/.test(t)) return;
        if (c.contains('mosaique')) {
          blocs.push({ genre: 'mosaique', panneaux: Array.prototype.map.call(n.querySelectorAll('[data-graphe]'), function (k) {
            var G = graphe(k);
            return blocDe(G, (G.options && G.options.titre) || G.titre || '');
          }) });
        } else if (c.contains('trace')) blocs.push(blocDe(graphe(n), ''));
        else if (c.contains('legende')) { if (n.getAttribute('data-texte')) blocs.push({ genre: 'texte', style: 'note', texte: E(n.getAttribute('data-texte')) }); }
        else if (t === 'TABLE') blocs.push(blocTableau(n));
        else if (t === 'H3' || t === 'H4') blocs.push({ genre: 'texte', style: t === 'H3' ? 'titre' : 'sous-titre', texte: libelle(n).trim() });
        else if (t === 'P') { var x = libelle(n).trim(); if (x) blocs.push({ genre: 'texte', style: c.contains('note') || c.contains('sous') ? 'note' : 'corps', texte: x }); }
        else if (t === 'UL') Array.prototype.forEach.call(n.children, function (l) { blocs.push({ genre: 'texte', style: 'corps', texte: '– ' + libelle(l).trim() }); });
        else if (c.contains('alerte')) { blocs.push({ genre: 'texte', style: 'sous-titre', texte: libelle(n.querySelector('b') || n).trim() }); Array.prototype.forEach.call(n.querySelectorAll('li'), function (l) { blocs.push({ genre: 'texte', style: 'corps', texte: '– ' + libelle(l).trim() }); }); }
        else parcourir(n);
      });
    }
    parcourir(racine);
    // les conditions sont déjà le sous-titre de la figure
    var f = r.vue.figure || (function () { var m = String(r.vue.titre || '').split(' — '); return { titre: E(m.shift()), sous: E(m.join(' · ')) }; })();
    blocs = blocs.filter(function (b) { return !(b.genre === 'texte' && b.texte === f.sous); });
    return { titre: f.titre, sous: f.sous, blocs: blocs, pied: r.vue.pied || [] };
  }
  /** Tout le rapport en données : `caracteriser.py --rapport`, ou le serveur, en fait le PDF. */
  function decrireRapport() {
    var M = metaRapport(), G = Object.assign({}, U.rapport.garde);
    G.titre = G.titre || M.titre; G.date = G.date || M.date; G.modele = M.modele; G.generateur = M.generateur;
    return { version: 1, garde: G, isometrie: M.isometrie, plans: M.plans, silhouette: D.silhouette || null,
      sections: CFDI.groupesRapport(U.rapport.elements, M.sections, U.rapport.sections).map(function (gr) {
        return { titre: gr.titre, legende: gr.legende, vues: gr.elements.map(function (x) {
          var v = U.vues[x.cle] || { commentaire: '', epingles: [] }, d = decrireVue(x.hash);
          return { nom: x.titre, titre: d.titre, sous: d.sous, blocs: d.blocs, pied: d.pied, commentaire: v.commentaire,
                   epingles: CFDI.epinglesDe(U, x.cle).map(function (p) { return { n: p.n, texte: p.texte }; }) };
        }) };
      }) };
  }

  /** Une vue du rapport, rendue comme à l'écran à la largeur d'une page, sans commandes, avec son commentaire. */
  function rendreElement(x) {
    var h = horsEcran(x.hash).html;
    var v = U.vues[x.cle], notes = '';
    if (v && (v.commentaire.trim() || v.epingles.length)) {
      notes = '<div class="commentaire-rapport">' + CFDI.paragraphes(v.commentaire) + (v.epingles.length ? '<ol class="liste-epingles">' + CFDI.epinglesDe(U, x.cle).map(function (p) {
        return '<li value="' + p.n + '">' + E(p.texte || '(sans texte)') + '</li>';
      }).join('') + '</ol>' : '') + '</div>';
    }
    return '<div class="contenu-vue">' + h + '</div>' + notes;
  }

  function documentHTML() { return '<div class="document">' + CFDI.documentRapport(U, metaRapport(), rendreElement) + '</div>'; }

  /** La place d'une vue dans le site : pages générales, puis familles et grandeurs dans l'ordre du menu. */
  function rangSite(x) {
    var e = lireEtat(x.hash), F = FAMILLES[e.f];
    if (!F) return e.page === 'point' ? -1 : -2;
    return D.familles.indexOf(F) + (F.grandeurs.map(function (q) { return q.cle; }).indexOf(e.g) + 1) / 1000;
  }

  function pageRapport() {
    VUE = { titre: '' };
    var G = U.rapport.garde, L = U.rapport.elements, M = metaRapport();
    var o = ['<h2>Rapport</h2><p class="sous">Les vues choisies (« Ajouter au rapport », en bas de chaque vue) avec leurs commentaires et épingles, rangées par section : ' +
             'page de garde, sommaire, puis chaque section et ses vues. En PDF, ou en Word pour reprendre textes, tableaux et figures ailleurs.</p>'];
    var rien = L.length ? '' : ' disabled';
    o.push('<div class="outils">' + (SERVEUR ? '<button data-action="creer-pdf" class="principal"' + rien + '>Créer le PDF</button> <button data-action="creer-word" class="principal"' + rien + '>Créer le document Word</button> '
             : '<button data-action="decrire-rapport" class="principal"' + rien + '>Enregistrer la description (pour le PDF et Word)</button> ') +
           '<button data-action="imprimer"' + rien + '>Imprimer depuis le navigateur (figures du site)</button> ' +
           bouton(etat.apercu ? 'Revenir à l’édition' : 'Aperçu', { apercu: etat.apercu ? null : '1' }, !!etat.apercu) + '</div>' +
           (MESSAGE.rapport ? '<p class="' + (MESSAGE.rapport.alerte ? 'alerte' : 'sous') + '">' + MESSAGE.rapport.html + '</p>' : '') +
           '<p class="note">' + (SERVEUR ? 'Les deux sont écrits par caracteriser.py : mêmes vues, mêmes zooms, figures retracées par cfd-plot au format des figures de SORTIE/.'
             : 'Ouvert comme fichier, le site ne peut pas tracer avec cfd-plot. Enregistrer la description, puis : <code>python caracteriser.py --rapport RAPPORT.json</code> (PDF), avec <code>--format docx</code> pour Word — ou servir le site (<code>--servir-seul</code>), qui le fait d’un clic.') + '</p>');
    if (etat.apercu) {
      o.push(L.length ? '<div class="apercu">' + documentHTML() + '</div>' : '<p class="note">Rien à prévisualiser : aucune vue dans le rapport.</p>');
      return o.join('');
    }
    function champ(k, libelle, defaut) {
      return '<label><span>' + libelle + '</span><input type="text" spellcheck="true" lang="fr" data-garde="' + k + '" value="' + E(G[k]) + '" placeholder="' + E(defaut || '') + '"></label>';
    }
    o.push('<h3>Page de garde</h3><div class="formulaire garde-formulaire">' + champ('titre', 'Titre', M.titre) + champ('sous_titre', 'Sous-titre', '') +
           champ('auteur', 'Auteur', '') + champ('reference', 'Référence', '') + champ('date', 'Date', M.date) + '</div>' +
           '<label class="resume"><span>Résumé</span><textarea data-garde="resume" spellcheck="true" lang="fr" rows="4" placeholder="Ce que le lecteur doit retenir (une ligne vide sépare deux paragraphes).">' +
           E(G.resume) + '</textarea></label>');
    o.push(propositions(textesDuRapport()));
    o.push('<h3>Contenu (' + L.length + ' vue' + (L.length > 1 ? 's' : '') + ')</h3>');
    if (!L.length) o.push('<p class="note">Aucune vue : ouvrir une vue (courbes, carte, point de vol…) et cliquer « Ajouter au rapport » en bas de page, ou ajouter une section entière ci-dessous.</p>');
    else {
      var gr = CFDI.groupesRapport(L, M.sections, U.rapport.sections);
      var choix = M.sections.map(function (x) { return [x.cle, x.titre]; }).concat([['', 'Vues générales']]);
      o.push('<table class="liste rapport-liste"><tr><th>#</th><th>Titre (modifiable)</th><th>Section</th><th>Commentaire</th><th></th></tr>' + gr.map(function (g, k) {
        return '<tr class="tete-section"><th>' + (k + 1) + '</th><th colspan="3">' + E(g.titre) + '</th><td class="actions">' +
          '<button class="petit" data-action="monter-section" data-cle="' + E(g.cle) + '" title="Monter toute la section"' + (k ? '' : ' disabled') + '>↑ section</button>' +
          '<button class="petit" data-action="descendre-section" data-cle="' + E(g.cle) + '" title="Descendre toute la section"' + (k < gr.length - 1 ? '' : ' disabled') + '>↓ section</button></td></tr>' +
          g.elements.map(function (x, m) {
            var v = U.vues[x.cle], i = L.indexOf(x);
            return '<tr><td class="nombre">' + (k + 1) + '.' + (m + 1) + '</td><td><input type="text" spellcheck="true" lang="fr" data-titre-element="' + i + '" value="' + E(x.titre) + '"></td><td><select data-section-element="' + i + '" aria-label="Section de cette vue">' +
              choix.map(function (c) { return '<option value="' + E(c[0]) + '"' + (c[0] === g.cle ? ' selected' : '') + '>' + E(c[1]) + '</option>'; }).join('') +
              '</select></td><td>' + (v && v.commentaire.trim() ? '✓' : '') + (v && v.epingles.length ? ' ' + v.epingles.length + ' épingle(s)' : '') + '</td><td class="actions">' +
              '<a href="' + E(x.hash) + '">voir</a> <button class="petit" data-action="monter" data-i="' + i + '"' + (m ? '' : ' disabled') + '>↑</button>' +
              '<button class="petit" data-action="descendre" data-i="' + i + '"' + (m < g.elements.length - 1 ? '' : ' disabled') + '>↓</button>' +
              '<button class="petit" data-action="retirer-rapport" data-i="' + i + '">retirer</button></td></tr>';
          }).join('');
      }).join('') + '</table>');
    }
    o.push('<p class="outils">' + (L.length ? '<button data-action="ranger-rapport" title="Sections et vues dans l’ordre du menu">Remettre dans l’ordre du site</button> ' : '') +
      '<label>Ajouter toute une section : <select id="section-entiere">' + M.sections.filter(function (x) { return D.familles.some(function (f) { return f.section === x.cle; }); }).map(function (x) {
        return '<option value="' + E(x.cle) + '">' + E(x.titre) + '</option>';
      }).join('') + '</select></label> <button data-action="ajouter-section">Ajouter ses vues</button></p>' +
      '<p class="note">Une vue ajoutée se range d’elle-même dans sa section, à sa place dans le menu ; les flèches changent l’ordre des vues et des sections. Le PDF, Word et l’impression le suivent.</p>');
    o.push('<p class="note">En imprimant depuis le navigateur : destination « Enregistrer au format PDF », format A4 portrait, ' +
           'cocher « Graphiques d’arrière-plan » pour garder les couleurs des cartes.</p>');
    return o.join('');
  }

  /**
   * Le mode impression : le rapport remplace le site à l'écran, et y reste tant qu'on n'en sort pas.
   * Rien n'est défait sur `afterprint` : l'évènement part à la fermeture de l'aperçu, alors que la boîte
   * d'impression du système (« Print to PDF ») relit la page ensuite — elle n'y trouvait plus le rapport.
   */
  function enImpression() { return document.body.classList.contains('imprimer'); }
  function preparerImpression() {
    IMPRESSION = 700;
    try {
      el('impression').innerHTML = '<div class="barre-impression"><button class="principal">Imprimer / enregistrer en PDF</button> ' +
        '<button>Revenir au site</button></div>' + documentHTML();
    } finally { IMPRESSION = null; }
    var b = el('impression').querySelectorAll('.barre-impression button');
    b[0].addEventListener('click', function () { window.print(); });
    b[1].addEventListener('click', finImpression);
    document.body.classList.add('imprimer');
    window.scrollTo(0, 0);
  }
  function imprimer() {
    preparerImpression();
    setTimeout(function () { window.print(); }, 60);
  }
  function finImpression() {
    if (!enImpression()) return;
    document.body.classList.remove('imprimer');
    el('impression').innerHTML = '';
    rendre();
  }

  /* ---------------------------------------------------------------- rendu */

  function rendreFamille() {
    var F = FAMILLES[etat.f];
    if (!F) return '<p class="alerte">Famille « ' + E(etat.f || '') + ' » inconnue.</p>';
    if (CMP() && !confsVues(F).length) {  /* l'excès de poussée à vide, par exemple */
      VUE = { titre: '' };
      return enTete(F) + '<div class="commandes">' + groupesComparaison(F, false).join('') + '</div><p class="alerte">Rien à comparer ici pour ' + E(etatMasse().libelle) + '.</p>';
    }
    return F.genre === 'carte' ? vueCarte(F) : F.genre === 'poles' ? vuePoles(F) : F.genre === 'diagramme' ? vueDiagramme(F) :
      F.genre === 'controle' ? vueControle(F) : vueCourbes(F);
  }

  function telecharger(nom, texte, type) {
    telechargerBlob(nom, new Blob([texte], { type: type }));
  }
  function telechargerBlob(nom, blob) {
    var a = document.createElement('a'), u = URL.createObjectURL(blob);
    a.href = u; a.download = nom; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(u); }, 1000);
  }
  function copier(texte, b) {
    function dit(t) { var a = b.textContent; b.textContent = t; setTimeout(function () { b.textContent = a; }, 1300); }
    function repli() {
      var z = document.createElement('textarea');
      z.value = texte; document.body.appendChild(z); z.select();
      try { dit(document.execCommand('copy') ? 'Copié' : 'Copie refusée'); } catch (e) { dit('Copie refusée'); }
      z.remove();
    }
    if (navigator.clipboard && g.isSecureContext) navigator.clipboard.writeText(texte).then(function () { dit('Copié'); }, repli); else repli();
  }
  function repondre(b, t) { if (b._avant === undefined) b._avant = b.textContent; b.textContent = t; clearTimeout(b._att); b._att = setTimeout(function () { b.textContent = b._avant; b.disabled = false; }, 1600); }
  function nomFichier() {
    return String((exporter && exporter.nom) || VUE.titre || 'vue').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9.=+-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 90);
  }
  /** Toute la vue en une image SVG : titre, conditions, légende, graphiques côte à côte. */
  function imageVue() {
    var f = VUE.figure || { titre: E(VUE.titre || ''), sous: '' }, vues = {}, cles = [], plus = 0;
    graphes.forEach(function (G) {
      ((G.spec && G.spec.series) || []).forEach(function (t) { if (t.nom && !t.muette && !vues[t.nom]) { vues[t.nom] = 1; cles.push(t); } });
      plus = Math.max(plus, (G.spec && G.spec.largeur) || 0);
    });
    return svgAutonome(CFDI.planche({ titre: f.titre, sous: f.sous, legende: cles, pied: VUE.pied, largeur: Math.max(760, Math.min(1500, graphes.length > 2 ? 3 * plus + 60 : 2 * plus + 50)),
      dessins: graphes.map(function (G) { return { svg: G.image || (G.carte || G.gr).svg, titre: (G.options && G.options.titre) || G.titre || '' }; }) }));
  }
  function enPng(svg) {
    return new Promise(function (ok, ko) {
      var u = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' })), im = new Image();
      im.onload = function () {
        var e = Math.min(2.5, 8000 / Math.max(im.width, im.height)), c = document.createElement('canvas');
        c.width = Math.round(im.width * e); c.height = Math.round(im.height * e);
        var x = c.getContext('2d');
        x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height);
        x.drawImage(im, 0, 0, c.width, c.height);
        URL.revokeObjectURL(u);
        c.toBlob(function (b) { if (b) ok(b); else ko(new Error('image vide')); }, 'image/png');
      };
      im.onerror = function () { URL.revokeObjectURL(u); ko(new Error('image illisible')); };
      im.src = u;
    });
  }
  /** Une image (promesse de PNG) au presse-papiers ; un navigateur qui ne sait pas la reçoit en fichier. */
  function copierImage(promesse, b) {
    b.disabled = true;
    function enFichier() { return promesse.then(function (i) { telechargerBlob(nomFichier() + '.png', i); repondre(b, 'Presse-papiers refusé : enregistrée'); }); }
    var fait = navigator.clipboard && navigator.clipboard.write && g.ClipboardItem && g.isSecureContext
      ? navigator.clipboard.write([new g.ClipboardItem({ 'image/png': promesse })]).then(function () { repondre(b, 'Image copiée'); }, enFichier) : enFichier();
    fait.catch(function (e) { repondre(b, 'Échec'); window.alert('Image : ' + e.message); });
  }
  /** La vue retracée par cfd-plot, par le serveur : promesse d'un Blob. */
  function figureCfdPlot(format) {
    var d = decrireVue(chaine(etat));
    d.silhouette = D.silhouette || null;
    d.format = format;
    return fetch('api/figure', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) }).then(function (r) {
      return r.ok ? r.blob() : r.json().then(function (j) { throw new Error(j.erreur || 'HTTP ' + r.status); });
    });
  }
  function enregistrerCfdPlot(format, b) {
    b.disabled = true;
    figureCfdPlot(format).then(function (i) { telechargerBlob(nomFichier() + '_cfdplot.' + format, i); repondre(b, 'Enregistré'); },
                               function (e) { repondre(b, 'Échec'); window.alert('cfd-plot : ' + e.message); });
  }
  /* une figure enregistrée seule a besoin des règles de la page */
  function svgAutonome(svg) {
    var regles = '';
    Array.prototype.forEach.call(document.styleSheets, function (s) {
      Array.prototype.forEach.call(s.cssRules, function (c) { if (/svg|:root/.test(c.selectorText || '')) regles += c.cssText.replace(/svg\.graphique /g, '').replace(/svg /g, ''); });
    });
    return svg.replace(/<rect class="cible"[^>]*>/, '').replace(/(<svg[^>]*>)/, '$1<style>text{font-family:sans-serif}' + regles.replace(/</g, '') + '</style><rect width="100%" height="100%" fill="#fff"/>');
  }

  function brancherBoutons(racine) {
    Array.prototype.forEach.call(racine.querySelectorAll('button[data-action]'), function (b) {
      b.addEventListener('click', function () {
        var a = b.getAttribute('data-action');
        if (a === 'copier') copier(exporter.texte('\t'), b);
        else if (a === 'csv') telecharger(nomFichier() + '.csv', exporter.texte(','), 'text/csv');
        else if (ACTIONS[a]) ACTIONS[a](b);
      });
    });
  }
  function brancher() {
    var vue = el('vue'), bulle = el('infobulle');
    function montrer(ev, html) {
      bulle.innerHTML = html; bulle.style.display = 'block';
      var w = bulle.offsetWidth, x = ev.pageX + 16;
      if (x + w > window.scrollX + document.documentElement.clientWidth - 8) x = ev.pageX - w - 16;
      bulle.style.left = Math.max(4, x) + 'px'; bulle.style.top = (ev.pageY + 14) + 'px';
    }
    function cacher() { bulle.style.display = 'none'; }
    Array.prototype.forEach.call(vue.querySelectorAll('[data-graphe]'), function (n) {
      var G = graphes[Number(n.getAttribute('data-graphe'))];
      if (!G || G.image || n.closest('.document')) return;  /* une vue du rapport n'est pas interactive */
      var svg = n.querySelector('svg'), zone = svg.querySelector('.lecture'), depart = null;
      function position(ev) {
        var r = svg.getBoundingClientRect(), f = svg.viewBox.baseVal.width / r.width;
        return { x: (ev.clientX - r.left) * f, y: (ev.clientY - r.top) * f };
      }
      if (G.carte) {
        var c = G.carte;
        function dans(p) { return p.x >= c.cadre.x0 && p.x <= c.cadre.x1 && p.y >= c.cadre.y1 && p.y <= c.cadre.y0; }
        svg.addEventListener('mousemove', function (ev) {
          var p = position(ev);
          if (!dans(p)) { cacher(); return; }
          var x = c.ex.inverse(p.x), y = c.ey.inverse(p.y), z = CFDI.bilineaire(G.q, x, y);
          montrer(ev, '<b>' + G.G.symbole + ' = ' + nb(z) + (CFDI.fini(z) && G.G.unite !== '-' ? ' ' + E(G.G.unite) : '') + '</b><br>' + valeurDim(G.F.x, x) + '<br>' + valeurDim(G.F.y, y));
        });
        svg.addEventListener('mouseleave', cacher);
        svg.addEventListener('click', function (ev) {
          var p = position(ev);
          if (!dans(p)) return;
          if (MODE_EPINGLE) poserEpingle(c.ex.inverse(p.x), c.ey.inverse(p.y));
          else changer({ cx: Number(c.ex.inverse(p.x).toPrecision(4)), cy: Number(c.ey.inverse(p.y).toPrecision(4)) });
        });
        return;
      }
      var gr = G.gr, spec = G.spec, cadre = gr.cadre;
      function dedans(p) { return p.x >= cadre.x0 && p.x <= cadre.x1 && p.y >= cadre.y1 && p.y <= cadre.y0; }
      svg.addEventListener('mousemove', function (ev) {
        var p = position(ev);
        if (depart) {
          zone.innerHTML = '<rect class="cadre-zoom" x="' + Math.min(p.x, depart.x) + '" y="' + Math.min(p.y, depart.y) + '" width="' + Math.abs(p.x - depart.x) + '" height="' + Math.abs(p.y - depart.y) + '"/>';
          cacher(); return;
        }
        if (!dedans(p) || G.options.muet) { zone.innerHTML = ''; cacher(); return; }
        if (spec.points) {
          var q = CFDI.plusProchePoint(spec.points, gr, p);
          if (q) montrer(ev, q.info); else cacher();
          return;
        }
        var l = CFDI.lectureEnX(spec.series, gr.ex.inverse(p.x));
        if (!l) return;
        var px = gr.ex(l.x), F = G.options.F;
        zone.innerHTML = '<line class="curseur" x1="' + px + '" y1="' + cadre.y1 + '" x2="' + px + '" y2="' + cadre.y0 + '"/>' + l.lignes.map(function (k) {
          return CFDI.fini(k.y) && k.y >= gr.dy[0] && k.y <= gr.dy[1] ? '<circle cx="' + px + '" cy="' + gr.ey(k.y) + '" r="4" fill="' + E(k.serie.couleur) + '" stroke="#fff" stroke-width="1.5"/>' : '';
        }).join('');
        montrer(ev, (F ? '<b>' + valeurDim(F.x, l.x) + '</b>' : '<b>' + nb(l.x) + '</b>') + '<table>' + l.lignes.map(function (k) {
          return '<tr><td><i style="background:' + E(k.serie.couleur) + '"></i>' + (k.serie.nom || '') + '</td><td class="nombre">' + nb(k.y) + '</td></tr>';
        }).join('') + '</table>');
      });
      svg.addEventListener('mouseleave', function () { if (!depart) zone.innerHTML = ''; cacher(); });
      if (G.options.zoom) {
        svg.addEventListener('mousedown', function (ev) { var p = position(ev); if (!MODE_EPINGLE && dedans(p)) { depart = p; ev.preventDefault(); } });
        svg.addEventListener('click', function (ev) { var p = position(ev); if (MODE_EPINGLE && dedans(p)) poserEpingle(gr.ex.inverse(p.x), gr.ey.inverse(p.y)); });
        svg.addEventListener('mouseup', function (ev) {
          if (!depart) return;
          var p = position(ev), a = depart;
          depart = null; zone.innerHTML = '';
          if (Math.abs(p.x - a.x) < 8 || Math.abs(p.y - a.y) < 8) return;
          var b = function (f, u, w, lo, hi) { return [f.inverse(u), f.inverse(w)].map(function (t) { return Math.max(lo, Math.min(hi, t)); }).sort(function (s, t) { return s - t; }).map(function (t) { return Number(t.toPrecision(5)); }).join(','); };
          changer({ zx: b(gr.ex, a.x, p.x, gr.dx[0], gr.dx[1]), zy: b(gr.ey, a.y, p.y, gr.dy[0], gr.dy[1]) });
        });
      }
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-curseur]'), function (n) {
      n.addEventListener('input', function () {
        var m = {}, id = n.id;
        m[n.getAttribute('data-curseur')] = JSON.parse(n.getAttribute('data-liste'))[Number(n.value)];
        changer({ d: m }, true);  /* pas d'entrée d'historique par cran du curseur */
        var r = el(id);
        if (r) r.focus();
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-hash]'), function (n) {
      n.addEventListener('change', function () { var m = {}; m[n.getAttribute('data-hash')] = n.value || null; changer(m); });
    });
    brancherBoutons(vue);
    Array.prototype.forEach.call(vue.querySelectorAll('[data-creer]'), function (n) {
      n.addEventListener(n.tagName === 'SELECT' ? 'change' : 'input', function () {
        var s = SAISIE.creer, k = n.getAttribute('data-creer');
        if (k.slice(0, 2) === 'xv') s.xv[Number(k.slice(2))] = n.value; else s[k] = n.value;
        if (n.tagName !== 'SELECT') return;
        if (k === 'x') s.xv = null; else s[k === 'd1' ? 'v1' : 'v2'] = n.value ? listeDe(n.value) : '';
        if (k === 'd1' && !n.value) { s.d2 = ''; s.v2 = ''; }
        rendre();
        var apres = el('vue').querySelector('select[data-creer="' + k + '"]');
        if (apres) apres.focus();
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('[data-creer-fixe]'), function (n) {
      n.addEventListener('input', function () { SAISIE.creer.fixes[n.getAttribute('data-creer-fixe')] = n.value; });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('[data-creer-conf]'), function (n) {
      n.addEventListener('change', function () {
        SAISIE.creer.confs = Array.prototype.filter.call(vue.querySelectorAll('[data-creer-conf]'), function (q) { return q.checked; }).map(function (q) { return q.getAttribute('data-creer-conf'); });
        rendre();
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('textarea[data-commentaire]'), function (z) {
      z.addEventListener('input', function () {
        var cle = CFDI.cleVue(etat);
        CFDI.commenter(U, cle, metaVue(), z.value); sauver(); rendreMenu();
        /* les propositions suivent une pause dans la frappe */
        clearTimeout(z._att);
        z._att = setTimeout(function () {
          var p = el('orthographe');
          if (!p || cle !== CFDI.cleVue(etat)) return;
          p.innerHTML = propositions([{ ou: '', cle: 'vue:' + cle, texte: z.value }]);
          brancherBoutons(p);
        }, 900);
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('[data-garde]'), function (z) {
      z.addEventListener('input', function () { U.rapport.garde[z.getAttribute('data-garde')] = z.value; sauver(); });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-titre-element]'), function (z) {
      z.addEventListener('input', function () { U.rapport.elements[Number(z.getAttribute('data-titre-element'))].titre = z.value; sauver(); });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('select[data-section-element]'), function (z) {
      z.addEventListener('change', function () { CFDI.changerSection(U, Number(z.getAttribute('data-section-element')), z.value); sauver(); rendre(); });
    });
    var F = FAMILLES[etat.f];
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-entree]'), function (z) {
      z.addEventListener('input', function () { (SAISIE[F.id] = SAISIE[F.id] || {})[z.getAttribute('data-entree')] = z.value; });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('details.calcul'), function (z) {
      z.addEventListener('toggle', function () { if (F) (SAISIE[F.id] = SAISIE[F.id] || {}).ouvert = z.open; });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-ajout-dim]'), function (z) {
      z.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') ACTIONS['ajouter-valeur'](); });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-importer]'), function (z) {
      z.addEventListener('change', function () {
        var f = z.files && z.files[0];
        if (!f) return;
        var r = new FileReader();
        r.onload = function () {
          try {
            U = CFDI.fusionner(U, CFDI.lireEtatUtilisateur(String(r.result)));
            appliquerAjouts(); sauver(); rendre();
          } catch (e) { window.alert('Import refusé : ' + e.message); }
        };
        r.readAsText(f);
      });
    });
  }

  /* les boutons data-action de la vue, hors copier / csv / svg */
  var ACTIONS = {
    'rapport': function () {
      CFDI.basculerRapport(U, { cle: CFDI.cleVue(etat), hash: chaine(etat), titre: VUE.titre || '', section: VUE.section || '' }, rangSite);
      sauver(); rendre();
    },
    'epingler': function () { MODE_EPINGLE = !MODE_EPINGLE; rendre(); },
    'retirer-epingle': function (b) { CFDI.retirerEpingle(U, CFDI.cleVue(etat), b.getAttribute('data-id')); sauver(); rendre(); },
    'ajouter-valeur': function () {
      var F = FAMILLES[etat.f], fait = false;
      Array.prototype.forEach.call(el('vue').querySelectorAll('input[data-ajout-dim]'), function (n) {
        if (!fait && n.value.trim()) { fait = true; ajouterValeur(F, n.getAttribute('data-ajout-dim'), n.value); }
      });
      if (!fait) dire(F, 'Donner une valeur dans l’une des cases.', true);
    },
    'calculer-courbe': function () { calculerCourbe(FAMILLES[etat.f]); },
    'reinitialiser': function () { var F = FAMILLES[etat.f]; SAISIE[F.id] = { ouvert: true }; delete MESSAGE[F.id]; rendre(); },
    'retirer-calcul': function (b) {
      var F = FAMILLES[etat.f];
      CFDI.retirerCalcul(U, F.id, b.getAttribute('data-id'));
      appliquerAjouts(); sauver(); delete MESSAGE[F.id]; rendre();
    },
    'exporter-notes': function () { telecharger('ANNOTATIONS.json', JSON.stringify(U, null, 1), 'application/json'); },
    'effacer-notes': function () {
      if (!window.confirm('Effacer tous les commentaires, épingles, le rapport et les calculs ajoutés ?')) return;
      U = CFDI.toucher(CFDI.etatVide()); appliquerAjouts(); sauver(); rendre();
    },
    'copier-image': function (b) { copierImage(enPng(imageVue()), b); },
    'png': function () { enPng(imageVue()).then(function (i) { telechargerBlob(nomFichier() + '.png', i); }, function (e) { window.alert(e.message); }); },
    'svg': function () { telecharger(nomFichier() + '.svg', imageVue(), 'image/svg+xml'); },
    'cp-copier': function (b) { copierImage(figureCfdPlot('png'), b); },
    'cp-png': function (b) { enregistrerCfdPlot('png', b); },
    'cp-svg': function (b) { enregistrerCfdPlot('svg', b); },
    'cp-pdf': function (b) { enregistrerCfdPlot('pdf', b); },
    'palette-partout': function (b) {
      var genre = b.getAttribute('data-genre'), m = {};
      U.palettes[genre] = palette(genre);
      m[genre === 'cartes' ? 'pac' : 'pal'] = null;
      sauver(); changer(m);
    },
    'rapport-cadrage': function () {
      var x = CFDI.elementRapport(U, CFDI.cleVue(etat));
      if (x) { x.hash = chaine(etat); sauver(); rendre(); }
    },
    'creer-pdf': function (b) { creerRapport(b, 'pdf'); },
    'creer-word': function (b) { creerRapport(b, 'word'); },
    'decrire-rapport': function () { telecharger('RAPPORT.json', JSON.stringify(decrireRapport()), 'application/json'); },
    'creer-figure': creerFigure,
    'retirer-creation': function (b) {
      var id = b.getAttribute('data-id'), F = FAMILLES[id];
      if (!window.confirm('Retirer « ' + (F ? F.titre : id) + ' », ses notes et ses vues du rapport ?')) return;
      CFDI.retirerCreation(U, id); appliquerAjouts(); sauver(); location.hash = '#page=creer&s=' + encodeURIComponent(F ? F.section : '');
      rendre();
    },
    'imprimer': imprimer,
    'monter': function (b) { CFDI.deplacerRapport(U, Number(b.getAttribute('data-i')), -1); sauver(); rendre(); },
    'descendre': function (b) { CFDI.deplacerRapport(U, Number(b.getAttribute('data-i')), 1); sauver(); rendre(); },
    'monter-section': function (b) { CFDI.deplacerSection(U, D.sections, b.getAttribute('data-cle'), -1); sauver(); rendre(); },
    'descendre-section': function (b) { CFDI.deplacerSection(U, D.sections, b.getAttribute('data-cle'), 1); sauver(); rendre(); },
    'ranger-rapport': function () { CFDI.rangerRapport(U, rangSite); sauver(); rendre(); },
    'ajouter-section': function () {
      var cle = el('section-entiere').value;
      D.familles.filter(function (f) { return f.section === cle && f.grandeurs.some(function (q) { return !q.vide; }); }).forEach(function (f) {
        var hash = '#page=famille&f=' + encodeURIComponent(f.id), k = CFDI.cleVue(lireEtat(hash));
        if (!CFDI.dansRapport(U, k)) CFDI.basculerRapport(U, { cle: k, hash: hash, titre: horsEcran(hash).vue.titre || f.titre, section: cle }, rangSite);
      });
      sauver(); rendre();
    },
    'corriger': function (b) {
      var c = JSON.parse(b.getAttribute('data-correction'));
      recrire(b.getAttribute('data-texte'), function (t) { return c.lot ? CFDI.corrections(t, U.refus).filter(function (x) { return x.motif === c.motif; }).reverse().reduce(CFDI.corriger, t) : CFDI.corriger(t, c); });
      CFDI.toucher(U); sauver(); rendre();
    },
    'refuser-correction': function (b) {
      var c = JSON.parse(b.getAttribute('data-correction'));
      (c.lot || [CFDI.cleCorrection(c)]).forEach(function (k) { if (U.refus.indexOf(k) < 0) U.refus.push(k); });
      CFDI.toucher(U); sauver(); rendre();
    },
    'tout-corriger': function (b) {
      JSON.parse(b.getAttribute('data-textes')).forEach(function (k) { recrire(k, function (t) { return CFDI.toutCorriger(t, U.refus); }); });
      CFDI.toucher(U); sauver(); rendre();
    },
    'retirer-rapport': function (b) { U.rapport.elements.splice(Number(b.getAttribute('data-i')), 1); CFDI.toucher(U); sauver(); rendre(); }
  };

  function rendre() {
    var avant = etat && etat.page + etat.f;
    etat = lireEtat();
    etat.page = etat.page || 'accueil';
    graphes = []; exporter = null; VUE = { titre: '' };
    if (avant !== etat.page + etat.f) MODE_EPINGLE = false;
    var ouverts = Array.prototype.map.call(document.querySelectorAll('#vue details'), function (d) { return d.open; });
    rendreMenu();
    el('infobulle').style.display = 'none';
    var h = etat.page === 'notes' ? pageNotes() : etat.page === 'rapport' ? pageRapport() : etat.page === 'creer' ? pageCreer() : contenuVue();
    el('vue').innerHTML = h + (VUE.titre ? barreFigure() + panneauNotes() : '');
    document.body.classList.toggle('mode-epingle', MODE_EPINGLE);
    if (avant === etat.page + etat.f) Array.prototype.forEach.call(document.querySelectorAll('#vue details'), function (d, i) { d.open = !!ouverts[i]; });
    else window.scrollTo(0, 0);
    brancher();
  }

  /** Le point de `points` le plus proche de p (px), à moins de 18 px. */
  CFDI.plusProchePoint = function (points, gr, p) {
    var m = null, d = 18 * 18;
    points.forEach(function (q) {
      var e = Math.pow(gr.ex(q.x) - p.x, 2) + Math.pow(gr.ey(q.y) - p.y, 2);
      if (e < d) { d = e; m = q; }
    });
    return m;
  };

  CFDI.demarrerSite = function () {
    D = JSON.parse(el('donnees').textContent);
    CFDI.chargerPalettes(D.palettes);
    (D.configurations || []).forEach(function (c, i) { CONFS[c.nom] = Object.assign({ rang: i }, c); });
    D.familles.forEach(function (f) {
      f.dims = f.dims || [];
      FAMILLES[f.id] = f;
      f.sources.forEach(function (s) { var k = Object.keys(s.col)[0]; s._n = k ? s.col[k].length : 0; });
    });
    CLE_LOCALE = 'cfd-caracterisation:' + D.titre;
    U = CFDI.etatVide();
    try {
      var local = localStorage.getItem(CLE_LOCALE);
      if (local) U = CFDI.lireEtatUtilisateur(local);
    } catch (e) { U = CFDI.etatVide(); }
    appliquerAjouts();
    window.addEventListener('hashchange', function () { if (enImpression()) finImpression(); else rendre(); });
    var attente = null;
    window.addEventListener('resize', function () { if (!enImpression()) { clearTimeout(attente); attente = setTimeout(rendre, 150); } });
    window.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && enImpression()) finImpression(); else if (ev.key === 'Escape' && MODE_EPINGLE) { MODE_EPINGLE = false; rendre(); } });
    // Ctrl+P depuis la page du rapport : le rapport, pas son formulaire
    window.addEventListener('beforeprint', function () { if (!enImpression() && etat.page === 'rapport' && U.rapport.elements.length) preparerImpression(); });
    rendre();
    if (!/^https?:$/.test(location.protocol)) { statut('fichier local : notes gardées dans ce navigateur'); return; }
    fetch('api/etat').then(function (r) { return r.ok ? r.json() : null; }).then(function (s) {
      if (!s || !s.parametres) { statut('servi sans modèle : notes gardées dans ce navigateur'); return null; }
      SERVEUR = s;
      return fetch('api/annotations').then(function (r) { return r.json(); }).then(function (a) {
        var lu = a && a.annotations ? CFDI.lireEtatUtilisateur(a.annotations) : null;
        if (lu && CFDI.plusRecent(U, lu) === lu) U = lu; else if (U.modifie) envoyer();
        appliquerAjouts();
        statut((CMP() ? CMP().modeles.length + ' modèles connectés' : 'modèle « ' + s.modele + ' » connecté') + ' · notes dans ' + (s.fichier || 'ANNOTATIONS.json'));
        rendre();
      });
    }).catch(function (e) { statut('serveur : ' + e.message + ' — notes gardées dans ce navigateur', true); });
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
