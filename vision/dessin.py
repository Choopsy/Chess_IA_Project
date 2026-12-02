"""Dessiner la grille, le nom des cases et des bandeaux de texte.

OpenCV ne sait pas ecrire les accents (il affiche des "??") : tout texte
passe par `sans_accents` avant d'etre dessine.
"""

from __future__ import annotations

import unicodedata
from typing import Optional, Sequence, Tuple

import chess
import cv2
import numpy as np

from .calibration import Calibration

GRILLE = (0, 255, 255)          # jaune (BGR)
NOM = (255, 255, 255)
CONTOUR = (0, 0, 0)
A1 = (0, 0, 255)                # rouge
COIN = (255, 0, 255)            # magenta
POLICE = cv2.FONT_HERSHEY_SIMPLEX


#: Ce que NFKD ne sait pas ramener a de l'ASCII (le point median des noms de moteurs).
REMPLACEMENTS = {"\u00b7": "-", "\u2014": "-", "\u2013": "-", "\u2019": "'", "\u2026": "..."}


def sans_accents(texte: str) -> str:
    for avant, apres in REMPLACEMENTS.items():
        texte = texte.replace(avant, apres)
    decompose = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c))


def texte(image: np.ndarray, ecrit: str, position: Tuple[int, int], echelle: float = 0.5,
          couleur=NOM, epaisseur: int = 1) -> None:
    """Du texte lisible sur n'importe quel fond : contour noir, puis couleur.

    Le contour est le meme texte decale d'un pixel dans les 8 directions, a la
    meme epaisseur : avec OpenCV 5, l'epaisseur change aussi la largeur des
    lettres, et un contour plus epais ne tomberait plus sous le texte.
    """
    ecrit = sans_accents(ecrit)
    x, y = int(position[0]), int(position[1])
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx or dy:
                cv2.putText(image, ecrit, (x + dx, y + dy), POLICE, echelle, CONTOUR,
                            epaisseur, cv2.LINE_AA)
    cv2.putText(image, ecrit, (x, y), POLICE, echelle, couleur, epaisseur, cv2.LINE_AA)


def bandeau(image: np.ndarray, lignes: Sequence[str], en_haut: bool = False,
            couleur=NOM) -> None:
    """Quelques lignes de texte sur fond sombre, en bas (ou en haut) de l'image."""
    if not lignes:
        return
    hauteur_ligne = 22
    h = hauteur_ligne * len(lignes) + 10
    y0 = 0 if en_haut else image.shape[0] - h
    zone = image[y0:y0 + h]
    zone[:] = (zone * 0.35).astype(image.dtype)
    for i, ligne in enumerate(lignes):
        texte(image, ligne, (10, y0 + 22 + i * hauteur_ligne), 0.55, couleur)


def dessiner_grille_vue(vue: np.ndarray, calib: Calibration, noms: bool = True) -> np.ndarray:
    """La vue de dessus avec la grille, le nom des cases et a1 en rouge."""
    image = vue.copy()
    n = calib.taille_vue
    c = calib.taille_case
    # a1 en surbrillance : c'est elle qui dit si l'orientation est bonne.
    x0, y0, x1, y1 = calib.rect_case(chess.A1)
    calque = image.copy()
    cv2.rectangle(calque, (x0, y0), (x1, y1), A1, -1)
    cv2.addWeighted(calque, 0.35, image, 0.65, 0, image)
    cv2.rectangle(image, (x0, y0), (x1, y1), A1, 3)
    for i in range(9):
        p = int(round(i * c))
        cv2.line(image, (p, 0), (p, n), GRILLE, 1, cv2.LINE_AA)
        cv2.line(image, (0, p), (n, p), GRILLE, 1, cv2.LINE_AA)
    if noms:
        echelle = max(0.35, c / 160)
        for case in chess.SQUARES:
            x0, y0, _, _ = calib.rect_case(case)
            texte(image, chess.square_name(case), (x0 + 4, y0 + int(c * 0.22)), echelle)
    return image


def dessiner_grille_image(image: np.ndarray, calib: Calibration,
                          noms: bool = True) -> np.ndarray:
    """L'image d'origine avec la grille projetee : on voit si elle colle au plateau."""
    resultat = image.copy()
    n = calib.taille_vue
    c = calib.taille_case
    for i in range(9):
        p = i * c
        for a, b in (((p, 0), (p, n)), ((0, p), (n, p))):
            # Une ligne droite reste droite par homographie : deux points suffisent.
            pa, pb = calib.vers_image([a, b])
            cv2.line(resultat, tuple(int(v) for v in pa), tuple(int(v) for v in pb),
                     GRILLE, 1, cv2.LINE_AA)
    poly = calib.polygone_case(chess.A1).astype(np.int32)
    cv2.polylines(resultat, [poly], True, A1, 2, cv2.LINE_AA)
    if noms:
        centres = calib.vers_image([calib.centre_case(sq) for sq in chess.SQUARES])
        # Taille du texte : d'apres la taille apparente d'une case dans l'image.
        largeur = np.linalg.norm(np.array(calib.coins_image[1]) - np.array(calib.coins_image[0])) / 8
        echelle = max(0.3, min(0.6, largeur / 110))
        for case, (x, y) in zip(chess.SQUARES, centres):
            texte(resultat, chess.square_name(case), (x - 9 * echelle * 2, y + 5), echelle)
    return resultat


def dessiner_coins(image: np.ndarray, coins: Sequence[Tuple[float, float]],
                   echelle: float = 1.0, actif: Optional[int] = None) -> None:
    """Les coins deja cliques, numerotes, et le contour s'il y en a plusieurs."""
    pts = [(int(x * echelle), int(y * echelle)) for x, y in coins]
    if len(pts) >= 2:
        cv2.polylines(image, [np.array(pts, dtype=np.int32)], len(pts) == 4, COIN, 1, cv2.LINE_AA)
    for i, p in enumerate(pts):
        cv2.circle(image, p, 9 if i == actif else 6, COIN, 2, cv2.LINE_AA)
        texte(image, str(i + 1), (p[0] + 8, p[1] - 8), 0.5, COIN)


def loupe(image: np.ndarray, centre: Tuple[float, float], rayon: int = 40,
          taille: int = 180) -> np.ndarray:
    """Un zoom autour du curseur, pour cliquer un coin au pixel pres."""
    x, y = int(round(centre[0])), int(round(centre[1]))
    bord = cv2.copyMakeBorder(image, rayon, rayon, rayon, rayon, cv2.BORDER_CONSTANT)
    zone = bord[y:y + 2 * rayon, x:x + 2 * rayon]
    zoom = cv2.resize(zone, (taille, taille), interpolation=cv2.INTER_LINEAR)
    m = taille // 2
    cv2.line(zoom, (m, 0), (m, taille), (0, 0, 255), 1)
    cv2.line(zoom, (0, m), (taille, m), (0, 0, 255), 1)
    cv2.rectangle(zoom, (0, 0), (taille - 1, taille - 1), NOM, 1)
    return zoom
