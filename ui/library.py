"""La page des parties jouees.

Elle se construit entierement a partir de `logs/` : l'index donne la liste, le
journal detaille de chaque partie donne les coups. Toutes les parties passees y
apparaissent donc retroactivement, y compris celles jouees en terminal.

Aucun caractere special n'est utilise pour les icones : l'etoile des favoris et
la croix de suppression sont dessinees. Une police systeme qui n'aurait pas ces
symboles afficherait des carres -- ca nous est arrive.
"""

import math
from typing import List, Optional

import pygame

from gamelog import Favorites, delete_games, is_playable, load_moves, read_index

from . import theme

ROW_H = 44
HEADER_H = 34
CHIP_H = 30
SUPPR_W = 110


def draw_star(surface, centre, rayon, couleur, pleine: bool) -> None:
    points = []
    for index in range(10):
        angle = -math.pi / 2 + index * math.pi / 5
        longueur = rayon if index % 2 == 0 else rayon * 0.45
        points.append((centre[0] + longueur * math.cos(angle),
                       centre[1] + longueur * math.sin(angle)))
    pygame.draw.polygon(surface, couleur, points, width=0 if pleine else 2)


def draw_cross(surface, centre, taille, couleur) -> None:
    x, y = centre
    pygame.draw.line(surface, couleur, (x - taille, y - taille), (x + taille, y + taille), 2)
    pygame.draw.line(surface, couleur, (x - taille, y + taille), (x + taille, y - taille), 2)


