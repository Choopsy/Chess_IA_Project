"""L'approfondissement iteratif, mesure : ce que coute de recommencer.

    python tools/iteratif.py

Deux tableaux.

1. Pour chaque position, le cout **cumule** des iterations 1, 2, 3, 4 -- et, a
   cote, ce que coute une recherche directe a profondeur 3 ou 4 (`qs3`, et la
   meme a P4). Si refaire les profondeurs precedentes etait du gaspillage, la
   colonne cumulee serait nettement plus chere. Elle ne l'est pas : le coup
   trouve a l'iteration d-1, essaye en premier, fait elaguer l'iteration d.

2. Ce que donne chaque budget du registre : la profondeur atteinte, et la part
   du budget partie dans une iteration abandonnee en route.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES
from engine.iteratif_engine import IteratifEngine
from engine.quiescence_engine import QuiescenceEngine

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from horizon import POSITIONS  # noqa: E402  (les memes six positions)


def espace(n: int) -> str:
    return format(n, ",").replace(",", " ")


def cumul(fen: str, jusqua: int):
    """Positions examinees a la fin de chaque iteration."""
    moteur = IteratifEngine(seed=1, budget_noeuds=10 ** 9)
    moteur.profondeur_max = jusqua
    paliers = []
    racine = moteur._racine

    def espion(board, profondeur, coups, partiel):
        resultat = racine(board, profondeur, coups, partiel)
        paliers.append(moteur.nodes)
        return resultat

    moteur._racine = espion
    moteur.choose_move(chess.Board(fen))
    return paliers


def main() -> int:
    print("Approfondissement iteratif : positions examinees, cumulees iteration apres iteration\n")
    print("  %-16s %8s %8s %8s %8s   %10s %10s" % (
        "position", "prof 1", "1+2", "1+2+3", "1+..+4", "direct P3", "direct P4"))
    print("  " + "-" * 82)
    total_it, total_p4 = 0, 0
    for titre, fen in POSITIONS:
        paliers = cumul(fen, 4)
        directs = []
        for profondeur in (3, 4):
            moteur = QuiescenceEngine(seed=1, depth=profondeur)
            moteur.choose_move(chess.Board(fen))
            directs.append(moteur.nodes)
        paliers += [paliers[-1]] * (4 - len(paliers))
        total_it += paliers[3]
        total_p4 += directs[1]
        print("  %-16s %8s %8s %8s %8s   %10s %10s" % (
            (titre,) + tuple(espace(n) for n in paliers) + tuple(espace(n) for n in directs)))
    print("  " + "-" * 82)
    print("  jusqu'a P4 : %s positions en iteratif, %s en direct (%+.0f %%)\n" % (
        espace(total_it), espace(total_p4), 100 * (total_it - total_p4) / total_p4))

    print("Les budgets du registre, sur les memes positions\n")
    print("  %-30s %-20s %12s %10s %12s" % (
        "moteur", "profondeurs", "positions", "temps", "abandonne"))
    print("  " + "-" * 90)
    for cle in ("it10k", "it50k", "it1s", "it3s"):
        profondeurs, noeuds, perdus, duree = [], 0, 0, 0.0
        for _, fen in POSITIONS:
            moteur = ENGINES[cle](seed=1)
            debut = time.perf_counter()
            moteur.choose_move(chess.Board(fen))
            duree += time.perf_counter() - debut
            profondeurs.append(moteur.profondeur_atteinte)
            noeuds += moteur.nodes
            perdus += moteur.noeuds_perdus
        print("  %-30s %-20s %12s %9.1fs %11.0f%%" % (
            ENGINES[cle].name, " ".join(map(str, profondeurs)), espace(noeuds // len(POSITIONS)),
            duree / len(POSITIONS), 100 * perdus / max(1, noeuds)))
    print("\n  « abandonne » : la part du budget partie dans une iteration interrompue.")
    print("  Les budgets en secondes dependent de la machine ; ceux en positions, non.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
