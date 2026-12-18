/*
 * 80_description.js — décrire une vue en données, pour la redessiner ailleurs ; sans DOM.
 *
 * `carac/rendu.py` trace ces descriptions avec cfd-plot : mêmes courbes, même cadrage, mêmes couleurs.
 * Un bloc = { genre: 'courbes' | 'carte' | 'mosaique' | 'silhouette' | 'tableau' | 'texte', … }.
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI;

  /** Un graphique de courbes : sa spec, et les étendues que le site lui a données. */
  CFDI.blocCourbes = function (spec, gr, titre) {
    return {
      genre: 'courbes', titre: titre || '', dx: gr.dx, dy: gr.dy,
      x: { titre: spec.x.titre || '', inverse: !!spec.x.inverse }, y: { titre: (spec.y && spec.y.titre) || '' },
      series: (spec.series || []).map(function (s) {
        return { nom: s.nom || '', couleur: s.couleur, tirets: s.tirets || '', largeur: s.largeur || 2, opacite: s.opacite || 1, muette: !!s.muette, x: s.x, y: s.y };
      }),
      bandes: spec.bandes || [], zones: spec.zones || [], hlignes: spec.hlignes || [], vlignes: spec.vlignes || [], obliques: spec.obliques || [],
      points: (spec.points || []).map(function (p) { return { x: p.x, y: p.y, couleur: p.couleur, forme: p.forme || '' }; }),
      epingles: spec.epingles || []
    };
  };

  /** Une carte : sa grille, ses niveaux, et la couleur de chaque bande. */
  CFDI.blocCarte = function (spec, titre) {
    var N = spec.niveaux;
    return {
      genre: 'carte', titre: titre || '', x: { titre: spec.x.titre }, y: { titre: spec.y.titre }, barre: spec.barre || '',
      grille: { x: spec.G.x, y: spec.G.y, z: spec.G.z, etat: spec.G.etat }, niveaux: N,
      couleurs: N.slice(1).map(function (_, k) { return CFDI.couleurBandePalette(spec.palette, N, k, spec.signe); }),
      deborde: spec.deborde || [false, false], points_vol: spec.points || [],
      isos: spec.isos || [], epingles: spec.epingles || [],
      champs: (spec.champs || []).map(function (c) { return { grille: { x: c.G.x, y: c.G.y, z: c.G.z }, niveaux: c.niveaux, textes: c.textes || [] }; })
    };
  };

  /** L'engin : ses repères seuls ; l'image est jointe une fois pour tout le document. */
  CFDI.blocSilhouette = function (S, marques) {
    var xs = marques.map(function (m) { return m.x; }).filter(CFDI.fini);
    var b = S ? { x0: S.x0, x1: S.x1, z0: S.z0, z1: S.z1 } : { x0: Math.min.apply(null, xs) - 0.2, x1: Math.max.apply(null, xs) + 0.2, z0: 0, z1: 0 };
    return Object.assign({ genre: 'silhouette', marques: marques.filter(function (m) { return CFDI.fini(m.x); }) }, b);
  };

  /** Les valeurs d'une carte en tableau : une ligne par ordonnée, une colonne par abscisse. */
  CFDI.texteCarte = function (G, nomX, nomY, sep) {
    function v(x) { return CFDI.fini(x) ? String(x) : ''; }
    return [[nomY + ' \\ ' + nomX].concat(G.x.map(v)).join(sep)].concat(G.y.map(function (y, j) {
      return [v(y)].concat(G.z[j].map(v)).join(sep);
    })).join('\n') + '\n';
  };

  /**
   * Une image de toute la vue : titre, conditions, légende et graphiques, en un seul SVG.
   * v = { titre, sous, legende: [{ nom, couleur, tirets }], dessins: [{ svg, titre }], pied: [lignes], largeur }
   */
  CFDI.planche = function (v) {
    var L = v.largeur || 1100, y = 14, o = [], marge = 14;
    function nu(h) { return String(h || '').replace(/<[^>]*>/g, ''); }
    function texte(x, yy, h, taille, gras, couleur, ancre) {
      o.push('<text x="' + x + '" y="' + yy + '" font-size="' + taille + '"' + (gras ? ' font-weight="600"' : '') + ' fill="' + couleur + '" text-anchor="' + (ancre || 'start') + '">' + CFDI.libelleSvg(h) + '</text>');
    }
    if (v.titre) { y += 14; texte(marge, y, v.titre, 18, true, '#1d2330'); y += 8; }
    if (v.sous) { y += 14; texte(marge, y, v.sous, 13, false, '#5d6679'); y += 6; }
    var cles = (v.legende || []).filter(function (s) { return s.nom; }), x = marge;
    if (cles.length) {
      y += 16;
      cles.forEach(function (s) {
        var w = 40 + 7.2 * nu(s.nom).length;
        if (x + w > L - marge && x > marge) { x = marge; y += 18; }
        o.push('<line x1="' + x + '" y1="' + (y - 4) + '" x2="' + (x + 26) + '" y2="' + (y - 4) + '" stroke="' + CFDI.echapper(s.couleur) + '" stroke-width="2.4" stroke-dasharray="' + CFDI.echapper(s.tirets || '') + '"/>');
        texte(x + 31, y, s.nom, 13, false, '#1d2330');
        x += w + 12;
      });
      y += 4;
    }
    y += 6;
    var rang = [], haut = 0, large = L;
    x = marge;
    function cote(svg, nom) { return Number((new RegExp('<svg[^>]* ' + nom + '="([0-9.]+)"').exec(svg) || [0, 0])[1]); }
    (v.dessins || []).forEach(function (d) {
      var w = cote(d.svg, 'width'), h = cote(d.svg, 'height'), t = d.titre ? 20 : 0;
      if (x > marge && x + w > L - marge) { x = marge; y += haut + 10; haut = 0; }
      if (t) texte(x + 6, y + 14, d.titre, 14, true, '#1d2330');
      o.push(d.svg.replace('<svg ', '<svg x="' + x + '" y="' + (y + t) + '" ').replace(/<rect class="cible"[^>]*>/, ''));
      haut = Math.max(haut, h + t);
      large = Math.max(large, x + w + marge);
      x += w + 12;
      rang.push(d);
    });
    /* le pied, replié à la largeur de l'image */
    y += haut + 4; haut = 0;
    (v.pied || []).forEach(function (t) {
      var ligne = '', place = Math.floor((L - 2 * marge) / 5.6);
      t.split(' ').forEach(function (mot) {
        if (ligne && (ligne + ' ' + mot).length > place) { y += 14; texte(marge, y, CFDI.echapper(ligne), 11, false, '#5d6679'); ligne = mot; } else ligne += (ligne ? ' ' : '') + mot;
      });
      y += 14; texte(marge, y, CFDI.echapper(ligne), 11, false, '#5d6679');
    });
    var H = Math.ceil(y + haut + 10);
    large = Math.ceil(large);
    return '<svg xmlns="http://www.w3.org/2000/svg" width="' + large + '" height="' + H + '" viewBox="0 0 ' + large + ' ' + H + '">' + o.join('') + '</svg>';
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
