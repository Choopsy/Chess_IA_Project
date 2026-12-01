#!/usr/bin/env bash
# Lance le bot Lichess (dans WSL) :
#
#     bash lichess/lancer_bot.sh        # le bot accepte les defis ; Ctrl+C pour l'arreter
#     bash lichess/lancer_bot.sh -u     # passe le compte en BOT : definitif, une seule fois
BOT="$(cd "$(dirname "$0")/../.." && pwd)/lichess-bot"
if [ -x "$HOME/miniconda3/envs/lichess/bin/python" ]; then
    PY="$HOME/miniconda3/envs/lichess/bin/python"
else
    PY="$HOME/.venvs/lichess-bot/bin/python"
fi
cd "$BOT" || exit 1
if grep -q 'COLLE_TON_JETON_ICI' config.yml && [ -z "$LICHESS_BOT_TOKEN" ]; then
    echo "Le jeton n'est pas encore dans $BOT/config.yml (ligne token:)."
    exit 1
fi
exec "$PY" lichess-bot.py "$@"
