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
  function valeurDim(d, v) { return d.symbole + ' = ' + nb(v) + (d.unite && d.unite !== '-' ? (d.unite === '°' ? '°' : ' ' + E(d.unite)) : ''); }
  /* comparaison de modèles : une source est « configuration · modèle » ; on regarde une configuration à la fois,
     la couleur (ou le trait) porte le modèle */
  function CMP() { return D.comparaison || null; }
  function etatMasse() {
    var e = CMP().etats;
    return (e.filter(function (x) { return x.nom === etat.etat; })[0] || e[0]);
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
    lien('#page=rapport', 'Rapport PDF' + (nr ? ' <span class="compte">' + nr + '</span>' : ''), etat.page === 'rapport');
    (D.sections || []).forEach(function (s) {
      var f = D.familles.filter(function (x) { return x.section === s.cle; });
      if (!f.length) return;
      o.push('<div class="menu-titre">' + E(s.titre) + '</div>');
      f.forEach(function (x) { lien('#page=famille&f=' + encodeURIComponent(x.id), E(x.titre), etat.page === 'famille' && etat.f === x.id); });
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
    if (D.silhouette) o.push('<div class="boite">' + CFDI.silhouette(D.silhouette, marquesConf(), largeur(1200)) + '</div>');
    if ((D.avertissements || []).length) {
      o.push('<div class="alerte"><b>À savoir (' + D.avertissements.length + ')</b><ul>' + D.avertissements.map(function (a) {
        return '<li><span class="discret">' + E(a[0]) + '</span> ' + E(a[1]) + '</li>';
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
    if (D.silhouette || F) o.push('<div class="boite">' + CFDI.silhouette(D.silhouette, marquesConf().concat(F ? marquesFoyer(F, 0.8) : []), largeur(1200)) + '</div>');
    if ((D.avertissements || []).length) {
      o.push('<div class="alerte"><b>À savoir (' + D.avertissements.length + ')</b><ul>' +
             D.avertissements.map(function (a) { return '<li><span class="discret">' + E(a[0]) + '</span> ' + E(a[1]) + '</li>'; }).join('') + '</ul></div>');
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
    var par = opt.par, fix = conditions(F, par), confs = confsVues(F), series = [], bandes = [], ref = opt.ecart ? confRef(F) : null;
    if (ref && confs.indexOf(ref) < 0) confs = [ref].concat(confs);
    var dim = F.dims.filter(function (d) { return d.col === par; })[0];
    var vals = dim ? CFDI.valeurs(F.sources, par) : [null];
    if (dim && etat['v.' + par]) {
      var garde = etat['v.' + par].split(',').map(Number);
      vals = vals.filter(function (v) { return garde.indexOf(v) >= 0; });
    }
    var toutes = dim ? CFDI.valeurs(F.sources, par) : [];
    vals.forEach(function (v) {
      var cond = Object.assign({}, fix);
      if (dim) cond[par] = v;
      var lot = F.sources.filter(function (s) { return confs.indexOf(s.conf) >= 0; }).map(function (s) {
        var c = CFDI.courbe(s, F.x.col, G.col, cond), i = rangConf(s.conf);
        return { x: c.x, y: c.y, conf: s.conf, nom: (confs.length > 1 || !dim ? nomConf(s.conf) : '') + (dim ? (confs.length > 1 ? ' · ' : '') + valeurDim(dim, v) : ''),
                 couleur: dim ? CFDI.couleurCourbe(toutes.indexOf(v), toutes.length) : CFDI.COULEURS[i % 7], tirets: TRAITS[i % TRAITS.length] };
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
        var b = CFDI.enveloppe(c, 2), coul = dim ? CFDI.couleurCourbe(toutes.indexOf(v), toutes.length) : CFDI.COULEURS[rangConf(T.conf)];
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
      vlignes: reperesX.map(function (r) { return { v: r[0], texte: r[1] }; }), epingles: opt.epingles || []
    };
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
      return '<span class="cle"><svg width="28" height="8"><line x1="0" y1="4" x2="28" y2="4" stroke="' + E(s.couleur) + '" stroke-width="2.4" stroke-dasharray="' + E(s.tirets || '') + '"/></svg>' + s.nom + '</span>';
    }).join('') + '</div>';
  }

  /** Place un graphique dans la page ; sa lecture au curseur est branchée après l'écriture du HTML. */
  function poser(spec, options) {
    var gr = CFDI.graphique(spec);
    graphes.push({ gr: gr, spec: spec, options: options || {} });
    return '<div class="trace" data-graphe="' + (graphes.length - 1) + '">' + gr.svg + '</div>';
  }

  function texteConditions(F, sauf) {
    var c = conditions(F, sauf);
    return (CMP() ? [E(etatMasse().libelle)] : []).concat(F.dims.filter(function (d) { return d.col !== sauf; }).map(function (d) { return valeurDim(d, c[d.col]); })).join(' · ');
  }

  function commandes(F, G) {
    var o = [], confs = confsVues(F), ajoutees = {};
    if (F.grandeurs.length > 1) o.push('<div class="grandeurs">' + boutonsGrandeurs(F, G, true, { zy: null }).join('') + '</div>');
    ajoutsDe(F, 'valeur').forEach(function (a) { ajoutees[a.dim + '=' + a.valeur] = 1; });
    function libelleValeur(d, x) { return nb(x) + (ajoutees[d.col + '=' + x] ? '*' : ''); }
    var par = etat.par && F.dims.some(function (d) { return d.col === etat.par; }) ? etat.par : 'conf';
    F.dims.forEach(function (d) {
      var v = CFDI.valeurs(F.sources, d.col);
      if (v.length < 2) return;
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
          .concat([bouton('superposer', { par: d.col, zy: null }, false, 'Une courbe par valeur')])));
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
    return '<div class="commandes">' + o.join('') + '</div>';
  }

  function enTete(F, G) {
    var s = (D.sections || []).filter(function (x) { return x.cle === F.section; })[0];
    return '<p class="fil">' + E(s ? s.titre : '') + '</p><h2>' + E(F.titre) + (G && F.grandeurs.length > 1 ? ' : ' + E(G.nom) : '') + '</h2>';
  }

  function zoom(cle) {
    var v = (etat[cle] || '').split(',').map(Number);
    return v.length === 2 && v[0] < v[1] ? v : null;
  }

  function vueCourbes(F) {
    var G = F.grandeurs.length === 1 ? F.grandeurs[0] : F.grandeurs.filter(function (x) { return x.cle === etat.g; })[0];
    var par = etat.par && F.dims.some(function (d) { return d.col === etat.par; }) ? etat.par : null;
    var o = [enTete(F, G), commandes(F, G)], cond = texteConditions(F, par);
    VUE = { titre: F.titre + (G ? ' : ' + G.nom : etat.gg ? ' : ' + etat.gg : '') + (cond ? ' — ' + cond.replace(/<[^>]*>/g, '') : ''), section: F.section,
            epinglable: !!G };
    o.push(panneauCalcul(F));
    if (!G) {
      var L = largeur(1500), n = L > 1080 ? 3 : L > 680 ? 2 : 1, w = Math.floor((L - 14 * (n - 1)) / n) - 14, premiere = null;
      var choisies = F.grandeurs.filter(function (x) { return !etat.gg || (x.groupe || '') === etat.gg; });
      var nulles = choisies.filter(function (x) { return x.vide; });
      var h = choisies.filter(function (x) { return !x.vide; }).map(function (x) {
        var sp = specCourbes(F, x, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, compact: true, largeur: w, hauteur: Math.round(w * 0.66) });
        premiere = premiere || sp;
        return '<section class="vignette"><h4><a href="' + E(chaine(avec({ g: x.cle }))) + '">' + E(x.nom) + '</a></h4>' + poser(sp, { F: F }) + '</section>';
      });
      o.push((cond ? '<p class="sous">' + cond + '</p>' : '') + (premiere ? legende(premiere.series) : '') + '<div class="mosaique">' + h.join('') + '</div>');
      if (nulles.length) {
        o.push('<p class="note">Sans courbe ici : ' + nulles.map(function (x) {
          return '<a href="' + E(chaine(avec({ g: x.cle, gg: null }))) + '">' + x.symbole + '</a> (' + E(x.vide) + ')';
        }).join(', ') + '.</p>');
      }
      o.push('<p class="note">Cliquer sur un titre agrandit la courbe et donne ses valeurs.</p>');
      return o.join('');
    }
    var zx = zoom('zx'), zy = zoom('zy'), W = largeur(1100);
    var spec = specCourbes(F, G, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, largeur: W, hauteur: Math.round(Math.min(560, W * 0.52)), zx: zx, zy: zy,
                                   epingles: CFDI.epinglesDe(U, CFDI.cleVue(etat)) });
    var utiles = spec.series.filter(function (s) { return !s.muette; });
    if (G.vide) {
      o.push('<p class="alerte">' + G.symbole + ' : ' + E(G.vide) + ' dans cette famille — le modèle ne le calcule pas, ou il ne dépend pas de ces entrées.</p>');
    } else if (!utiles.some(function (s) { return s.y.some(CFDI.fini); })) {
      o.push('<p class="alerte">Aucune valeur ici : ce point n’est pas calculable (hors domaine, ou sans équilibre).</p>');
    }
    o.push('<p class="sous">' + [cond, E(G.note || '')].filter(Boolean).join(' · ') + '</p>' + legende(spec.series));
    o.push('<div class="boite">' + poser(spec, { F: F, zoom: true }) + '</div>');
    o.push('<p class="note">Glisser sur la courbe pour zoomer' + (zx || zy ? ' · <a href="' + E(chaine(avec({ zx: null, zy: null }))) + '">revenir à la vue entière</a>' : '') +
           (F.tirages && !etat.ecart ? ' · traits fins : un tirage chacun, bande : moyenne ± 2 écarts-types des tirages' : '') + '</p>');
    var nue = utiles.map(function (s) { return { x: s.x, y: s.y, nom: s.nom.replace(/<[^>]*>/g, '') }; });
    o.push(valeurs(F.x.col, F.x.symbole, utiles, nue, F.id + '_' + G.cle));
    o.push(fichiersVus(F, G, par));
    return o.join('');
  }

  var exporter = null;
  function valeurs(colx, symx, series, nue, nom) {
    exporter = { texte: function (sep) { return CFDI.texteCourbes(colx, nue, sep); }, nom: nom };
    var xs = CFDI.valeurs(series.map(function (s) { return { col: { x: s.x } }; }), 'x');
    if (xs.length > 400 || series.length > 24) return '<div class="outils">' + BOUTONS + '</div>';
    var rangs = series.map(function (s) { var o = {}; s.x.forEach(function (x, i) { o[x] = s.y[i]; }); return o; });
    return '<details class="valeurs"><summary>Valeurs</summary><div class="outils">' + BOUTONS + '</div><div class="defile"><table class="liste"><tr><th>' + symx + '</th>' +
      series.map(function (s) { return '<th>' + s.nom + '</th>'; }).join('') + '</tr>' + xs.map(function (x) {
        return '<tr><td class="nombre">' + nb(x, 6) + '</td>' + rangs.map(function (o) { return '<td class="nombre">' + nb(o[x], 5) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</table></div></details>';
  }
  var BOUTONS = '<button data-action="copier">Copier les valeurs</button> <button data-action="csv">Enregistrer en CSV</button> <button data-action="svg">Enregistrer la figure (SVG)</button>';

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
    VUE = { titre: F.titre + ' : ' + G.nom, section: F.section, epinglable: true };
    if (F.grandeurs.length > 1) b.push('<div class="grandeurs">' + boutonsGrandeurs(F, G, false, { iso: null }).join('') + '</div>');
    var S = F.sources, ref = confRef(F), ecart = ecartPossible(F) && etat.ecart === '1';
    if (CMP()) {
      var vus = confsVues(F);
      if (ecart && vus.indexOf(ref) < 0) vus = vus.concat([ref]);
      S = S.filter(function (s) { return vus.indexOf(s.conf) >= 0; });
      VUE.titre += ' — ' + etatMasse().libelle;
      b = b.concat(groupesComparaison(F, true));
    } else if (ecartPossible(F)) b.push(groupe('Panneau d’écart', [bouton('Afficher', { ecart: ecart ? null : '1' }, ecart, nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf))]));
    b.push('<div class="commande"><label class="nom-commande" for="iso">Iso-ligne à</label><input id="iso" data-hash="iso" type="text" inputmode="decimal" size="7" value="' + E(etat.iso || '') + '"> ' + E(G.unite === '-' ? '' : G.unite) + '</div>');
    o.push('<div class="commandes">' + b.join('') + '</div>' + (CMP() ? '<p class="sous">' + E(etatMasse().libelle) + '</p>' : ''));

    var grilles = S.map(function (s) { return CFDI.grille(s, F.x.col, F.y.col, G.col, {}, 'Equilibre'); });
    var z = [];
    grilles.forEach(function (q) { q.z.forEach(function (l) { z = z.concat(l); }); });
    var fin = z.filter(CFDI.fini), change = fin.some(function (v) { return v < 0; }) && fin.some(function (v) { return v > 0; });
    var signe = !!G.signe && change, N = CFDI.niveaux(z, signe), L = largeur(1500), np = S.length + (ecart ? S.length - 1 : 0);
    var cols = IMPRESSION ? Math.min(np, 2) : L > 1250 ? Math.min(np, 3) : L > 720 ? Math.min(np, 2) : 1, w = Math.min(620, Math.floor((L - 14 * (cols - 1)) / cols) - 14);
    var Q = grilles[0], cx = etat.cx === undefined ? Q.x[Math.floor(Q.x.length / 2)] : Number(etat.cx), cy = etat.cy === undefined ? Q.y[Math.floor(Q.y.length / 3)] : Number(etat.cy);
    /* en comparaison, une limite (nz admissible, butée) est celle d'un modèle : i[2] */
    var remarquables = G.isos || [], accord = remarquables.every(function (i) { return i[0] === remarquables[0][0]; });
    if (!accord) remarquables = remarquables.filter(function (i) { return !i[2] || S.some(function (s) { return nomConf(s.conf) === i[2]; }); });
    function texteIso(i) { return i[1] + (i[2] && !accord ? ' (' + i[2] + ')' : ''); }
    var isos = remarquables.map(function (i) { return { v: i[0], texte: i[1], modele: i[2] }; }), iso = Number(String(etat.iso || '').replace(',', '.'));
    if (etat.iso && isFinite(iso)) isos.unshift({ v: iso, texte: nb(iso) });
    var epingles = CFDI.epinglesDe(U, CFDI.cleVue(etat));
    function panneau(q, niv, sg, titre, iso2, lire) {
      var c = CFDI.carte({ largeur: w, hauteur: Math.round(w * 0.78), G: q, niveaux: niv, signe: sg, isos: iso2, curseur: { x: cx, y: cy }, epingles: epingles,
                           x: { titre: F.x.symbole + unite(F.x.unite) }, y: { titre: F.y.symbole + unite(F.y.unite) } });
      graphes.push({ carte: c, q: q, F: F, G: G, titre: titre });
      return '<section class="vignette"><h4>' + E(titre) + '</h4><div class="trace" data-graphe="' + (graphes.length - 1) + '">' + c.svg + '</div><p class="lu">' +
             nb(lire) + (CFDI.fini(lire) && G.unite !== '-' ? ' ' + E(G.unite) : '') + ' <span class="discret">au curseur</span></p></section>';
    }
    if (!fin.length) {
      o.push('<p class="alerte">' + (G.vide ? G.symbole + ' : ' + E(G.vide) + ' sur cette carte.' : 'Aucune valeur calculable sur cette carte.') + '</p>');
      return o.join('');
    }
    o.push(CFDI.echelleCouleurs(N, signe, titreAxe(G), Math.min(640, L)));
    o.push('<div class="mosaique cartes-' + cols + '">' + S.map(function (s, i) {
      return panneau(grilles[i], N, signe, nomConf(s.conf), isos.filter(function (l) { return !l.modele || l.modele === nomConf(s.conf); }), CFDI.bilineaire(grilles[i], cx, cy));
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
      'cliquer sur une carte place le curseur des coupes'].filter(Boolean).join(' · ') + '</p>');

    /* coupes par le curseur */
    function coupe(horizontale) {
      var axe = horizontale ? F.x : F.y, series = S.map(function (s, i) {
        var q = grilles[i], a = horizontale ? q.x : q.y, k = rangConf(s.conf);
        return { x: a, y: a.map(function (v) { return horizontale ? CFDI.bilineaire(q, v, cy) : CFDI.bilineaire(q, cx, v); }), nom: nomConf(s.conf), couleur: CFDI.COULEURS[k % 7], tirets: TRAITS[k % TRAITS.length] };
      });
      var fixe = horizontale ? valeurDim(F.y, cy) : valeurDim(F.x, cx), wl = Math.min(640, Math.floor(L / (L > 720 || IMPRESSION ? 2 : 1)) - 28);
      return '<section class="vignette"><h4>Coupe à ' + fixe + '</h4>' + poser({ largeur: wl, hauteur: Math.round(wl * 0.6), compact: true,
        x: { titre: axe.symbole + unite(axe.unite) }, y: { titre: G.symbole + unite(G.unite) }, series: series, vlignes: [{ v: horizontale ? cx : cy }],
        hlignes: remarquables.filter(function (i, k) { return remarquables.map(texteIso).indexOf(texteIso(i)) === k; }).map(function (i) { return { v: i[0], texte: texteIso(i) }; }) }, {}) + '</section>';
    }
    o.push('<h3>Coupes</h3>' + legende(S.map(function (s) { var k = rangConf(s.conf); return { nom: E(nomConf(s.conf)), couleur: CFDI.COULEURS[k % 7], tirets: TRAITS[k % TRAITS.length] }; })) +
           '<div class="mosaique">' + coupe(true) + coupe(false) + '</div>');
    o.push(fichiersVus(F, G, null));
    return o.join('');
  }

  /* ------------------------------------------------------ stabilité, pôles */

  function foyerA(F, conf, col, mach) {
    var s = F.sources.filter(function (x) { return x.conf === conf; })[0] || F.sources[0];
    return CFDI.lire(s.col.mach, s.col[col], mach);
  }
  function marquesFoyer(F, mach) {
    var c = confsVues(F)[0] || F.sources[0].conf;
    return [{ x: foyerA(F, c, 'x_foyer', mach), genre: 'foyer', texte: 'Foyer en tangage', couleur: '#C0392B' },
            { x: foyerA(F, c, 'x_foyer_route', mach), genre: 'foyer', texte: 'Foyer de route', couleur: '#7D3C98' }]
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
    o.push('<div class="boite">' + CFDI.silhouette(D.silhouette, marquesConf().concat(CMP() && S.length > 1 ? [] : marquesFoyer(F, M)), L) + '</div>');
    var vl = (D.configurations || []).map(function (c, i) { return { v: c.xg, texte: 'CDG ' + c.libelle, couleur: CFDI.COULEURS[i % 7] }; });
    var series = [{ nom: 'Foyer en tangage', couleur: '#C0392B', x: s0.col.x_foyer, y: s0.col.mach }, { nom: 'Foyer de route', couleur: '#7D3C98', tirets: '7 4', x: s0.col.x_foyer_route, y: s0.col.mach }];
    if (CMP()) {  /* un foyer par modèle : la couleur dit le modèle, le tireté la route */
      vl = marquesConf().map(function (m) { return { v: m.x, texte: m.texte, couleur: '#333' }; });
      series = [];
      S.forEach(function (s) {
        var coul = CFDI.COULEURS[rangConf(s.conf) % 7];
        series.push({ nom: 'Foyer en tangage, ' + E(nomConf(s.conf)), couleur: coul, x: s.col.x_foyer, y: s.col.mach },
                    { nom: 'Foyer de route, ' + E(nomConf(s.conf)), couleur: coul, tirets: '7 4', x: s.col.x_foyer_route, y: s.col.mach });
      });
    }
    var xs = CMP() ? [].concat.apply(vl.map(function (v) { return v.v; }), series.map(function (s) { return s.x; })) : s0.col.x_foyer.concat(s0.col.x_foyer_route, vl.map(function (v) { return v.v; })), e = CFDI.etendue(xs, 0.12);
    o.push(legende(series) + '<div class="boite">' + poser({ largeur: L, hauteur: Math.round(Math.min(480, L * 0.45)), x: { titre: 'Position depuis le nez, x (m), nez à gauche', min: e[0], max: e[1], inverse: true },
      y: { titre: 'Nombre de Mach', min: machs[0], max: machs[machs.length - 1] }, series: series, vlignes: vl, hlignes: [{ v: M, texte: 'M = ' + nb(M) }] }, { muet: true }) + '</div>');
    o.push('<table class="liste"><tr><th>À M = ' + nb(M) + '</th><th>CDG (m)</th><th>Foyer (m)</th><th>Marge statique (cal)</th><th>Foyer de route (m)</th><th>Marge de route (cal)</th></tr>' +
      S.map(function (s) {
        function v(c) { return CFDI.lire(s.col.mach, s.col[c], M); }
        return '<tr><th>' + E(nomConf(s.conf)) + '</th>' + ['x_g', 'x_foyer', 'marge', 'x_foyer_route', 'marge_route'].map(function (c) { return '<td class="nombre' + (c.indexOf('marge') === 0 && v(c) <= 0 ? ' mauvais' : '') + '">' + nb(v(c)) + '</td>'; }).join('') + '</tr>';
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
    o.push('<div class="legende"><span class="cle">● oscillation d’incidence</span><span class="cle">▲ oscillation de lacet</span><span class="cle">Mach ' + nb(machs[0]) +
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
        y: { titre: 'Partie imaginaire (rad/s)', min: -i1, max: i1 }, zones: [{ x0: 0, x1: 1e6, texte: 'instable', classe: 'butee' }], series: [], points: pts }, {}) + '</section>');
    });
    return o.join('') + '</div><p class="note">Plus un pôle est à gauche, plus l’oscillation s’éteint vite ; à droite de zéro, elle grandit.</p>';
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
    if (D.silhouette) o.push('<div class="boite">' + CFDI.silhouette(D.silhouette, marques.filter(function (k) { return CFDI.fini(k.x); }), largeur(1100)) + '</div>');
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

  /** Les sources reprennent leurs lignes d'origine, puis reçoivent les valeurs ajoutées de l'état utilisateur. */
  function appliquerAjouts() {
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
      (VUE.epinglable ? '<button data-action="epingler"' + (MODE_EPINGLE ? ' class="actif"' : '') + '>' +
        (MODE_EPINGLE ? 'Cliquer sur le graphique… (Échap : annuler)' : 'Épingler un point du graphique') + '</button>' : '') + '</div>' +
      '<textarea data-commentaire rows="3" placeholder="Commentaire : il suit cette vue (grandeur, conditions, configurations) et part avec elle dans le rapport.">' +
      E(v.commentaire) + '</textarea>' + (v.epingles.length ? '<ol class="liste-epingles">' + CFDI.epinglesDe(U, cle).map(function (p) {
        return '<li value="' + p.n + '">' + E(p.texte || '(sans texte)') + ' <span class="discret">(' + nb(p.x) + ' ; ' + nb(p.y) + ')</span> ' +
               '<button class="petit" data-action="retirer-epingle" data-id="' + E(p.id) + '">retirer</button></li>';
      }).join('') + '</ol>' : '') + '</section>';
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
             isometrie: D.isometrie || '' };
  }

  /** Une vue du rapport, rendue comme à l'écran à la largeur d'une page, sans commandes, avec son commentaire. */
  function rendreElement(x) {
    var avant = { etat: etat, graphes: graphes, vue: VUE, mode: MODE_EPINGLE, largeur: IMPRESSION }, h;
    etat = lireEtat(x.hash);
    etat.page = etat.page || 'accueil';
    IMPRESSION = IMPRESSION || 700;
    MODE_EPINGLE = false;
    graphes = [];
    try {
      h = etat.page === 'famille' ? rendreFamille() : etat.page === 'point' && D.point ? pagePoint() : pageAccueil();
    } finally {
      etat = avant.etat; graphes = avant.graphes; VUE = avant.vue; MODE_EPINGLE = avant.mode; IMPRESSION = avant.largeur;
    }
    var v = U.vues[x.cle], notes = '';
    if (v && (v.commentaire.trim() || v.epingles.length)) {
      notes = '<div class="commentaire-rapport">' + CFDI.paragraphes(v.commentaire) + (v.epingles.length ? '<ol class="liste-epingles">' + CFDI.epinglesDe(U, x.cle).map(function (p) {
        return '<li value="' + p.n + '">' + E(p.texte || '(sans texte)') + '</li>';
      }).join('') + '</ol>' : '') + '</div>';
    }
    return '<div class="contenu-vue">' + h + '</div>' + notes;
  }

  function documentHTML() { return '<div class="document">' + CFDI.documentRapport(U, metaRapport(), rendreElement) + '</div>'; }

  function pageRapport() {
    VUE = { titre: '' };
    var G = U.rapport.garde, L = U.rapport.elements, M = metaRapport(), titres = {};
    (D.sections || []).forEach(function (s) { titres[s.cle] = s.titre; });
    var o = ['<h2>Rapport PDF</h2><p class="sous">Les vues choisies (« Ajouter au rapport », en bas de chaque vue) avec leurs commentaires et épingles : ' +
             'page de garde, sommaire, une page de transition par section, une vue par page. C’est le navigateur qui fait le PDF.</p>'];
    o.push('<div class="outils"><button data-action="imprimer" class="principal"' + (L.length ? '' : ' disabled') + '>Imprimer / enregistrer en PDF</button> ' +
           bouton(etat.apercu ? 'Revenir à l’édition' : 'Aperçu', { apercu: etat.apercu ? null : '1' }, !!etat.apercu) + '</div>');
    if (etat.apercu) {
      o.push(L.length ? '<div class="apercu">' + documentHTML() + '</div>' : '<p class="note">Rien à prévisualiser : aucune vue dans le rapport.</p>');
      return o.join('');
    }
    function champ(k, libelle, defaut) {
      return '<label><span>' + libelle + '</span><input type="text" data-garde="' + k + '" value="' + E(G[k]) + '" placeholder="' + E(defaut || '') + '"></label>';
    }
    o.push('<h3>Page de garde</h3><div class="formulaire garde-formulaire">' + champ('titre', 'Titre', M.titre) + champ('sous_titre', 'Sous-titre', '') +
           champ('auteur', 'Auteur', '') + champ('reference', 'Référence', '') + champ('date', 'Date', M.date) + '</div>' +
           '<label class="resume"><span>Résumé</span><textarea data-garde="resume" rows="4" placeholder="Ce que le lecteur doit retenir (une ligne vide sépare deux paragraphes).">' +
           E(G.resume) + '</textarea></label>');
    o.push('<h3>Contenu (' + L.length + ' vue' + (L.length > 1 ? 's' : '') + ')</h3>');
    if (!L.length) o.push('<p class="note">Aucune vue : ouvrir une vue (courbes, carte, point de vol…) et cliquer « Ajouter au rapport » en bas de page.</p>');
    else {
      o.push('<table class="liste rapport-liste"><tr><th>#</th><th>Titre (modifiable)</th><th>Section</th><th>Commentaire</th><th></th></tr>' + L.map(function (x, i) {
        var v = U.vues[x.cle];
        return '<tr><td class="nombre">' + (i + 1) + '</td><td><input type="text" data-titre-element="' + i + '" value="' + E(x.titre) + '"></td><td>' + E(titres[x.section] || 'Vues générales') +
               '</td><td>' + (v && v.commentaire.trim() ? '✓' : '') + (v && v.epingles.length ? ' ' + v.epingles.length + ' épingle(s)' : '') + '</td><td class="actions">' +
               '<a href="' + E(x.hash) + '">voir</a> <button class="petit" data-action="monter" data-i="' + i + '"' + (i ? '' : ' disabled') + '>↑</button>' +
               '<button class="petit" data-action="descendre" data-i="' + i + '"' + (i < L.length - 1 ? '' : ' disabled') + '>↓</button>' +
               '<button class="petit" data-action="retirer-rapport" data-i="' + i + '">retirer</button></td></tr>';
      }).join('') + '</table><p class="note">Les vues sont rangées par section dans le PDF, dans l’ordre de la liste à l’intérieur de chaque section.</p>');
    }
    o.push('<p class="note">Dans la fenêtre d’impression : destination « Enregistrer au format PDF », format A4 portrait, ' +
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
    return F.genre === 'carte' ? vueCarte(F) : F.genre === 'poles' ? vuePoles(F) : F.genre === 'diagramme' ? vueDiagramme(F) : vueCourbes(F);
  }

  function telecharger(nom, texte, type) {
    var a = document.createElement('a'), u = URL.createObjectURL(new Blob([texte], { type: type }));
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
  /* une figure enregistrée seule a besoin des règles de la page */
  function svgAutonome(svg) {
    var regles = '';
    Array.prototype.forEach.call(document.styleSheets, function (s) {
      Array.prototype.forEach.call(s.cssRules, function (c) { if (/svg|:root/.test(c.selectorText || '')) regles += c.cssText.replace(/svg\.graphique /g, '').replace(/svg /g, ''); });
    });
    return svg.replace(/<rect class="cible"[^>]*>/, '').replace(/(<svg[^>]*>)/, '$1<style>text{font-family:sans-serif}' + regles.replace(/</g, '') + '</style><rect width="100%" height="100%" fill="#fff"/>');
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
      if (!G || n.closest('.document')) return;  /* une vue du rapport n'est pas interactive */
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
    Array.prototype.forEach.call(vue.querySelectorAll('button[data-action]'), function (b) {
      b.addEventListener('click', function () {
        var a = b.getAttribute('data-action');
        if (a === 'copier') copier(exporter.texte('\t'), b);
        else if (a === 'csv') telecharger(exporter.nom + '.csv', exporter.texte(','), 'text/csv');
        else if (a === 'svg') telecharger(exporter.nom + '.svg', svgAutonome(graphes.filter(function (x) { return x.options && x.options.zoom; }).concat(graphes)[0].gr.svg), 'image/svg+xml');
        else if (ACTIONS[a]) ACTIONS[a](b);
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('textarea[data-commentaire]'), function (z) {
      z.addEventListener('input', function () { CFDI.commenter(U, CFDI.cleVue(etat), metaVue(), z.value); sauver(); rendreMenu(); });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('[data-garde]'), function (z) {
      z.addEventListener('input', function () { U.rapport.garde[z.getAttribute('data-garde')] = z.value; sauver(); });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input[data-titre-element]'), function (z) {
      z.addEventListener('input', function () { U.rapport.elements[Number(z.getAttribute('data-titre-element'))].titre = z.value; sauver(); });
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
      CFDI.basculerRapport(U, { cle: CFDI.cleVue(etat), hash: chaine(etat), titre: VUE.titre || '', section: VUE.section || '' });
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
    'imprimer': imprimer,
    'monter': function (b) { CFDI.deplacerRapport(U, Number(b.getAttribute('data-i')), -1); sauver(); rendre(); },
    'descendre': function (b) { CFDI.deplacerRapport(U, Number(b.getAttribute('data-i')), 1); sauver(); rendre(); },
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
    var h = etat.page === 'famille' ? rendreFamille() : etat.page === 'point' && D.point ? pagePoint() : etat.page === 'notes' ? pageNotes()
      : etat.page === 'rapport' ? pageRapport() : pageAccueil();
    el('vue').innerHTML = h + (VUE.titre ? panneauNotes() : '');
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
