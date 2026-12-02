"""Retrouver le coup joue a partir des cases qui ont change.

Ce module ne regarde aucune image : il recoit 64 scores de changement (voir
`changements.py`) et la position avant le coup. C'est ce qui le rend
reutilisable tel quel par le futur echiquier automatique, quelle que soit la
facon de mesurer les changements.

Chaque coup legal touche des cases bien precises :

    coup simple, capture         2 cases (depart, arrivee)
    roque                        4 cases (roi et tour, depart et arrivee)
    prise en passant             3 cases (depart, arrivee, pion pris)
    promotion                    2 cases (comme un coup simple)

Les quatre promotions d'un meme pion touchent les memes cases : la camera ne
peut pas les distinguer. On les regroupe en un seul candidat, joue en dame par
defaut, et c'est a toi de dire si tu as pris une autre piece.

Pour chaque candidat, deux questions :
  - les cases attendues ont-elles **toutes** change ? (la plus faible compte)
  - une case **non attendue** a-t-elle change ? (la plus forte compte)

Une case voisine d'une case attendue compte a moitie : une piece haute penche
sur l'image et deborde sur sa voisine.

On ne devine jamais en silence : si le meilleur candidat n'est pas net, ou si
le deuxieme le talonne, la decision est "incertaine" et on te demande.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional

import chess
import numpy as np

from .changements import SEUIL_CHANGEMENT

#: Plus de cases changees que ca : une main ou un bras est encore dans l'image.
MAX_CASES_CHANGEES = 8

#: Une case voisine d'une case attendue compte pour cette fraction.
POIDS_VOISINE = 0.5

#: Seuils de decision, en unites de SEUIL_CHANGEMENT.
MIN_ATTENDU = 1.0          # chaque case attendue doit avoir change au moins de ca
MAX_INEXPLIQUE = 0.7       # aucune autre case ne doit avoir change plus que ca
MIN_ECART = 0.5            # avance minimale sur le deuxieme candidat

#: Combien de candidats on te propose quand la detection n'est pas sure.
NB_CANDIDATS_DEMANDE = 5

PIECES_PROMOTION = {chess.QUEEN: "dame", chess.ROOK: "tour",
                    chess.BISHOP: "fou", chess.KNIGHT: "cavalier"}


def cases_touchees(board: chess.Board, coup: chess.Move) -> FrozenSet[chess.Square]:
    """Les cases dont le contenu change quand on joue `coup` dans `board`."""
    cases = {coup.from_square, coup.to_square}
    if board.is_castling(coup):
        # python-chess code le roque comme "le roi va en g1/c1" (e1g1), ou en
        # Chess960 comme "le roi prend sa tour". On retrouve la tour en jouant
        # le coup : ce sont les cases dont le contenu a change.
        apres = board.copy(stack=False)
        apres.push(coup)
        cases = {sq for sq in chess.SQUARES if board.piece_at(sq) != apres.piece_at(sq)}
    elif board.is_en_passant(coup):
        # Le pion pris n'est pas sur la case d'arrivee : il est a cote du
        # pion qui prend, sur sa rangee de depart.
        cases.add(chess.square(chess.square_file(coup.to_square),
                               chess.square_rank(coup.from_square)))
    return frozenset(cases)


def _voisines(cases: FrozenSet[chess.Square]) -> FrozenSet[chess.Square]:
    autour = set()
    for sq in cases:
        f, r = chess.square_file(sq), chess.square_rank(sq)
        for df in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if 0 <= f + df < 8 and 0 <= r + dr < 8:
                    autour.add(chess.square(f + df, r + dr))
    return frozenset(autour - set(cases))


@dataclass
class Candidat:
    """Un coup legal (ou un groupe de promotions), et son accord avec l'image."""

    coups: List[chess.Move]              #: 1 coup, ou les 4 promotions d'un pion
    cases: FrozenSet[chess.Square]       #: les cases que ce coup doit changer
    plus_faible: float = 0.0             #: le changement le plus faible parmi les cases attendues
    inexplique: float = 0.0              #: le plus fort changement ailleurs (pondere)
    note: float = 0.0                    #: plus_faible (plafonne) - inexplique

    @property
    def promotion(self) -> bool:
        return len(self.coups) > 1

    def coup(self, piece: int = chess.QUEEN) -> chess.Move:
        """Le coup a jouer ; pour une promotion, la piece choisie (dame par defaut)."""
        if not self.promotion:
            return self.coups[0]
        return next(c for c in self.coups if c.promotion == piece)

    def san(self, board: chess.Board) -> str:
        texte = board.san(self.coup())
        return texte + " (promotion : dame par defaut)" if self.promotion else texte


