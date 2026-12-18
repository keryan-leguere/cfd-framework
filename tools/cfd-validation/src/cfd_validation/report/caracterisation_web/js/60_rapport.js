/*
 * 60_rapport.js — le rapport imprimable (puis « Enregistrer en PDF »), sans DOM.
 *
 * Page de garde, sommaire, puis une page de transition par section, et chaque vue choisie sur sa
 * page, avec son commentaire et ses épingles. Le navigateur fait le PDF : aucune dépendance, aucun
 * réseau, ce qui est imprimé est exactement ce qu'on a regardé.
 *
 *   CFDI.documentRapport(u, meta, rendre) → HTML
 *     u      : l'état utilisateur (50_notes) — page de garde et éléments
 *     meta   : { titre, date, modele, generateur, isometrie, plans, sections: [{ cle, titre, legende }] }
 *     rendre : function (element, numero) → le HTML de la vue (graphiques compris)
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, E = CFDI.echapper;

  /** Le texte en paragraphes : une ligne vide sépare deux paragraphes, un retour simple reste un retour. */
  CFDI.paragraphes = function (texte) {
    return String(texte || '').trim().split(/\n\s*\n/).filter(function (p) { return p.trim(); }).map(function (p) {
      return '<p>' + E(p.trim()).replace(/\n/g, '<br>') + '</p>';
    }).join('');
  };

  /**
   * Les éléments rangés par section, dans l'ordre `choisi` par l'utilisateur ; une section qui n'y est pas encore se
   * place d'après l'ordre du site (les vues générales à la fin).
   */
  CFDI.groupesRapport = function (elements, sections, choisi) {
    var site = (sections || []).map(function (s) { return s.cle; }), ordre = (choisi || []).slice(), groupes = {}, cles = [];
    site.forEach(function (k, i) {
      if (ordre.indexOf(k) >= 0) return;
      var j = -1;
      for (var p = i - 1; p >= 0 && j < 0; p--) j = ordre.indexOf(site[p]);
      ordre.splice(j + 1, 0, k);
    });
    elements.forEach(function (x) {
      var k = x.section || '';
      if (!groupes[k]) { groupes[k] = []; cles.push(k); }
      groupes[k].push(x);
    });
    cles.sort(function (a, b) {
      var i = ordre.indexOf(a), j = ordre.indexOf(b);
      return (i < 0 ? 1e6 : i) - (j < 0 ? 1e6 : j);
    });
    return cles.map(function (k) {
      var s = (sections || []).filter(function (x) { return x.cle === k; })[0];
      return { cle: k, titre: s ? s.titre : (k || 'Vues générales'), legende: s ? s.legende || '' : '', elements: groupes[k] };
    });
  };

  CFDI.documentRapport = function (u, meta, rendre) {
    var G = u.rapport.garde, o = [], groupes = CFDI.groupesRapport(u.rapport.elements, meta.sections, u.rapport.sections), n = 0;
    var titre = G.titre || meta.titre, sous = G.sous_titre || '';
    // le titre par défaut commence par le genre du document, écrit au-dessus : ne pas le dire deux fois
    var court = titre.replace(/^Carte d['’]identité aérodynamique\s*:\s*/, '');
    o.push('<section class="page garde"><div class="garde-haut"><p class="garde-genre">Carte d’identité aérodynamique</p>' +
           '<h1>' + E(court.charAt(0).toUpperCase() + court.slice(1)) + '</h1>' + (sous ? '<p class="garde-sous">' + E(sous) + '</p>' : '') + '</div>' +
           (meta.isometrie ? '<div class="garde-engin' + (meta.plans ? ' avec-plans' : '') + '"><img alt="Vue isométrique de la maquette" src="' + E(meta.isometrie) + '"></div>' : '') +
           (meta.plans ? '<div class="garde-plans"><img alt="Mise en plan cotée de la maquette : profil, face, dessus" src="' + E(meta.plans) + '"></div>' : '') +
           '<table class="garde-infos">' + [['Auteur', G.auteur], ['Référence', G.reference], ['Date', G.date || meta.date],
             ['Modèle', meta.modele]].filter(function (l) { return l[1]; }).map(function (l) {
             return '<tr><th>' + E(l[0]) + '</th><td>' + E(l[1]) + '</td></tr>';
           }).join('') + '</table>' +
           (G.resume ? '<div class="garde-resume"><h2>Résumé</h2>' + CFDI.paragraphes(G.resume) + '</div>' : '') +
           '<p class="garde-pied">' + E(meta.generateur || '') + '</p></section>');
    o.push('<section class="page sommaire"><h2>Sommaire</h2><ol class="sommaire">' + groupes.map(function (gr, i) {
      /* des ancres : l'impression du navigateur en fait des liens internes du PDF (à l'écran, l'aperçu ne réagit pas au clic) */
      return '<li><a class="sommaire-section" href="#rapport-' + (i + 1) + '">' + (i + 1) + '. ' + E(gr.titre) + '</a><ol>' + gr.elements.map(function (x, j) {
        return '<li><a href="#rapport-' + (i + 1) + '-' + (j + 1) + '">' + (i + 1) + '.' + (j + 1) + ' ' + E(x.titre) + '</a></li>';
      }).join('') + '</ol></li>';
    }).join('') + '</ol></section>');
    groupes.forEach(function (gr, i) {
      o.push('<section class="page transition" id="rapport-' + (i + 1) + '"><p class="transition-numero">' + (i + 1) + '</p><h2>' + E(gr.titre) + '</h2>' +
             (gr.legende ? '<p class="transition-legende">' + E(gr.legende) + '</p>' : '') +
             '<ul>' + gr.elements.map(function (x) { return '<li>' + E(x.titre) + '</li>'; }).join('') + '</ul></section>');
      gr.elements.forEach(function (x, j) {
        n += 1;
        o.push('<section class="page element" id="rapport-' + (i + 1) + '-' + (j + 1) + '"><p class="element-numero">' + (i + 1) + '.' + (j + 1) + ' · ' + E(gr.titre) + '</p>' +
               rendre(x, n) + '</section>');
      });
    });
    return o.join('');
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
