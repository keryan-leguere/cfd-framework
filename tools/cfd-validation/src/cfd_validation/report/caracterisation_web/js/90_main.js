/*
 * 90_main.js — l'interface du site : menu, pages, commandes, lecture au curseur.
 *
 * Tout l'état de la vue est dans le hash de l'URL (#page=…&f=…&g=…&d.mach=0.8) : un lien montre
 * exactement ce qu'on a regardé, « Précédent » défait la dernière action.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper, nb = CFDI.nb;
  var D, etat, CONFS = {}, FAMILLES = {}, graphes = [];
  /* le trait porte la configuration quand la couleur porte la condition */
  var TRAITS = ['', '7 4', '2 3', '9 3 2 3', '12 4', '4 2'];

  /* ------------------------------------------------------------------ état */

  function lireEtat() {
    var e = { d: {} };
    location.hash.replace(/^#/, '').split('&').forEach(function (kv) {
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
  function nomConf(c) { return (CONFS[c] || {}).libelle || c; }
  function rangConf(c) { return (CONFS[c] || { rang: 0 }).rang; }
  function confsDe(F) { return F.sources.map(function (s) { return s.conf; }); }
  function confsVues(F) {
    var v = (etat.conf || '').split(',').filter(function (c) { return confsDe(F).indexOf(c) >= 0; });
    return v.length ? v : confsDe(F);
  }
  function bouton(texte, modif, actif, titre) {
    return '<a class="puce' + (actif ? ' actif' : '') + '" href="' + E(chaine(avec(modif))) + '"' + (titre ? ' title="' + E(titre) + '"' : '') +
           (actif ? ' aria-current="true"' : '') + '>' + texte + '</a>';
  }
  function groupe(titre, boutons) { return '<div class="commande"><span class="nom-commande">' + titre + '</span>' + boutons.join('') + '</div>'; }

  /* ------------------------------------------------------------------ menu */

  function rendreMenu() {
    var o = [];
    function lien(h, texte, actif, classe) { o.push('<a class="' + (classe || '') + (actif ? ' actif' : '') + '" href="' + E(h) + '">' + texte + '</a>'); }
    lien('#page=accueil', 'Vue d’ensemble', etat.page === 'accueil');
    if (D.point) lien('#page=point', 'Point de vol', etat.page === 'point');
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
    return (D.configurations || []).map(function (c) { return { x: c.xg, genre: 'cdg', texte: 'CDG ' + c.libelle }; });
  }

  function pageAccueil() {
    var o = ['<h2>Vue d’ensemble</h2>'];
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

  function largeur(max) { return Math.max(360, Math.min(max || 1100, el('vue').clientWidth - 50)); }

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
                 texte: D.domaines.noms[t[i0]] || '', classe: 'domaine-' + t[i0] });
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
    if (F.iso_finesse) opt.ecart = null;  /* Cz(Cx) : deux courbes sans abscisse commune */
    var par = opt.par, fix = conditions(F, par), confs = confsVues(F), series = [], bandes = [];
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
      if (opt.ecart && lot.length === 2) {
        var e = CFDI.ecart(lot[0], lot[1]);
        lot = [{ x: e.x, y: e.y, nom: nomConf(lot[1].conf) + ' − ' + nomConf(lot[0].conf) + (dim ? ' · ' + valeurDim(dim, v) : ''),
                 couleur: dim ? lot[0].couleur : '#333' }];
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
    var xs = [];
    series.forEach(function (s) { xs = xs.concat(s.x); });
    var ext = CFDI.etendue(xs, F.iso_finesse ? 0.03 : 0), ecart = !!opt.ecart || !!opt.nominal;
    if (F.iso_finesse && !opt.zx) opt.zx = ext;
    return {
      largeur: opt.largeur, hauteur: opt.hauteur, compact: opt.compact,
      x: { titre: opt.compact ? F.x.symbole + unite(F.x.unite) : titreAxe(F.x), min: opt.zx ? opt.zx[0] : undefined, max: opt.zx ? opt.zx[1] : undefined },
      y: { titre: (opt.nominal ? 'Écart au nominal, ' : ecart ? 'Écart de ' : '') + (opt.compact ? G.symbole + unite(G.unite) : titreAxe(G)), min: opt.zy ? opt.zy[0] : undefined, max: opt.zy ? opt.zy[1] : undefined },
      series: series, bandes: bandes, zones: zonesX(F, ext).concat(!ecart && F.butees_y && F.butees_y[G.cle] ?
        [{ y0: F.butees_y[G.cle], y1: 1e6, texte: 'au-delà de la butée', classe: 'butee' }, { y0: -1e6, y1: -F.butees_y[G.cle], texte: 'au-delà de la butée', classe: 'butee' }] : []),
      hlignes: ecart ? [] : (G.reperes || []).filter(function (r) { return r[0] !== 0; }).map(function (r) { return { v: r[0], texte: r[1] }; }),
      obliques: F.iso_finesse && !ecart ? [1, 2, 3, 4, 6, 8, 10].map(function (f) { return { pente: f, texte: 'f = ' + f }; }) : [],
      vlignes: []
    };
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
    return F.dims.filter(function (d) { return d.col !== sauf; }).map(function (d) { return valeurDim(d, c[d.col]); }).join(' · ');
  }

  function commandes(F, G) {
    var o = [], confs = confsVues(F);
    if (F.grandeurs.length > 1) {
      o.push(groupe('Grandeur', [bouton('Toutes', { g: null, zx: null, zy: null }, !G)].concat(F.grandeurs.map(function (x) {
        return bouton(x.symbole, { g: x.cle, zy: null }, G && G.cle === x.cle, x.nom);
      }))));
    }
    var par = etat.par && F.dims.some(function (d) { return d.col === etat.par; }) ? etat.par : 'conf';
    F.dims.forEach(function (d) {
      var v = CFDI.valeurs(F.sources, d.col);
      if (v.length < 2) return;
      if (par === d.col) {
        var garde = etat['v.' + d.col] ? etat['v.' + d.col].split(',').map(Number) : v;
        o.push(groupe(d.symbole + unite(d.unite), v.map(function (x) {
          var m = {}, suite = garde.indexOf(x) >= 0 ? garde.filter(function (y) { return y !== x; }) : garde.concat([x]);
          m['v.' + d.col] = suite.length && suite.length < v.length ? suite.join(',') : null;
          return bouton(nb(x), m, garde.indexOf(x) >= 0);
        }).concat([bouton('une seule valeur', { par: null, zy: null }, false, 'Fixer ' + d.col)])));
      } else {
        var c = conditions(F, par)[d.col];
        o.push(groupe(d.symbole + unite(d.unite), v.map(function (x) { var m = {}; m[d.col] = x; return bouton(nb(x), { d: m }, x === c); })
          .concat([bouton('superposer', { par: d.col, zy: null }, false, 'Une courbe par valeur')])));
      }
    });
    if (F.sources.length > 1) {
      var b = F.sources.map(function (s) {
        var vu = confs.indexOf(s.conf) >= 0, suite = vu ? confs.filter(function (c) { return c !== s.conf; }) : confs.concat([s.conf]);
        return bouton(E(nomConf(s.conf)), { conf: suite.length && suite.length < F.sources.length ? suite.join(',') : null }, vu);
      });
      if (F.sources.length === 2 && !F.iso_finesse) b.push(bouton('Écart', { ecart: etat.ecart ? null : '1', conf: null, zy: null }, !!etat.ecart, nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf)));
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
    if (!G) {
      var L = largeur(1500), n = L > 1080 ? 3 : L > 680 ? 2 : 1, w = Math.floor((L - 14 * (n - 1)) / n) - 14, premiere = null;
      var h = F.grandeurs.map(function (x) {
        var sp = specCourbes(F, x, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, compact: true, largeur: w, hauteur: Math.round(w * 0.66) });
        premiere = premiere || sp;
        return '<section class="vignette"><h4><a href="' + E(chaine(avec({ g: x.cle }))) + '">' + E(x.nom) + '</a></h4>' + poser(sp, { F: F }) + '</section>';
      });
      o.push((cond ? '<p class="sous">' + cond + '</p>' : '') + legende(premiere.series) + '<div class="mosaique">' + h.join('') + '</div>');
      o.push('<p class="note">Cliquer sur un titre agrandit la courbe et donne ses valeurs.</p>');
      return o.join('');
    }
    var zx = zoom('zx'), zy = zoom('zy'), W = largeur(1100);
    var spec = specCourbes(F, G, { par: par, ecart: etat.ecart, nominal: F.tirages && etat.nominal, largeur: W, hauteur: Math.round(Math.min(560, W * 0.52)), zx: zx, zy: zy });
    var utiles = spec.series.filter(function (s) { return !s.muette; });
    if (!utiles.some(function (s) { return s.y.some(CFDI.fini); })) {
      o.push('<p class="alerte">Aucune valeur ici : ce point n’est pas calculable (hors domaine, ou sans équilibre).</p>');
    }
    o.push('<p class="sous">' + [cond, E(G.note || '')].filter(Boolean).join(' · ') + '</p>' + legende(spec.series));
    o.push('<div class="boite">' + poser(spec, { F: F, zoom: true }) + '</div>');
    o.push('<p class="note">Glisser sur la courbe pour zoomer' + (zx || zy ? ' · <a href="' + E(chaine(avec({ zx: null, zy: null }))) + '">revenir à la vue entière</a>' : '') +
           (F.tirages && !etat.ecart ? ' · traits fins : un tirage chacun, bande : moyenne ± 2 écarts-types des tirages' : '') + '</p>');
    var nue = utiles.map(function (s) { return { x: s.x, y: s.y, nom: s.nom.replace(/<[^>]*>/g, '') }; });
    o.push(valeurs(F.x.col, F.x.symbole, utiles, nue, F.id + '_' + G.cle));
    if (F.fichiers && F.fichiers[G.cle]) o.push(fichiers(F.fichiers[G.cle]));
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

  function fichiers(liste) {
    return '<details class="valeurs"><summary>Figures du rapport (' + liste.length + ')</summary><ul class="fichiers">' + liste.map(function (f) {
      return '<li><a href="' + E(encodeURI(f)) + '">' + E(f) + '</a></li>';
    }).join('') + '</ul></details>';
  }

  /* ---------------------------------------------------------------- cartes */

  function vueCarte(F) {
    var G = F.grandeurs.filter(function (x) { return x.cle === etat.g; })[0] || F.grandeurs[0];
    var o = [enTete(F, G)], b = [];
    if (F.grandeurs.length > 1) b.push(groupe('Grandeur', F.grandeurs.map(function (x) { return bouton(x.symbole, { g: x.cle, iso: null }, x === G, x.nom); })));
    var deux = F.sources.length === 2, ecart = deux && etat.ecart === '1';
    if (deux) b.push(groupe('Panneau d’écart', [bouton('Afficher', { ecart: ecart ? null : '1' }, ecart, nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf))]));
    b.push('<div class="commande"><label class="nom-commande" for="iso">Iso-ligne à</label><input id="iso" data-hash="iso" type="text" inputmode="decimal" size="7" value="' + E(etat.iso || '') + '"> ' + E(G.unite === '-' ? '' : G.unite) + '</div>');
    o.push('<div class="commandes">' + b.join('') + '</div>');

    var grilles = F.sources.map(function (s) { return CFDI.grille(s, F.x.col, F.y.col, G.col, {}, 'Equilibre'); });
    var z = [];
    grilles.forEach(function (q) { q.z.forEach(function (l) { z = z.concat(l); }); });
    var fin = z.filter(CFDI.fini), change = fin.some(function (v) { return v < 0; }) && fin.some(function (v) { return v > 0; });
    var signe = !!G.signe && change, N = CFDI.niveaux(z, signe), L = largeur(1500), np = F.sources.length + (ecart ? 1 : 0);
    var cols = L > 1250 ? Math.min(np, 3) : L > 720 ? Math.min(np, 2) : 1, w = Math.min(620, Math.floor((L - 14 * (cols - 1)) / cols) - 14);
    var Q = grilles[0], cx = etat.cx === undefined ? Q.x[Math.floor(Q.x.length / 2)] : Number(etat.cx), cy = etat.cy === undefined ? Q.y[Math.floor(Q.y.length / 3)] : Number(etat.cy);
    var isos = (G.isos || []).map(function (i) { return { v: i[0], texte: i[1] }; }), iso = Number(String(etat.iso || '').replace(',', '.'));
    if (etat.iso && isFinite(iso)) isos.unshift({ v: iso, texte: nb(iso) });
    function panneau(q, niv, sg, titre, iso2, lire) {
      var c = CFDI.carte({ largeur: w, hauteur: Math.round(w * 0.78), G: q, niveaux: niv, signe: sg, isos: iso2, curseur: { x: cx, y: cy },
                           x: { titre: F.x.symbole + unite(F.x.unite) }, y: { titre: F.y.symbole + unite(F.y.unite) } });
      graphes.push({ carte: c, q: q, F: F, G: G, titre: titre });
      return '<section class="vignette"><h4>' + E(titre) + '</h4><div class="trace" data-graphe="' + (graphes.length - 1) + '">' + c.svg + '</div><p class="lu">' +
             nb(lire) + (CFDI.fini(lire) && G.unite !== '-' ? ' ' + E(G.unite) : '') + ' <span class="discret">au curseur</span></p></section>';
    }
    if (!fin.length) { o.push('<p class="alerte">Aucune valeur calculable sur cette carte.</p>'); return o.join(''); }
    o.push(CFDI.echelleCouleurs(N, signe, titreAxe(G), Math.min(640, L)));
    o.push('<div class="mosaique cartes-' + cols + '">' + F.sources.map(function (s, i) {
      return panneau(grilles[i], N, signe, nomConf(s.conf), isos, CFDI.bilineaire(grilles[i], cx, cy));
    }).join('') + (ecart ? (function () {
      var e = CFDI.ecartGrilles(grilles[0], grilles[1]), ze = [];
      e.z.forEach(function (l) { ze = ze.concat(l); });
      return panneau(e, CFDI.niveaux(ze, true), true, 'Écart : ' + nomConf(F.sources[1].conf) + ' − ' + nomConf(F.sources[0].conf), [], CFDI.bilineaire(e, cx, cy));
    })() : '') + '</div>');
    o.push('<p class="note">' + [F.manquant ? 'Pointillés : ' + E(F.manquant) : '', F.non_equilibre ? 'croisillons : ' + E(F.non_equilibre) : '',
      isos.length && (G.isos || []).length ? 'trait épais : ' + G.isos.map(function (i) { return E(i[1]); }).join(', ') : '',
      'cliquer sur une carte place le curseur des coupes'].filter(Boolean).join(' · ') + '</p>');

    /* coupes par le curseur */
    function coupe(horizontale) {
      var axe = horizontale ? F.x : F.y, series = F.sources.map(function (s, i) {
        var q = grilles[i], a = horizontale ? q.x : q.y, k = rangConf(s.conf);
        return { x: a, y: a.map(function (v) { return horizontale ? CFDI.bilineaire(q, v, cy) : CFDI.bilineaire(q, cx, v); }), nom: nomConf(s.conf), couleur: CFDI.COULEURS[k % 7], tirets: TRAITS[k % TRAITS.length] };
      });
      var fixe = horizontale ? valeurDim(F.y, cy) : valeurDim(F.x, cx), wl = Math.min(640, Math.floor(L / (L > 720 ? 2 : 1)) - 28);
      return '<section class="vignette"><h4>Coupe à ' + fixe + '</h4>' + poser({ largeur: wl, hauteur: Math.round(wl * 0.6), compact: true,
        x: { titre: axe.symbole + unite(axe.unite) }, y: { titre: G.symbole + unite(G.unite) }, series: series, vlignes: [{ v: horizontale ? cx : cy }],
        hlignes: (G.isos || []).map(function (i) { return { v: i[0], texte: i[1] }; }) }, {}) + '</section>';
    }
    o.push('<h3>Coupes</h3>' + legende(F.sources.map(function (s) { var k = rangConf(s.conf); return { nom: E(nomConf(s.conf)), couleur: CFDI.COULEURS[k % 7], tirets: TRAITS[k % TRAITS.length] }; })) +
           '<div class="mosaique">' + coupe(true) + coupe(false) + '</div>');
    if (F.fichiers && F.fichiers[G.cle]) o.push(fichiers(F.fichiers[G.cle]));
    return o.join('');
  }

  /* ------------------------------------------------------ stabilité, pôles */

  function foyerA(F, conf, col, mach) {
    var s = F.sources.filter(function (x) { return x.conf === conf; })[0] || F.sources[0];
    return CFDI.lire(s.col.mach, s.col[col], mach);
  }
  function marquesFoyer(F, mach) {
    var c = F.sources[0].conf;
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
    var o = [enTete(F), '<div class="commandes">' + curseur('mach', 'Mach', machs, M) + '</div>'];
    o.push('<div class="boite">' + CFDI.silhouette(D.silhouette, marquesConf().concat(marquesFoyer(F, M)), L) + '</div>');
    var vl = (D.configurations || []).map(function (c, i) { return { v: c.xg, texte: 'CDG ' + c.libelle, couleur: CFDI.COULEURS[i % 7] }; });
    var series = [{ nom: 'Foyer en tangage', couleur: '#C0392B', x: s0.col.x_foyer, y: s0.col.mach }, { nom: 'Foyer de route', couleur: '#7D3C98', tirets: '7 4', x: s0.col.x_foyer_route, y: s0.col.mach }];
    var xs = s0.col.x_foyer.concat(s0.col.x_foyer_route, vl.map(function (v) { return v.v; })), e = CFDI.etendue(xs, 0.12);
    o.push(legende(series) + '<div class="boite">' + poser({ largeur: L, hauteur: Math.round(Math.min(480, L * 0.45)), x: { titre: 'Position depuis le nez, x (m), nez à gauche', min: e[0], max: e[1], inverse: true },
      y: { titre: 'Nombre de Mach', min: machs[0], max: machs[machs.length - 1] }, series: series, vlignes: vl, hlignes: [{ v: M, texte: 'M = ' + nb(M) }] }, { muet: true }) + '</div>');
    o.push('<table class="liste"><tr><th>À M = ' + nb(M) + '</th><th>CDG (m)</th><th>Foyer (m)</th><th>Marge statique (cal)</th><th>Foyer de route (m)</th><th>Marge de route (cal)</th></tr>' +
      F.sources.map(function (s) {
        function v(c) { return CFDI.lire(s.col.mach, s.col[c], M); }
        return '<tr><th>' + E(nomConf(s.conf)) + '</th>' + ['x_g', 'x_foyer', 'marge', 'x_foyer_route', 'marge_route'].map(function (c) { return '<td class="nombre' + (c.indexOf('marge') === 0 && v(c) <= 0 ? ' mauvais' : '') + '">' + nb(v(c)) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</table><p class="note">Stable tant que le CDG est devant le foyer, vers le nez : marge positive.</p>');
    return o.join('');
  }

  function vuePoles(F) {
    var alt = CFDI.valeurs(F.sources, 'altitude'), Z = proche(alt, etat.d.altitude, alt[0]), machs = CFDI.valeurs(F.sources, 'mach');
    var o = [enTete(F), '<div class="commandes">' + groupe('Altitude (m)', alt.map(function (a) { return bouton(nb(a), { d: { altitude: a } }, a === Z); })) + '</div>'];
    var L = largeur(1400), n = L > 760 ? Math.min(2, F.sources.length) : 1, w = Math.min(680, Math.floor(L / n) - 28), re = [0], im = [0];
    F.sources.forEach(function (s) { CFDI.lignes(s, {}).forEach(function (i) { ['tangage', 'lacet'].forEach(function (m) { re.push(s.col[m + '_re1'][i], s.col[m + '_re2'][i]); im.push(Math.abs(s.col[m + '_im1'][i])); }); }); });
    var r0 = CFDI.etendue(re, 0.05), i1 = CFDI.etendue(im, 0.06)[1];
    o.push('<div class="legende"><span class="cle">● oscillation d’incidence</span><span class="cle">▲ oscillation de lacet</span><span class="cle">Mach ' + nb(machs[0]) +
      ' <span class="rampe" style="background:linear-gradient(90deg,' + [0.15, 0.4, 0.7, 1].map(CFDI.couleurChamp).join(',') + ')"></span> ' + nb(machs[machs.length - 1]) + '</span></div><div class="mosaique">');
    F.sources.forEach(function (s) {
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
    function lire(q, conf) {
      var t = T[q.table], s = t && t.sources.filter(function (x) { return x.conf === conf || x.conf === '*'; })[0];
      if (!s || !s.col[q.col]) return null;
      var r = t.axes.length === 1 ? CFDI.lire(s.col[t.axes[0]], s.col[q.col], v[t.axes[0]])
        : CFDI.bilineaire(CFDI.grille(s, t.axes[0], t.axes[1], q.col), v[t.axes[0]], v[t.axes[1]]);
      if (q.produit && CFDI.fini(r)) { var f = lire(q.produit, conf); return CFDI.fini(f) ? r * f * q.produit.echelle[conf] : null; }
      return r;
    }
    var confs = (D.configurations || []).map(function (c) { return c.nom; }), marques = marquesConf();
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
            var x = lire(q, c);
            return '<td class="nombre' + (q.positif && CFDI.fini(x) && x <= 0 ? ' mauvais' : '') + '">' + nb(x) + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</table></section>';
    }).join('') + '</div>');
    o.push('<p class="note">« — » : hors du domaine du modèle, sans équilibre, ou donnée absente de vehicule.yaml. ' + E(P.note || '') + '</p>');
    return o.join('');
  }

  /* ---------------------------------------------------------------- rendu */

  function rendreFamille() {
    var F = FAMILLES[etat.f];
    if (!F) return '<p class="alerte">Famille « ' + E(etat.f || '') + ' » inconnue.</p>';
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
      var G = graphes[Number(n.getAttribute('data-graphe'))], svg = n.querySelector('svg'), zone = svg.querySelector('.lecture'), depart = null;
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
          if (dans(p)) changer({ cx: Number(c.ex.inverse(p.x).toPrecision(4)), cy: Number(c.ey.inverse(p.y).toPrecision(4)) });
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
        svg.addEventListener('mousedown', function (ev) { var p = position(ev); if (dedans(p)) { depart = p; ev.preventDefault(); } });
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
        else telecharger(exporter.nom + '.svg', svgAutonome(graphes[0].gr.svg), 'image/svg+xml');
      });
    });
  }

  function rendre() {
    var avant = etat && etat.page + etat.f;
    etat = lireEtat();
    etat.page = etat.page || 'accueil';
    graphes = []; exporter = null;
    var ouverts = Array.prototype.map.call(document.querySelectorAll('#vue details'), function (d) { return d.open; });
    rendreMenu();
    el('infobulle').style.display = 'none';
    el('vue').innerHTML = etat.page === 'famille' ? rendreFamille() : etat.page === 'point' && D.point ? pagePoint() : pageAccueil();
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
    D.familles.forEach(function (f) { f.dims = f.dims || []; FAMILLES[f.id] = f; });
    window.addEventListener('hashchange', rendre);
    var attente = null;
    window.addEventListener('resize', function () { clearTimeout(attente); attente = setTimeout(rendre, 150); });
    rendre();
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
