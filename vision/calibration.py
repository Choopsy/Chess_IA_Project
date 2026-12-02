"""La calibration : ou est l'echiquier dans l'image, et dans quel sens.

Quatre coins cliques suffisent. Une transformation de perspective (une
*homographie*, une matrice 3x3) envoie ces quatre points sur les coins d'un
carre : on obtient la *vue de dessus*, ou chaque case est un carre de
`taille_vue / 8` pixels, quel que soit l'angle de la webcam.

Reste le sens du plateau. On le decrit par deux coins de la vue de dessus :
celui ou se trouve a1, et celui ou se trouve h1. Ces deux coins suffisent a
couvrir les quatre rotations (de quel cote sont les Blancs ?) et le miroir
(certaines webcams retournent l'image).

Ce module n'ouvre aucune fenetre : la boucle de jeu et le futur echiquier
automatique s'en servent tels quels.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

import chess
import cv2
import numpy as np

VERSION = 1

#: Les quatre coins, dans l'ordre ou on les range : sens des aiguilles d'une
#: montre en partant d'en haut a gauche.
COINS = ["haut-gauche", "haut-droite", "bas-droite", "bas-gauche"]

#: La case de la vue de dessus (colonne, ligne) qui touche chaque coin.
#: Colonne 0 = a gauche, ligne 0 = en haut.
COIN_CELLULE = {
    "haut-gauche": (0, 0),
    "haut-droite": (7, 0),
    "bas-droite": (7, 7),
    "bas-gauche": (0, 7),
}

#: Un quart de tour dans le sens des aiguilles d'une montre.
QUART_DE_TOUR = {
    "haut-gauche": "haut-droite",
    "haut-droite": "bas-droite",
    "bas-droite": "bas-gauche",
    "bas-gauche": "haut-gauche",
}

COTES = ["bas", "gauche", "haut", "droite"]

Point = Tuple[float, float]


# ---------------------------------------------------------------------------
# Le sens du plateau

def _voisins(c1: Tuple[int, int], c2: Tuple[int, int]) -> bool:
    """Deux coins voisins partagent un bord : une seule coordonnee differe."""
    return (c1[0] == c2[0]) != (c1[1] == c2[1])


def axes(a1: str, h1: str) -> Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]:
    """Origine (case a1), pas d'une colonne (a->b), pas d'une rangee (1->2)."""
    if a1 not in COIN_CELLULE or h1 not in COIN_CELLULE:
        raise ValueError("Coin inconnu : %s / %s (attendu : %s)" % (a1, h1, ", ".join(COINS)))
    pa, ph = COIN_CELLULE[a1], COIN_CELLULE[h1]
    if not _voisins(pa, ph):
        raise ValueError("a1 (%s) et h1 (%s) doivent etre sur le meme bord" % (a1, h1))
    # a8 : l'autre coin voisin de a1.
    a8 = next(c for c in COINS if c not in (a1, h1) and _voisins(COIN_CELLULE[c], pa))
    p8 = COIN_CELLULE[a8]
    pas_colonne = ((ph[0] - pa[0]) // 7, (ph[1] - pa[1]) // 7)
    pas_rangee = ((p8[0] - pa[0]) // 7, (p8[1] - pa[1]) // 7)
    return pa, pas_colonne, pas_rangee


def cellule_de(case: chess.Square, a1: str, h1: str) -> Tuple[int, int]:
    """(colonne, ligne) de la vue de dessus ou se trouve `case`."""
    origine, dc, dr = axes(a1, h1)
    f, r = chess.square_file(case), chess.square_rank(case)
    return (origine[0] + f * dc[0] + r * dr[0],
            origine[1] + f * dc[1] + r * dr[1])


def tourner(a1: str, h1: str) -> Tuple[str, str]:
    """Le meme plateau, tourne d'un quart de tour (sens horaire)."""
    return QUART_DE_TOUR[a1], QUART_DE_TOUR[h1]


def miroir(a1: str, h1: str) -> Tuple[str, str]:
    """Le meme plateau vu dans un miroir : a1 et h1 echangent leur place."""
    return h1, a1


def cote_blancs(a1: str, h1: str) -> str:
    """Le bord de la vue de dessus ou sont les Blancs : bas, haut, gauche, droite."""
    for cote in COTES:
        if cote in a1.split("-") and cote in h1.split("-"):
            return cote
    raise ValueError("a1 et h1 ne sont pas sur un meme bord")


def orientation_pour(cote: str, en_miroir: bool = False) -> Tuple[str, str]:
    """(a1, h1) quand les Blancs sont du cote `cote` de la vue de dessus."""
    a1, h1 = "bas-gauche", "bas-droite"         # vue classique, depuis les Blancs
    for _ in range(4):
        if cote_blancs(a1, h1) == cote:
            return miroir(a1, h1) if en_miroir else (a1, h1)
        a1, h1 = tourner(a1, h1)
    raise ValueError("Cote inconnu : %s (attendu : %s)" % (cote, ", ".join(COTES)))


