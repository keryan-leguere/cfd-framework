#!/usr/bin/env bash
# Chaîne complète : lot de trajectoires → domaine de vol → parties 1 et 2.
#   bash RUN_E2E.sh             (TRAJECTOIRES/*.csv ; lot de démonstration s'il est vide)
#   bash RUN_E2E.sh --exemple   (réécrit le lot de démonstration)
# Python : $PYTHON, sinon python3. cfd-doe, cfd-trajcast, cfd-plot et openpyxl y sont installés.
set -euo pipefail
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" executer_e2e.py "$@"
