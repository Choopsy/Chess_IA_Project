"""La page des statistiques : ce que valent les moteurs, et ce qu'ils coutent.

Quatre vues, une par question :

* **Classement** -- l'Elo ajuste sur l'ensemble des duels, moteur par moteur.
* **Duels** -- qui a joue contre qui, et avec quel resultat. Les cases vides
  sont la pour etre vues : deux moteurs qui ne se sont jamais rencontres ne se
  comparent pas directement.
* **Cout / force** -- l'image qui resume la serie : chaque etape achete de la
  force avec du temps.
* **Mes parties** -- le bilan humain, en vue du tournoi de fin de serie.

Tout le calcul est dans `stats.py`, qui se teste sans ouvrir de fenetre. Ici il
n'y a que du dessin.
"""

import math
from typing import List, Optional

import pygame

import stats as donnees

from . import theme

ROW_H = 36
HEADER_H = 32
CHIP_H = 30

#: Une marche par etape de la serie. C'est une rampe **ordinale** -- une seule
#: teinte, du sombre au clair -- et non des couleurs categorielles : les etapes
#: sont ordonnees, et une progression se lit dans la clarte, pas dans la teinte.
#: Validee contre le fond de l'application : clarte monotone, ecarts visibles,
#: extremite sombre a 2,7 fois le contraste du fond. Huit marches depuis l'etape
#: 10, espacees regulierement en clarte percue (OKLab).
ETAPE_COULEURS = {1: (31, 98, 192), 3: (56, 119, 211), 4: (83, 141, 226),
                  5: (112, 162, 237), 6: (142, 184, 246), 7: (173, 205, 252),
                  8: (207, 226, 255), 10: (242, 247, 255)}
ETAPE_DEFAUT = (120, 128, 142)

VUES = [("classement", "Classement"), ("duels", "Duels"),
        ("carte", "Coût / force"), ("humain", "Mes parties")]

#: Les colonnes triables du classement : cle, titre, largeur relative, extracteur.
COLONNES = [
    ("rang", "#", 0.8, None),
    ("nom", "MOTEUR", 3.6, lambda m: m.nom),
    ("etape", "ÉTAPE", 1.0, lambda m: m.etape),
    ("parties", "PARTIES", 1.2, lambda m: m.parties),
    ("adversaires", "ADV.", 0.8, lambda m: m.adversaires),
    ("score", "SCORE", 1.1, lambda m: m.score),
    ("elo", "ELO", 1.1, lambda m: m.elo),
    ("externe", "CCRL ~", 1.1, lambda m: m.elo_externe),
    ("ms", "MS / COUP", 1.3, lambda m: m.cout.ms_par_coup),
    ("noeuds", "NŒUDS / S", 1.3, lambda m: m.cout.noeuds_par_seconde),
]


def nombre(valeur, gabarit="%.0f", vide="—"):
    return gabarit % valeur if valeur is not None else vide


def espace(valeur) -> str:
    """12345 -> '12 345'. Un grand nombre se lit par tranches de trois."""
    return "{:,}".format(int(valeur)).replace(",", " ")


def _trait(rect, centre):
    """Le trait qui relie une etiquette ecartee a son point (None si elle est
    a sa hauteur : pas besoin de trait)."""
    if abs(rect.centery - centre[1]) <= 6:
        return None
    bord = rect.left - 3 if rect.left > centre[0] else rect.right + 3
    depart = (centre[0] + (10 if bord > centre[0] else -10), centre[1])
    return depart, (bord, rect.centery)