# ---------------------------------------------------------------------------
# Les coins cliques

def ordonner_coins(points: Sequence[Point]) -> List[Point]:
    """Range 4 points cliques dans n'importe quel ordre : HG, HD, BD, BG.

    On trie par angle autour du centre (dans une image, y descend : l'angle
    croissant tourne dans le sens des aiguilles d'une montre), puis on
    commence par le point le plus en haut a gauche.
    """
    if len(points) != 4:
        raise ValueError("Il faut exactement 4 coins, pas %d" % len(points))
    pts = np.array(points, dtype=float)
    centre = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0])
    pts = pts[np.argsort(angles)]
    debut = int(np.argmin(pts[:, 0] + pts[:, 1]))
    pts = np.roll(pts, -debut, axis=0)
    return [(float(x), float(y)) for x, y in pts]


# ---------------------------------------------------------------------------
# La calibration elle-meme

@dataclass
class Calibration:
    """Tout ce qu'il faut pour passer de l'image de la webcam aux cases."""

    coins_image: List[Point]                    #: HG, HD, BD, BG, en pixels de l'image
    taille_image: Tuple[int, int]               #: (largeur, hauteur) de l'image calibree
    taille_vue: int = 800                       #: cote de la vue de dessus, en pixels
    a1: str = "bas-gauche"                      #: coin de la vue de dessus ou est a1
    h1: str = "bas-droite"                      #: coin de la vue de dessus ou est h1
    source: str = ""                            #: d'ou venait l'image (pour memoire)
    methode_orientation: str = "manuel"         #: "auto" ou "manuel"
    confiance_orientation: Optional[float] = None
    cree_le: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def __post_init__(self):
        self.coins_image = ordonner_coins(self.coins_image)
        self.taille_image = (int(self.taille_image[0]), int(self.taille_image[1]))
        axes(self.a1, self.h1)                  # leve une erreur si le sens est absurde
        self._h = None
        self._h_inv = None

    # -- La transformation de perspective --------------------------------

    @property
    def homographie(self) -> np.ndarray:
        """Matrice 3x3 : pixel de l'image -> pixel de la vue de dessus."""
        if self._h is None:
            n = self.taille_vue
            source = np.array(self.coins_image, dtype=np.float32)
            cible = np.array([(0, 0), (n, 0), (n, n), (0, n)], dtype=np.float32)
            self._h = cv2.getPerspectiveTransform(source, cible)
        return self._h

    @property
    def homographie_inverse(self) -> np.ndarray:
        """Matrice 3x3 : pixel de la vue de dessus -> pixel de l'image."""
        if self._h_inv is None:
            self._h_inv = np.linalg.inv(self.homographie)
        return self._h_inv

    def redresser(self, image: np.ndarray) -> np.ndarray:
        """La vue de dessus : un carre de `taille_vue` pixels, 8 x 8 cases."""
        self._verifier_taille(image)
        n = self.taille_vue
        return cv2.warpPerspective(image, self.homographie, (n, n), flags=cv2.INTER_LINEAR)

    def vers_image(self, points_vue: Sequence[Point]) -> np.ndarray:
        """Points de la vue de dessus -> points de l'image d'origine."""
        pts = np.array(points_vue, dtype=np.float32).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.homographie_inverse).reshape(-1, 2)

    def vers_vue(self, points_image: Sequence[Point]) -> np.ndarray:
        """Points de l'image d'origine -> points de la vue de dessus."""
        pts = np.array(points_image, dtype=np.float32).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.homographie).reshape(-1, 2)

    # -- Les cases ---------------------------------------------------------

    @property
    def taille_case(self) -> float:
        return self.taille_vue / 8

    def cellule(self, case: chess.Square) -> Tuple[int, int]:
        """(colonne, ligne) de la case dans la vue de dessus."""
        return cellule_de(case, self.a1, self.h1)

    def case_en(self, colonne: int, ligne: int) -> chess.Square:
        """La case qui se trouve a (colonne, ligne) dans la vue de dessus."""
        return self._table_inverse()[(colonne, ligne)]

    def rect_case(self, case: chess.Square, marge: float = 0.0) -> Tuple[int, int, int, int]:
        """(x0, y0, x1, y1) de la case dans la vue de dessus.

        `marge` (0 a 0,5) retire une fraction du cote sur chaque bord : utile
        pour ne mesurer que l'interieur d'une case, loin des lignes.
        """
        c = self.taille_case
        col, lig = self.cellule(case)
        m = c * marge
        return (int(round(col * c + m)), int(round(lig * c + m)),
                int(round((col + 1) * c - m)), int(round((lig + 1) * c - m)))

    def centre_case(self, case: chess.Square) -> Point:
        """Centre de la case dans la vue de dessus."""
        col, lig = self.cellule(case)
        c = self.taille_case
        return ((col + 0.5) * c, (lig + 0.5) * c)

    def polygone_case(self, case: chess.Square) -> np.ndarray:
        """Les 4 coins de la case dans l'image d'origine (pour dessiner)."""
        x0, y0, x1, y1 = self.rect_case(case)
        return self.vers_image([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

    def _table_inverse(self) -> Dict[Tuple[int, int], chess.Square]:
        cle = (self.a1, self.h1)
        if getattr(self, "_inverse_pour", None) != cle:
            self._inverse = {self.cellule(sq): sq for sq in chess.SQUARES}
            self._inverse_pour = cle
        return self._inverse

    # -- Le sens -----------------------------------------------------------

    @property
    def cote_blancs(self) -> str:
        return cote_blancs(self.a1, self.h1)

    def orienter(self, a1: str, h1: str, methode: str = "manuel",
                 confiance: Optional[float] = None) -> None:
        axes(a1, h1)
        self.a1, self.h1 = a1, h1
        self.methode_orientation = methode
        self.confiance_orientation = confiance

    # -- Changement de resolution -----------------------------------------

    def pour_taille(self, largeur: int, hauteur: int) -> "Calibration":
        """La meme calibration pour une image d'une autre resolution.

        Pratique si la webcam a ete calibree en 1280x720 et qu'on la relit en
        640x360 : les coins suivent, a l'echelle.
        """
        if (largeur, hauteur) == self.taille_image:
            return self
        sx = largeur / self.taille_image[0]
        sy = hauteur / self.taille_image[1]
        return Calibration(
            coins_image=[(x * sx, y * sy) for x, y in self.coins_image],
            taille_image=(largeur, hauteur), taille_vue=self.taille_vue,
            a1=self.a1, h1=self.h1, source=self.source,
            methode_orientation=self.methode_orientation,
            confiance_orientation=self.confiance_orientation, cree_le=self.cree_le)

    def _verifier_taille(self, image: np.ndarray) -> None:
        hauteur, largeur = image.shape[:2]
        if (largeur, hauteur) != self.taille_image:
            raise ValueError(
                "Image de %dx%d, calibration faite sur %dx%d : utilise "
                "calibration.pour_taille(%d, %d)" % (largeur, hauteur, *self.taille_image,
                                                     largeur, hauteur))

    # -- Fichier JSON ------------------------------------------------------

    def vers_dict(self) -> dict:
        return {
            "version": VERSION,
            "cree_le": self.cree_le,
            "source": self.source,
            "taille_image": list(self.taille_image),
            "coins_image": [[round(x, 2), round(y, 2)] for x, y in self.coins_image],
            "taille_vue_dessus": self.taille_vue,
            "orientation": {"a1": self.a1, "h1": self.h1, "blancs": self.cote_blancs},
            "detection_orientation": {
                "methode": self.methode_orientation,
                "confiance": (None if self.confiance_orientation is None
                              else round(self.confiance_orientation, 3)),
            },
            # Redondante (on la recalcule depuis les coins), mais pratique a
            # lire, et utilisable telle quelle par un autre programme.
            "homographie": [[round(float(v), 8) for v in ligne] for ligne in self.homographie],
        }

    @classmethod
    def depuis_dict(cls, d: dict) -> "Calibration":
        if d.get("version") != VERSION:
            raise ValueError("Version de calibration inconnue : %r" % d.get("version"))
        detection = d.get("detection_orientation", {})
        return cls(
            coins_image=[tuple(p) for p in d["coins_image"]],
            taille_image=tuple(d["taille_image"]),
            taille_vue=int(d.get("taille_vue_dessus", 800)),
            a1=d["orientation"]["a1"], h1=d["orientation"]["h1"],
            source=d.get("source", ""),
            methode_orientation=detection.get("methode", "manuel"),
            confiance_orientation=detection.get("confiance"),
            cree_le=d.get("cree_le", ""))

    def sauver(self, chemin: str) -> None:
        dossier = os.path.dirname(chemin)
        if dossier:
            os.makedirs(dossier, exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(self.vers_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def charger(cls, chemin: str) -> "Calibration":
        with open(chemin, encoding="utf-8") as f:
            return cls.depuis_dict(json.load(f))

    def resume(self) -> str:
        conf = ("" if self.confiance_orientation is None
                else ", confiance %.2f" % self.confiance_orientation)
        return ("Blancs en %s (a1 %s, h1 %s ; %s%s)"
                % (self.cote_blancs, self.a1, self.h1, self.methode_orientation, conf))


#: Ou les scripts rangent la calibration par defaut.
CHEMIN_DEFAUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "donnees", "calibration.json")
