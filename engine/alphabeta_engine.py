"""Etape 5 : le meme minimax, mais qui arrete de perdre son temps.

L'elagage alpha-beta ne change rien a ce que le moteur joue. Il remarque
simplement qu'une seule reponse adverse suffit parfois a condamner un coup :
si tu envisages un coup et que ma premiere reponse te prend ta dame, inutile
de regarder mes trente autres reponses, ce coup est deja ecarte.

Deux bornes suivent la recherche :

- **alpha**, le mieux que le camp au trait s'est deja garanti ailleurs ;
- **beta**, ce que l'adversaire lui concede au maximum.

Des qu'une branche depasse beta, on s'arrete : l'adversaire ne la laissera
jamais arriver, il choisira autre chose plus haut dans l'arbre.

Le gain depend entierement de l'ordre d'examen des coups. En commencant par les
captures les plus juteuses (tri MVV-LVA : prendre gros avec petit), on trouve
tres vite un bon coup, la borne monte, et l'elagage devient massif. C'est pour
ca que `ordering` existe : il permet de mesurer separement ce qu'apporte
l'elagage et ce qu'apporte le tri.

Ce moteur doit renvoyer *exactement* le meme score que `MinimaxEngine` a
profondeur egale. `tools/smoke_test.py` le verifie a chaque execution.
"""

import random
from typing import List, Optional, Tuple

import chess

from .base import Engine, Reporter, SearchInfo
from .evaluation import MATE, PIECE_VALUES, material

REPORT_EVERY = 4000
INFINI = 10 * MATE


