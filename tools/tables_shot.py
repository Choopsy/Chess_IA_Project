"""Dessine les tables de position, telles que le moteur les lit.

    python tools/tables_shot.py [dossier_de_sortie]

Une case colorée par case de l'échiquier : rouge quand la table penalise, bleu
quand elle recompense, gris quand elle est indifferente. Toutes les tables
partagent la meme echelle, donc les panneaux sont comparables entre eux.

Le bleu et le rouge plutot que le vert et le rouge : c'est la paire que les
daltoniens distinguent, et la seule qui donne un milieu neutre credible.

Les valeurs sont lues directement dans `engine/evaluation.py` : si on retouche
une table, l'image suit.
"""

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame

from engine.evaluation import CAVALIER, DAME, FOU, PION, ROI_FINALE, ROI_MILIEU, TOUR
from ui import theme

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "shots")

CANVAS = (1920, 1080)
SURFACE = (14, 16, 20)
PANNEAU = (32, 35, 42)
BORDURE = (70, 77, 92)
NEUTRE = (56, 56, 53)        # le milieu : ni bonus ni malus
NEGATIF = (208, 59, 59)
POSITIF = (57, 135, 229)
ECHELLE = 50                 # meme echelle pour toutes les tables

CASE = 44
PANNEAUX = [
    ("Pion", PION, "il veut avancer"),
    ("Cavalier", CAVALIER, "il fuit les bords"),
    ("Fou", FOU, "il veut les grandes diagonales"),
    ("Tour", TOUR, "elle veut la 7e rangée"),
    ("Dame", DAME, "elle veut le centre, sans excès"),
    ("Roi, milieu de partie", ROI_MILIEU, "il se cache derrière ses pions"),
    ("Roi, finale", ROI_FINALE, "il monte au centre et participe"),
]


def couleur(valeur: int):
    if valeur == 0:
        return NEUTRE
    pole = POSITIF if valeur > 0 else NEGATIF
    part = min(1.0, abs(valeur) / ECHELLE)
    return tuple(int(NEUTRE[i] + (pole[i] - NEUTRE[i]) * part) for i in range(3))


def dessiner_table(surface, table, x, y):
    """La table est ecrite dans l'ordre de lecture : rangee 8 en haut."""
    for index, valeur in enumerate(table):
        colonne, ligne = index % 8, index // 8
        rect = pygame.Rect(x + colonne * CASE, y + ligne * CASE, CASE - 2, CASE - 2)
        pygame.draw.rect(surface, couleur(valeur), rect, border_radius=3)
        if valeur:
            theme.text(surface, "%+d" % valeur, rect.center, 13,
                       (245, 245, 245), anchor="center")
    for ligne in range(8):
        theme.text(surface, str(8 - ligne), (x - 10, y + ligne * CASE + CASE // 2 - 1),
                   12, theme.TEXT_DIM, anchor="midright")
    for colonne in range(8):
        theme.text(surface, "abcdefgh"[colonne],
                   (x + colonne * CASE + CASE // 2 - 1, y + 8 * CASE + 4), 12,
                   theme.TEXT_DIM, anchor="midtop")


def main():
    pygame.init()
    pygame.display.set_mode((10, 10))
    os.makedirs(OUT, exist_ok=True)

    surface = pygame.Surface(CANVAS)
    surface.fill(SURFACE)

    theme.text(surface, "Les tables de position, vues du côté des blancs",
               (60, 40), 32, theme.TEXT, bold=True)
    theme.text(surface, "Un bonus ou un malus en centipions pour chaque case. "
                        "Même échelle partout, donc les panneaux se comparent.",
               (60, 84), 19, theme.TEXT_DIM)

    largeur_table = 8 * CASE
    colonnes = 4
    marge = 60
    ecart = (CANVAS[0] - 2 * marge - colonnes * largeur_table) // (colonnes - 1)

    for index, (nom, table, remarque) in enumerate(PANNEAUX):
        col, row = index % colonnes, index // colonnes
        x = marge + col * (largeur_table + ecart)
        y = 170 + row * 430
        fond = pygame.Rect(x - 26, y - 56, largeur_table + 44, 8 * CASE + 92)
        pygame.draw.rect(surface, PANNEAU, fond, border_radius=12)
        if "Roi" in nom:
            pygame.draw.rect(surface, BORDURE, fond, width=1, border_radius=12)
        theme.text(surface, nom, (x - 10, y - 46), 21, theme.TEXT, bold=True)
        theme.text(surface, remarque, (x - 10, y - 22), 15, theme.TEXT_DIM)
        dessiner_table(surface, table, x, y)

    # --- legende : l'echelle divergente, dans l'emplacement libre -----------
    lx = marge + 3 * (largeur_table + ecart)
    ly = 170 + 430
    disponible = CANVAS[0] - marge - lx
    fond = pygame.Rect(lx - 26, ly - 56, disponible + 26, 8 * CASE + 92)
    pygame.draw.rect(surface, PANNEAU, fond, border_radius=12)
    theme.text(surface, "Lecture de l'échelle", (lx - 10, ly - 46), 21, theme.TEXT, bold=True)

    barre = pygame.Rect(lx - 10, ly + 10, disponible - 24, 28)
    for pas in range(barre.width):
        valeur = -ECHELLE + 2 * ECHELLE * pas / barre.width
        pygame.draw.line(surface, couleur(int(valeur)),
                         (barre.x + pas, barre.y), (barre.x + pas, barre.bottom))
    pygame.draw.rect(surface, BORDURE, barre, width=1)
    theme.text(surface, "mauvaise case", (barre.x, barre.y - 22), 15, theme.TEXT_DIM)
    theme.text(surface, "bonne case", (barre.right, barre.y - 22), 15, theme.TEXT_DIM,
               anchor="topright")
    for valeur, position, ancre in ((-ECHELLE, 0.0, "topleft"), (0, 0.5, "midtop"),
                                    (ECHELLE, 1.0, "topright")):
        theme.text(surface, "%+d" % valeur if valeur else "0",
                   (barre.x + int(position * barre.width), barre.bottom + 8), 15,
                   theme.TEXT_DIM, anchor=ancre)

    for ligne, texte in enumerate([
        "Un cavalier en a1 vaut 50 centipions",
        "de moins qu'au centre : un demi-pion,",
        "pour la même pièce.",
        "",
        "Le moteur n'a aucune notion de",
        "« développement ». Il a ces nombres.",
        "",
        "Les deux tables du roi sont opposées,",
        "et c'est ce basculement qui fait mater",
        "en finale : le score étant une",
        "différence, pousser le roi adverse loin",
        "du centre rapporte.",
    ]):
        theme.text(surface, texte, (lx - 10, ly + 76 + ligne * 26), 16,
                   theme.TEXT if ligne in (0, 7) else theme.TEXT_DIM)

    chemin = os.path.join(OUT, "30_tables_position.png")
    pygame.image.save(surface, chemin)
    print("->", os.path.basename(chemin))


if __name__ == "__main__":
    main()
