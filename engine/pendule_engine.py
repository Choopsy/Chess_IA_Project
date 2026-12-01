"""Etape 10 : il joue avec une pendule.

Jusqu'ici, chaque moteur avait un budget fixe par coup : 10 000 positions, ou
une seconde. Une vraie partie ne marche pas comme ca. Sur Lichess, ou dans
n'importe quel logiciel d'echecs, on recoit une **pendule** : il te reste
2 min 40, et tu gagnes 2 secondes a chaque coup joue. A toi de repartir.

Trop depenser tot, c'est perdre au temps ; trop economiser, c'est jouer vite
des coups faibles et finir la partie avec une minute inutilisee. La regle
retenue ici est la plus classique :

- on suppose qu'il reste une trentaine de coups a jouer (un peu moins quand la
  partie avance, jamais moins de 20) ;
- on s'accorde sa part du temps restant, plus l'essentiel de l'increment
  (qu'on recupere de toute facon apres le coup) ;
- jamais plus du quart du temps restant sur un seul coup, et on garde une
  petite marge pour la latence (reseau, interface).

Le reste vient de l'etape 7 : l'approfondissement iteratif s'arrete quand le
temps accorde est ecoule, et ne commence pas une iteration qu'il ne pourra pas
finir.

Quand personne ne lui donne de pendule -- dans un tournoi du projet, ou dans
l'interface -- il joue comme dans une partie en 3 minutes + 2 secondes par
coup, avec une pendule virtuelle qu'il tient lui-meme.
"""

import time
from typing import Optional, Tuple

import chess

from .evaluation import EvalConfig
from .transposition_engine import TranspositionEngine

#: Cadence de la pendule virtuelle : (secondes au depart, increment par coup).
CADENCE_PAR_DEFAUT = (180.0, 2.0)

#: Secondes gardees de cote a chaque coup : le temps de transmettre le coup.
MARGE = 0.15


