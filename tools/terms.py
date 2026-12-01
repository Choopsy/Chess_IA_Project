"""Ce que coute chaque terme d'evaluation.

    python tools/terms.py                # la mesure complete
    python tools/terms.py --rapide       # une verification en quelques secondes

L'evaluation est appelee a chaque feuille, des dizaines de milliers de fois par
coup. Chaque terme ajoute la ralentit, donc reduit la profondeur atteignable a
temps egal. La question n'est jamais « est-ce que ce terme rend l'evaluation
plus juste », elle est « est-ce qu'il la rend assez plus juste pour meriter la
profondeur qu'il coute ».

Cet outil mesure la moitie « cout » de la question. La moitie « gain » se mesure
dans l'arene, en faisant s'affronter les configurations.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import AlphaBetaEngine, PositionalEngine
from engine.base import SearchInfo
from engine.evaluation import EvalConfig, material, positional
from gamelog import format_duration

POSITIONS = [
    ("depart", chess.STARTING_FEN),
    ("italienne", "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
    ("milieu charge", "r2q1rk1/pp2ppbp/2np1np1/2p5/2P1P3/2N1BP2/PP1QN1PP/R3KB1R w KQ - 0 1"),
    ("finale", "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"),
]

#: Cumulatif : chaque ligne ajoute un terme a la precedente, pour lire le cout
#: marginal de chacun.
CONFIGS = [
    ("matériel seul", None),
    ("+ tables de position", EvalConfig(tables=True, pions=False, roi=False, mobilite=False)),
    ("+ structure de pions", EvalConfig(tables=True, pions=True, roi=False, mobilite=False)),
    ("+ sécurité du roi", EvalConfig(tables=True, pions=True, roi=True, mobilite=False)),
    ("+ mobilité", EvalConfig(tables=True, pions=True, roi=True, mobilite=True)),
]


def cout_evaluation(config, boards, tours: int) -> float:
    """Microsecondes par appel d'evaluation."""
    debut = time.perf_counter()
    for _ in range(tours):
        for board in boards:
            if config is None:
                material(board)
            else:
                material(board) + positional(board, config)
    ecoule = time.perf_counter() - debut
    return 1e6 * ecoule / (tours * len(boards))


def cout_recherche(config, fens, profondeur):
    """(positions examinees, secondes) pour un coup, en moyenne."""
    noeuds = 0
    debut = time.perf_counter()
    for fen in fens:
        moteur = (AlphaBetaEngine(seed=1, depth=profondeur) if config is None
                  else PositionalEngine(seed=1, depth=profondeur, config=config))
        info = SearchInfo()
        moteur.choose_move(chess.Board(fen),
                           report=lambda data: info.__dict__.update(data.__dict__))
        noeuds += info.nodes
    ecoule = time.perf_counter() - debut
    return noeuds / len(fens), ecoule / len(fens)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Cout de chaque terme d'evaluation.")
    parser.add_argument("--profondeur", type=int, default=3, help="profondeur de recherche")
    parser.add_argument("--rapide", action="store_true",
                        help="version allegee, pour verifier que l'outil tourne")
    args = parser.parse_args(argv)

    positions = POSITIONS[:2] if args.rapide else POSITIONS
    profondeur = 2 if args.rapide else args.profondeur
    tours = 200 if args.rapide else 2000
    boards = [chess.Board(fen) for _, fen in positions]
    fens = [fen for _, fen in positions]

    print("Cout de chaque terme, a profondeur %d\n" % profondeur)
    print("  %-24s %14s %14s %12s %12s" % (
        "configuration", "µs / éval", "positions/coup", "temps/coup", "ralenti"))
    print("  " + "-" * 80)

    reference = None
    for nom, config in CONFIGS:
        micro = cout_evaluation(config, boards, tours)
        noeuds, secondes = cout_recherche(config, fens, profondeur)
        if reference is None:
            reference = secondes
        print("  %-24s %14.2f %14s %12s %11.1fx" % (
            nom, micro, "{:,}".format(int(noeuds)).replace(",", " "),
            format_duration(secondes), secondes / reference))

    print("\n  Le coût se lit ici ; le gain se mesure dans l'arène :")
    print("    python tools/arena.py pos3 ab3 -n 100")
    return 0


if __name__ == "__main__":
    sys.exit(main())
