"""Couleurs, geometrie et polices de l'interface.

Tout ce qui est esthetique est regroupe ici : changer l'apparence du jeu ne
demande de toucher qu'a ce fichier.
"""

import pygame

# --- Couleurs de l'interface -------------------------------------------------
BG = (22, 24, 29)
PANEL = (32, 35, 42)
PANEL_SOFT = (42, 46, 56)
BORDER = (56, 61, 73)
TEXT = (233, 236, 241)
TEXT_DIM = (146, 153, 166)
ACCENT = (126, 168, 255)
GOOD = (124, 198, 130)
BAD = (226, 110, 110)

# --- Couleurs du plateau -----------------------------------------------------
LIGHT_SQ = (238, 238, 210)
DARK_SQ = (118, 150, 86)
LAST_MOVE = (246, 246, 105, 105)
SELECTED = (255, 206, 84, 140)
CHECK_GLOW = (214, 76, 76, 165)
HINT_DOT = (26, 30, 22, 95)

# --- Palette de l'evaluation (etape 6) ---------------------------------------
#: Une echelle divergente : bleu pour ce qui rapporte, rouge pour ce qui coute,
#: gris neutre au milieu. On evite le rouge/vert, illisible pour une personne
#: daltonienne -- et le gris central permet de voir d'un coup d'oeil ou la
#: table ne dit rien.
HEAT_NEUTRE = (56, 58, 66)
HEAT_NEGATIF = (208, 59, 59)
HEAT_POSITIF = (57, 135, 229)
HEAT_ECHELLE = 50          # au-dela de +/- 50 centipions, la couleur sature


def heat(valeur, echelle=HEAT_ECHELLE):
    """Couleur de la case pour une valeur de table, en centipions."""
    t = max(-1.0, min(1.0, valeur / float(echelle)))
    cible = HEAT_POSITIF if t >= 0 else HEAT_NEGATIF
    force = abs(t)
    return tuple(int(HEAT_NEUTRE[i] + force * (cible[i] - HEAT_NEUTRE[i]))
                 for i in range(3))


# --- Geometrie ---------------------------------------------------------------
#: En dessous, la fenetre devient illisible ; pygame refuse de descendre plus bas.
MIN_WIDTH, MIN_HEIGHT = 1000, 700
DEFAULT_SIZE = (1124, 744)


def initial_size():
    """La plus grande fenetre confortable sur cet ecran.

    On n'ouvre pas en vrai plein ecran par defaut : une fenetre presque pleine
    reste deplacable, et le logiciel de capture la retrouve plus facilement.
    """
    try:
        largeur, hauteur = pygame.display.get_desktop_sizes()[0]
    except Exception:
        return DEFAULT_SIZE
    if largeur < MIN_WIDTH or hauteur < MIN_HEIGHT:
        return DEFAULT_SIZE
    return (int(largeur * 0.92), int(hauteur * 0.88))


class Layout:
    """Toute la geometrie de la fenetre, recalculee a chaque redimensionnement.

    Rien n'est fige : la taille des cases se deduit de la place disponible, et
    le bloc plateau + panneau est centre. C'est ce qui permet de jouer en petite
    fenetre comme en plein ecran.
    """

    def __init__(self, width: int, height: int):
        self.width = max(MIN_WIDTH, int(width))
        self.height = max(MIN_HEIGHT, int(height))
        self.margin = 28
        self.topbar = 64
        self.status_h = 56
        self.gap = 24

        self.panel_w = int(max(360, min(480, self.width * 0.30)))
        libre_l = self.width - 2 * self.margin - self.gap - self.panel_w
        libre_h = self.height - self.topbar - self.status_h
        self.square = max(40, min(libre_l, libre_h) // 8)
        self.board = self.square * 8

        bloc = self.board + self.gap + self.panel_w
        self.board_x = max(self.margin, (self.width - bloc) // 2)
        self.board_y = self.topbar + max(0, (libre_h - self.board) // 2)
        self.panel_x = self.board_x + self.board + self.gap

        #: tailles derivees, pour que tout grandisse ensemble
        self.captured = max(18, self.square // 3)
        self.promo = max(48, self.square)
        #: La carte joueur doit contenir sa rangee de pieces prises. Elle etait
        #: figee a 68 px pendant que les icones, elles, suivaient la taille du
        #: plateau : en grande fenetre les pieces depassaient par le bas.
        self.card = max(68, 48 + self.captured)


_FONT_CANDIDATES = "segoeui,dejavusans,arial,helvetica,freesans,liberationsans"
_fonts = {}


def font(size: int, bold: bool = False) -> pygame.font.Font:
    """Police mise en cache, avec repli sur la police par defaut de pygame."""
    key = (size, bold)
    if key not in _fonts:
        path = pygame.font.match_font(_FONT_CANDIDATES)
        item = pygame.font.Font(path, size) if path else pygame.font.Font(None, size)
        item.set_bold(bold)
        _fonts[key] = item
    return _fonts[key]


def text(surface, message, pos, size=18, color=TEXT, bold=False, anchor="topleft"):
    """Ecrit `message` et renvoie le rectangle occupe."""
    image = font(size, bold).render(message, True, color)
    rect = image.get_rect(**{anchor: pos})
    surface.blit(image, rect)
    return rect
