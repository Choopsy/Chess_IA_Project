"""Fabrique de fausses photos de webcam, dont on connait la verite.

On dessine le plateau vu de dessus (avec les sprites de l'interface, `ui/`),
on le pose de travers sur une table, en perspective, avec un eclairage inegal
et du bruit. Comme c'est nous qui l'avons pose, on connait la position exacte
des quatre coins et le sens du plateau : les tests peuvent verifier que la
calibration retrouve tout ca.

    python -m vision.fausse_photo --sortie vision/donnees/fausse.jpg
    python -m vision.fausse_photo --blancs gauche --miroir --graine 7 --sortie ...
    python -m vision.fausse_photo --fen "<FEN>" --sortie ...

Le script affiche les coins, au format attendu par `calibrer --coins`.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Tuple

import chess
import cv2
import numpy as np

from .calibration import COTES, cellule_de, orientation_pour
from .source import ecrire_image

# Couleurs d'un plateau en bois (RGB) : la webcam ne verra pas le vert de l'UI.
CLAIRE = (232, 206, 160)
FONCEE = (160, 110, 70)
CADRE = (95, 60, 35)
TABLE = (85, 78, 70)


def _sprites_prets() -> None:
    """Les sprites de ui/pieces.py ont besoin d'un affichage pygame.

    Sans fenetre ouverte, on en cree une invisible (pilote "dummy").
    """
    import pygame
    if pygame.display.get_init() and pygame.display.get_surface() is not None:
        return
    ancien = os.environ.get("SDL_VIDEODRIVER")
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    try:
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_mode((1, 1))
    finally:
        if ancien is None:
            del os.environ["SDL_VIDEODRIVER"]
        else:
            os.environ["SDL_VIDEODRIVER"] = ancien


def rendre_plateau(board: chess.Board, a1: str, h1: str, case: int = 100,
                   cadre: int = 40) -> np.ndarray:
    """Le plateau vu exactement de dessus, avec un cadre en bois (image BGR)."""
    import pygame
    _sprites_prets()
    # Importe ici : on ne charge l'interface que si on fabrique une photo.
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if racine not in sys.path:
        sys.path.insert(0, racine)
    from ui.pieces import piece_surface

    n = 8 * case
    surface = pygame.Surface((n + 2 * cadre, n + 2 * cadre))
    surface.fill(CADRE)
    taille_piece = int(case * 0.9)
    for sq in chess.SQUARES:
        col, lig = cellule_de(sq, a1, h1)
        x, y = cadre + col * case, cadre + lig * case
        # a1 est foncee : (colonne + rangee) paire -> case foncee.
        foncee = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 0
        surface.fill(FONCEE if foncee else CLAIRE, (x, y, case, case))
        piece = board.piece_at(sq)
        if piece:
            sprite = piece_surface(piece, taille_piece)
            # Selon la version de SDL_image, le SVG est dessine a sa taille
            # naturelle (45 px, dans le coin) au lieu de la taille demandee :
            # on recadre ces 45 px et on les remet a l'echelle.
            boite = sprite.get_bounding_rect()
            if taille_piece > 45 and boite.right <= 45 and boite.bottom <= 45:
                sprite = pygame.transform.smoothscale(sprite.subsurface((0, 0, 45, 45)),
                                                      (taille_piece, taille_piece))
            surface.blit(sprite, sprite.get_rect(center=(x + case // 2, y + case // 2)))
    rgb = pygame.surfarray.array3d(surface).transpose(1, 0, 2)
    return np.ascontiguousarray(rgb[:, :, ::-1])


def fabriquer(board: Optional[chess.Board] = None, a1: str = "bas-gauche",
              h1: str = "bas-droite", graine: int = 0,
              taille_photo: Tuple[int, int] = (1280, 720),
              case: int = 100, cadre: int = 40, bruit: Optional[int] = None):
    """Une fausse photo de webcam.

    `graine` fixe la camera (angle, position, table) ; `bruit` fixe l'eclairage
    et le bruit du capteur. Une partie filmee = la meme graine pour toutes les
    photos, un bruit different pour chacune.

    Renvoie (photo, coins, rendu) : la photo (BGR), les 4 coins de la zone de
    jeu dans la photo (HG, HD, BD, BG de la vue de dessus) et le rendu de dessus
    sans cadre, qui est ce que la calibration doit retrouver.
    """
    board = board if board is not None else chess.Board()
    alea = np.random.default_rng(graine)
    alea_bruit = np.random.default_rng(graine if bruit is None else 1000003 * (bruit + 1) + graine)
    rendu = rendre_plateau(board, a1, h1, case, cadre)
    n = 8 * case
    largeur, hauteur = taille_photo

    # Ou poser le plateau : un trapeze (la webcam est un peu inclinee), tourne
    # de quelques degres, decale, chaque coin bouge un peu.
    cx = largeur / 2 + alea.uniform(-60, 60)
    cy = hauteur / 2 + alea.uniform(-20, 20)
    s = min(largeur, hauteur) * 0.40
    coins = np.array([(-0.85 * s, -s), (0.85 * s, -s), (s, 0.95 * s), (-s, 0.95 * s)])
    angle = np.radians(alea.uniform(-8, 8))
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    coins = coins @ rotation.T + (cx, cy) + alea.uniform(-15, 15, size=(4, 2))

    source = np.array([(cadre, cadre), (cadre + n, cadre), (cadre + n, cadre + n),
                       (cadre, cadre + n)], dtype=np.float32)
    h = cv2.getPerspectiveTransform(source, coins.astype(np.float32))

    # La table : une couleur, des taches douces.
    taches = cv2.resize(alea.uniform(-18, 18, size=(9, 16)), (largeur, hauteur),
                        interpolation=cv2.INTER_CUBIC)
    photo = np.empty((hauteur, largeur, 3), dtype=np.float32)
    photo[:] = TABLE[::-1]
    photo += taches[:, :, None]

    plateau = cv2.warpPerspective(rendu, h, (largeur, hauteur), flags=cv2.INTER_LINEAR)
    masque = cv2.warpPerspective(np.ones(rendu.shape[:2], np.float32), h, (largeur, hauteur))
    photo = photo * (1 - masque[:, :, None]) + plateau.astype(np.float32) * masque[:, :, None]

    # Une lampe d'un cote, un peu de flou, du bruit de capteur.
    gauche, droite = alea.uniform(0.8, 1.0), alea.uniform(1.0, 1.15)
    if bruit is not None:
        # D'une photo a l'autre, l'exposition automatique bouge un peu.
        exposition = alea_bruit.uniform(0.94, 1.06)
        gauche, droite = gauche * exposition, droite * exposition
    photo *= np.linspace(gauche, droite, largeur, dtype=np.float32)[None, :, None]
    photo = cv2.GaussianBlur(photo, (3, 3), 0)
    photo += alea_bruit.normal(0, 5, size=photo.shape).astype(np.float32)
    photo = np.clip(photo, 0, 255).astype(np.uint8)

    vue_parfaite = rendu[cadre:cadre + n, cadre:cadre + n].copy()
    return photo, [(float(x), float(y)) for x, y in coins], vue_parfaite


def coins_en_texte(coins: List[Tuple[float, float]]) -> str:
    return ";".join("%d,%d" % (round(x), round(y)) for x, y in coins)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="Fabrique une fausse photo de webcam.")
    p.add_argument("--sortie", required=True, help="fichier image a ecrire (.jpg, .png)")
    p.add_argument("--fen", help="position (defaut : position de depart)")
    p.add_argument("--blancs", choices=COTES, default="bas",
                   help="cote des Blancs dans la vue de dessus (defaut : bas)")
    p.add_argument("--miroir", action="store_true", help="image retournee, comme certaines webcams")
    p.add_argument("--graine", type=int, default=0, help="change l'angle, la lumiere, le bruit")
    args = p.parse_args(argv)

    board = chess.Board(args.fen) if args.fen else chess.Board()
    a1, h1 = orientation_pour(args.blancs, args.miroir)
    photo, coins, _ = fabriquer(board, a1, h1, args.graine)
    ecrire_image(args.sortie, photo)
    print("Photo ecrite : %s" % args.sortie)
    print("Blancs en %s, a1 %s, h1 %s" % (args.blancs, a1, h1))
    print('Coins : --coins "%s"' % coins_en_texte(coins))


if __name__ == "__main__":
    main()
