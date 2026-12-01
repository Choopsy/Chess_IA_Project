"""Interface commune a tous les moteurs de la serie.

Chaque episode ajoute un moteur qui herite de `Engine`. Comme ils partagent
tous la meme interface, on peut :
  - les brancher indifferemment dans la boucle terminal ou dans l'UI ;
  - les faire jouer les uns contre les autres pour mesurer les progres.

Le contrat est minimal : une position en entree, un coup en sortie. En option,
le moteur peut raconter ce qu'il fait pendant qu'il cherche (`report`), ce qui
alimente le panneau de reflexion de l'interface graphique.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import chess


@dataclass
class SearchInfo:
    """Etat de la recherche a un instant donne.

    C'est ce que l'UI affiche en direct. A l'etape 1 il n'y a presque rien a
    montrer ; a partir du minimax, ce panneau devient le coeur des videos.
    """

    depth: int = 0                      #: profondeur atteinte
    nodes: int = 0                      #: positions examinees
    score: Optional[float] = None       #: evaluation en pions, du point de vue du trait
    pv: List[chess.Move] = field(default_factory=list)  #: variante principale
    elapsed: float = 0.0                #: secondes ecoulees
    label: str = ""                     #: courte phrase decrivant ce que fait le moteur


#: Fonction que le moteur appelle pour publier sa progression.
Reporter = Callable[[SearchInfo], None]


class Engine(ABC):
    """Un moteur d'echecs : il regarde une position et choisit un coup."""

    #: Nom affiche dans la console, dans l'UI et dans les PGN.
    name = "engine"

    @abstractmethod
    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        """Renvoie le coup a jouer dans la position `board`.

        Le moteur ne doit *jamais* modifier `board` de facon durable : s'il
        explore des coups, il les annule avant de rendre la main. Le coup
        renvoye doit etre legal. `report` est optionnel : s'il est fourni, le
        moteur peut l'appeler aussi souvent qu'il veut avec un `SearchInfo`.
        """

    @classmethod
    def disponible(cls) -> bool:
        """Le moteur peut-il jouer sur cette machine ?

        Toujours vrai pour nos moteurs, ecrits en Python. Un moteur externe
        (Stockfish) depend d'un executable qui peut manquer : il reste alors
        dans le registre -- ses tournois passes restent lisibles -- mais les
        outils qui parcourent "tous les moteurs" le sautent.
        """
        return True

    @classmethod
    def pourquoi_indisponible(cls) -> str:
        return ""

    def close(self) -> None:
        """Libere ce que le moteur tient (un processus externe, par exemple).
        Rien a faire pour nos moteurs Python."""

    def __str__(self) -> str:
        return self.name
