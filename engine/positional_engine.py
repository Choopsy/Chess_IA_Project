"""Etape 6 : il arrete de ne compter que le bois.

Jusqu'ici, deux positions avec le meme materiel avaient le meme score. Le
moteur n'avait aucune raison de developper une piece, d'occuper le centre, de
roquer, ni meme -- on l'a mesure a l'etape 5 -- de faire quoi que ce soit
d'utile dans une finale gagnee : 19 des 26 coups legaux y avaient exactement la
meme valeur.

Ce moteur reprend exactement la recherche de l'etape 5 -- negamax, elagage
alpha-beta, tri MVV-LVA -- et ne change qu'une chose : ce qu'il evalue a la
feuille. Tout le reste est identique, ce qui rend la comparaison honnete.

Deux ajouts qui vont ensemble :

- **les tables de position**, qui donnent une preference la ou il n'y en avait
  aucune, et dont la table de roi bascule entre milieu de partie et finale ;
- **la detection de repetition** dans la recherche : une position deja vue vaut
  zero. Sans les tables, ca deplacerait seulement le probleme (il eviterait la
  repetition pour aller taper la regle des 50 coups) ; avec les tables, il
  pousse le roi adverse vers le bord et finit par mater.
"""

from typing import Optional

import chess

from .alphabeta_engine import AlphaBetaEngine
from .evaluation import DEFAUT, EvalConfig, material, positional


class PositionalEngine(AlphaBetaEngine):
    """Alpha-beta, avec une evaluation qui regarde aussi ou sont les pieces."""

    name = "Positionnel v4"
    etiquette = "évaluation positionnelle"
    depth = 3
    repetition = True
    config = DEFAUT

    def __init__(self, seed: Optional[int] = None, depth: Optional[int] = None,
                 ordering: Optional[bool] = None, config: Optional[EvalConfig] = None):
        super().__init__(seed=seed, depth=depth, ordering=ordering)
        if config is not None:
            self.config = config

    def _evaluate(self, board: chess.Board) -> int:
        # Les positions terminales ont deja ete ecartees par la recherche :
        # on additionne directement materiel et position.
        return material(board) + positional(board, self.config)


class PositionalDepth3(PositionalEngine):
    name = "Positionnel v4 · P3"
    depth = 3


class PositionalDepth4(PositionalEngine):
    name = "Positionnel v4 · P4"
    depth = 4
