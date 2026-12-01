"""Les moteurs du projet, un par etape de la serie.

Aucune version n'est jamais ecrasee : chaque episode ajoute un fichier et une
entree dans `ENGINES`. Toutes restent jouables, comparables, et selectionnables
dans l'interface.
"""

from .base import Engine, Reporter, SearchInfo
from .random_engine import RandomEngine
from .greedy_engine import GreedyEngine
from .minimax_engine import MinimaxEngine, MinimaxDepth2, MinimaxDepth3
from .alphabeta_engine import (AlphaBetaEngine, AlphaBetaDepth3,
                               AlphaBetaDepth4, AlphaBetaDepth5)
from .positional_engine import (PositionalEngine, PositionalDepth3,
                                PositionalDepth4)
from .quiescence_engine import QuiescenceEngine, QuiescenceDepth3
from .iteratif_engine import (IteratifEngine, Iteratif10k, Iteratif50k,
                              Iteratif1s, Iteratif3s)
from .transposition_engine import (TranspositionEngine, Transposition10k,
                                   Transposition50k, Transposition1s, Transposition3s)
from .pendule_engine import PenduleEngine, PenduleEngine2
from .stockfish_engine import (StockfishEngine, Stockfish1400, Stockfish1700,
                               Stockfish2000)

#: Moteurs disponibles, dans l'ordre des episodes (--white / --black <cle>).
ENGINES = {
    "random": RandomEngine,
    "greedy": GreedyEngine,
    "minimax2": MinimaxDepth2,
    "minimax3": MinimaxDepth3,
    "ab3": AlphaBetaDepth3,
    "ab4": AlphaBetaDepth4,
    "ab5": AlphaBetaDepth5,
    "pos3": PositionalDepth3,
    "pos4": PositionalDepth4,
    # Etape 7 : la quiescence, puis l'approfondissement iteratif sous budget.
    # Les budgets en positions sont reproductibles (on mesure avec) ; ceux en
    # secondes dependent de la machine (on joue contre eux).
    "qs3": QuiescenceDepth3,
    "it10k": Iteratif10k,
    "it50k": Iteratif50k,
    "it1s": Iteratif1s,
    "it3s": Iteratif3s,
    # Etape 8 : les memes budgets, avec une table de transposition et les
    # killer moves. Comparaison directe, budget pour budget, avec it*.
    "tt10k": Transposition10k,
    "tt50k": Transposition50k,
    "tt1s": Transposition1s,
    "tt3s": Transposition3s,
    # Etape 10 : la meme recherche, mais qui gere une vraie pendule. C'est lui
    # que le protocole UCI et le bot Lichess font jouer par defaut.
    "ttpendule": PenduleEngine,
    # La meme, qui ose depenser son temps (budget souple + budget dur, et
    # prevision du cout de la profondeur suivante).
    "ttpendule2": PenduleEngine2,
    # Etape 9 : les etalons. Ils ne font pas partie de la serie, ils la mesurent.
    "sf1400": Stockfish1400,
    "sf1700": Stockfish1700,
    "sf2000": Stockfish2000,
}


def disponibles():
    """Les cles des moteurs qui peuvent jouer sur cette machine.

    C'est ce que parcourent les outils quand on ne leur donne pas de liste :
    un Stockfish absent ne doit pas faire planter un banc d'essai.
    """
    return [cle for cle, cls in ENGINES.items() if cls.disponible()]


def etalons():
    """{cle: Elo nominal} des moteurs de force connue."""
    return {cle: cls.elo for cle, cls in ENGINES.items()
            if issubclass(cls, StockfishEngine)}

__all__ = [
    "Engine", "Reporter", "SearchInfo",
    "RandomEngine", "GreedyEngine", "MinimaxEngine", "MinimaxDepth2", "MinimaxDepth3",
    "AlphaBetaEngine", "AlphaBetaDepth3", "AlphaBetaDepth4", "AlphaBetaDepth5",
    "PositionalEngine", "PositionalDepth3", "PositionalDepth4",
    "QuiescenceEngine", "QuiescenceDepth3",
    "IteratifEngine", "Iteratif10k", "Iteratif50k", "Iteratif1s", "Iteratif3s",
    "TranspositionEngine", "Transposition10k", "Transposition50k",
    "Transposition1s", "Transposition3s", "PenduleEngine", "PenduleEngine2",
    "StockfishEngine", "Stockfish1400", "Stockfish1700", "Stockfish2000",
    "ENGINES", "disponibles", "etalons",
]
