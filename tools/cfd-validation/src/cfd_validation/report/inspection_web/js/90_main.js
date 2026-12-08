/*
 * 90_main.js — l'interface : pages, contrôles, état dans l'URL.
 *
 * L'état de la vue vit dans le fragment de l'URL (#page=table&t=CX&x=alpha…) :
 * une vue se partage par un lien, et se capture en navigateur sans tête.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;
  var E = CFDI.echapper, fmt = CFDI.fmt;
  var D = null;            /* les données */
  var TABLES = {};         /* nom → CFDI.Table */
  var LOIS = {};           /* nom de table → loi */
  var etat = {};
  var survol = null;       /* { cibles, idSurvol, svg } du graphique courant */

  var LIBELLE_CONSIGNE = {
    sature: 'Saturé', extrapole: 'Extrapolé', inatteignable: 'Inatteignable', null: 'Consigne non déclarée'
  };
  var NOM_GENRE = { lecture: 'Lecture', bornes: 'Bornes', interpolation: 'Interpolation', autre: '' };

  /* ---------------------------------------------------------------- état */

  function lireEtat() {
    var h = location.hash.replace(/^#/, '');
    var e = { p: {} };
    h.split('&').forEach(function (kv) {
      if (!kv) return;
      var i = kv.indexOf('='), k = decodeURIComponent(i < 0 ? kv : kv.slice(0, i));
      var v = i < 0 ? '' : decodeURIComponent(kv.slice(i + 1));
      if (k.indexOf('p.') === 0) e.p[k.slice(2)] = Number(v);
      else e[k] = v;
    });
    e.page = e.page || 'accueil';
    return e;
  }

  function chaine(e) {
    var parties = [];
    Object.keys(e).forEach(function (k) {
      if (k === 'p') return;
      if (e[k] === undefined || e[k] === null || e[k] === '') return;
      parties.push(encodeURIComponent(k) + '=' + encodeURIComponent(e[k]));
    });
    Object.keys(e.p || {}).forEach(function (k) {
      if (CFDI.fini(e.p[k])) parties.push('p.' + encodeURIComponent(k) + '=' + encodeURIComponent(String(e.p[k])));
    });
    return '#' + parties.join('&');
  }

  function lien(e) { return chaine(Object.assign({ p: {} }, e)); }

  function changer(modif) {
    var e = Object.assign({}, etat, modif);
    e.p = Object.assign({}, etat.p || {}, modif.p || {});
    var h = chaine(e);
    if (h === location.hash) rendre(); else location.hash = h;
  }

  /* ---------------------------------------------------------------- aides */

  function el(id) { return document.getElementById(id); }

  function axeHtml(a) { return (a.libelle_html || E(a.nom)) + (a.unite ? ' (' + E(a.unite) + ')' : ''); }
  function axeCourt(a) { return a.libelle_html || E(a.nom); }
  function tableHtml(d) { return d.libelle_html || E(d.nom); }

  function badge(texte, classe, titre) {
    return '<span class="badge ' + (classe || '') + '"' + (titre ? ' title="' + E(titre) + '"' : '') + '>' + texte + '</span>';
  }

  function badgesVerifications(d) {
    return (d.verifications || []).map(function (v) {
      var classe = !v.meme_table ? 'autre' : v.conforme ? 'ok' : 'ko';
      var titre = D.verifications[v.verification].identifiant + ' — ' + v.verdict +
        (v.meme_table ? '' : ' (résultats obtenus sur une autre version de la table)');
      return badge(NOM_GENRE[v.genre] + (v.meme_table ? (v.conforme ? ' ✓' : ' ✗') : ' ≠'), classe, titre);
    }).join(' ');
  }

  function copier(texte, bouton) {
    function fait() { var t = bouton.textContent; bouton.textContent = 'Copié'; setTimeout(function () { bouton.textContent = t; }, 1200); }
    function repli() {
      var z = document.createElement('textarea');
      z.value = texte; document.body.appendChild(z); z.select();
      try { document.execCommand('copy'); fait(); } catch (e) { /* rien à faire */ }
      document.body.removeChild(z);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(texte).then(fait, repli);
    else repli();
  }

  /** Le nœud le plus proche de 0 (les braquages, les angles s'y regardent d'abord), sinon le premier. */
  function noeudParDefaut(grille) {
    if (grille[0] <= 0 && grille[grille.length - 1] >= 0) {
      var best = 0;
      grille.forEach(function (v, i) { if (Math.abs(v) < Math.abs(grille[best])) best = i; });
      return grille[best];
    }
    return grille[0];
  }

  function rangProche(grille, x) {
    var best = 0;
    grille.forEach(function (v, i) { if (Math.abs(v - x) < Math.abs(grille[best] - x)) best = i; });
    return best;
  }

  /* ---------------------------------------------------------------- menu */

  function rendreMenu() {
    var o = [];
    o.push('<a class="' + (etat.page === 'accueil' ? 'actif' : '') + '" href="' + lien({ page: 'accueil' }) + '">Vue d’ensemble</a>');
    if (D.lois) o.push('<a class="' + (etat.page === 'lois' ? 'actif' : '') + '" href="' + lien({ page: 'lois' }) + '">Lois de dispersion</a>');
    o.push('<div class="menu-titre">Tables</div>');
    D.tables.forEach(function (d) {
      var actif = etat.page === 'table' && etat.t === d.nom;
      var marques = '';
      var ko = (d.verifications || []).some(function (v) { return v.meme_table && !v.conforme; });
      var autre = (d.verifications || []).some(function (v) { return !v.meme_table; });
      if (ko) marques += '<span class="pastille ko" title="un contrôle non conforme"></span>';
      else if (autre) marques += '<span class="pastille autre" title="résultats d’une autre version"></span>';
      else if ((d.verifications || []).length) marques += '<span class="pastille ok" title="contrôles conformes"></span>';
      o.push('<a class="table-lien ' + (actif ? 'actif' : '') + '" href="' + lien({ page: 'table', t: d.nom }) + '">' +
             marques + '<span class="nom">' + E(d.nom) + '</span><span class="forme">' + d.forme.join('×') + '</span></a>');
    });
    el('menu').innerHTML = o.join('');
  }

  /* ---------------------------------------------------------------- accueil */

  function pageAccueil() {
    var o = ['<h2>' + E(D.titre) + '</h2>'];
    var meta = Object.keys(D.metadonnees || {});
    o.push('<table class="cles">');
    o.push('<tr><th>Généré le</th><td>' + E(D.date) + '</td></tr>');
    meta.forEach(function (k) { o.push('<tr><th>' + E(k) + '</th><td>' + E(D.metadonnees[k]) + '</td></tr>'); });
    o.push('<tr><th>Tables</th><td>' + D.tables.length + ' — ' +
           D.tables.reduce(function (s, d) { return s + d.n_noeuds; }, 0).toLocaleString('fr-FR') + ' nœuds</td></tr>');
    if (D.lois) o.push('<tr><th>Dispersion</th><td>' + D.lois.coefficients.length + ' lois, convention ' +
                       E(D.lois.convention) + ' : c′ = ' + E(D.lois.formule) + '</td></tr>');
    o.push('</table>');

    if (D.verifications.length) {
      o.push('<h3>Contrôles relus</h3><table class="liste"><tr><th>Identifiant</th><th>Contrôle</th><th>Verdict</th><th>Date</th><th>Dossier</th></tr>');
      D.verifications.forEach(function (v) {
        o.push('<tr><td>' + E(v.identifiant) + '</td><td>' + E(v.controle) + '</td><td>' +
               badge(E(v.verdict), v.conforme ? 'ok' : 'ko') + '</td><td>' + E((v.date || '').slice(0, 19)) +
               '</td><td class="chemin">' + E(v.dossier) + '</td></tr>');
      });
      o.push('</table>');
      var autres = D.tables.filter(function (d) { return (d.verifications || []).some(function (v) { return !v.meme_table; }); });
      if (autres.length) {
        o.push('<p class="alerte">Résultats obtenus sur une <b>autre version</b> de ' +
               autres.map(function (d) { return E(d.nom); }).join(', ') +
               ' (empreinte SHA-256 différente) : ils sont montrés, marqués ≠, mais ne disent rien des tables affichées ici.</p>');
      }
      var orphelines = [];
      D.verifications.forEach(function (v) {
        v.tables.forEach(function (n) { if (!TABLES[n] && orphelines.indexOf(n) < 0) orphelines.push(n); });
      });
      if (orphelines.length) {
        o.push('<p class="note">Tables jugées par les contrôles mais absentes des déclarations : ' +
               orphelines.map(E).join(', ') + '.</p>');
      }
    }

    o.push('<h3>Tables</h3><table class="liste"><tr><th>Table</th><th>Description</th><th>Axes</th><th>Nœuds</th>' +
           '<th>Valeurs</th><th>Lecture</th><th>Dispersion</th><th>Contrôles</th><th>À regarder</th></tr>');
    D.tables.forEach(function (d) {
      var axes = d.axes.map(function (a) {
        return (a.absolu ? '|' + axeCourt(a) + '|' : axeCourt(a)) + '<sub class="n">' + a.grille.length + '</sub>';
      }).join(' × ');
      var lecture = [];
      if (d.conditions) lecture.push('si ' + E(d.conditions));
      Object.keys(d.fixes).forEach(function (k) { lecture.push(E(k) + ' = ' + E(d.fixes[k])); });
      var sing = d.singularites.length;
      o.push('<tr><td><a href="' + lien({ page: 'table', t: d.nom }) + '">' + E(d.nom) + '</a></td><td>' +
             E(d.description) + '</td><td>' + axes + '</td><td class="nombre">' + d.n_noeuds.toLocaleString('fr-FR') +
             '</td><td class="nombre">' + fmt(d.min) + ' … ' + fmt(d.max) + '</td><td>' + lecture.join('<br>') +
             '</td><td>' + (d.loi ? '<a href="' + lien({ page: 'lois' }) + '">' + E(d.loi) + '</a>' : '') +
             '</td><td>' + badgesVerifications(d) + '</td><td class="nombre">' +
             (sing ? '<a href="' + lien({ page: 'table', t: d.nom, vue: 'details' }) + '">' + sing + '</a>' : '') + '</td></tr>');
    });
    o.push('</table>');
    o.push('<p class="note">« À regarder » : nœuds non finis, ou qui s’écartent de la droite de leurs voisins de plus de ' +
           fmt(D.seuil_singularites) + ' fois le résidu médian, <i>dans toutes les directions</i> — ce que fait une faute de ' +
           'saisie, pas une raideur réelle (un pic transsonique ne s’écarte que selon Mach). Ce n’est pas un verdict. ' +
           'Un nœud au bord d’un axe n’est jugé que par les autres axes, un coin jamais.</p>');
    return o.join('');
  }

  /* ---------------------------------------------------------------- lois */

  function svgDensite(c, titre, largeur) {
    if (c.dirac) {
      return '<div class="dirac">Masse en ' + fmt(c.moyenne, 6) + ' (' + E(c.libelle) + ') : ' + titre + ' constant.</div>';
    }
    var lo = c.courbe.x[0], hi = c.courbe.x[c.courbe.x.length - 1];
    var verticales = [];
    [1, 2, 3].forEach(function (k) {
      [-1, 1].forEach(function (s) {
        var x = c.moyenne + s * k * c.sigma;
        if (x >= lo && x <= hi) verticales.push({ x: x, texte: (s < 0 ? '−' : '+') + k + 'σ', classe: 'sigma' });
      });
    });
    var spec = {
      largeur: largeur, hauteur: 230,
      x: { titre: E(titre), min: lo - 0.05 * (hi - lo), max: hi + 0.05 * (hi - lo) },
      y: { titre: 'densité', min: 0 },
      series: [{ couleur: CFDI.COULEURS[0], morceaux: [{ x: c.courbe.x, y: c.courbe.y }] }],
      verticales: verticales
    };
    return CFDI.svgCourbes(spec).svg;
  }

  function ligneComposante(nom, c) {
    var sup = [CFDI.relireInfini(c.support[0]), CFDI.relireInfini(c.support[1])];
    return '<tr><th>' + nom + '</th><td>' + c.type + ' — ' + E(c.libelle) + '</td><td class="nombre">' + fmt(c.M, 6) +
           '</td><td class="nombre">' + fmt(c.ET, 6) + '</td><td class="nombre">' +
           (c.sigma_mere === null ? '' : fmt(c.sigma_mere, 6)) + '</td><td class="nombre">' + fmt(c.sigma, 6) +
           '</td><td class="nombre">[' + fmt(sup[0], 6) + ' ; ' + fmt(sup[1], 6) + ']</td></tr>';
  }

  function pageLois() {
    var L = D.lois, o = ['<h2>Lois de dispersion</h2>'];
    o.push('<p>Convention <b>' + E(L.convention) + '</b> : c′ = ' + E(L.formule) + '. ' +
           (L.source ? 'Source : <span class="chemin">' + E(L.source) + '</span>.' : '') + '</p>');
    o.push('<p class="note"><b>ET est une demi-étendue, pas un écart-type.</b> Pour les gaussiennes, σ = ET/2 (« σ déclaré ») ; ' +
           'les types 5 et 6 sont tronqués à ±3σ et ±2σ, et leur écart-type réel (« σ de la loi ») est plus petit. ' +
           'Les bandes des coupes supposent biais et facteur indépendants.</p>');
    (L.remarques || []).forEach(function (r) { o.push('<p class="alerte">' + E(r) + '</p>'); });
    var largeur = Math.max(300, Math.min(520, Math.floor((el('vue').clientWidth - 60) / 2)));
    L.coefficients.forEach(function (c) {
      o.push('<section class="carte-loi"><h3>' + E(c.nom) +
             (c.table ? ' — <a href="' + lien({ page: 'table', t: c.table, vue: 'coupe', bande: '2' }) + '">voir la table ' + E(c.table) + '</a>'
                      : ' <span class="note">(pas de table ' + E(c.table_declaree) + ' déclarée)</span>') + '</h3>');
      var args = [];
      if (c.arg_biais) args.push('biais → <code>' + E(c.arg_biais) + '</code>');
      if (c.arg_fe) args.push('facteur → <code>' + E(c.arg_fe) + '</code>');
      if (args.length) o.push('<p class="note">Arguments du code : ' + args.join(', ') + '</p>');
      o.push('<table class="liste"><tr><th></th><th>Type</th><th>M</th><th>ET</th><th>σ déclaré (ET/2)</th><th>σ de la loi</th><th>Support</th></tr>');
      o.push(ligneComposante('Biais', c.biais));
      o.push(ligneComposante('FE', c.fe));
      var f = c.facteur, fs = [CFDI.relireInfini(f.support[0]), CFDI.relireInfini(f.support[1])];
      o.push('<tr class="discret"><th>Facteur appliqué</th><td colspan="3">' + (L.convention === 'lineaire' ? 'FE' : E(L.formule)) +
             '</td><td></td><td class="nombre">' + fmt(f.sigma, 6) + '</td><td class="nombre">[' + fmt(fs[0], 6) + ' ; ' + fmt(fs[1], 6) + ']</td></tr>');
      o.push('</table><div class="densites">' + svgDensite(c.biais, 'biais', largeur) + svgDensite(c.fe, 'FE', largeur) + '</div></section>');
    });
    return o.join('');
  }

  /* ---------------------------------------------------------------- table */

  function controleAxe(T, k, valeur, libre) {
    var a = T.axes[k], gr = a.grille, i = rangProche(gr, valeur);
    var surNoeud = gr[i] === valeur;
    return '<div class="ctl-axe"><label>' + axeHtml(a) + '</label>' +
      '<input type="range" min="0" max="' + (gr.length - 1) + '" step="1" value="' + i + '" data-axe="' + E(a.nom) + '" class="curseur">' +
      (libre ? '<input type="number" step="any" value="' + valeur + '" data-axe="' + E(a.nom) + '" class="libre">' :
               '<span class="valeur">' + fmt(valeur, 6) + '</span>') +
      '<span class="etat-noeud">' + (surNoeud ? 'nœud ' + (i + 1) + '/' + gr.length : 'entre nœuds — interpolé') + '</span></div>';
  }

  function selecteur(nom, options, valeur, titre) {
    return '<label class="ctl">' + titre + ' <select data-ctl="' + nom + '">' + options.map(function (o) {
      return '<option value="' + E(o[0]) + '"' + (String(o[0]) === String(valeur) ? ' selected' : '') + '>' + o[1] + '</option>';
    }).join('') + '</select></label>';
  }

  function enTeteTable(d) {
    var o = ['<h2>' + E(d.nom) + (d.libelle_html && d.libelle !== d.nom ? ' <span class="libelle">' + d.libelle_html + '</span>' : '') + '</h2>'];
    o.push('<p class="description">' + E(d.description || '') + '</p><p class="badges">');
    o.push(badge(d.forme.join(' × ') + ' = ' + d.n_noeuds.toLocaleString('fr-FR') + ' nœuds'));
    o.push(badge('sonde ' + E(d.sonde)));
    if (d.conditions) o.push(badge('lue si ' + E(d.conditions), 'info'));
    Object.keys(d.fixes).forEach(function (k) { o.push(badge(E(k) + ' = ' + E(d.fixes[k]), 'info')); });
    d.axes.forEach(function (a) { if (a.absolu) o.push(badge('lue en |' + E(a.nom) + '|', 'info')); });
    if (d.inversion) o.push(badge('entrées par ' + E(d.inversion.nom), 'info', d.inversion.doc));
    (d.dependances || []).forEach(function (x) { o.push(badge(E(x.description) + ' (résolu)', 'info')); });
    if (d.loi) o.push(badge('dispersée : ' + E(d.loi), 'loi'));
    if (d.non_finis) o.push(badge(d.non_finis + ' valeurs non finies', 'ko'));
    o.push(badgesVerifications(d) + '</p>');
    var vues = [['coupe', 'Coupe'], ['grille', 'Grille'], ['details', 'Détails']];
    o.push('<nav class="onglets">' + vues.map(function (v) {
      return '<a class="' + (etat.vue === v[0] ? 'actif' : '') + '" href="' + chaine(Object.assign({}, etat, { vue: v[0] })) + '">' + v[1] + '</a>';
    }).join('') + '</nav>');
    return o.join('');
  }

  /* coordonnées des axes fixés, depuis l'état (défaut : le nœud le plus proche de 0) */
  function coordonnees(T, libre) {
    return T.axes.map(function (a) {
      var v = etat.p[a.nom];
      if (!CFDI.fini(v)) return noeudParDefaut(a.grille);
      return libre ? v : a.grille[rangProche(a.grille, v)];
    });
  }

  function marquesNoeuds(d) {
    var echecs = {}, singuliers = {};
    (d.verifications || []).forEach(function (v) {
      if (v.genre === 'lecture' && v.meme_table) (v.echecs || []).forEach(function (e) { echecs[e.noeud] = e; });
    });
    var T = TABLES[d.nom];
    d.singularites.forEach(function (s) { singuliers[T.indice(s.indices)] = s; });
    return { echecs: echecs, singuliers: singuliers };
  }

  function infoPoint(T, coords, valeur, noeud) {
    return T.axes.map(function (a, k) { return axeCourt(a) + ' = ' + E(CFDI.exact(coords[k])); }).join('<br>') +
      '<br><b>' + E(T.nom) + ' = ' + E(CFDI.exact(valeur)) + '</b>' + (noeud ? '' : '<br><i>interpolé</i>');
  }

  function vueCoupe(d) {
    var T = TABLES[d.nom], dim = T.dim;
    var kx = T.rangAxe(etat.x); if (kx < 0) kx = dim >= 2 ? 1 : 0;
    var kc = etat.c === 'aucune' ? -1 : T.rangAxe(etat.c);
    if (kc < 0 && etat.c !== 'aucune') kc = dim >= 2 ? (kx === 0 ? 1 : 0) : -1;
    if (kc === kx) kc = -1;
    var ext = etat.ext !== '0', modeBande = d.loi ? (etat.bande || 'non') : 'non';
    var ax = T.axes[kx], absolu = ax.absolu, miroir = absolu && etat.miroir !== '0';
    var coords = coordonnees(T, true);
    var o = [];

    /* contrôles */
    o.push('<div class="controles">');
    o.push(selecteur('x', T.axes.map(function (a) { return [a.nom, axeCourt(a)]; }), ax.nom, 'Abscisse'));
    if (dim >= 2) {
      o.push(selecteur('c', [['aucune', 'aucune']].concat(T.axes.filter(function (a, k) { return k !== kx; })
        .map(function (a) { return [a.nom, axeCourt(a) + ' (' + a.grille.length + ')']; })), kc < 0 ? 'aucune' : T.axes[kc].nom, 'Une courbe par'));
    }
    o.push('<label class="ctl"><input type="checkbox" data-ctl="ext"' + (ext ? ' checked' : '') + '> hors bornes (±10 %)</label>');
    if (absolu) o.push('<label class="ctl"><input type="checkbox" data-ctl="miroir"' + (miroir ? ' checked' : '') + '> côté négatif (miroir)</label>');
    if (d.loi) {
      o.push(selecteur('bande', [['non', 'aucune'], ['1', '±1σ'], ['2', '±2σ'], ['3', '±3σ'], ['support', 'support']], modeBande, 'Dispersion'));
    }
    o.push('</div><div class="controles axes-fixes">');
    T.axes.forEach(function (a, k) { if (k !== kx && k !== kc) o.push(controleAxe(T, k, coords[k], true)); });
    o.push('</div>');

    /* axes fixés hors domaine, conditions non tenues */
    var alertes = [];
    T.axes.forEach(function (a, k) {
      if (k === kx || k === kc) return;
      var h = T.horsDomaine(k, coords[k]);
      if (h) alertes.push(E(a.nom) + ' = ' + fmt(coords[k], 6) + ' est hors grille, côté « ' + E(h) + ' » : pas de valeur à montrer.');
    });
    var horsCondition = [];
    d.conditions_liste.forEach(function (c) {
      var k = T.rangAxe(c.entree);
      if (k >= 0 && k !== kx && k !== kc && !CFDI.condition(c, coords[k])) {
        horsCondition.push(E(c.entree) + ' = ' + fmt(coords[k], 6) + ' ne vérifie pas ' + E(c.entree + ' ' + c.operateur + ' ' + c.valeur));
      }
    });
    if (horsCondition.length) {
      o.push('<p class="alerte">Le code ne lit pas cette table ici : ' + horsCondition.join(' ; ') + '. Les valeurs montrées sont celles de la table, pas ce que rend le code.</p>');
    }
    if (alertes.length) { o.push('<p class="alerte">' + alertes.join('<br>') + '</p>'); return o.join(''); }

    /* courbes */
    var gx = ax.grille, nx = gx.length, etendue = gx[nx - 1] - gx[0];
    var abs = CFDI.abscisses(gx, modeBande !== 'non' ? 12 : 1, ext ? 0.1 : 0, T.consignes(kx));
    var valeursC = kc >= 0 ? T.axes[kc].grille : [null];
    var marques = marquesNoeuds(d), loi = d.loi ? LOIS[d.nom] : null;
    /* support infini (gaussienne non tronquée) : une bande qui remplit tout ne dit rien */
    var supportInfini = loi && modeBande === 'support' && [loi.biais.support, loi.facteur.support].some(function (sp) {
      return !CFDI.fini(CFDI.relireInfini(sp[0])) || !CFDI.fini(CFDI.relireInfini(sp[1]));
    });
    var fixesSurNoeud = T.axes.every(function (a, k) { return k === kx || k === kc || CFDI.rangNoeud(a.grille, coords[k]) >= 0; });
    var series = [], bandes = [], legende = [], lignesValeurs = [];
    valeursC.forEach(function (vc, j) {
      var c = coords.slice();
      if (kc >= 0) c[kc] = vc;
      var couleur = CFDI.couleurCourbe(j, valeursC.length);
      /* une courbe que le code ne lit pas (condition sur l'axe des courbes) : estompée */
      var nonLue = kc >= 0 && d.conditions_liste.some(function (cd) {
        return cd.entree === T.axes[kc].nom && !CFDI.condition(cd, vc);
      });
      var ys = T.coupe(kx, c, abs.x);
      var morceaux = [], cour = null;
      for (var i = 0; i < abs.x.length; i++) {
        var dedans = abs.dedans[i];
        if (!cour || cour.dedans !== dedans) {
          var prec = cour;
          cour = { x: [], y: [], dedans: dedans, tirets: !dedans };
          if (prec) { cour.x.push(prec.x[prec.x.length - 1]); cour.y.push(prec.y[prec.y.length - 1]); }
          morceaux.push(cour);
        }
        cour.x.push(abs.x[i]); cour.y.push(ys[i]);
      }
      var points = [], valeursNoeuds = [];
      gx.forEach(function (xv, i) {
        c[kx] = xv;
        var v = T.interpoler(c);
        valeursNoeuds.push(v);
        points.push({ x: xv, y: v, forme: fixesSurNoeud ? 'plein' : 'creux', info: infoPoint(T, c, v, fixesSurNoeud) });
        if (fixesSurNoeud) {
          var idx = c.map(function (cv, k) { return CFDI.rangNoeud(T.axes[k].grille, cv); });
          var plat = T.indice(idx);
          if (marques.singuliers[plat]) points.push({ x: xv, y: v, forme: 'singulier', info: 'À regarder : score ' + fmt(marques.singuliers[plat].score, 3) + '<br>' + infoPoint(T, c, v, true) });
          if (marques.echecs[plat]) {
            var e = marques.echecs[plat];
            points.push({ x: xv, y: v, forme: 'echec', info: '<b>Lecture en échec</b> (' + E(e.statut) + ')<br>table ' + E(CFDI.exact(e.valeur_TAB)) +
                         '<br>code ' + E(CFDI.exact(e.valeur_CODE)) + '<br>' + infoPoint(T, c, v, true) });
          }
        }
      });
      if (miroir) {
        morceaux = morceaux.concat(morceaux.map(function (m) {
          return { x: m.x.map(function (v) { return -v; }), y: m.y, tirets: m.tirets, miroir: true };
        }));
        points = points.concat(points.filter(function (p) { return p.x !== 0 && p.forme !== 'echec' && p.forme !== 'singulier'; })
          .map(function (p) { return { x: -p.x, y: p.y, forme: 'creux', info: p.info + '<br><i>image miroir (−' + E(ax.nom) + ')</i>' }; }));
      }
      if (loi && modeBande !== 'non' && !supportInfini) {
        var bas = [], haut = [];
        ys.forEach(function (y) {
          var b = CFDI.bornesBande(CFDI.bandeDispersion(y, loi), modeBande);
          bas.push(b[0]); haut.push(b[1]);
        });
        bandes.push({ x: abs.x, bas: bas, haut: haut, couleur: couleur, opacite: valeursC.length > 3 ? 0.10 : 0.18 });
        if (miroir) bandes.push({ x: abs.x.map(function (v) { return -v; }), bas: bas, haut: haut, couleur: couleur, opacite: valeursC.length > 3 ? 0.10 : 0.18 });
      }
      if (nonLue) points = points.map(function (p) { return p.forme === 'plein' ? Object.assign({}, p, { forme: 'creux' }) : p; });
      series.push({ couleur: couleur, morceaux: morceaux, points: points, estompee: nonLue });
      legende.push('<span class="cle' + (nonLue ? ' estompee' : '') + '"><span class="trait" style="background:' + couleur + '"></span>' +
                   (kc >= 0 ? axeCourt(T.axes[kc]) + ' = ' + fmt(vc, 6) : E(d.nom)) + (nonLue ? ' (non lue)' : '') + '</span>');
      lignesValeurs.push(valeursNoeuds);
    });

    /* zones : hors bornes, miroir, hors condition */
    var xmin = gx[0] - (ext ? 0.1 * etendue : 0), xmax = gx[nx - 1] + (ext ? 0.1 * etendue : 0);
    var zones = [];
    var cons = T.consignes(kx);
    if (ext) {
      if (!miroir) zones.push({ x0: xmin, x1: gx[0], texte: LIBELLE_CONSIGNE[cons[0]], classe: 'hors-bornes' });
      zones.push({ x0: gx[nx - 1], x1: xmax, texte: LIBELLE_CONSIGNE[cons[1]], classe: 'hors-bornes' });
      if (miroir) zones.push({ x0: -xmax, x1: -gx[nx - 1], texte: LIBELLE_CONSIGNE[cons[1]], classe: 'hors-bornes' });
    }
    if (miroir) {
      if (gx[0] > 0) zones.push({ x0: -gx[0], x1: gx[0], texte: LIBELLE_CONSIGNE[cons[0]], classe: 'hors-bornes' });
      zones.push({ x0: -(ext ? xmax : gx[nx - 1]), x1: 0, texte: 'Miroir : lue en |' + ax.nom + '|', classe: 'miroir' });
      xmin = -xmax;
    }
    d.conditions_liste.forEach(function (c) {
      if (c.entree !== ax.nom) return;
      var z = null;
      if (c.operateur === '>' || c.operateur === '>=') z = [xmin, c.valeur];
      if (c.operateur === '<' || c.operateur === '<=') z = [c.valeur, xmax];
      if (z && z[1] > z[0]) zones.push({ x0: z[0], x1: z[1], texte: 'Hors condition : non lue', classe: 'hors-condition' });
    });
    var verticales = miroir ? [{ x: 0, classe: 'symetrie' }] : [];

    var largeur = Math.max(480, el('vue').clientWidth - 30);
    var g = CFDI.svgCourbes({
      largeur: largeur, hauteur: 440,
      x: { titre: axeHtml(ax), min: xmin, max: xmax },
      y: { titre: tableHtml(d) + (d.unite ? ' (' + E(d.unite) + ')' : '') },
      zones: zones, bandes: bandes, series: series, verticales: verticales
    });
    survol = g;
    o.push('<div class="graphique-boite">' + g.svg + '</div>');
    o.push('<div class="legende">' + legende.join('') +
           (fixesSurNoeud ? '' : ' <span class="note">○ axes fixés entre nœuds : valeurs interpolées</span>') +
           (supportInfini ? ' <span class="note">support infini (gaussienne non tronquée) : pas de bande — choisir ±kσ</span>' :
            modeBande !== 'non' ? ' <span class="note">bande : ' + (modeBande === 'support' ? 'support de la loi' : '±' + modeBande + 'σ') + ', ' + E(D.lois.formule) + '</span>' : '') +
           '</div>');

    /* valeurs aux nœuds de l'abscisse */
    var tsv = [[ax.nom].concat(valeursC.map(function (vc) { return kc >= 0 ? T.axes[kc].nom + '=' + vc : d.nom; })).join('\t')];
    var h = ['<details class="valeurs"><summary>Valeurs aux nœuds de ' + axeCourt(ax) + '</summary>',
             '<button class="copier">Copier (TSV)</button><table class="liste"><tr><th>' + axeCourt(ax) + '</th>'];
    valeursC.forEach(function (vc) { h.push('<th>' + (kc >= 0 ? axeCourt(T.axes[kc]) + ' = ' + fmt(vc, 6) : E(d.nom)) + '</th>'); });
    h.push('</tr>');
    gx.forEach(function (xv, i) {
      h.push('<tr><th>' + fmt(xv, 6) + '</th>');
      var ligne = [String(xv)];
      lignesValeurs.forEach(function (vals) { h.push('<td class="nombre">' + E(CFDI.exact(vals[i])) + '</td>'); ligne.push(String(vals[i])); });
      h.push('</tr>'); tsv.push(ligne.join('\t'));
    });
    h.push('</table></details>');
    o.push(h.join(''));
    vueCoupe.tsv = tsv.join('\n');
    return o.join('');
  }

  function vueGrille(d) {
    var T = TABLES[d.nom], dim = T.dim;
    var ky = dim >= 2 ? T.rangAxe(etat.gy) : -1, kx = T.rangAxe(etat.gx);
    if (kx < 0) kx = dim >= 2 ? 1 : 0;
    if (dim >= 2 && (ky < 0 || ky === kx)) ky = kx === 0 ? 1 : 0;
    var coords = coordonnees(T, false), o = [];
    o.push('<div class="controles">');
    if (dim >= 2) {
      o.push(selecteur('gy', T.axes.map(function (a) { return [a.nom, axeCourt(a)]; }), T.axes[ky].nom, 'Lignes'));
      o.push(selecteur('gx', T.axes.map(function (a) { return [a.nom, axeCourt(a)]; }), T.axes[kx].nom, 'Colonnes'));
    }
    o.push('<label class="ctl"><input type="checkbox" data-ctl="couleurs"' + (etat.couleurs !== '0' ? ' checked' : '') + '> couleurs</label>');
    o.push('</div><div class="controles axes-fixes">');
    T.axes.forEach(function (a, k) { if (k !== kx && k !== ky) o.push(controleAxe(T, k, coords[k], false)); });
    o.push('</div>');
    var marques = marquesNoeuds(d);
    var lignes = ky >= 0 ? T.axes[ky].grille : [null], colonnes = T.axes[kx].grille;
    var idx = coords.map(function (v, k) { return CFDI.rangNoeud(T.axes[k].grille, v); });
    var vals = [], lo = Infinity, hi = -Infinity;
    lignes.forEach(function (_, i) {
      vals.push(colonnes.map(function (_, j) {
        if (ky >= 0) idx[ky] = i;
        idx[kx] = j;
        var v = T.valeur(idx);
        if (CFDI.fini(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
        return { v: v, plat: T.indice(idx) };
      }));
    });
    var divergent = lo < 0 && hi > 0, amax = Math.max(Math.abs(lo), Math.abs(hi));
    function couleur(v) {
      if (!CFDI.fini(v) || etat.couleurs === '0') return null;
      if (divergent) return CFDI.couleurDivergente(v / amax);
      return CFDI.couleurSequentielle(hi > lo ? (v - lo) / (hi - lo) : 0.5);
    }
    var tsv = [], h = ['<button class="copier">Copier (TSV)</button><div class="grille-boite"><table class="grille"><tr><th class="coin">' +
      (ky >= 0 ? axeCourt(T.axes[ky]) + ' ↓ ' : '') + axeCourt(T.axes[kx]) + ' →</th>'];
    tsv.push([(ky >= 0 ? T.axes[ky].nom + '\\' : '') + T.axes[kx].nom].concat(colonnes.map(String)).join('\t'));
    colonnes.forEach(function (c) { h.push('<th>' + fmt(c, 6) + '</th>'); });
    h.push('</tr>');
    vals.forEach(function (ligne, i) {
      h.push('<tr><th>' + (ky >= 0 ? fmt(lignes[i], 6) : '') + '</th>');
      var t = [ky >= 0 ? String(lignes[i]) : d.nom];
      ligne.forEach(function (c, j) {
        var fond = couleur(c.v), classes = ['nombre'];
        if (marques.singuliers[c.plat]) classes.push('singulier');
        if (marques.echecs[c.plat]) classes.push('echec');
        var style = fond ? ' style="background:' + fond + ';color:' + CFDI.texteSur(fond) + '"' : '';
        var titre = T.axes.map(function (a, k) {
          return a.nom + ' = ' + T.axes[k].grille[k === kx ? j : k === ky ? i : idx[k]];
        }).join(', ') + ' → ' + CFDI.exact(c.v);
        var cible = { x: T.axes[kx].nom, vue: 'coupe', p: {} };
        T.axes.forEach(function (a, k) { if (k !== kx) cible.p[a.nom] = a.grille[k === ky ? i : idx[k]]; });
        if (ky >= 0) cible.c = 'aucune';
        h.push('<td class="' + classes.join(' ') + '"' + style + ' title="' + E(titre) + '"><a href="' +
               chaine(Object.assign({}, etat, cible, { p: cible.p })) + '">' + fmt(c.v, 4) + '</a></td>');
        t.push(String(c.v));
      });
      h.push('</tr>'); tsv.push(t.join('\t'));
    });
    h.push('</table></div>');
    o.push(h.join(''));
    o.push('<p class="note">Valeurs de la table aux nœuds (survoler pour la valeur exacte, cliquer pour la coupe). ' +
           (divergent ? 'Couleurs centrées sur 0. ' : '') +
           '<span class="cadre-singulier">cadre orange</span> : nœud à regarder ; <span class="cadre-echec">cadre rouge</span> : lecture en échec.</p>');
    vueGrille.tsv = tsv.join('\n');
    return o.join('');
  }

  function pasGrille(gr) {
    var p = gr.slice(1).map(function (v, i) { return v - gr[i]; });
    var reg = p.every(function (x) { return Math.abs(x - p[0]) <= 1e-9 * Math.max(1, Math.abs(p[0])); });
    return reg ? 'régulier, ' + fmt(p[0], 6) : 'irrégulier, ' + fmt(Math.min.apply(null, p), 4) + ' … ' + fmt(Math.max.apply(null, p), 4);
  }

  function lienNoeud(d, indices, axe) {
    var T = TABLES[d.nom], kx = axe ? T.rangAxe(axe) : (T.dim >= 2 ? 1 : 0), p = {};
    T.axes.forEach(function (a, k) { if (k !== kx) p[a.nom] = a.grille[indices[k]]; });
    return lien({ page: 'table', t: d.nom, vue: 'coupe', x: T.axes[kx].nom, c: 'aucune', p: p });
  }

  function vueDetails(d) {
    var T = TABLES[d.nom], o = [];
    o.push('<h3>Axes</h3><table class="liste"><tr><th>#</th><th>Axe</th><th>Libellé</th><th>Nœuds</th><th>Min</th><th>Max</th>' +
           '<th>Pas</th><th>Consigne min</th><th>Consigne max</th><th>Grille</th></tr>');
    d.axes.forEach(function (a, k) {
      var gr = a.grille;
      o.push('<tr><td>' + (k + 1) + '</td><td><code>' + E(a.nom) + '</code>' + (a.absolu ? ' <span class="badge info">|' + E(a.nom) + '|</span>' : '') +
             '</td><td>' + axeHtml(a) + '</td><td class="nombre">' + gr.length + '</td><td class="nombre">' + fmt(gr[0], 6) +
             '</td><td class="nombre">' + fmt(gr[gr.length - 1], 6) + '</td><td>' + pasGrille(gr) + '</td><td>' +
             E(LIBELLE_CONSIGNE[a.consignes[0]]) + '</td><td>' + E(LIBELLE_CONSIGNE[a.consignes[1]]) +
             '</td><td class="grille-valeurs">' + gr.map(function (v) { return E(CFDI.exact(v)); }).join(' ') + '</td></tr>');
    });
    o.push('</table><p class="note">Axes dans l’ordre des indices Fortran : le premier varie le plus vite dans T(…).</p>');

    o.push('<h3>Lecture par le code</h3><table class="cles">');
    o.push('<tr><th>Sonde</th><td><code>' + E(d.sonde) + '</code></td></tr>');
    o.push('<tr><th>Entrées</th><td>' + (d.inversion ? '<code>' + E(d.inversion.nom) + '</code> — ' + E(d.inversion.doc) :
           'les axes sont des entrées du modèle, injectés tels quels') + '</td></tr>');
    if ((d.dependances || []).length) {
      o.push('<tr><th>Axes calculés</th><td>' + d.dependances.map(function (x) {
        return E(x.description) + ' — entrées retrouvées par résolution' + (x.libres ? ' (libres : ' + E(x.libres.join(', ')) + ')' : '');
      }).join('<br>') + '</td></tr>');
    }
    o.push('<tr><th>Entrées fixées</th><td>' + (Object.keys(d.fixes).map(function (k) { return E(k) + ' = ' + E(d.fixes[k]); }).join(', ') || '—') + '</td></tr>');
    o.push('<tr><th>Condition de lecture</th><td>' + (E(d.conditions) || 'toujours lue') + '</td></tr>');
    var t = d.tolerance;
    o.push('<tr><th>Tolérance sur un nœud</th><td>' + (t.rtol === 0 && t.atol === 0 ? 'bit pour bit' : 'rtol ' + fmt(t.rtol, 3) + ', atol ' + fmt(t.atol, 3)) +
           ' <span class="note">(' + (t.origine === 'declaree' ? 'déclarée' : 'par défaut') + ')</span><br>' + E(t.justification || '') + '</td></tr>');
    o.push('<tr><th>Valeurs</th><td>' + fmt(d.min, 6) + ' … ' + fmt(d.max, 6) + (d.non_finis ? ', <b>' + d.non_finis + ' non finies</b>' : '') + '</td></tr>');
    o.push('<tr><th>Empreinte SHA-256</th><td class="chemin">' + E(d.sha256) + '</td></tr></table>');

    o.push('<h3>Nœuds à regarder</h3>');
    if (!d.singularites.length) {
      o.push('<p class="note">Aucun : aucun nœud ne s’écarte de plus de ' + fmt(D.seuil_singularites) +
             ' fois le résidu médian de la droite de ses voisins dans toutes les directions (bords d’axe jugés par les autres axes, coins non jugés).</p>');
    } else {
      o.push('<table class="liste"><tr><th>Nœud</th><th>Valeur</th><th>Droite des voisins</th><th>Selon</th><th>Score</th><th></th></tr>');
      d.singularites.forEach(function (s) {
        var c = T.coordonnees(s.indices);
        o.push('<tr><td>' + T.axes.map(function (a, k) { return E(a.nom) + ' = ' + fmt(c[k], 6); }).join(', ') +
               '</td><td class="nombre">' + E(CFDI.exact(T.valeur(s.indices))) + '</td><td class="nombre">' + fmt(s.attendu, 6) +
               '</td><td>' + E(s.axe || '') + '</td><td class="nombre">' + (s.raison === 'pic' ? fmt(s.score, 3) : E(s.raison)) +
               '</td><td><a href="' + lienNoeud(d, s.indices, s.axe) + '">coupe</a></td></tr>');
      });
      o.push('</table>');
    }

    o.push('<h3>Contrôles</h3>');
    if (!(d.verifications || []).length) o.push('<p class="note">Aucun résultat relu pour cette table.</p>');
    (d.verifications || []).forEach(function (v) {
      var V = D.verifications[v.verification];
      o.push('<h4>' + E(V.identifiant) + ' — ' + E(V.controle) + ' ' + badge(E(v.verdict), v.conforme ? 'ok' : 'ko') + '</h4>');
      if (!v.meme_table) o.push('<p class="alerte">Ces résultats portent sur une autre version de la table (empreinte ' + E((v.sha256 || '').slice(0, 16)) + '…, celle-ci ' + E(d.sha256.slice(0, 16)) + '…).</p>');
      if (v.hors_condition) o.push('<p class="note">' + v.hors_condition + ' points hors condition, non jugés.</p>');
      if (v.genre === 'lecture') {
        o.push('<p>' + (v.appels || 0).toLocaleString('fr-FR') + ' appels : ' + (v.identiques || 0) + ' identiques, ' + (v.tolerees || 0) +
               ' dans la tolérance, ' + (v.echecs_n || 0) + ' en échec ; ULP max ' + fmt(v.max_ulp, 3) + '.</p>');
        if ((v.echecs || []).length) {
          o.push('<table class="liste"><tr><th>Nœud</th><th>Table</th><th>Code</th><th>Statut</th><th>Appels en échec</th><th></th></tr>');
          v.echecs.forEach(function (e) {
            var idx = T.indices(e.noeud), c = T.coordonnees(idx);
            o.push('<tr><td>' + T.axes.map(function (a, k) { return E(a.nom) + ' = ' + fmt(c[k], 6); }).join(', ') + '</td><td class="nombre">' +
                   E(CFDI.exact(e.valeur_TAB)) + '</td><td class="nombre">' + E(CFDI.exact(e.valeur_CODE)) + '</td><td>' + E(e.statut) +
                   '</td><td class="nombre">' + e.appels + '</td><td>' + (v.meme_table ? '<a href="' + lienNoeud(d, idx) + '">coupe</a>' : '') + '</td></tr>');
          });
          o.push('</table>');
        }
        if (v.remarque) o.push('<p class="note">' + E(v.remarque) + '</p>');
      } else if (v.genre === 'bornes') {
        o.push('<table class="liste"><tr><th>Face</th><th>Borne</th><th>Point</th><th>Consigne</th><th>Observé</th><th>Points</th><th>Échecs</th></tr>');
        (v.faces || []).forEach(function (f) {
          o.push('<tr class="' + (f.conforme ? '' : 'ligne-ko') + '"><td>' + E(f.face) + '</td><td class="nombre">' + fmt(f.borne, 6) + '</td><td class="nombre">' +
                 fmt(f.valeur, 6) + '</td><td>' + E(f.consigne) + '</td><td>' + E(f.observe) + '</td><td class="nombre">' + f.points +
                 '</td><td class="nombre">' + f.echecs + '</td></tr>');
        });
        o.push('</table>');
      } else if (v.genre === 'interpolation') {
        o.push('<table class="liste"><tr><th>Groupe</th><th>Observé</th><th>Points</th><th>Mailles</th><th>Échecs</th><th>Mailles en échec</th></tr>');
        (v.groupes || []).forEach(function (gp) {
          o.push('<tr class="' + (gp.conforme ? '' : 'ligne-ko') + '"><td>' + E(gp.groupe) + '</td><td>' + E(gp.observe) + '</td><td class="nombre">' +
                 gp.points + '</td><td class="nombre">' + gp.mailles + '</td><td class="nombre">' + gp.echecs + '</td><td>' +
                 E((gp.mailles_en_echec || []).slice(0, 12).join(', ')) + ((gp.mailles_en_echec || []).length > 12 ? '…' : '') + '</td></tr>');
        });
        o.push('</table>');
      }
      o.push('<p class="note chemin">' + E(V.dossier) + '</p>');
    });
    return o.join('');
  }

  function pageTable() {
    var d = null;
    D.tables.forEach(function (t) { if (t.nom === etat.t) d = t; });
    if (!d) return '<p class="alerte">Table « ' + E(etat.t || '') + ' » inconnue.</p>';
    etat.vue = etat.vue || 'coupe';
    var corps = etat.vue === 'grille' ? vueGrille(d) : etat.vue === 'details' ? vueDetails(d) : vueCoupe(d);
    return enTeteTable(d) + '<div class="corps-vue">' + corps + '</div>';
  }

  /* ---------------------------------------------------------------- rendu */

  function brancher() {
    var vue = el('vue');
    Array.prototype.forEach.call(vue.querySelectorAll('[data-ctl]'), function (n) {
      n.addEventListener('change', function () {
        var m = {};
        m[n.getAttribute('data-ctl')] = n.type === 'checkbox' ? (n.checked ? '1' : '0') : n.value;
        changer(m);
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input.curseur'), function (n) {
      n.addEventListener('input', function () {
        var d = TABLES[etat.t], k = d.rangAxe(n.getAttribute('data-axe')), p = {};
        p[n.getAttribute('data-axe')] = d.axes[k].grille[Number(n.value)];
        changer({ p: p });
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('input.libre'), function (n) {
      n.addEventListener('change', function () {
        var v = Number(n.value), p = {};
        if (!isFinite(v)) return;
        p[n.getAttribute('data-axe')] = v;
        changer({ p: p });
      });
    });
    Array.prototype.forEach.call(vue.querySelectorAll('button.copier'), function (b) {
      b.addEventListener('click', function () {
        copier(etat.vue === 'grille' ? vueGrille.tsv : vueCoupe.tsv, b);
      });
    });
    var svg = vue.querySelector('.graphique-boite svg');
    var bulle = el('infobulle');
    if (svg && survol) {
      var g = survol;
      svg.addEventListener('mousemove', function (ev) {
        var r = svg.getBoundingClientRect(), f = svg.viewBox.baseVal.width / r.width;
        var c = CFDI.plusProche(g.cibles, (ev.clientX - r.left) * f, (ev.clientY - r.top) * f, 24);
        var cercle = document.getElementById(g.idSurvol);
        if (!c) { bulle.style.display = 'none'; cercle.setAttribute('cx', -20); return; }
        cercle.setAttribute('cx', c.px); cercle.setAttribute('cy', c.py); cercle.setAttribute('stroke', c.couleur);
        bulle.innerHTML = c.info; bulle.style.display = 'block';
        bulle.style.left = (ev.pageX + 14) + 'px'; bulle.style.top = (ev.pageY + 14) + 'px';
      });
      svg.addEventListener('mouseleave', function () { bulle.style.display = 'none'; });
    }
  }

  function rendre() {
    etat = lireEtat();
    survol = null;
    rendreMenu();
    var html;
    if (etat.page === 'lois' && D.lois) html = pageLois();
    else if (etat.page === 'table') html = pageTable();
    else html = pageAccueil();
    el('vue').innerHTML = html;
    el('infobulle').style.display = 'none';
    brancher();
  }

  CFDI.demarrer = function () {
    D = JSON.parse(el('donnees').textContent);
    D.tables.forEach(function (d) { TABLES[d.nom] = CFDI.Table(d); });
    if (D.lois) D.lois.coefficients.forEach(function (c) { if (c.table) LOIS[c.table] = c; });
    el('titre').textContent = D.titre;
    document.title = D.titre;
    window.addEventListener('hashchange', rendre);
    var attente = null;
    window.addEventListener('resize', function () { clearTimeout(attente); attente = setTimeout(rendre, 150); });
    rendre();
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