@dataclass
class Decision:
    """Ce que la detection conclut. `coup` n'est rempli que si elle est sure."""

    candidats: List[Candidat]
    sure: bool
    raison: str
    changees: List[chess.Square] = field(default_factory=list)
    force: Optional[np.ndarray] = None   #: les 64 changements, en unites de seuil

    @property
    def meilleur(self) -> Optional[Candidat]:
        return self.candidats[0] if self.candidats else None

    @property
    def coup(self) -> Optional[chess.Move]:
        """Le coup reconnu (dame en cas de promotion), ou None s'il faut demander."""
        return self.meilleur.coup() if self.sure and self.meilleur else None

    @property
    def rien(self) -> bool:
        """Aucune case n'a change : personne n'a joue."""
        return not self.changees


def regrouper(board: chess.Board) -> List[Candidat]:
    """Les coups legaux, regroupes par cases touchees (les promotions ensemble)."""
    groupes: Dict[FrozenSet[chess.Square], List[chess.Move]] = {}
    for coup in board.legal_moves:
        groupes.setdefault(cases_touchees(board, coup), []).append(coup)
    return [Candidat(coups=coups, cases=cases) for cases, coups in groupes.items()]


def analyser(board: chess.Board, scores: np.ndarray,
             seuil: float = SEUIL_CHANGEMENT) -> Decision:
    """Classe les coups legaux selon leur accord avec les changements mesures."""
    force = np.asarray(scores, dtype=np.float32) / seuil
    changees = [sq for sq in chess.SQUARES if force[sq] >= MIN_ATTENDU]

    candidats = regrouper(board)
    for c in candidats:
        c.plus_faible = float(min(force[sq] for sq in c.cases))
        voisines = _voisines(c.cases)
        ailleurs = [force[sq] * (POIDS_VOISINE if sq in voisines else 1.0)
                    for sq in chess.SQUARES if sq not in c.cases]
        c.inexplique = float(max(ailleurs)) if ailleurs else 0.0
        # Au-dela de 2 seuils, une case a "franchement" change : plus ne
        # prouve rien de plus (une piece blanche sur case bleue n'est pas un
        # meilleur coup qu'une piece bleue sur case bleue).
        c.note = min(c.plus_faible, 2.0) - c.inexplique
    candidats.sort(key=lambda c: c.note, reverse=True)

    decision = Decision(candidats=candidats, sure=False, raison="",
                        changees=changees, force=force)
    if not candidats:
        decision.raison = "aucun coup legal (partie terminee)"
    elif not changees:
        decision.raison = "aucune case n'a change"
    elif len(changees) > MAX_CASES_CHANGEES:
        decision.raison = "%d cases changees : une main est encore au-dessus du plateau ?" % len(changees)
    else:
        m = candidats[0]
        ecart = m.note - candidats[1].note if len(candidats) > 1 else float("inf")
        complets = [c for c in candidats if c.plus_faible >= MIN_ATTENDU]
        if m.plus_faible < MIN_ATTENDU and complets:
            # Un coup explique bien ses cases, mais d'autres ont change aussi.
            decision.raison = "une case a change sans raison (%s)" % _case_inexpliquee(complets[0], force)
        elif m.plus_faible < MIN_ATTENDU:
            decision.raison = "aucun coup legal n'explique ces changements"
        elif m.inexplique > MAX_INEXPLIQUE:
            decision.raison = "une case a change sans raison (%s)" % _case_inexpliquee(m, force)
        elif ecart < MIN_ECART:
            decision.raison = "deux coups possibles, trop proches"
        else:
            decision.sure = True
            decision.raison = "ok"
    if not decision.sure:
        # On va te demander : en tete de liste, les coups dont toutes les
        # cases ont change (une main qui traine ailleurs ne doit pas cacher
        # le bon coup en 5e position).
        candidats.sort(key=lambda c: (min(c.plus_faible, 2.0), c.note), reverse=True)
    return decision


def _case_inexpliquee(c: Candidat, force: np.ndarray) -> str:
    voisines = _voisines(c.cases)
    meilleure = max((sq for sq in chess.SQUARES if sq not in c.cases),
                    key=lambda sq: force[sq] * (POIDS_VOISINE if sq in voisines else 1.0))
    return chess.square_name(meilleure)
