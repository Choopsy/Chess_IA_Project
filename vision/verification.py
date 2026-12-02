"""Le plateau correspond-il a la position que le programme croit connaitre ?

Le suivi ne reconnait pas les pieces : il part d'une position connue et ne
regarde que les cases qui changent. Si le vrai plateau est mal range au depart,
ou si un coup a ete mal compris, tout ce qui suit est faux. Ce module verifie
donc, case par case, ce qu'on sait voir de facon fiable :

    vide, piece blanche, ou piece noire (bleue sur notre plateau)

Il ne distingue pas un roi d'une dame, ni un fou d'un pion : deux pieces de
meme couleur echangees passent inapercues. C'est pour ca que l'ecran de
depart rappelle de verifier le roi et la dame a l'oeil.

**Comment.** Pour chaque case, on mesure quelques nombres sur sa vue de
dessus : la couleur du centre (Lab), son contraste avec le pourtour de la
case, sa texture (les contours nets d'une piece, les reflets d'une piece
vernie). On n'impose aucune couleur : le programme apprend sur l'image
elle-meme a quoi ressemblent, sur **ce** plateau et sous **cette** lumiere,
une case claire vide, une case foncee vide, une piece blanche sur case claire,
etc. Pour chacun de ces 6 groupes, il prend la mediane des cases qui devraient
en faire partie : une ou deux pieces mal placees ne la faussent pas.

Ensuite, chaque case est comparee aux 3 contenus possibles sur sa couleur de
case. Si elle ressemble nettement plus a un autre contenu qu'a celui attendu
(un ecart de `SEUIL_ANOMALIE`), c'est une anomalie.

Le modele appris au depart est garde pour toute la partie : apres chaque coup,
on peut verifier que le plateau colle toujours (l'exposition automatique de la
webcam est compensee sur les cases vides).

Le module `Edition` sert a corriger la position a la main, quand elle est
fausse : il ne depend d'aucune fenetre, ce qui permet de le tester.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import chess
import cv2
import numpy as np

from .calibration import Calibration

VIDE, BLANC, NOIR = 0, 1, 2
NOMS_CONTENU = {VIDE: "vide", BLANC: "piece blanche", NOIR: "piece noire"}

#: Une case est en anomalie si elle ressemble a un autre contenu plus qu'a
#: celui attendu, avec au moins cet ecart (distance normalisee). Sur la
#: vraie photo de depart, une position juste donne au pire 0,5 ; une piece
#: deplacee, ajoutee ou retiree donne 1 a 7.
SEUIL_ANOMALIE = 0.7

#: ... et si la distance au contenu vu ne depasse pas cette fraction de la
#: distance au contenu attendu. Sur la vraie photo, la pire vraie erreur (un
#: pion bleu absent sur case bleue) donne 0,73 ; sur les fausses photos,
#: un fou noir pris pour une piece blanche donnait 0,87.
RAPPORT_MAX = 0.8

#: Le centre mesure : on retire cette fraction du cote sur chaque bord.
MARGE_CENTRE = 0.25

#: Ecart-type minimal de chaque mesure, pour qu'aucune ne pese trop.
ECHELLE_MIN = 1.0

NB_MESURES = 8


def contenu_attendu(board: chess.Board) -> np.ndarray:
    """VIDE, BLANC ou NOIR pour chacune des 64 cases (index python-chess)."""
    contenu = np.zeros(64, dtype=np.int64)
    for sq, piece in board.piece_map().items():
        contenu[sq] = BLANC if piece.color == chess.WHITE else NOIR
    return contenu


def _parite(case: chess.Square) -> int:
    """0 pour une case foncee (comme a1), 1 pour une case claire."""
    return (chess.square_file(case) + chess.square_rank(case)) % 2


PARITES = np.array([_parite(sq) for sq in chess.SQUARES])


def mesurer(vue: np.ndarray, calib: Calibration) -> np.ndarray:
    """Les mesures de chaque case : un tableau (64, NB_MESURES).

    0-2  couleur mediane du centre (L, a, b)
    3    ecart-type de la luminosite du centre
    4    luminosite du centre moins celle du pourtour
    5    contours nets du centre (passe-haut : une case vide est unie)
    6    etendue des luminosites du centre (les reflets d'une piece vernie)
    7    ecart de teinte entre le centre et le pourtour
    """
    lab = cv2.cvtColor(cv2.GaussianBlur(vue, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    lab[:, :, 0] *= 100.0 / 255.0
    lum = lab[:, :, 0]
    contours = np.abs(lum - cv2.GaussianBlur(lum, (0, 0), calib.taille_case * 0.05))
    mesures = np.zeros((64, NB_MESURES), dtype=np.float32)
    for sq in chess.SQUARES:
        x0, y0, x1, y1 = calib.rect_case(sq, MARGE_CENTRE)
        centre = lab[y0:y1, x0:x1].reshape(-1, 3)
        X0, Y0, X1, Y1 = calib.rect_case(sq, 0.06)
        case = lab[Y0:Y1, X0:X1]
        k = int((Y1 - Y0) * 0.12)
        pourtour = np.ones(case.shape[:2], dtype=bool)
        pourtour[k:-k, k:-k] = False
        bord = case[pourtour]
        l = centre[:, 0]
        couleur = np.median(centre, axis=0)
        mesures[sq] = [
            couleur[0], couleur[1], couleur[2],
            l.std(),
            couleur[0] - np.median(bord[:, 0]),
            contours[y0:y1, x0:x1].mean(),
            np.percentile(l, 95) - np.percentile(l, 5),
            np.linalg.norm(couleur[1:] - np.median(bord[:, 1:], axis=0)),
        ]
    return mesures


@dataclass
class Anomalie:
    case: chess.Square
    attendu: int
    vu: int
    ecart: float

    def texte(self) -> str:
        return "%s : attendu %s, je vois %s" % (chess.square_name(self.case),
                                                 NOMS_CONTENU[self.attendu], NOMS_CONTENU[self.vu])

    def court(self) -> str:
        return "%s (%s ?)" % (chess.square_name(self.case),
                              {VIDE: "vide", BLANC: "blanche", NOIR: "noire"}[self.vu])


class Modele:
    """A quoi ressemblent, sur ce plateau, les 3 contenus sur les 2 couleurs de case."""

    def __init__(self, prototypes: Dict[Tuple[int, int], np.ndarray], echelle: np.ndarray):
        self.prototypes = prototypes
        self.echelle = echelle

    @classmethod
    def apprendre(cls, mesures: np.ndarray, attendu: np.ndarray) -> "Modele":
        prototypes = {}
        residus = []
        for contenu in (VIDE, BLANC, NOIR):
            for parite in (0, 1):
                groupe = mesures[(attendu == contenu) & (PARITES == parite)]
                if len(groupe) == 0:
                    continue        # ce contenu n'existe pas dans la position : on ne le verra pas
                prototypes[(contenu, parite)] = np.median(groupe, axis=0)
                if len(groupe) >= 3:
                    residus.append(np.abs(groupe - prototypes[(contenu, parite)]))
        if residus:
            # 1,4826 x mediane des ecarts : l'ecart-type, sans se laisser
            # tirer par les quelques cases fausses.
            echelle = np.median(np.vstack(residus), axis=0) * 1.4826
        else:
            echelle = np.ones(mesures.shape[1], dtype=np.float32)
        return cls(prototypes, np.maximum(echelle, ECHELLE_MIN))

    def distances(self, mesures: np.ndarray) -> np.ndarray:
        """(64, 3) : distance de chaque case a chaque contenu (inf si inconnu)."""
        d = np.full((64, 3), np.inf)
        for sq in chess.SQUARES:
            for contenu in (VIDE, BLANC, NOIR):
                proto = self.prototypes.get((contenu, PARITES[sq]))
                if proto is not None:
                    d[sq, contenu] = float(np.sqrt(np.mean(((mesures[sq] - proto) / self.echelle) ** 2)))
        return d

    def compenser(self, mesures: np.ndarray, attendu: np.ndarray) -> np.ndarray:
        """Retire le changement global de luminosite depuis l'apprentissage.

        L'exposition automatique de la webcam eclaircit ou assombrit tout le
        plateau : on mesure ce decalage sur les cases qui devraient etre vides.
        """
        ecarts = [mesures[sq, 0] - self.prototypes[(VIDE, PARITES[sq])][0]
                  for sq in chess.SQUARES
                  if attendu[sq] == VIDE and (VIDE, PARITES[sq]) in self.prototypes]
        if len(ecarts) < 4:
            return mesures
        corrigees = mesures.copy()
        corrigees[:, 0] -= float(np.median(ecarts))
        return corrigees


def verifier(vue: np.ndarray, calib: Calibration, board: chess.Board,
             modele: Optional[Modele] = None) -> Tuple[List[Anomalie], Modele]:
    """Les cases qui ne correspondent pas a `board`, les plus nettes d'abord.

    Sans `modele`, il est appris sur cette image meme (position de depart).
    Avec, on reutilise celui du depart : c'est le cas en cours de partie, ou
    il reste trop peu de pieces de chaque sorte pour en apprendre un.
    """
    attendu = contenu_attendu(board)
    mesures = mesurer(vue, calib)
    if modele is None:
        modele = Modele.apprendre(mesures, attendu)
    else:
        mesures = modele.compenser(mesures, attendu)
    d = modele.distances(mesures)
    anomalies = []
    for sq in chess.SQUARES:
        vu = int(np.argmin(d[sq]))
        ecart = float(d[sq, attendu[sq]] - d[sq, vu])
        # Il faut les deux : un ecart net, et un contenu vu nettement plus
        # proche, en proportion. Une piece loin de tous les modeles (un fou
        # noir a croix blanche, quand le modele des pieces noires a surtout
        # vu des pions) n'est pas pour autant une piece blanche.
        if vu != attendu[sq] and ecart >= SEUIL_ANOMALIE and d[sq, vu] <= RAPPORT_MAX * d[sq, attendu[sq]]:
            anomalies.append(Anomalie(sq, int(attendu[sq]), vu, ecart))
    anomalies.sort(key=lambda a: a.ecart, reverse=True)
    return anomalies, modele


def rappel_roi_dame(board: chess.Board) -> str:
    """Ce que la camera ne sait pas verifier : ou sont les rois et les dames."""
    morceaux = []
    for couleur, nom in ((chess.WHITE, "blanc"), (chess.BLACK, "noir")):
        rois = [chess.square_name(sq) for sq in board.pieces(chess.KING, couleur)]
        dames = [chess.square_name(sq) for sq in board.pieces(chess.QUEEN, couleur)]
        texte = "roi %s %s" % (nom, ", ".join(rois) or "absent")
        if dames:
            texte += ", dame%s %s" % ("s" if len(dames) > 1 else "", ", ".join(dames))
        morceaux.append(texte)
    rappel = " ; ".join(morceaux)
    if board.board_fen() == chess.Board().board_fen():
        rappel += "  (la dame sur sa couleur)"
    return rappel


# ---------------------------------------------------------------------------
# Corriger la position a la main

#: Touche -> piece, avec les initiales francaises (et anglaises en plus).
LETTRES_PIECES = {
    "p": chess.PAWN, "c": chess.KNIGHT, "n": chess.KNIGHT, "f": chess.BISHOP,
    "b": chess.BISHOP, "t": chess.ROOK, "d": chess.QUEEN, "q": chess.QUEEN,
    "r": chess.KING, "k": chess.KING,
}


class Edition:
    """La position en cours de correction.

    - `cliquer(case)` : la premiere case est selectionnee, la seconde recoit
      sa piece (les deux pieces s'echangent si la seconde est occupee) ;
    - `poser(lettre)` : pose une piece blanche sur la case selectionnee ; la
      meme lettre une seconde fois la rend noire ;
    - `vider(case)`, `changer_trait()`, puis `valider()`.
    """

    def __init__(self, board: chess.Board):
        self.board = board.copy(stack=False)
        self.board.ep_square = None
        self.selection: Optional[chess.Square] = None
        self.message = ""

    def cliquer(self, case: chess.Square) -> None:
        if self.selection is None:
            self.selection = case
            piece = self.board.piece_at(case)
            self.message = "%s selectionnee (%s). Clique la case d'arrivee, ou une lettre." % (
                chess.square_name(case), _nom_piece(piece) if piece else "vide")
            return
        if case == self.selection:
            self.selection = None
            self.message = ""
            return
        depart, arrivee = self.board.piece_at(self.selection), self.board.piece_at(case)
        self._mettre(case, depart)
        self._mettre(self.selection, arrivee)
        self.message = "%s <-> %s" % (chess.square_name(self.selection), chess.square_name(case)) \
            if arrivee and depart else "%s -> %s" % (
                chess.square_name(self.selection if depart else case),
                chess.square_name(case if depart else self.selection))
        self.selection = None

    def poser(self, lettre: str) -> bool:
        type_piece = LETTRES_PIECES.get(lettre.lower())
        if type_piece is None or self.selection is None:
            return False
        actuelle = self.board.piece_at(self.selection)
        couleur = chess.WHITE
        if actuelle is not None and actuelle.piece_type == type_piece and actuelle.color == chess.WHITE:
            couleur = chess.BLACK
        piece = chess.Piece(type_piece, couleur)
        self._mettre(self.selection, piece)
        self.message = "%s : %s" % (chess.square_name(self.selection), _nom_piece(piece))
        return True

    def vider(self, case: chess.Square) -> None:
        self._mettre(case, None)
        if self.selection == case:
            self.selection = None
        self.message = "%s videe" % chess.square_name(case)

    def changer_trait(self) -> None:
        self.board.turn = not self.board.turn
        self.message = "Trait aux %s" % ("Blancs" if self.board.turn == chess.WHITE else "Noirs")

    def _mettre(self, case: chess.Square, piece: Optional[chess.Piece]) -> None:
        if piece is None:
            self.board.remove_piece_at(case)
        else:
            self.board.set_piece_at(case, piece)
        # Un roque n'est possible que si le roi et la tour sont encore chez eux.
        self.board.castling_rights = self.board.clean_castling_rights()

    def valider(self) -> Tuple[bool, str]:
        """(ok, message). La position doit etre jouable selon les regles."""
        statut = self.board.status()
        if statut == chess.STATUS_VALID:
            return True, "Position corrigee."
        raisons = [
            (chess.STATUS_NO_WHITE_KING, "il manque le roi blanc"),
            (chess.STATUS_NO_BLACK_KING, "il manque le roi noir"),
            (chess.STATUS_TOO_MANY_KINGS, "trop de rois"),
            (chess.STATUS_PAWNS_ON_BACKRANK, "un pion sur la premiere ou la derniere rangee"),
            (chess.STATUS_OPPOSITE_CHECK, "le camp qui n'a pas le trait est en echec (J change le trait)"),
            (chess.STATUS_TOO_MANY_WHITE_PIECES, "trop de pieces blanches"),
            (chess.STATUS_TOO_MANY_BLACK_PIECES, "trop de pieces noires"),
            (chess.STATUS_TOO_MANY_WHITE_PAWNS, "trop de pions blancs"),
            (chess.STATUS_TOO_MANY_BLACK_PAWNS, "trop de pions noirs"),
            (chess.STATUS_TOO_MANY_CHECKERS, "un roi est en echec par trop de pieces"),
            (chess.STATUS_IMPOSSIBLE_CHECK, "un echec impossible"),
        ]
        texte = ", ".join(t for s, t in raisons if statut & s) or "position impossible"
        return False, "Position refusee : %s." % texte


_NOMS_PIECES = {chess.PAWN: "pion", chess.KNIGHT: "cavalier", chess.BISHOP: "fou",
                chess.ROOK: "tour", chess.QUEEN: "dame", chess.KING: "roi"}


def _nom_piece(piece: chess.Piece) -> str:
    feminin = piece.piece_type in (chess.ROOK, chess.QUEEN)
    couleur = "blanc" if piece.color == chess.WHITE else "noir"
    return "%s %s%s" % (_NOMS_PIECES[piece.piece_type], couleur, "he" if feminin and couleur == "blanc"
                        else "e" if feminin else "")
