"""Etape 7 (1/2) : il ne s'arrete plus au milieu d'un echange.

Jusqu'ici, la recherche s'arretait net a la profondeur demandee et evaluait la
position telle quelle. Si le dernier coup examine etait une prise, la reprise
-- pourtant evidente -- n'etait jamais vue : le moteur comptait une dame de
plus alors qu'il allait la rendre au coup suivant. C'est l'**effet d'horizon**.
On l'a mesure : sur six positions, cinq variantes principales de `pos3` se
terminaient sur une prise, et resoudre l'echange changeait l'evaluation de
190 a 913 centipions.

La correction s'appelle la **recherche de quiescence** (de *quiet*, calme) :
arrive a l'horizon, on ne note pas tout de suite. On continue a jouer, mais
seulement les coups qui changent brutalement le score, jusqu'a ce que la
position soit calme :

- **les prises et les promotions**, triees MVV-LVA comme d'habitude ;
- **les echecs**, mais seulement au premier coup de la quiescence : un echec
  sans prise peut preparer une fourchette ou un mat, mais si on les autorisait
  partout, deux rois pourraient se donner l'echec a l'infini ;
- **toutes les parades** quand on est soi-meme en echec : on ne peut pas
  « ne rien faire » en echec, et c'est la qu'on detecte les mats.

Et surtout, le **stand-pat** : le camp au trait n'est jamais oblige de prendre.
Avant d'examiner les prises, on note la position telle quelle ; si c'est deja
assez bon pour depasser beta, on s'arrete. Sans ca, le moteur croirait qu'il
doit reprendre une piece protegee et perdrait tout.

Tout le reste -- negamax, alpha-beta, tri, evaluation positionnelle -- est
celui de l'etape 6. Seule la feuille change.
"""

from typing import List, Optional, Tuple

import chess

from .alphabeta_engine import INFINI
from .evaluation import MATE, EvalConfig
from .positional_engine import PositionalEngine

#: Garde-fou : longueur maximale d'une suite de prises. En pratique on ne
#: l'atteint presque jamais (il n'y a que 30 pieces a prendre), mais une
#: recherche qui ne peut pas finir est un bug qu'on ne veut pas debusquer en
#: direct devant la camera.
QS_MAX = 16


class QuiescenceEngine(PositionalEngine):
    """L'etape 6, avec une recherche de quiescence a la place de la feuille."""

    name = "Quiescence v5"
    etiquette = "quiescence"
    depth = 3
    #: Nombre de demi-coups de quiescence pendant lesquels on essaie aussi les
    #: echecs sans prise. 0 = prises et promotions seulement.
    echecs_en_quiescence = 1

    def __init__(self, seed: Optional[int] = None, depth: Optional[int] = None,
                 ordering: Optional[bool] = None, config: Optional[EvalConfig] = None,
                 echecs: Optional[int] = None):
        super().__init__(seed=seed, depth=depth, ordering=ordering, config=config)
        if echecs is not None:
            self.echecs_en_quiescence = echecs
        self.qnodes = 0

    def choose_move(self, board: chess.Board, report=None) -> chess.Move:
        self.qnodes = 0
        return super().choose_move(board, report)

    # --------------------------------------------------------------- feuille
    def _feuille(self, board: chess.Board, alpha: int, beta: int,
                 ply: int) -> Tuple[int, List[chess.Move]]:
        return self._quiescence(board, alpha, beta, ply, 0)

    def _quiescence(self, board: chess.Board, alpha: int, beta: int, ply: int,
                    qply: int) -> Tuple[int, List[chess.Move]]:
        """Score du camp au trait, en ne jouant que les coups qui fachent.

        Renvoie aussi la suite jouee : la variante principale affichee montre
        ainsi l'echange resolu jusqu'au bout.
        """
        if qply > 0:
            # Le noeud a qply = 0 a deja ete compte par la recherche normale.
            self.nodes += 1
            self.qnodes += 1
            if self.nodes >= self._next_report:
                self._next_report += 4000
                self._publish()

        if board.is_insufficient_material():
            return 0, []

        if board.is_check():
            # En echec, pas de stand-pat : il faut parer, et toutes les parades
            # comptent, meme les coups calmes. Aucune parade = mat.
            coups = self._ordered(board)
            if not coups:
                return -(MATE - ply), []
            if qply >= QS_MAX:
                return self._statique(board), []
            meilleur, ligne = -INFINI, []
        else:
            # Stand-pat : « je peux aussi ne rien prendre ». C'est une borne
            # basse du score, puisqu'on ne joue que des coups qui ameliorent.
            statique = self._statique(board)
            if statique >= beta or qply >= QS_MAX:
                return statique, []
            if statique > alpha:
                alpha = statique
            meilleur, ligne = statique, []
            coups = self._coups_bruyants(board, qply)

        for coup in coups:
            board.push(coup)
            score, suite = self._quiescence(board, -beta, -alpha, ply + 1, qply + 1)
            board.pop()
            score = -score
            if score > meilleur:
                meilleur, ligne = score, [coup] + suite
            if meilleur > alpha:
                alpha = meilleur
            if alpha >= beta:
                self.cuts += 1
                break
        return meilleur, ligne

    def _statique(self, board: chess.Board) -> int:
        """L'evaluation de l'etape 6, du point de vue du camp au trait."""
        score = self._evaluate(board)
        return score if board.turn == chess.WHITE else -score

    def _coups_bruyants(self, board: chess.Board, qply: int) -> List[chess.Move]:
        """Prises et promotions en dame (MVV-LVA), puis echecs si autorises."""
        bruyants, echecs = [], []
        avec_echecs = qply < self.echecs_en_quiescence
        for coup in board.legal_moves:
            if board.is_capture(coup) or coup.promotion == chess.QUEEN:
                bruyants.append(coup)
            elif avec_echecs and board.gives_check(coup):
                echecs.append(coup)
        bruyants.sort(key=lambda coup: -self._move_score(board, coup))
        return bruyants + echecs

    # ---------------------------------------------------------------- rapport
    def _publish(self, final: bool = False) -> None:
        if self._report is None:
            return
        from .base import SearchInfo
        suffixe = "" if final else "…"
        self._report(SearchInfo(
            depth=self.depth,
            nodes=self.nodes,
            score=None if self._best_score is None else self._best_score / 100,
            pv=list(self._best_line),
            label="%s, profondeur %d + échanges (%d %% des positions)%s" % (
                self.etiquette, self.depth,
                round(100 * self.qnodes / max(1, self.nodes)), suffixe),
        ))


class QuiescenceDepth3(QuiescenceEngine):
    name = "Quiescence v5 · P3"
    depth = 3
