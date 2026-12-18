/*
 * 55_orthographe.js — proposer des corrections dans les textes de l'utilisateur ; sans DOM, sans réseau, sans dictionnaire.
 *
 * Le site est un fichier ouvert sur un poste isolé : il n'a pas de correcteur complet. Trois aides se complètent :
 *   - le correcteur du navigateur souligne les fautes pendant la frappe (zones marquées `spellcheck`, `lang=fr`) ;
 *   - ce module propose ce qui est sûr : accents oubliés, fautes courantes (domaine compris), mots doublés, typographie ;
 *   - le rapport Word est déclaré en français : le correcteur de Word relit le reste, accords compris.
 * Rien n'est corrigé en silence : chaque proposition se voit, s'accepte ou se refuse. Un mot qui existe sans son
 * accent (« a », « ou », « élevé ») n'est jamais touché hors d'une tournure sans ambiguïté.
 *
 *   CFDI.corrections(texte, refus) → [{ i, avant, apres, motif }], dans l'ordre du texte, sans recouvrement
 */
(function (g) {
  'use strict';
  var CFDI = g.CFDI, INSECABLE = '\u00a0', MOTS = {};

  ('acceleration>accélération, accelerations>accélérations, accelerer>accélérer, acceuil>accueil, addresse>adresse, aeraulique>aéraulique, aerien>aérien, ' +
    'aerienne>aérienne, aerodynamique>aérodynamique, aerodynamiques>aérodynamiques, aéronotique>aéronautique, aeronautique>aéronautique, ' +
    'aerospatial>aérospatial, altitide>altitude, amortissment>amortissement, amortisement>amortissement, apogee>apogée, apparament>apparemment, ' +
    'apparait>apparaît, appercu>aperçu, apres>après, asymetrie>asymétrie, asymetrique>asymétrique, aujourdhui>aujourd\'hui, aupres>auprès, bientot>bientôt, ' +
    'bracage>braquage, calible>calibre, caractere>caractère, caracteres>caractères, caracteristique>caractéristique, caracteristiques>caractéristiques, ' +
    'coefficent>coefficient, coefficents>coefficients, coefficiant>coefficient, coeficient>coefficient, coeficients>coefficients, coherence>cohérence, ' +
    'coherent>cohérent, coherente>cohérente, completement>complètement, connait>connaît, connection>connexion, connections>connexions, controle>contrôle, ' +
    'controles>contrôles, critere>critère, criteres>critères, cependent>cependant, decollage>décollage, decrit>décrit, defaut>défaut, defauts>défauts, ' +
    'definition>définition, definitions>définitions, definir>définir, deja>déjà, demontre>démontre, demontrer>démontrer, depart>départ, ' +
    'dependance>dépendance, dependances>dépendances, depend>dépend, deplacement>déplacement, deplacements>déplacements, derapage>dérapage, derivee>dérivée, ' +
    'derivees>dérivées, determiner>déterminer, developpement>développement, developement>développement, dévelopement>développement, difference>différence, ' +
    'differences>différences, different>différent, differente>différente, differentes>différentes, differents>différents, donnee>donnée, donnees>données, ' +
    'duree>durée, durees>durées, ecart>écart, ecarts>écarts, echelle>échelle, echelles>échelles, ecoulement>écoulement, ecoulements>écoulements, egal>égal, ' +
    'egale>égale, egalement>également, element>élément, elements>éléments, energie>énergie, entree>entrée, entrees>entrées, environement>environnement, ' +
    'equation>équation, equations>équations, equilbre>équilibre, equilibrage>équilibrage, equilibre>équilibre, equilibres>équilibres, etape>étape, ' +
    'etapes>étapes, etat>état, etats>états, etendue>étendue, etre>être, etude>étude, etudes>études, evaluation>évaluation, evaluer>évaluer, eviter>éviter, ' +
    'evolution>évolution, evolutions>évolutions, example>exemple, examples>exemples, experimental>expérimental, experimentale>expérimentale, ' +
    'exterieur>extérieur, finese>finesse, francais>français, frequence>fréquence, frequences>fréquences, fusee>fusée, fusees>fusées, general>général, ' +
    'generale>générale, generalement>généralement, generaux>généraux, geometrie>géométrie, geometrique>géométrique, gravite>gravité, helice>hélice, ' +
    'hypothese>hypothèse, hypotheses>hypothèses, incidance>incidence, incidances>incidences, inferieur>inférieur, inferieure>inférieure, ' +
    'instabilite>instabilité, interessant>intéressant, interressant>intéressant, interet>intérêt, interieur>intérieur, language>langage, lineaire>linéaire, ' +
    'lineaires>linéaires, linearite>linéarité, maitrise>maîtrise, malgres>malgré, maintenent>maintenant, manoeuvrabilite>manœuvrabilité, ' +
    'manoeuvrabilité>manœuvrabilité, manoeuvre>manœuvre, manoeuvres>manœuvres, materiel>matériel, meme>même, memes>mêmes, methode>méthode, ' +
    'methodes>méthodes, modele>modèle, modeles>modèles, modelisation>modélisation, momenent>moment, necessaire>nécessaire, necessaires>nécessaires, ' +
    'negatif>négatif, negatifs>négatifs, negative>négative, negatives>négatives, notament>notamment, numerique>numérique, numeriques>numériques, ' +
    'occurence>occurrence, occurences>occurrences, organsiation>organisation, parallele>parallèle, parralele>parallèle, parametre>paramètre, ' +
    'parametres>paramètres, parmis>parmi, periode>période, plutot>plutôt, portence>portance, poussee>poussée, precis>précis, precise>précise, ' +
    'precision>précision, precisions>précisions, presente>présente, prevision>prévision, probleme>problème, problemes>problèmes, propriete>propriété, ' +
    'proprietes>propriétés, qualite>qualité, quantite>quantité, realise>réalise, realiser>réaliser, reduction>réduction, reduit>réduit, reel>réel, ' +
    'reelle>réelle, reference>référence, references>références, reflection>réflexion, regime>régime, regimes>régimes, region>région, regulier>régulier, ' +
    'repere>repère, reperes>repères, reponse>réponse, reponses>réponses, reserve>réserve, resistance>résistance, resultat>résultat, resultats>résultats, ' +
    'roulit>roulis, role>rôle, roles>rôles, securite>sécurité, sensibilite>sensibilité, serie>série, series>séries, simetrie>symétrie, stabilite>stabilité, ' +
    'subsonic>subsonique, superieur>supérieur, superieure>supérieure, supersonic>supersonique, symetrie>symétrie, symetries>symétries, ' +
    'symetrique>symétrique, symetriques>symétriques, symmetrie>symétrie, symmétrie>symétrie, symmétrique>symétrique, systeme>système, systemes>systèmes, ' +
    'tanguage>tangage, temperature>température, temperatures>températures, theorie>théorie, theorique>théorique, theoriques>théoriques, ' +
    'tolerance>tolérance, trainee>traînée, trainees>traînées, trajectoir>trajectoire, transonic>transsonique, tres>très, validite>validité, ' +
    'variabilite>variabilité, vehicule>véhicule, vehicules>véhicules, verification>vérification, verifications>vérifications, verifie>vérifie, ' +
    'verifier>vérifier, voila>voilà ').split(', ').forEach(function (p) {
    var c = p.trim().split('>');
    MOTS[c[0]] = c[1];
  });

  var LETTRE = 'A-Za-zÀ-ÖØ-öø-ÿŒœ';
  /* [expression, remplacement, motif] ; le premier groupe capturé, s'il y en a un, reste en place */
  var REGLES = [
    [new RegExp('(^|[^' + LETTRE + "'’])(rapport|égale?s?|quant|supérieure?s?|inférieure?s?|due?s?) a(?= )", 'g'), '$1$2 à', 'accent'],
    [/(^|[ (])([Gg])r[aâ]ce a(?= )/g, '$1$2râce à', 'accent'], [/c['’]est[ -]a[ -]dire/g, "c'est-à-dire", 'accent'], [/jusqu(['’])a(?= )/g, 'jusqu$1à', 'accent'], [/(^|[ (])a (partir|cause|travers) /g, '$1à $2 ', 'accent'],
    [/(^|[ (])si (ils?)(?= )/g, "$1s'$2", 'élision'],
    [new RegExp('(^|[^' + LETTRE + '])([' + LETTRE + ']{2,}) \\2(?![' + LETTRE + '-])', 'g'), '$1$2', 'mot doublé'],
    [/([^ \n]) {2,}(?=[^ \n])/g, '$1 ', 'espaces'], [/([^ \n]) +(?=[,.](?:\s|$))/g, '$1', 'espace avant « , » ou « . »'],
    [new RegExp(',(?=[' + LETTRE + '])', 'g'), ', ', 'espace après la virgule'], [/\.{3}/g, '…', 'points de suspension'],
    [/([^\s;:!?])( ?)([;:!?])(?=\s|$)/g, '$1' + INSECABLE + '$3', 'espace insécable']
  ];
  var DOUBLES = { nous: 1, vous: 1 };

  CFDI.cleCorrection = function (c) { return c.avant + '→' + c.apres; };

  CFDI.corrections = function (texte, refus) {
    var t = String(texte || ''), o = [], m;
    function noter(i, avant, apres, motif) {
      if (avant === apres) return;
      var c = { i: i, avant: avant, apres: apres, motif: motif };
      if ((refus || []).indexOf(CFDI.cleCorrection(c)) >= 0) return;
      if (o.some(function (x) { return i < x.i + x.avant.length && x.i < i + avant.length; })) return;
      o.push(c);
    }
    var mots = new RegExp('[' + LETTRE + ']+', 'g');
    while ((m = mots.exec(t))) {
      var bas = m[0].toLowerCase(), juste = Object.prototype.hasOwnProperty.call(MOTS, bas) ? MOTS[bas] : null;
      /* un sigle (tout en capitales), un nom de fichier ou une adresse (collés à / . _ @) ne sont pas des mots */
      if (!juste || (m[0].length > 1 && m[0] === m[0].toUpperCase()) || /[\/_@\\]/.test(t.charAt(m.index - 1) + t.charAt(m.index + m[0].length)) ||
          /^\.[A-Za-z0-9]/.test(t.slice(m.index + m[0].length))) continue;
      if (m[0].charAt(0) !== bas.charAt(0)) juste = juste.charAt(0).toUpperCase() + juste.slice(1);
      noter(m.index, m[0], juste, 'orthographe');
    }
    REGLES.forEach(function (r) {
      r[0].lastIndex = 0;
      while ((m = r[0].exec(t))) {
        if (r[2] === 'mot doublé' && DOUBLES[m[2].toLowerCase()]) continue;
        /* pas `m[0].replace` : ce qui suit le motif (une lecture en avant) n'est pas dans m[0] */
        var apres = r[1].replace(/\$(\d)/g, function (_, k) { return m[k] || ''; });
        noter(m.index, m[0], apres, r[2]);
      }
    });
    return o.sort(function (a, b) { return a.i - b.i; });
  };

  /** Le texte, une correction appliquée (elle vaut pour ce texte-là : la position compte). */
  CFDI.corriger = function (texte, c) {
    return texte.substr(c.i, c.avant.length) === c.avant ? texte.slice(0, c.i) + c.apres + texte.slice(c.i + c.avant.length) : texte;
  };

  /** Toutes les corrections proposées, jusqu'à ce qu'il n'y en ait plus. */
  CFDI.toutCorriger = function (texte, refus) {
    for (var k = 0; k < 5; k++) {
      var l = CFDI.corrections(texte, refus);
      if (!l.length) break;
      l.reverse().forEach(function (c) { texte = CFDI.corriger(texte, c); });
    }
    return texte;
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
