"""Etape 3 : le moteur qui compte les points.

Il essaie chaque coup legal, regarde la position obtenue, garde celui qui lui
laisse le plus de materiel. C'est tout : il ne regarde pas ce que l'adversaire
repondra. Une profondeur de recherche de 1.

Ca suffit pour qu'il arrete de donner ses pieces gratuitement et qu'il ramasse
tout ce qui traine -- y compris les mats en un, puisqu'un mat vaut plus que
n'importe quelle capture. Ca ne suffit pas pour qu'il survive a un piege : il
prendra un pion defendu avec sa dame sans sourciller, et c'est exactement le
probleme que l'etape suivante va resoudre.
"""

import random
from typing import Optional

import chess

from .base import Engine, Reporter, SearchInfo
from .evaluation import evaluate_for


class GreedyEngine(Engine):
    """Choisit le coup qui maximise le materiel apres ce coup."""

    name = "Glouton v1"

    def __init__(self, seed: Optional[int] = None):
        # A valeur egale on tire au sort : en debut de partie aucun coup ne
        # rapporte quoi que ce soit, donc il joue au hasard. C'est visible a
        # l'oeil nu, et c'est la meilleure demonstration de sa limite.
        self.rng = random.Random(seed)

    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        mover = board.turn
        best_score = None
        best_moves = []
        nodes = 0

        for move in board.legal_moves:
            board.push(move)
            score = evaluate_for(board, mover)
            board.pop()
            nodes += 1

            if best_score is None or score > best_score:
                best_score, best_moves = score, [move]
            elif score == best_score:
                best_moves.append(move)

        choice = self.rng.choice(best_moves)

        if report is not None:
            report(SearchInfo(
                depth=1,
                nodes=nodes,
                score=best_score / 100,
                pv=[choice],
                label="évaluation matérielle, profondeur 1",
            ))
        return choice
