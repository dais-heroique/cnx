#!/bin/sh
# Installation de CNX (macOS / Linux). Aucune clé API nécessaire.
cd "$(dirname "$0")"
PY=$(command -v python3.12 || command -v python3)
[ -z "$PY" ] && { echo "Python 3.10+ introuvable"; exit 1; }
exec "$PY" scripts/installer.py "$@"