class AlphaBetaEngine(Engine):
    """Negamax a profondeur fixe, avec elagage alpha-beta."""

    name = "Alphabêta v3"
    etiquette = "alpha-bêta"
    depth = 3
    ordering = True
    #: Detection de repetition pendant la recherche. Laissee a False ici pour
    #: que ce moteur reste exactement celui de l'etape 5 ; l'etape 6 l'active.
    repetition = False

    def __init__(self, seed: Optional[int] = None, depth: Optional[int] = None,
                 ordering: Optional[bool] = None):
        if depth is not None:
            self.depth = depth
        if ordering is not None:
            self.ordering = ordering
        self.rng = random.Random(seed)
        self.nodes = 0
        self.cuts = 0
        self._report: Optional[Reporter] = None
        self._next_report = REPORT_EVERY
        self._best_score: Optional[int] = None
        self._best_line: List[chess.Move] = []

    # ------------------------------------------------------------------ public
    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        self.nodes = 0
        self.cuts = 0
        self._report = report
        self._next_report = REPORT_EVERY
        self._best_score = None
        self._best_line = []

        best: List[Tuple[chess.Move, List[chess.Move]]] = []
        for move in self._ordered(board):
            # On cherche avec alpha = meilleur - 1 : tout coup qui vaut au moins
            # autant que le meilleur connu renvoie sa valeur exacte, donc les
            # ex aequo restent detectables. Un centipion de fenetre en plus ne
            # coute rien, et ca garde le tirage au sort entre coups equivalents.
            alpha = -INFINI if self._best_score is None else self._best_score - 1
            board.push(move)
            score, line = self._search(board, self.depth - 1, -INFINI, -alpha, 1)
            board.pop()
            score = -score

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
    def _search(self, board: chess.Board, depth: int, alpha: int, beta: int,
                ply: int) -> Tuple[int, List[chess.Move]]:
        """Renvoie (score, variante) du point de vue du camp au trait."""
        self.nodes += 1
        if self.nodes >= self._next_report:
            self._next_report += REPORT_EVERY
            self._publish()

        if self.repetition and ply > 0 and board.halfmove_clock >= 4 \
                and board.is_repetition(2):
            # Une position deja vue vaut une nulle : quand on mene largement,
            # c'est catastrophique, donc le moteur l'evite.
            return 0, []

        if depth <= 0:
            return self._feuille(board, alpha, beta, ply)

        moves = self._ordonner(board, ply)
        if not moves:
            return (-(MATE - ply) if board.is_check() else 0), []
        if board.is_insufficient_material():
            return 0, []

        best_score, best_line = -INFINI, []
        for move in moves:
            board.push(move)
            score, line = self._search(board, depth - 1, -beta, -alpha, ply + 1)
            board.pop()
            score = -score

            if score > best_score:
                best_score, best_line = score, [move] + line
            if best_score > alpha:
                alpha = best_score
            if alpha >= beta:
                # L'adversaire ne laissera jamais cette position arriver :
                # inutile d'examiner les coups restants.
                self.cuts += 1
                break
        return best_score, best_line

    def _feuille(self, board: chess.Board, alpha: int, beta: int,
                 ply: int) -> Tuple[int, List[chess.Move]]:
        """Ce que vaut une position quand la profondeur est epuisee.

        Meme feuille que le minimax : on ne genere les coups que si le roi est
        en echec, pour ne pas rater un mat a l'horizon. `alpha` et `beta` ne
        servent pas ici ; ils sont la pour l'etape 7, ou la feuille devient une
        petite recherche a elle seule (la quiescence).
        """
        if board.is_check() and not any(board.legal_moves):
            return -(MATE - ply), []
        if board.is_insufficient_material():
            return 0, []
        score = self._evaluate(board)
        return (score if board.turn == chess.WHITE else -score), []

    def _evaluate(self, board: chess.Board) -> int:
        """Evaluation d'une feuille, du point de vue des blancs.

        Les positions terminales ont deja ete ecartees juste au-dessus : inutile
        de les retester ici. C'est le point de surcharge de l'etape 6.
        """
        return material(board)

    # ------------------------------------------------------------ tri des coups
    def _ordonner(self, board: chess.Board, ply: int) -> List[chess.Move]:
        """Les coups d'un noeud interne, dans l'ordre ou on les examine.

        Ici, simplement le tri MVV-LVA. L'approfondissement iteratif (etape 7)
        le surcharge pour essayer d'abord le coup de l'iteration precedente.
        """
        return self._ordered(board)

    def _ordered(self, board: chess.Board) -> List[chess.Move]:
        moves = list(board.legal_moves)
        if not self.ordering or len(moves) < 2:
            return moves
        return sorted(moves, key=lambda move: -self._move_score(board, move))

    @staticmethod
    def _move_score(board: chess.Board, move: chess.Move) -> int:
        """MVV-LVA : prendre gros avec petit d'abord, promouvoir ensuite."""
        if board.is_capture(move):
            victime = board.piece_type_at(move.to_square)
            valeur_victime = PIECE_VALUES.get(victime, 100)   # None = prise en passant
            agresseur = board.piece_type_at(move.from_square)
            return 10000 + 10 * valeur_victime - PIECE_VALUES.get(agresseur, 0)
        if move.promotion:
            return 9000 + PIECE_VALUES.get(move.promotion, 0)
        return 0

    # ---------------------------------------------------------------- rapport
    def _publish(self, final: bool = False) -> None:
        if self._report is None:
            return
        suffixe = "" if final else "…"
        detail = "élagage + tri" if self.ordering else "élagage seul"
        self._report(SearchInfo(
            depth=self.depth,
            nodes=self.nodes,
            score=None if self._best_score is None else self._best_score / 100,
            pv=list(self._best_line),
            label="%s, %s, profondeur %d%s" % (self.etiquette, detail, self.depth, suffixe),
        ))


class AlphaBetaDepth3(AlphaBetaEngine):
    name = "Alphabêta v3 · P3"
    depth = 3


class AlphaBetaDepth4(AlphaBetaEngine):
    name = "Alphabêta v3 · P4"
    depth = 4


class AlphaBetaDepth5(AlphaBetaEngine):
    name = "Alphabêta v3 · P5"
    depth = 5
