#!/usr/bin/env bash
# Lance les six tests de validation du modèle, puis écrit le récapitulatif.
# Aucun script n'a d'option pour fausser un test. Une option inconnue fait
# sortir le test en 1 (ERREUR), jamais en 2 (NON CONFORME) : une erreur d'appel
# ne peut pas passer pour un verdict.
#
#   bash RUN_VALIDATION.sh                  # tous les tests
#   bash RUN_VALIDATION.sh --sans-figures   # options transmises à chaque test
#
# Le module f2py doit être construit avant ; ce script ne le construit pas :
#   cd ../PYTHON && bash construire.sh
# (ou, depuis MODELE_AERO/ : cmake --build build -t validation_production)
#
# Chaque test est lancé **dans son répertoire**, comme à la main (cd <TEST>) :
#   <TEST>/SORTIE/RUN_VALIDATION/      ses pièces (resume.json, journal, CSV, figures)
#   <TEST>/SORTIE/RUN_VALIDATION.txt   sa sortie terminal
# Le récapitulatif reste ici : SORTIE/RECAP.txt (une ligne par test, conforme ou
# non, et le pourcentage). Un chemin relatif passé en option l'est donc au
# répertoire de chaque test : préférer un chemin absolu (--dossier "$PWD/…").
# Code de retour : 0 si tous les tests sont conformes, 1 sinon.
#
# L'interpréteur se choisit par CFD_VALIDATION_PYTHON (défaut python3).
set -uo pipefail

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${CFD_VALIDATION_PYTHON:-python3}"
SORTIE="$ICI/SORTIE"
PIECES="SORTIE/RUN_VALIDATION"   # relatif au répertoire du test

# Un test par ligne : répertoire | script | options propres au test.
# Contrat d'un script de test : il accepte --sortie DIR, y écrit resume.json, et
# rend 0 (conforme), 2 (non conforme) ou autre chose (il a échoué).
# --combinaisons : les COMBINAISONS de ModeleAero (PYTHON/modele_aero.py) ;
# « --combinaisons 3 » discrétise chaque entrée de ModeleAero.BORNES en 3 valeurs.
TESTS=(
    "01_LECTURE_TABLES|01_lecture_tables.py|--combinaisons"
    "02_BORNES_TABLES|02_bornes_tables.py|--combinaisons"
    "03_INTERPOLATION_TABLES|03_interpolation_tables.py|--combinaisons --jobs 4"
    "04_FORMULES|04_formules.py|"
    "05_INTEGRATION|05_integration.py|"
    "06_DISPERSION|06_dispersion.py|--jobs 4"
)

rm -rf "$SORTIE"
mkdir -p "$SORTIE"
bilans=()
for t in "${TESTS[@]}"; do
    IFS='|' read -r rep script options <<< "$t"
    printf '== %-24s ' "$rep"
    debut=$SECONDS
    mkdir -p "$ICI/$rep/SORTIE"
    # shellcheck disable=SC2086  # options : plusieurs mots voulus
    (cd "$ICI/$rep" && "$PY" "$script" $options --sortie "$PIECES" "$@") > "$ICI/$rep/$PIECES.txt" 2>&1
    code=$?
    case $code in
        0) etat="conforme" ;;
        2) etat="NON CONFORME" ;;
        *) etat="ERREUR (code $code)" ;;
    esac
    echo "$etat ($((SECONDS - debut)) s) — $rep/$PIECES.txt"
    bilans+=("$rep:$code:$ICI/$rep/$PIECES")
done

echo
"$PY" "$ICI/recapituler.py" "$SORTIE" "${bilans[@]}"
