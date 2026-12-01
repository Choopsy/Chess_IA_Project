#!/usr/bin/env bash
# Prepare lichess-bot, une seule fois, dans WSL :
#
#     bash lichess/installer_lichess_bot.sh
#
# lichess-bot demande Python 3.11 ou plus recent ; l'environnement « chess » du
# projet est en 3.10. On lui cree donc son propre environnement, « lichess »,
# avec conda si tu l'as, sinon avec le python3 du systeme s'il est assez recent.
# Le moteur, lui, continue de tourner avec l'environnement « chess ».
set -e
BOT="$(cd "$(dirname "$0")/../.." && pwd)/lichess-bot"
[ -f "$BOT/lichess-bot.py" ] || { echo "lichess-bot introuvable dans $BOT"; exit 1; }

if [ -x "$HOME/miniconda3/bin/conda" ]; then
    if [ ! -x "$HOME/miniconda3/envs/lichess/bin/python" ]; then
        "$HOME/miniconda3/bin/conda" create -y -n lichess python=3.12
    fi
    PY="$HOME/miniconda3/envs/lichess/bin/python"
else
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
        echo "Il faut Python 3.11+ (ou miniconda) pour lichess-bot."; exit 1; }
    python3 -m venv "$HOME/.venvs/lichess-bot"
    PY="$HOME/.venvs/lichess-bot/bin/python"
fi
"$PY" -m pip install -r "$BOT/requirements.txt"
echo
echo "lichess-bot est pret. Il reste a coller ton jeton dans $BOT/config.yml"
echo "(ligne token:), puis : bash lichess/lancer_bot.sh -u   (passage en BOT, definitif)"
