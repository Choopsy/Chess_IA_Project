"""Etape 1 : le moteur qui joue au hasard."""

import random
from typing import Optional

import chess

from .base import Engine, Reporter, SearchInfo


class RandomEngine(Engine):
    """Choisit uniformement un coup parmi les coups legaux.

    Aucune intelligence : c'est notre point zero. Il sert de reference absolue
    -- tous les moteurs des episodes suivants devront l'ecraser, et le jour ou
    l'un d'eux ne bat plus le hasard, c'est qu'il y a un bug.
    """

    name = "Random v0"

    def __init__(self, seed: Optional[int] = None):
        # Un seed fixe rend les parties reproductibles : pratique pour rejouer
        # exactement la meme partie devant la camera.
        self.rng = random.Random(seed)

    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        moves = list(board.legal_moves)
        if report is not None:
            # Il n'examine aucune position : il compte les coups et en tire un.
            report(SearchInfo(depth=0, nodes=len(moves), label="tirage au sort"))
        return self.rng.choice(moves)
