"""Etape 4 : le moteur qui anticipe la reponse de l'adversaire.

Glouton v1 se demandait « quel coup me rapporte le plus ». Celui-ci se demande
« quel coup me rapporte le plus *sachant que l'autre va repondre du mieux
qu'il peut* ». Il essaie chacun de ses coups, puis toutes les reponses a chacun,
et garde celui dont la pire suite reste la meilleure.

On l'ecrit en **negamax** : comme les echecs sont un jeu a somme nulle, ce qui
est bon pour un camp est exactement l'oppose de ce qui est bon pour l'autre.
Une seule fonction recursive suffit donc, avec un signe qui s'inverse a chaque
demi-coup, au lieu de deux fonctions symetriques « max » et « min ».

Deux details qui comptent :

- **La distance au mat.** Un mat en 1 et un mat en 3 ont le meme score brut. Sans
  precaution, le moteur choisirait l'un ou l'autre au hasard et pourrait tourner
  en rond dans une position gagnee jusqu'a la regle des 50 coups. On retranche
  donc le nombre de demi-coups au score : mater vite vaut mieux que mater tard,
  et se faire mater tard vaut mieux que se faire mater tout de suite.
- **Les feuilles.** A profondeur 0 on appelle `material()` et non `evaluate()` :
  les positions terminales ont deja ete detectees juste au-dessus, et repasser
  par `evaluate()` referait toute la detection de mat pour rien. Sur des dizaines
  de milliers de feuilles, ca double le temps de recherche.

Limite connue : la repetition n'est pas detectee pendant la recherche (c'est
couteux et ca n'a pas d'interet a ces profondeurs). Elle le reste en partie
reelle, par la regle des 50 coups et la triple repetition.
"""

import random
from typing import List, Optional, Tuple

import chess

from .base import Engine, Reporter, SearchInfo
from .evaluation import MATE, material

#: On ne publie pas la progression a chaque position : le verrou entre le thread
#: de recherche et celui de l'affichage couterait plus cher que la recherche.
REPORT_EVERY = 2000


class MinimaxEngine(Engine):
    """Negamax a profondeur fixe."""

    name = "Minimax v2"
    depth = 2

    def __init__(self, seed: Optional[int] = None, depth: Optional[int] = None):
        if depth is not None:
            self.depth = depth
        # A score egal on tire au sort, comme Glouton v1 : en debut de partie
        # beaucoup de coups se valent encore.
        self.rng = random.Random(seed)
        self.nodes = 0
        self._report: Optional[Reporter] = None
        self._next_report = REPORT_EVERY
        self._best_score: Optional[int] = None
        self._best_line: List[chess.Move] = []

    # ------------------------------------------------------------------ public
    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        self.nodes = 0
        self._report = report
        self._next_report = REPORT_EVERY
        self._best_score = None
        self._best_line = []

        best: List[Tuple[chess.Move, List[chess.Move]]] = []
        for move in board.legal_moves:
            board.push(move)
            score, line = self._negamax(board, self.depth - 1, 1)
            board.pop()
            score = -score  # le score revenait du point de vue de l'adversaire

            if self._best_score is None or score > self._best_score:
                self._best_score = score
                best = [(move, [move] + line)]
                self._best_line = best[0][1]
            elif score == self._best_score:
                best.append((move, [move] + line))
            self._publish()

        choice, line = self.rng.choice(best)
        self._best_line = line
        self._publish(final=True)
        return choice

    # --------------------------------------------------------------- recherche
    def _negamax(self, board: chess.Board, depth: int, ply: int) -> Tuple[int, List[chess.Move]]:
        """Renvoie (score, variante) du point de vue du camp au trait."""
        self.nodes += 1
        if self.nodes >= self._next_report:
            self._next_report += REPORT_EVERY
            self._publish()

        if depth <= 0:
            # A la feuille, on evite de generer tous les coups legaux : c'est le
            # poste de cout principal, et 96 % des positions visitees sont des
            # feuilles. On ne le fait que si le roi est en echec, pour ne pas
            # rater un mat a l'horizon.
            if board.is_check() and not any(board.legal_moves):
                return -(MATE - ply), []
            if board.is_insufficient_material():
                return 0, []
            score = material(board)
            return (score if board.turn == chess.WHITE else -score), []

        moves = list(board.legal_moves)
        if not moves:
            # Plus aucun coup : mat si on est en echec, pat sinon.
            return (-(MATE - ply) if board.is_check() else 0), []
        if board.is_insufficient_material():
            return 0, []

        best_score, best_line = None, []
        for move in moves:
            board.push(move)
            score, line = self._negamax(board, depth - 1, ply + 1)
            board.pop()
            score = -score
            if best_score is None or score > best_score:
                best_score, best_line = score, [move] + line
        return best_score, best_line

    # ---------------------------------------------------------------- rapport
    def _publish(self, final: bool = False) -> None:
        if self._report is None:
            return
        self._report(SearchInfo(
            depth=self.depth,
            nodes=self.nodes,
            score=None if self._best_score is None else self._best_score / 100,
            pv=list(self._best_line),
            label="négamax, profondeur %d" % self.depth if final
                  else "négamax, profondeur %d…" % self.depth,
        ))


class MinimaxDepth2(MinimaxEngine):
    name = "Minimax v2 · P2"
    depth = 2


class MinimaxDepth3(MinimaxEngine):
    name = "Minimax v2 · P3"
    depth = 3
