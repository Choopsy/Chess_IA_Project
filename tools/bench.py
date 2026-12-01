"""Banc d'essai : ce que coute un coup, pour chaque moteur.

    python tools/bench.py                    # tous les moteurs
    python tools/bench.py minimax2 minimax3  # seulement ceux-la

Quatre positions representatives, un coup demande a chaque moteur, et on
compte : positions examinees, temps, vitesse. C'est la mesure a relancer a
chaque episode -- elle raconte l'autre moitie de l'histoire, celle du cout.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES, disponibles
from engine.base import SearchInfo
from gamelog import format_duration

POSITIONS = [
    ("depart", chess.STARTING_FEN),
    ("milieu de partie", "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
    ("piege du glouton", "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"),
    ("finale", "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"),
]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Temps et positions examinees par coup.")
    parser.add_argument("engines", nargs="*", metavar="MOTEUR",
                        help="moteurs a mesurer parmi %s (tous par defaut)" % ", ".join(ENGINES))
    parser.add_argument("--resume", action="store_true",
                        help="n'afficher que la moyenne par moteur")
    args = parser.parse_args(argv)
    args.engines = args.engines or disponibles()
    inconnus = [cle for cle in args.engines if cle not in ENGINES]
    if inconnus:
        parser.error("moteur inconnu : %s" % ", ".join(inconnus))

    print("Banc d'essai : un coup demande sur quatre positions\n")
    if not args.resume:
        print("  %-18s %-18s %-7s %10s %10s %12s" % (
            "position", "moteur", "coup", "positions", "temps", "positions/s"))
        print("  " + "-" * 80)

    totaux = {}
    for titre, fen in POSITIONS:
        for cle in args.engines:
            board = chess.Board(fen)
            moteur = ENGINES[cle](seed=1)
            info = SearchInfo()
            start = time.perf_counter()
            move = moteur.choose_move(board, report=lambda data: info.__dict__.update(data.__dict__))
            seconds = time.perf_counter() - start
            vitesse = info.nodes / seconds if seconds > 0 else 0
            if not args.resume:
                print("  %-18s %-18s %-7s %10s %10s %12s" % (
                    titre, moteur.name, board.san(move),
                    "{:,}".format(info.nodes).replace(",", " "),
                    format_duration(seconds),
                    "{:,}".format(int(vitesse)).replace(",", " ")))
            entry = totaux.setdefault(moteur.name, [0, 0.0])
            entry[0] += info.nodes
            entry[1] += seconds
        if not args.resume:
            print()

    print("  Moyenne par coup")
    for nom, (nodes, seconds) in totaux.items():
        n = len(POSITIONS)
        print("    %-18s %10s positions   %10s   %s positions/s" % (
            nom, "{:,}".format(nodes // n).replace(",", " "),
            format_duration(seconds / n),
            "{:,}".format(int(nodes / seconds)).replace(",", " ") if seconds else "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
