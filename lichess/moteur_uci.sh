#!/usr/bin/env bash
# Lance le moteur UCI du projet. C'est ce fichier que lichess-bot (ou n'importe
# quel logiciel d'echecs) execute.
#
# Le Python utilise : $CHESS_PYTHON s'il est defini, sinon celui de
# l'environnement conda « chess », sinon le python3 du systeme.
cd "$(dirname "$0")/.." || exit 1
if [ -n "$CHESS_PYTHON" ]; then
    PY="$CHESS_PYTHON"
elif [ -x "$HOME/miniconda3/envs/chess/bin/python" ]; then
    PY="$HOME/miniconda3/envs/chess/bin/python"
else
    PY="python3"
fi
exec "$PY" uci.py "$@"
