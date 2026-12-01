"""Ce que coute l'elagage, et ce que coute le tri des coups.

    python tools/pruning.py [--depth 3]

Trois moteurs sur les memes positions : le minimax de l'etape 4, l'alpha-beta
sans tri, et l'alpha-beta avec tri MVV-LVA. Ils doivent tous les trois rendre
**le meme score** -- c'est la verification que l'elagage ne change pas le jeu --
et le nombre de positions examinees doit s'effondrer.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import AlphaBetaEngine, MinimaxEngine
from engine.base import SearchInfo
from gamelog import format_duration

POSITIONS = [
    ("depart", chess.STARTING_FEN),
    ("italienne", "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
    ("piege du glouton", "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"),
    ("fourchette", "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1"),
    ("finale", "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"),
    ("milieu charge", "r2q1rk1/pp2ppbp/2np1np1/2p5/2P1P3/2N1BP2/PP1QN1PP/R3KB1R w KQ - 0 1"),
]


def mesure(moteur, fen):
    board = chess.Board(fen)
    info = SearchInfo()
    start = time.perf_counter()
    moteur.choose_move(board, report=lambda data: info.__dict__.update(data.__dict__))
    return info.nodes, info.score, time.perf_counter() - start


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Effet de l'elagage et du tri des coups.")
    parser.add_argument("--depth", type=int, default=3, help="profondeur de recherche")
    args = parser.parse_args(argv)

    print("Positions examinees pour un coup, a profondeur %d\n" % args.depth)
    print("  %-18s %12s %12s %12s %9s   %s" % (
        "position", "minimax", "élagage", "élagage+tri", "gain", "même score ?"))
    print("  " + "-" * 86)

    totaux = [0, 0, 0]
    accord = True
    for nom, fen in POSITIONS:
        resultats = [
            mesure(MinimaxEngine(seed=1, depth=args.depth), fen),
            mesure(AlphaBetaEngine(seed=1, depth=args.depth, ordering=False), fen),
            mesure(AlphaBetaEngine(seed=1, depth=args.depth, ordering=True), fen),
        ]
        for index, (nodes, _, _) in enumerate(resultats):
            totaux[index] += nodes
        scores = {r[1] for r in resultats}
        identique = len(scores) == 1
        accord = accord and identique
        print("  %-18s %12s %12s %12s %8.1fx   %s" % (
            nom,
            "{:,}".format(resultats[0][0]).replace(",", " "),
            "{:,}".format(resultats[1][0]).replace(",", " "),
            "{:,}".format(resultats[2][0]).replace(",", " "),
            resultats[0][0] / max(1, resultats[2][0]),
            "oui" if identique else "NON %s" % sorted(scores)))

    print("  " + "-" * 86)
    print("  %-18s %12s %12s %12s %8.1fx" % (
        "TOTAL",
        "{:,}".format(totaux[0]).replace(",", " "),
        "{:,}".format(totaux[1]).replace(",", " "),
        "{:,}".format(totaux[2]).replace(",", " "),
        totaux[0] / max(1, totaux[2])))
    print("\n  L'élagage seul divise déjà le travail par %.1f. Le tri des coups le divise"
          % (totaux[0] / max(1, totaux[1])))
    print("  encore par %.1f — et ces trois moteurs jouent exactement le même jeu."
          % (totaux[1] / max(1, totaux[2])))
    return 0 if accord else 1


if __name__ == "__main__":
    sys.exit(main())