def temps_pour(restant: float, increment: float = 0.0,
               coups_a_jouer: Optional[int] = None, coup_numero: int = 1) -> float:
    """Le temps a s'accorder pour ce coup, en secondes.

    `coups_a_jouer` vient de la pendule quand elle le dit (« 40 coups en 2
    heures ») ; sinon on l'estime d'apres le numero du coup.
    """
    disponible = max(0.0, restant - MARGE)
    if coups_a_jouer is None:
        coups_a_jouer = max(20, 35 - coup_numero // 3)
    alloue = disponible / max(1, coups_a_jouer) + 0.75 * increment
    plafond = disponible / 4
    return max(0.02, min(alloue, plafond))


class PenduleEngine(TranspositionEngine):
    """Transposition v6, qui repartit lui-meme son temps selon la pendule."""

    name = "Transposition v6 · pendule"
    etiquette = "table de transposition, pendule"
    cadence: Tuple[float, float] = CADENCE_PAR_DEFAUT

    def __init__(self, seed: Optional[int] = None, config: Optional[EvalConfig] = None,
                 cadence: Optional[Tuple[float, float]] = None):
        super().__init__(seed=seed, budget_temps=1.0, config=config)
        if cadence is not None:
            self.cadence = cadence
        self._externe: Optional[Tuple[float, float, Optional[int]]] = None
        self._virtuel = self.cadence[0]
        self._dernier_coup = -1
        #: Ce qui a ete decide au dernier coup : (restant, accorde, utilise).
        self.dernier_temps: Optional[Tuple[float, float, float]] = None

    def regler(self, restant: float, increment: float = 0.0,
               coups_a_jouer: Optional[int] = None) -> None:
        """La vraie pendule, pour le prochain coup (c'est ce qu'envoie UCI)."""
        self._externe = (restant, increment, coups_a_jouer)

    def imposer(self, secondes: Optional[float] = None, positions: Optional[int] = None) -> None:
        """Un budget fixe pour le prochain coup, sans pendule (UCI `go movetime`,
        `go nodes`, `go infinite`)."""
        self._impose = (secondes, positions)

    def choose_move(self, board: chess.Board, report=None) -> chess.Move:
        impose = getattr(self, "_impose", None)
        if impose is not None:
            self._impose = None
            self.budget_temps, self.budget_noeuds = impose
            self._sans_pendule()
            self._dernier_coup = len(board.move_stack)
            debut = time.perf_counter()
            coup = super().choose_move(board, report)
            self.dernier_temps = (None, self.budget_temps, time.perf_counter() - debut)
            self.budget_noeuds = None
            return coup
        if self._externe is not None:
            restant, increment, coups_a_jouer = self._externe
            self._externe = None
            virtuelle = False
        else:
            # Pendule virtuelle. Une position plus jeune que la precedente,
            # c'est une nouvelle partie : on remet la pendule a zero.
            if len(board.move_stack) <= self._dernier_coup:
                self._virtuel = self.cadence[0]
            restant, increment, coups_a_jouer = self._virtuel, self.cadence[1], None
            virtuelle = True
        self._dernier_coup = len(board.move_stack)

        self._fixer_budget(restant, increment, coups_a_jouer, board.fullmove_number)
        debut = time.perf_counter()
        coup = super().choose_move(board, report)
        utilise = time.perf_counter() - debut
        self.dernier_temps = (restant, self.budget_temps, utilise)
        if virtuelle:
            self._virtuel = max(0.0, self._virtuel - utilise) + increment
        return coup

    def _fixer_budget(self, restant, increment, coups_a_jouer, coup_numero) -> None:
        """Le budget du coup, d'apres la pendule. La v1 : un seul budget."""
        self.budget_temps = temps_pour(restant, increment, coups_a_jouer, coup_numero)

    def _sans_pendule(self) -> None:
        """Appele quand le budget est impose de l'exterieur (UCI movetime, nodes,
        infinite, reflexion sur le temps adverse)."""

    def reprendre_la_main(self, ecoule: float, restant: float, increment: float = 0.0,
                          coups_a_jouer: Optional[int] = None, coup_numero: int = 1) -> None:
        """Reflexion sur le temps adverse : l'adversaire a joue le coup prevu
        (UCI `ponderhit`). La recherche continue, mais avec la vraie pendule
        a partir de maintenant ; le temps deja passe a reflechir etait gratuit."""
        self._fixer_budget(restant, increment, coups_a_jouer, coup_numero)
        self.budget_temps += ecoule

    def description_budget(self) -> str:
        if self.budget_noeuds is not None or self.budget_temps is None:
            return super().description_budget()
        return "%.1f s (pendule)" % self.budget_temps


class PenduleEngine2(PenduleEngine):
    """La meme pendule, mais qui ose depenser son temps.

    Mesure sur Lichess : la v1 finit ses parties avec pres de deux minutes
    inutilisees. En cause, la regle de l'etape 7 : ne jamais commencer une
    iteration apres 40 % du temps prevu. Prudente, mais aveugle.

    La v2 a deux limites au lieu d'une :

    - un budget **souple** (le temps prevu par `temps_pour`) : passe ce temps,
      on ne commence plus de nouvelle profondeur ;
    - un budget **dur** (trois fois plus, sans jamais depasser le quart du
      temps restant) : la limite absolue, ou l'on interrompt tout.

    Et avant de commencer une profondeur, elle **predit** son cout : la
    profondeur precedente, multipliee par le rapport observe entre les deux
    dernieres (entre 2 et 8). Si la prevision tient dans le budget dur, on y va.
    Sinon, s'il reste au moins la moitie du temps prevu, on la commence quand
    meme et on s'arrete au budget souple : un coup qui bat l'ancien meilleur est
    garde, et tout ce qui a ete calcule reste dans la table pour la suite.
    """

    name = "Transposition v6 · pendule v2"
    etiquette = "table de transposition, pendule v2"
    FACTEUR_DUR = 3.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._doux: Optional[float] = None
        self._durees = []

    def choose_move(self, board: chess.Board, report=None) -> chess.Move:
        self._durees = []
        return super().choose_move(board, report)

    def _fixer_budget(self, restant, increment, coups_a_jouer, coup_numero) -> None:
        doux = temps_pour(restant, increment, coups_a_jouer, coup_numero)
        plafond = max(doux, (restant - MARGE) / 4)
        self._doux = doux
        self._dur = min(self.FACTEUR_DUR * doux, plafond)
        self.budget_temps = self._dur

    def _sans_pendule(self) -> None:
        self._doux = None

    def reprendre_la_main(self, ecoule, restant, increment=0.0, coups_a_jouer=None, coup_numero=1):
        super().reprendre_la_main(ecoule, restant, increment, coups_a_jouer, coup_numero)
        self._doux += ecoule
        self._dur += ecoule

    def _racine(self, board, profondeur, coups, partiel):
        debut = time.perf_counter()
        resultat = super()._racine(board, profondeur, coups, partiel)
        self._durees.append(time.perf_counter() - debut)
        return resultat

    def prevision(self) -> float:
        """Le temps que devrait prendre la prochaine profondeur."""
        if not self._durees:
            return 0.0
        facteur = 4.0
        if len(self._durees) >= 2 and self._durees[-2] > 0.005:
            facteur = min(8.0, max(2.0, self._durees[-1] / self._durees[-2]))
        return self._durees[-1] * facteur

    def _budget_presque_vide(self) -> bool:
        if self._doux is None or self.budget_temps is None:
            return super()._budget_presque_vide()
        if self.budget_noeuds is not None and self.nodes >= self.budget_noeuds:
            return True
        ecoule = self._ecoule()
        if ecoule >= self._doux:
            return True
        if ecoule + self.prevision() <= self._dur:
            # elle devrait finir avant la limite dure : on y va
            self.budget_temps = self._dur
            return False
        if ecoule < 0.5 * self._doux:
            # elle ne finira pas, mais il reste au moins la moitie du temps
            # prevu : on la commence quand meme, et on s'arrete au budget
            # souple. Le travail n'est pas perdu : un coup qui bat l'ancien
            # meilleur est garde, et la table sert au coup suivant.
            self.budget_temps = self._doux
            return False
        return True