class StatsPage:
    def __init__(self, app):
        self.app = app
        self.vue = "classement"
        self.tri = "elo"
        self.croissant = False
        self.message: Optional[str] = None
        self.survol = None
        self.defilement = 0
        self.resume: Optional[donnees.Resume] = None
        self.refresh()

    # ------------------------------------------------------------------ etat
    def refresh(self) -> None:
        self.resume = donnees.resume(self.app.log_dir)
        self.survol = None

    def lignes(self) -> List[donnees.LigneMoteur]:
        """Le classement, dans l'ordre de tri demande."""
        extracteur = dict((c[0], c[3]) for c in COLONNES).get(self.tri)
        moteurs = list(self.resume.moteurs)
        if extracteur is None:
            return moteurs
        # Un moteur sans mesure n'a pas sa place au milieu du tableau : il ferme
        # la marche quel que soit le tri.
        def cle(moteur):
            valeur = extracteur(moteur)
            absent = valeur is None
            if isinstance(valeur, str):
                return (absent, valeur)
            return (absent, -(valeur or 0) if not self.croissant else (valeur or 0))
        ordonne = sorted(moteurs, key=cle)
        if isinstance(extracteur(moteurs[0]) if moteurs else None, str) and not self.croissant:
            ordonne.reverse()
        return ordonne

    # -------------------------------------------------------------- geometrie
    def _zones(self):
        L = self.app.L
        retour = pygame.Rect(L.width - L.margin - 120, 28, 120, 38)
        chips = []
        cx = L.margin
        for cle, libelle in VUES:
            largeur = theme.font(16).size(libelle)[0] + 28
            chips.append((pygame.Rect(cx, 96, largeur, CHIP_H), cle, libelle))
            cx += largeur + 8
        contenu = pygame.Rect(L.margin, 146, L.width - 2 * L.margin,
                              L.height - 146 - L.margin - 26)
        return retour, chips, contenu

    def _colonnes(self, table):
        total = sum(c[2] for c in COLONNES)
        libre = table.width - 28
        x = table.x + 14
        positions = {}
        for cle, _, poids, _ in COLONNES:
            positions[cle] = x
            x += libre * poids / total
        positions["_fin"] = table.right - 14
        return positions

    def _visibles(self, table) -> int:
        # en bas : le compteur de defilement, puis deux lignes de pied de tableau
        return max(1, (table.height - HEADER_H - 80) // ROW_H)

    def _rect_ligne(self, table, index):
        return pygame.Rect(table.x + 6, table.y + HEADER_H + index * ROW_H,
                           table.width - 12, ROW_H - 3)

    # ---------------------------------------------------------------- entrees
    def handle(self, event) -> None:
        if event.type == pygame.MOUSEWHEEL:
            # Douze moteurs depuis l'arrivee des etalons : en petite fenetre le
            # classement deborde, la molette le fait defiler.
            self.defilement = max(0, self.defilement - event.y)
            return
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_s):
                self.app.view = "board"
            elif event.key == pygame.K_r:
                self.refresh()
                self.message = "Données relues."
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                cles = [c for c, _ in VUES]
                pas = -1 if event.key == pygame.K_LEFT else 1
                self.vue = cles[(cles.index(self.vue) + pas) % len(cles)]
                self.message = None
            return
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return

        retour, chips, contenu = self._zones()
        if retour.collidepoint(event.pos):
            self.app.view = "board"
            return
        for rect, cle, _ in chips:
            if rect.collidepoint(event.pos):
                self.vue, self.message = cle, None
                return
        if self.vue == "classement":
            self._clic_entete(contenu, event.pos)

    def _clic_entete(self, table, position) -> None:
        if not (table.y <= position[1] < table.y + HEADER_H):
            return
        colonnes = self._colonnes(table)
        for index, (cle, _, _, extracteur) in enumerate(COLONNES):
            if extracteur is None:
                continue
            gauche = colonnes[cle] - 8
            suivante = COLONNES[index + 1][0] if index + 1 < len(COLONNES) else "_fin"
            if gauche <= position[0] < colonnes[suivante] - 8:
                if self.tri == cle:
                    self.croissant = not self.croissant
                else:
                    self.tri, self.croissant = cle, cle == "nom"
                return

    # ------------------------------------------------------------------ rendu
    def draw(self, screen) -> None:
        L = self.app.L
        screen.fill(theme.BG)
        retour, chips, contenu = self._zones()
        resume = self.resume

        theme.text(screen, "Statistiques", (L.margin, 28), 30, theme.TEXT, bold=True)
        sous_titre = ("%s parties de tournoi · %d duels · %d parties dans l'application"
                      % (espace(resume.parties_tournois), len(resume.duels),
                         resume.parties_appli))
        theme.text(screen, sous_titre, (L.margin, 66), 17, theme.TEXT_DIM)

        survol = retour.collidepoint(self.app.mouse)
        pygame.draw.rect(screen, (58, 64, 78) if survol else theme.PANEL_SOFT, retour,
                         border_radius=9)
        pygame.draw.rect(screen, theme.BORDER, retour, width=1, border_radius=9)
        theme.text(screen, "Retour", retour.center, 17, theme.TEXT, anchor="center")

        for rect, cle, libelle in chips:
            actif = cle == self.vue
            dessus = rect.collidepoint(self.app.mouse)
            fond = theme.ACCENT if actif else ((58, 64, 78) if dessus else theme.PANEL)
            pygame.draw.rect(screen, fond, rect, border_radius=15)
            if not actif:
                pygame.draw.rect(screen, theme.BORDER, rect, width=1, border_radius=15)
            theme.text(screen, libelle, rect.center, 16,
                       (18, 20, 24) if actif else theme.TEXT, bold=actif, anchor="center")

        pygame.draw.rect(screen, theme.PANEL, contenu, border_radius=12)
        self.survol = None
        if not resume.duels and self.vue in ("classement", "duels", "carte"):
            theme.text(screen, "Aucun tournoi dans logs/. Lance « python tools/ligue.py »"
                       " pour en produire.", (contenu.x + 16, contenu.y + 20), 18, theme.TEXT_DIM)
        elif self.vue == "classement":
            self._vue_classement(screen, contenu)
        elif self.vue == "duels":
            self._vue_duels(screen, contenu)
        elif self.vue == "carte":
            self._vue_carte(screen, contenu)
        else:
            self._vue_humain(screen, contenu)

        theme.text(screen, self.message or self._aide(),
                   (L.margin, L.height - L.margin + 4), 16,
                   theme.BAD if self.message else theme.TEXT_DIM)

    def _aide(self) -> str:
        if self.survol:
            return self.survol
        communs = " · flèches pour changer de vue · R pour relire · Échap pour revenir"
        return {
            "classement": "Clique un en-tête pour trier" + communs,
            "duels": "Survole une case pour le détail du duel" + communs,
            "carte": "Survole un point pour le détail" + communs,
            "humain": "Tes parties contre chaque moteur" + communs,
        }[self.vue] 

    # ------------------------------------------------------- vue : classement
    def _vue_classement(self, screen, table) -> None:
        resume = self.resume
        colonnes = self._colonnes(table)
        for cle, titre, _, extracteur in COLONNES:
            couleur = theme.ACCENT if cle == self.tri else theme.TEXT_DIM
            marque = ""
            if cle == self.tri:
                marque = " ^" if self.croissant else " v"
            theme.text(screen, titre + marque, (colonnes[cle], table.y + 11), 13,
                       couleur, bold=True)
        pygame.draw.line(screen, theme.BORDER, (table.x + 10, table.y + HEADER_H - 4),
                         (table.right - 10, table.y + HEADER_H - 4))

        # Le rang est toujours celui de l'Elo : trie par vitesse, Random v0 passe
        # en tete du tableau, mais il reste septieme.
        rangs = {m.cle: i + 1 for i, m in enumerate(m for m in resume.moteurs if m.parties)}
        toutes = self.lignes()
        visibles = self._visibles(table)
        self.defilement = min(self.defilement, max(0, len(toutes) - visibles))
        lignes = toutes[self.defilement:self.defilement + visibles]
        if len(toutes) > visibles:
            theme.text(screen, "%d-%d / %d · molette pour défiler"
                       % (self.defilement + 1, self.defilement + len(lignes), len(toutes)),
                       (table.right - 14, table.bottom - 70), 13, theme.TEXT_DIM,
                       anchor="topright")
        for index, moteur in enumerate(lignes):
            rect = self._rect_ligne(table, index)
            dessus = rect.collidepoint(self.app.mouse)
            if dessus or index % 2 == 0:
                pygame.draw.rect(screen, (52, 58, 70) if dessus else theme.PANEL_SOFT,
                                 rect, border_radius=8)
            mesure = moteur.parties > 0
            principal = theme.TEXT if mesure else theme.TEXT_DIM
            pastille = ETAPE_COULEURS.get(moteur.etape, ETAPE_DEFAUT)
            if moteur.etalon:
                pygame.draw.circle(screen, theme.TEXT_DIM, (colonnes["rang"] + 5, rect.centery),
                                   5, width=2)
            else:
                pygame.draw.circle(screen, pastille if mesure else ETAPE_DEFAUT,
                                   (colonnes["rang"] + 5, rect.centery), 5)
            theme.text(screen, str(rangs[moteur.cle]) if mesure else "—",
                       (colonnes["rang"] + 18, rect.centery), 15, theme.TEXT_DIM,
                       anchor="midleft")

            cout = moteur.cout
            valeurs = [
                ("nom", moteur.nom, 17, principal, False),
                ("etape", "étalon" if moteur.etalon else str(moteur.etape), 15,
                 theme.TEXT_DIM, False),
                ("parties", espace(moteur.parties) if mesure else "—", 16, principal, False),
                ("adversaires", str(moteur.adversaires) if mesure else "—", 16,
                 theme.TEXT_DIM if moteur.adversaires >= 2 else theme.BAD, False),
                ("score", "%.1f %%" % (100 * moteur.score) if mesure else "—", 16,
                 theme.TEXT_DIM, False),
                ("elo", nombre(moteur.elo, "%+.0f"), 18,
                 principal if moteur.fiable else theme.TEXT_DIM, mesure),
                ("externe", self._externe(moteur), 16,
                 theme.TEXT_DIM if moteur.etalon or self._extrapole(moteur) else principal,
                 False),
                ("ms", _duree(cout.ms_par_coup), 16, theme.TEXT_DIM, False),
                ("noeuds", espace(cout.noeuds_par_seconde)
                 if cout.noeuds_par_seconde else "—", 16, theme.TEXT_DIM, False),
            ]
            for cle, valeur, taille, couleur, gras in valeurs:
                theme.text(screen, valeur, (colonnes[cle], rect.centery), taille, couleur,
                           bold=gras, anchor="midleft")
            if dessus:
                self.survol = self._detail_moteur(moteur)

        self._pied_classement(screen, table, resume)

    def _extrapole(self, moteur) -> bool:
        ancre = self.resume.ancrage
        return bool(ancre and not moteur.etalon and ancre.extrapole(moteur.elo_externe))

    def _externe(self, moteur) -> str:
        """L'Elo traduit sur l'echelle des etalons. Pour un etalon, sa cote
        nominale ; pour un moteur hors du groupe ancre, rien : on ne peut pas
        traduire ce qui n'est relie a aucun etalon."""
        if moteur.etalon:
            return "%d" % donnees.ETALONS[moteur.cle]
        if moteur.elo_externe is None:
            return "—"
        ancre = self.resume.ancrage
        # Pas de signe « environ » unicode : une police systeme qui ne l'a pas
        # afficherait un carre, comme l'etoile et les fleches avant lui.
        prefixe = "~ " if ancre and ancre.fiable else "< "
        return prefixe + "%.0f" % moteur.elo_externe

    def _detail_moteur(self, moteur) -> str:
        if moteur.etalon and not moteur.parties:
            return ("%s : étalon de force connue (%d CCRL). Il n'a encore joué"
                    " aucun tournoi." % (moteur.nom, donnees.ETALONS[moteur.cle]))
        if not moteur.parties:
            return ("%s n'a jamais joué de tournoi : son Elo est inconnu, seul son"
                    " coût est mesuré." % moteur.nom)
        morceaux = ["%s : %s victoires, %s nulles, %s défaites sur %d adversaires"
                    % (moteur.nom, espace(moteur.victoires), espace(moteur.nulles),
                       espace(moteur.defaites), moteur.adversaires)]
        if moteur.adversaires < 2:
            morceaux.append("Elo appuyé sur un seul duel : il en hérite toute l'erreur")
        if self._extrapole(moteur):
            morceaux.append("cote CCRL extrapolée à %d points sous le plus faible étalon :"
                            " un ordre de grandeur, pas une mesure"
                            % (self.resume.ancrage.plancher - moteur.elo_externe))
        elif moteur.parties < donnees.SEUIL_FIABLE:
            morceaux.append("moins de %d parties, chiffre fragile" % donnees.SEUIL_FIABLE)
        source = moteur.cout.source
        if source == "banc":
            morceaux.append("vitesse mesurée au calibrage de la ligue")
        elif source == "parties":
            morceaux.append("vitesse mesurée sur %d parties de l'application"
                            % moteur.cout.parties)
        return "  ·  ".join(morceaux)

    def _pied_classement(self, screen, table, resume) -> None:
        y = table.bottom - 38
        lignes = []
        if resume.erreur is not None:
            lignes.append("L'Elo est ajusté sur les %s parties à la fois : il prédit les"
                          " scores observés à %.1f point de pourcentage près."
                          % (espace(resume.parties_tournois), 100 * resume.erreur))
        if len(resume.groupes) > 1:
            lignes.append("Attention : %d groupes de moteurs ne sont reliés par aucun duel."
                          " Leurs Elo ne se comparent pas entre eux." % len(resume.groupes))
        ancre = resume.ancrage
        if ancre is None:
            lignes.append("Aucun étalon Stockfish joué : la colonne CCRL reste vide.")
        else:
            phrase = ("Échelle ancrée sur %d étalon%s Stockfish (%+.0f points)."
                      % (len(ancre.etalons), "s" if len(ancre.etalons) > 1 else "",
                         ancre.decalage))
            if ancre.etirement is not None:
                phrase += " Étirement %.2f (1,00 = échelle juste)." % ancre.etirement
            if not ancre.fiable:
                phrase += " Les étalons gagnent presque tout : ce n'est qu'une borne haute."
            lignes.append(phrase)
        if resume.calibrage:
            lignes.append("Vitesses calibrées le %s." % resume.calibrage)
        # Deux lignes : la precision du modele, puis l'ancrage. En petite
        # fenetre, une seule ligne coupait justement la phrase sur l'ancrage.
        if lignes:
            theme.text(screen, self.app._fit(lignes[0], 15, table.width - 28),
                       (table.x + 14, y - 10), 15, theme.TEXT_DIM)
        if len(lignes) > 1:
            theme.text(screen, self.app._fit("   ".join(lignes[1:]), 15, table.width - 28),
                       (table.x + 14, y + 10), 15, theme.TEXT_DIM)

    # ------------------------------------------------------------ vue : duels
    def _vue_duels(self, screen, table) -> None:
        resume = self.resume
        cles = resume.mesures
        if not cles:
            return
        marge_gauche = min(190, int(table.width * 0.22))
        haut = table.y + 46
        dispo_l = table.width - marge_gauche - 28
        dispo_h = table.bottom - haut - 54
        cote = max(44, min(dispo_l // len(cles), dispo_h // len(cles)))
        # La grille est carree : c'est souvent la hauteur qui la limite, et le
        # bloc se retrouve colle a gauche. On le recentre dans la place restante.
        gauche = table.x + 14 + marge_gauche + max(0, (dispo_l - cote * len(cles)) // 2)

        for index, cle in enumerate(cles):
            x = gauche + index * cote
            theme.text(screen, cle, (x + cote // 2, haut - 12), 13, theme.TEXT_DIM,
                       bold=True, anchor="midbottom")
        for ligne, a in enumerate(cles):
            y = haut + ligne * cote
            nom = donnees.ENGINES[a].name
            theme.text(screen, self.app._fit(nom, 15, marge_gauche - 10),
                       (table.x + 14, y + cote // 2), 15, theme.TEXT, anchor="midleft")
            for colonne, b in enumerate(cles):
                case = pygame.Rect(gauche + colonne * cote + 1, y + 1, cote - 3, cote - 3)
                if a == b:
                    pygame.draw.rect(screen, (28, 31, 38), case, border_radius=6)
                    theme.text(screen, "—", case.center, 15, (70, 76, 88), anchor="center")
                    continue
                score = resume.score_de(a, b)
                duel = resume.duel(a, b)
                if score is None:
                    pygame.draw.rect(screen, (30, 33, 40), case, border_radius=6)
                    pygame.draw.rect(screen, (48, 52, 62), case, width=1, border_radius=6)
                    theme.text(screen, "jamais", case.center, 12, (96, 102, 115),
                               anchor="center")
                    continue
                # Polarite : bleu au-dessus de 50 %, rouge en dessous, gris neutre
                # au milieu. La meme echelle divergente que le mode evaluation.
                pygame.draw.rect(screen, theme.heat((score - 0.5) * 100), case, border_radius=6)
                clair = abs(score - 0.5) > 0.22
                encre = (255, 255, 255) if clair else (226, 230, 238)
                theme.text(screen, "%.0f %%" % (100 * score),
                           (case.centerx, case.centery - 7), 16, encre, bold=True,
                           anchor="center")
                theme.text(screen, espace(duel.parties), (case.centerx, case.centery + 10),
                           12, (214, 219, 228), anchor="center")
                if case.collidepoint(self.app.mouse):
                    pygame.draw.rect(screen, theme.TEXT, case, width=2, border_radius=6)
                    self.survol = self._detail_duel(a, b, duel, score)

        theme.text(screen, "Score de la ligne contre la colonne · bleu : elle domine ·"
                   " rouge : elle subit · le petit nombre est le nombre de parties",
                   (table.x + 14, table.bottom - 34), 15, theme.TEXT_DIM)

    def _detail_duel(self, a, b, duel, score) -> str:
        # `duel.ecart` est donne dans le sens du duel ; on le retourne si on
        # regarde la case depuis l'autre moteur.
        ecart = duel.ecart if duel.a == a else -duel.ecart
        raisons = ", ".join("%s %d" % (motif, nombre)
                            for motif, nombre in duel.raisons.most_common(3))
        return "%s contre %s : %s parties, %.1f %% (%+.0f Elo sur ce duel seul)%s" % (
            donnees.ENGINES[a].name, donnees.ENGINES[b].name, espace(duel.parties),
            100 * score, ecart, "  ·  " + raisons if raisons else "")

    # ------------------------------------------------------------ vue : carte
    def _vue_carte(self, screen, table) -> None:
        # Un seul axe d'Elo : seuls les moteurs du groupe principal (relies par
        # des duels) y ont leur place. Un groupe a part a son propre zero --
        # le placer sur le meme axe le mettrait au niveau du hasard.
        points = [m for m in self.resume.moteurs
                  if m.elo is not None and m.cout.ms_par_coup and m.groupe == 0]
        a_part = [m for m in self.resume.moteurs
                  if m.elo is not None and m.cout.ms_par_coup and m.groupe != 0]
        absents = [m for m in self.resume.moteurs
                   if m.elo is None or not m.cout.ms_par_coup]
        if len(points) < 2:
            theme.text(screen, "Pas encore assez de moteurs mesurés pour tracer la carte.",
                       (table.x + 16, table.y + 20), 18, theme.TEXT_DIM)
            return

        cadre = pygame.Rect(table.x + 74, table.y + 30, table.width - 190,
                            table.height - 112)
        xs = [math.log10(m.cout.ms_par_coup) for m in points]
        ys = [m.elo for m in points]
        x0, x1 = min(xs) - 0.35, max(xs) + 0.35
        y0, y1 = min(ys) - 120, max(ys) + 160

        def vers_ecran(ms, elo):
            fx = (math.log10(ms) - x0) / (x1 - x0)
            fy = (elo - y0) / (y1 - y0)
            return (int(cadre.x + fx * cadre.width), int(cadre.bottom - fy * cadre.height))

        # --- la grille, volontairement discrete ---------------------------
        decade = math.floor(x0)
        while decade <= x1:
            x = int(cadre.x + (decade - x0) / (x1 - x0) * cadre.width)
            if cadre.x <= x <= cadre.right:
                pygame.draw.line(screen, (46, 50, 60), (x, cadre.y), (x, cadre.bottom))
                valeur = 10 ** decade
                libelle = ("%g ms" % valeur) if valeur < 1000 else ("%g s" % (valeur / 1000))
                theme.text(screen, libelle, (x, cadre.bottom + 8), 13, theme.TEXT_DIM,
                           anchor="midtop")
            decade += 1
        pas = 500
        niveau = int(math.ceil(y0 / pas)) * pas
        while niveau <= y1:
            y = int(cadre.bottom - (niveau - y0) / (y1 - y0) * cadre.height)
            pygame.draw.line(screen, (46, 50, 60), (cadre.x, y), (cadre.right, y))
            theme.text(screen, "%+d" % niveau, (cadre.x - 10, y), 13, theme.TEXT_DIM,
                       anchor="midright")
            niveau += pas

        theme.text(screen, "temps par coup (échelle logarithmique)",
                   (cadre.centerx, cadre.bottom + 30), 14, theme.TEXT_DIM, anchor="midtop")
        theme.text(screen, "Elo", (cadre.x - 10, cadre.y - 14), 14, theme.TEXT_DIM,
                   anchor="midright")

        # --- les points ---------------------------------------------------
        proche, distance = None, 1e9
        places = []
        for moteur in points:
            centre = vers_ecran(moteur.cout.ms_par_coup, moteur.elo)
            places.append((moteur, centre))
            ecart = math.dist(centre, self.app.mouse)
            if ecart < distance:
                proche, distance = moteur, ecart
        if distance > 36:
            proche = None

        for moteur, centre in places:
            couleur = ETAPE_COULEURS.get(moteur.etape, ETAPE_DEFAUT)
            rayon = 11 if moteur is proche else 8
            pygame.draw.circle(screen, theme.PANEL, centre, rayon + 2)
            if moteur.etalon:
                # un etalon n'est pas un de nos moteurs : un anneau neutre, pas
                # une marche de la rampe
                pygame.draw.circle(screen, theme.TEXT_DIM, centre, rayon, width=2)
            else:
                pygame.draw.circle(screen, couleur, centre, rayon)
        for moteur, rect, centre in self._etiquettes(places, cadre, proche):
            # Une etiquette ecartee de son point lui est reliee par un trait
            # fin : sans lui, dans un amas, on lit un nom sous le mauvais point.
            trait = _trait(rect, centre)
            if trait is not None:
                pygame.draw.aaline(screen, (110, 117, 132), *trait)
            theme.text(screen, moteur.nom, rect.topleft, 15,
                       theme.TEXT if moteur is proche else theme.TEXT_DIM,
                       bold=moteur is proche)
        if proche is not None:
            self.survol = ("%s : %+.0f Elo pour %s par coup%s"
                           % (proche.nom, proche.elo,
                              _duree(proche.cout.ms_par_coup),
                              "  ·  " + espace(proche.cout.noeuds_par_seconde) + " nœuds/s"
                              if proche.cout.noeuds_par_seconde else ""))

        # --- la legende des etapes ---------------------------------------
        lx = cadre.right + 24
        ly = cadre.y + 6
        theme.text(screen, "ÉTAPE", (lx, ly), 12, theme.TEXT_DIM, bold=True)
        for index, etape in enumerate(sorted(ETAPE_COULEURS)):
            y = ly + 22 + index * 22
            pygame.draw.circle(screen, ETAPE_COULEURS[etape], (lx + 7, y + 6), 7)
            theme.text(screen, str(etape), (lx + 22, y + 6), 14, theme.TEXT_DIM,
                       anchor="midleft")
        if any(m.etalon for m in points):
            y = ly + 22 + len(ETAPE_COULEURS) * 22 + 6
            pygame.draw.circle(screen, theme.TEXT_DIM, (lx + 7, y + 6), 7, width=2)
            theme.text(screen, "étalon", (lx + 22, y + 6), 14, theme.TEXT_DIM,
                       anchor="midleft")

        morceaux = []
        if a_part:
            morceaux.append("Jamais opposés au reste : " + ", ".join(m.nom for m in a_part))
        if absents:
            morceaux.append("Non plaçables : " + ", ".join(m.nom for m in absents))
        if morceaux:
            theme.text(screen, self.app._fit("  ·  ".join(morceaux), 14, table.width - 28),
                       (table.x + 14, table.bottom - 28), 14, theme.TEXT_DIM)

    @staticmethod
    def _etiquettes(places, cadre, proche):
        """Place le nom de chaque point sans qu'il en chevauche un autre.

        Deux moteurs de force et de cout voisins tombent au meme endroit
        (Alphabeta P4 et Positionnel P3 se superposaient). Pour chaque point,
        de haut en bas, on essaie a droite puis a gauche, a la hauteur du point
        puis de plus en plus decale, et on garde la premiere place libre : ni
        sur une autre etiquette, ni sur un autre point.
        """
        points = [pygame.Rect(c[0] - 12, c[1] - 12, 24, 24) for _, c in places]
        prises: List[pygame.Rect] = []
        traits = []
        resultat = []
        for moteur, centre in sorted(places, key=lambda p: p[1][1]):
            largeur, hauteur = theme.font(15, moteur is proche).size(moteur.nom)
            cotes = [1, -1] if centre[0] < cadre.centerx else [-1, 1]
            choisi, moins_pire = None, None
            autres = [r for r, (_, c) in zip(points, places) if c != centre]
            # La serie s'allonge et les moteurs recents se serrent en haut a
            # droite : on s'autorise des decalages de plus en plus grands (un
            # trait relie alors l'etiquette a son point).
            for decalage in [0] + [signe * 18 * k for k in range(1, 12) for signe in (-1, 1)]:
                for cote in cotes:
                    ecart = 18 if decalage == 0 else 26
                    x = centre[0] + ecart if cote > 0 else centre[0] - ecart - largeur
                    rect = pygame.Rect(x, centre[1] + decalage - hauteur // 2, largeur, hauteur)
                    if rect.left < cadre.left - 60 or rect.right > cadre.right + 10 \
                            or rect.top < cadre.top - 26 or rect.bottom > cadre.bottom:
                        continue
                    # Un chevauchement de texte est illisible : il compte dix
                    # fois plus qu'un trait qui en croise un autre.
                    conflits = 10 * (len(rect.collidelistall(prises))
                                     + len(rect.collidelistall(autres)))
                    trait = _trait(rect, centre)
                    if trait is not None:
                        # le trait ne doit pas barrer une etiquette deja posee...
                        conflits += sum(1 for r in prises if r.clipline(*trait))
                    # ... ni une etiquette deja posee etre barree par son trait
                    conflits += sum(1 for t in traits if rect.clipline(*t))
                    if conflits == 0:
                        choisi = rect
                        break
                    if moins_pire is None or conflits < moins_pire[0]:
                        moins_pire = (conflits, rect)
                if choisi:
                    break
            if choisi is None:     # tout est pris : la place qui chevauche le moins
                if moins_pire is not None:
                    choisi = moins_pire[1]
                else:
                    x = centre[0] + 18 if cotes[0] > 0 else centre[0] - 18 - largeur
                    choisi = pygame.Rect(x, centre[1] - hauteur // 2, largeur, hauteur)
            prises.append(choisi)
            trait = _trait(choisi, centre)
            if trait is not None:
                traits.append(trait)
            resultat.append((moteur, choisi, centre))
        return resultat

    # ----------------------------------------------------------- vue : humain
    def _vue_humain(self, screen, table) -> None:
        bilans = self.resume.humain
        if not bilans:
            theme.text(screen, "Tu n'as pas encore joué contre un moteur depuis"
                       " l'application.", (table.x + 16, table.y + 20), 18, theme.TEXT_DIM)
            return
        total = sum(b.parties for b in bilans)
        gagnees = sum(b.victoires for b in bilans)
        nulles = sum(b.nulles for b in bilans)
        theme.text(screen, "%d partie%s contre un moteur · %d gagnée%s, %d nulle%s,"
                   " %d perdue%s" % (total, "s" if total > 1 else "", gagnees,
                                     "s" if gagnees > 1 else "", nulles,
                                     "s" if nulles > 1 else "",
                                     total - gagnees - nulles,
                                     "s" if total - gagnees - nulles > 1 else ""),
                   (table.x + 14, table.y + 14), 18, theme.TEXT, bold=True)

        entetes = [("MOTEUR", 0.0), ("PARTIES", 0.34), ("V", 0.45), ("N", 0.51),
                   ("D", 0.57), ("TON SCORE", 0.65), ("TON TEMPS", 0.79),
                   ("LE SIEN", 0.91)]
        libre = table.width - 28
        haut = table.y + 52
        for titre, part in entetes:
            theme.text(screen, titre, (table.x + 14 + libre * part, haut), 13,
                       theme.TEXT_DIM, bold=True)
        pygame.draw.line(screen, theme.BORDER, (table.x + 10, haut + 20),
                         (table.right - 10, haut + 20))

        for index, bilan in enumerate(bilans[:self._visibles(table)]):
            rect = pygame.Rect(table.x + 6, haut + 28 + index * ROW_H,
                               table.width - 12, ROW_H - 3)
            if index % 2 == 0:
                pygame.draw.rect(screen, theme.PANEL_SOFT, rect, border_radius=8)
            couleur_score = (theme.GOOD if bilan.score > 0.5
                             else theme.BAD if bilan.score < 0.5 else theme.TEXT_DIM)
            cellules = [
                (0.0, donnees.ENGINES[bilan.cle].name, 17, theme.TEXT, True),
                (0.34, str(bilan.parties), 16, theme.TEXT_DIM, False),
                (0.45, str(bilan.victoires), 16, theme.GOOD, False),
                (0.51, str(bilan.nulles), 16, theme.TEXT_DIM, False),
                (0.57, str(bilan.defaites), 16, theme.BAD, False),
                (0.65, "%.0f %%" % (100 * bilan.score), 17, couleur_score, True),
                (0.79, _duree(bilan.ms_humain), 16, theme.TEXT_DIM, False),
                (0.91, _duree(bilan.ms_moteur), 16, theme.TEXT_DIM, False),
            ]
            for part, valeur, taille, couleur, gras in cellules:
                theme.text(screen, valeur, (table.x + 14 + libre * part, rect.centery),
                           taille, couleur, bold=gras, anchor="midleft")


def _duree(ms) -> str:
    """Un temps par coup, dans l'unite qui le rend lisible."""
    if ms is None:
        return "—"
    if ms < 1:
        return "%.2f ms" % ms
    if ms < 1000:
        return "%.0f ms" % ms
    return "%.1f s" % (ms / 1000)