class Library:
    def __init__(self, app):
        self.app = app
        self.rows: List[dict] = []
        self.favoris = Favorites(app.log_dir)
        self.seulement_favoris = False
        self.joueur: Optional[str] = None      # None = tous les moteurs
        self.scroll = 0
        self.message: Optional[str] = None
        self.arme: Optional[tuple] = None      # la ligne en attente de confirmation
        self.refresh()

    # ------------------------------------------------------------------ etat
    def refresh(self) -> None:
        self.rows = read_index(self.app.log_dir)
        for row in self.rows:
            row["_jouable"] = is_playable(self.app.log_dir, row)
        self.favoris.reload()
        self.scroll = 0
        self.arme = None

    @property
    def joueurs(self) -> List[str]:
        noms = []
        for row in self.rows:
            for cle in ("blancs", "noirs"):
                nom = row.get(cle)
                if nom and nom not in noms:
                    noms.append(nom)
        return noms

    @property
    def illisibles(self) -> List[dict]:
        return [row for row in self.rows if not row["_jouable"]]

    def visibles(self) -> List[dict]:
        rows = self.rows
        if self.seulement_favoris:
            rows = [r for r in rows if (r.get("journal") or "") in self.favoris]
        if self.joueur:
            rows = [r for r in rows if self.joueur in (r.get("blancs"), r.get("noirs"))]
        return rows

    @staticmethod
    def _cle(row) -> tuple:
        return tuple((row.get(c) or "") for c in ("horodatage", "blancs", "noirs", "journal"))

    # -------------------------------------------------------------- geometrie
    def _zones(self):
        L = self.app.L
        largeur = L.width - 2 * L.margin
        retour = pygame.Rect(L.width - L.margin - 120, 28, 120, 38)
        nettoyer = None
        if self.illisibles:
            nettoyer = pygame.Rect(retour.x - 208, 28, 200, 38)

        chips = []
        cx, cy = L.margin, 96
        for label, actif in [("Toutes", not self.seulement_favoris and self.joueur is None),
                             ("Favoris", self.seulement_favoris)]:
            largeur_chip = theme.font(16).size(label)[0] + (48 if label == "Favoris" else 28)
            chips.append((pygame.Rect(cx, cy, largeur_chip, CHIP_H), label, actif))
            cx += largeur_chip + 8
        cx += 16
        for nom in self.joueurs:
            largeur_chip = theme.font(16).size(nom)[0] + 28
            if cx + largeur_chip > L.width - L.margin:
                break
            chips.append((pygame.Rect(cx, cy, largeur_chip, CHIP_H), nom, self.joueur == nom))
            cx += largeur_chip + 8

        table = pygame.Rect(L.margin, 150, largeur, L.height - 150 - L.margin - 26)
        return retour, nettoyer, chips, table

    def _colonnes(self, table):
        libre = table.width - 46 - 170 - 90 - 80 - 170 - SUPPR_W
        moitie = max(110, libre // 2)
        x = table.x + 14
        colonnes = {"etoile": x, "date": x + 46}
        colonnes["blancs"] = colonnes["date"] + 170
        colonnes["noirs"] = colonnes["blancs"] + moitie
        colonnes["resultat"] = colonnes["noirs"] + moitie
        colonnes["coups"] = colonnes["resultat"] + 90
        colonnes["issue"] = colonnes["coups"] + 80
        colonnes["suppr"] = table.right - SUPPR_W
        return colonnes

    def _lignes_visibles(self, table):
        return max(1, (table.height - HEADER_H - 12) // ROW_H)

    def _rect_ligne(self, table, index):
        return pygame.Rect(table.x + 6, table.y + HEADER_H + index * ROW_H, table.width - 12, ROW_H - 4)

    # ---------------------------------------------------------------- entrees
    def handle(self, event) -> None:
        if event.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, self.scroll - event.y)
            return
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_p):
                self.app.view = "board"
            elif event.key == pygame.K_f:
                self.seulement_favoris = not self.seulement_favoris
                self.scroll = 0
            return
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return

        retour, nettoyer, chips, table = self._zones()
        if retour.collidepoint(event.pos):
            self.app.view = "board"
            return
        if nettoyer and nettoyer.collidepoint(event.pos):
            nombre = delete_games(self.app.log_dir, self.illisibles)
            self.refresh()
            self.message = "%d partie%s sans journal retirée%s (fichiers dans logs/corbeille)" % (
                nombre, "s" if nombre > 1 else "", "s" if nombre > 1 else "")
            return
        for rect, label, _ in chips:
            if not rect.collidepoint(event.pos):
                continue
            if label == "Toutes":
                self.seulement_favoris, self.joueur = False, None
            elif label == "Favoris":
                self.seulement_favoris = not self.seulement_favoris
            else:
                self.joueur = None if self.joueur == label else label
            self.scroll = 0
            self.arme = None
            return

        rows = self.visibles()
        self.scroll = min(self.scroll, max(0, len(rows) - self._lignes_visibles(table)))
        colonnes = self._colonnes(table)
        for index in range(self._lignes_visibles(table)):
            position = self.scroll + index
            if position >= len(rows):
                break
            if not self._rect_ligne(table, index).collidepoint(event.pos):
                continue
            row = rows[position]
            journal = row.get("journal") or ""
            if event.pos[0] < colonnes["date"] - 8:
                self.favoris.toggle(journal)
                self.arme = None
            elif event.pos[0] >= colonnes["suppr"] - 10:
                if self.arme == self._cle(row):     # deuxieme clic : on confirme
                    delete_games(self.app.log_dir, [row])
                    self.refresh()
                    self.message = "Partie retirée de la liste."
                else:
                    self.arme = self._cle(row)
            elif not row["_jouable"]:
                self.arme = None
                self.message = "Cette partie n'a pas de journal de coups : rien à rejouer."
            else:
                self.arme = None
                self.message = self.app.open_game(row)
            return
        self.arme = None

    # ------------------------------------------------------------------ rendu
    def draw(self, screen) -> None:
        L = self.app.L
        screen.fill(theme.BG)
        retour, nettoyer, chips, table = self._zones()
        rows = self.visibles()

        theme.text(screen, "Parties jouées", (L.margin, 28), 30, theme.TEXT, bold=True)
        theme.text(screen, "%d partie%s · clique une ligne pour la revoir, l'étoile pour la garder"
                   % (len(rows), "s" if len(rows) > 1 else ""),
                   (L.margin, 66), 17, theme.TEXT_DIM)

        for rect, label, couleur in [(retour, "Retour", theme.TEXT),
                                     (nettoyer, "Nettoyer (%d)" % len(self.illisibles), theme.BAD)]:
            if rect is None:
                continue
            survol = rect.collidepoint(self.app.mouse)
            pygame.draw.rect(screen, (58, 64, 78) if survol else theme.PANEL_SOFT, rect, border_radius=9)
            pygame.draw.rect(screen, theme.BORDER, rect, width=1, border_radius=9)
            theme.text(screen, label, rect.center, 17, couleur, anchor="center")

        for rect, label, actif in chips:
            survol = rect.collidepoint(self.app.mouse)
            fond = theme.ACCENT if actif else ((58, 64, 78) if survol else theme.PANEL)
            pygame.draw.rect(screen, fond, rect, border_radius=15)
            if not actif:
                pygame.draw.rect(screen, theme.BORDER, rect, width=1, border_radius=15)
            decalage = 10 if label == "Favoris" else 0
            theme.text(screen, label, (rect.centerx + decalage, rect.centery), 16,
                       (18, 20, 24) if actif else theme.TEXT, bold=actif, anchor="center")
            if label == "Favoris":
                draw_star(screen, (rect.x + 18, rect.centery), 8,
                          (18, 20, 24) if actif else (245, 200, 80), True)

        pygame.draw.rect(screen, theme.PANEL, table, border_radius=12)
        colonnes = self._colonnes(table)
        for cle, titre in [("date", "DATE"), ("blancs", "BLANCS"), ("noirs", "NOIRS"),
                           ("resultat", "SCORE"), ("coups", "COUPS"), ("issue", "ISSUE")]:
            theme.text(screen, titre, (colonnes[cle], table.y + 12), 13, theme.TEXT_DIM, bold=True)
        pygame.draw.line(screen, theme.BORDER, (table.x + 10, table.y + HEADER_H - 4),
                         (table.right - 10, table.y + HEADER_H - 4))

        if not rows:
            theme.text(screen, "Aucune partie ne correspond. Joue une partie, elle apparaîtra ici.",
                       (table.x + 14, table.y + HEADER_H + 14), 18, theme.TEXT_DIM)
        else:
            self._draw_rows(screen, table, colonnes, rows)

        aide = "Une partie chargée se déroule avec les flèches gauche et droite du clavier."
        theme.text(screen, self.message or aide, (L.margin, L.height - L.margin + 4), 16,
                   theme.BAD if self.message else theme.TEXT_DIM)

    def _draw_rows(self, screen, table, colonnes, rows) -> None:
        visibles = self._lignes_visibles(table)
        maximum = max(0, len(rows) - visibles)
        self.scroll = min(self.scroll, maximum)

        for index in range(visibles):
            position = self.scroll + index
            if position >= len(rows):
                break
            row = rows[position]
            ligne = self._rect_ligne(table, index)
            survol = ligne.collidepoint(self.app.mouse)
            if survol or index % 2 == 0:
                pygame.draw.rect(screen, (52, 58, 70) if survol else theme.PANEL_SOFT,
                                 ligne, border_radius=8)

            journal = row.get("journal") or ""
            jouable = row["_jouable"]
            favori = journal in self.favoris
            draw_star(screen, (colonnes["etoile"] + 9, ligne.centery), 9,
                      (245, 200, 80) if favori else theme.TEXT_DIM, favori)

            principal = theme.TEXT if jouable else theme.TEXT_DIM
            vainqueur = row.get("vainqueur") or ""
            if vainqueur == "partie interrompue":
                vainqueur = "interrompue"
            if jouable:
                neutre = vainqueur in ("nulle", "interrompue")
                issue, couleur_issue = vainqueur, (theme.TEXT_DIM if neutre else theme.GOOD)
            else:
                issue, couleur_issue = "journal manquant", theme.BAD

            largeur_issue = colonnes["suppr"] - 16 - colonnes["issue"]
            for cle, valeur, taille, couleur in [
                ("date", row.get("horodatage", ""), 16, theme.TEXT_DIM),
                ("blancs", row.get("blancs", ""), 17, principal),
                ("noirs", row.get("noirs", ""), 17, principal),
                ("resultat", row.get("resultat", ""), 16, theme.TEXT_DIM),
                ("coups", row.get("coups", ""), 16, theme.TEXT_DIM),
                ("issue", self.app._fit(issue, 16, largeur_issue), 16, couleur_issue),
            ]:
                theme.text(screen, valeur, (colonnes[cle], ligne.centery), taille, couleur,
                           anchor="midleft")

            if self.arme == self._cle(row):
                theme.text(screen, "Confirmer ?", (colonnes["suppr"], ligne.centery), 16,
                           theme.BAD, bold=True, anchor="midleft")
            else:
                draw_cross(screen, (colonnes["suppr"] + 14, ligne.centery), 6,
                           theme.BAD if survol else theme.TEXT_DIM)

        if maximum:
            theme.text(screen, "%d / %d" % (min(self.scroll + visibles, len(rows)), len(rows)),
                       (table.right - 14, table.bottom - 22), 14, theme.TEXT_DIM, anchor="topright")
