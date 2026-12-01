"""La page Tournoi : preparer, lancer et suivre un tournoi sans terminal.

Trois ecrans, choisis d'apres le fichier d'etat du tournoi :

* **Preparer** -- les moteurs a cocher, les parametres, et le programme estime
  en direct (calcule a partir du dernier calibrage, sans rien mesurer) ;
* **Suivre** -- la progression, les duels, et si on le souhaite un mini-plateau
  qui montre une partie en train de se jouer ;
* **Bilan** -- quand le tournoi est fini ou arrete.

Le tournoi lui-meme tourne dans un autre processus (`tournoi.py`). Cette page
ne fait que lire `logs/tournoi_en_cours.json` deux fois par seconde et ecrire
des commandes : fermer l'application ne l'arrete pas, et la rouvrir le
retrouve. `python tools/tournoi.py --suivre` montre la meme chose en terminal.

Chaque element cliquable s'enregistre au moment ou il est dessine ; un clic
parcourt cette liste. Pas de geometrie a tenir en double.
"""

import json
import os
import time
from typing import Callable, List, Optional, Tuple

import chess
import pygame

import stats as donnees
import tournoi
from engine import ENGINES, etalons
from gamelog import format_duration

from . import theme
from .pieces import piece_surface

CHOIX_PARTIES = [None, 10, 20, 50, 100, 200, 300, 500]     # None : selon le budget
CHOIX_BUDGET = [2, 5, 10, 20, 30, 60]
CHOIX_COUPS = [100, 150, 200, 300]
CHOIX_DUREE = [None, 15, 30, 60, 120, 240, 480]
ACTIFS = tournoi.STATUTS_ACTIFS
#: Les statuts sont des cles sans accents dans le fichier ; on les affiche en francais.
LIBELLES = {"calibrage": "calibrage", "en cours": "en cours", "en pause": "en pause",
            "arret demande": "arrêt demandé", "termine": "terminé", "arrete": "arrêté",
            "erreur": "erreur"}


def _duree(secondes) -> str:
    if secondes is None:
        return "?"
    if secondes < 60:
        return "%d s" % max(1, round(secondes))
    if secondes < 3600:
        return "%d min" % round(secondes / 60)
    return "%d h %02d" % (secondes // 3600, round(secondes % 3600 / 60))


def _par_coup(secondes) -> str:
    if secondes is None:
        return "non calibré"
    ms = 1000 * secondes
    if ms < 1:
        return "%.2f ms" % ms
    if ms < 1000:
        return "%.0f ms" % ms
    return "%.1f s" % (ms / 1000)


def nom_court(cle: str) -> str:
    """« Alphabêta v3 · P3 » devient « Alphabêta P3 », « Stockfish · 1400 »
    devient « Stockfish 1400 ». Dans une liste de duels, deux noms complets ne
    tenaient pas sur une ligne."""
    if cle not in ENGINES:
        return cle
    nom = ENGINES[cle].name.replace(" · ", " ")
    return " ".join(mot for mot in nom.split() if not (mot[:1] == "v" and mot[1:].isdigit()))


def _suivant(choix, valeur, pas):
    index = choix.index(valeur) if valeur in choix else 0
    return choix[max(0, min(len(choix) - 1, index + pas))]


class TournoiPage:
    def __init__(self, app):
        self.app = app
        self.dossier = app.log_dir
        self.coeurs = os.cpu_count() or 2
        config = dict(tournoi.CONFIG_DEFAUT)
        try:     # on repart des reglages du dernier tournoi lance
            with open(tournoi.chemin(tournoi.CONFIG, self.dossier), encoding="utf-8") as handle:
                config.update(json.load(handle))
        except (OSError, ValueError):
            pass
        # Une configuration enregistree sur une autre machine peut demander plus
        # de parties simultanees que celle-ci n'a de coeurs.
        config["paralleles"] = max(1, min(int(config.get("paralleles") or 1), self.coeurs))
        self.config = config
        self.selection = {c for c in config.get("moteurs", []) if c in ENGINES} \
            or {"random", "greedy", "minimax2"}
        self.plateau = True
        self.etat: Optional[dict] = None
        self._lu = 0.0
        self._dernier_ok = 0.0
        self._zones: List[Tuple[pygame.Rect, Callable]] = []
        self.message: Optional[str] = None
        self.bilan_vu = False
        self.arme_arret = False
        self.lance_a = 0.0
        self.defilement = 0
        self.partie_vue = 0
        self.vers_preparer = False      # preparer le suivant pendant qu'un tournoi tourne
        self._file = (0.0, [])
        self._programme = (None, None)
        self.vitesses = tournoi.lire_vitesses(self.dossier)

    # ------------------------------------------------------------------ etat
    def refresh(self) -> None:
        self.vitesses = tournoi.lire_vitesses(self.dossier)
        self._programme = (None, None)
        self._lire_etat(force=True)

    def _lire_etat(self, force: bool = False) -> None:
        """Relit l'etat, mais ne lache pas le dernier etat valide sur une
        lecture ratee. Sur le disque Windows, une lecture tombe parfois pendant
        que le tournoi reecrit le fichier : la page croyait alors qu'aucun
        tournoi ne tournait, affichait l'ecran de preparation une demi-seconde,
        puis revenait au suivi. C'etait le « changement rapide de page »."""
        maintenant = time.time()
        if not force and maintenant - self._lu <= 0.5:
            return
        self._lu = maintenant
        nouveau = tournoi.lire_etat(self.dossier)
        if nouveau is not None:
            self.etat, self._dernier_ok = nouveau, maintenant
        elif self.etat is None or maintenant - self._dernier_ok > 5.0:
            # Cinq secondes sans lecture valide : le fichier a vraiment disparu.
            self.etat = None

    def file(self) -> list:
        """La file d'attente, relue au plus une fois par seconde : la lister a
        chaque image coute cher sur le disque Windows."""
        if time.time() - self._file[0] > 1.0:
            self._file = (time.time(), tournoi.file_attente(self.dossier))
        return self._file[1]

    def mode(self) -> str:
        if tournoi.en_cours(self.etat):
            return "preparer" if self.vers_preparer else "suivre"
        if time.time() - self.lance_a < 15:
            return "demarrage"      # le processus vient d'etre lance, il ecrit bientot
        if self.etat and not self.bilan_vu:
            return "bilan"
        return "preparer"

    def config_courante(self) -> dict:
        config = dict(self.config)
        config["moteurs"] = sorted(self.selection)
        return config

    def programme(self):
        """Le programme estime, recalcule seulement quand un reglage change."""
        config = self.config_courante()
        cle = json.dumps([config["moteurs"], config["parties"], config["budget"]])
        if self._programme[0] != cle:
            duels = tournoi.programme(config["moteurs"], self.vitesses, config["budget"] * 60,
                                      config["parties"] or config["max"],
                                      config["parties"] or config["min"], 3, self.dossier)
            self._programme = (cle, duels)
        return self._programme[1]

    # -------------------------------------------------------------- actions
    def lancer(self, config: Optional[dict] = None) -> None:
        config = config or self.config_courante()
        absents = [c for c in config["moteurs"] if not ENGINES[c].disponible()]
        if absents:
            self.message = ENGINES[absents[0]].pourquoi_indisponible()
            return
        self.config = dict(config)
        tournoi.lancer_en_arriere_plan(config, self.dossier)
        self.lance_a = time.time()
        self.bilan_vu = False
        self.arme_arret = False
        self.message = None
        self.defilement = 0

    def ajouter(self) -> None:
        """Met le tournoi prepare en file : il demarrera seul quand le tournoi
        en cours sera termine."""
        config = self.config_courante()
        absents = [c for c in config["moteurs"] if not ENGINES[c].disponible()]
        if absents:
            self.message = ENGINES[absents[0]].pourquoi_indisponible()
            return
        tournoi.ajouter_a_la_file(config, self.dossier)
        self._file = (0.0, [])
        self.vers_preparer = False
        self.message = None

    def lancer_file(self) -> None:
        tournoi.lancer_en_arriere_plan(None, self.dossier)
        self.lance_a = time.time()
        self.bilan_vu = False
        self.arme_arret = False
        self._file = (0.0, [])

    def retirer(self, fichier: str) -> None:
        tournoi.retirer_de_la_file(fichier)
        self._file = (0.0, [])

    def charge(self, pas: int) -> None:
        """Plus ou moins de parties simultanees, sans rien arreter."""
        etat = self.etat or {}
        maximum = etat.get("config", {}).get("paralleles", 1)
        actuelle = etat.get("limite") or maximum
        voulue = max(1, min(maximum, actuelle + pas))
        if voulue != actuelle:
            tournoi.envoyer_commande("paralleles", self.dossier, voulue)
            etat["limite"] = voulue          # affiche tout de suite, le tournoi confirmera
            self._lu = time.time()

    def commande(self, nom: str) -> None:
        tournoi.envoyer_commande(nom, self.dossier)
        self._lu = 0      # on relit l'etat au prochain tour pour voir l'effet

    def arreter(self) -> None:
        if self.arme_arret:
            self.commande("arreter")
            self.arme_arret = False
        else:
            self.arme_arret = True

    def basculer(self, cle: str) -> None:
        if cle in self.selection:
            self.selection.discard(cle)
        else:
            self.selection.add(cle)

    def choisir_groupe(self, cles) -> None:
        self.selection = {c for c in cles if ENGINES[c].disponible()}

    def regler(self, cle: str, choix, pas: int) -> None:
        self.config[cle] = _suivant(choix, self.config.get(cle), pas)

    # --------------------------------------------------------------- entrees
    def handle(self, event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_t):
                self.app.view = "board"
            elif event.key == pygame.K_SPACE and self.mode() == "suivre":
                self.commande("reprendre" if self.etat.get("statut") == "en pause" else "pause")
            elif event.key == pygame.K_r:
                self.refresh()
            return
        if event.type == pygame.MOUSEWHEEL:
            self.defilement = max(0, self.defilement - event.y)
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for rect, action in reversed(self._zones):
                if rect.collidepoint(event.pos):
                    action()
                    return
            self.arme_arret = False

    # ------------------------------------------------------------ elements
    def _zone(self, rect, action) -> None:
        self._zones.append((pygame.Rect(rect), action))

    def _bouton(self, screen, rect, libelle, action, actif=True, principal=False,
                danger=False, taille=16):
        rect = pygame.Rect(rect)
        survol = actif and rect.collidepoint(self.app.mouse)
        if principal and actif:
            fond = (150, 186, 255) if survol else theme.ACCENT
            encre = (18, 20, 24)
        else:
            fond = (58, 64, 78) if survol else theme.PANEL_SOFT
            encre = (theme.BAD if danger else theme.TEXT) if actif else theme.TEXT_DIM
        pygame.draw.rect(screen, fond, rect, border_radius=9)
        if not (principal and actif):
            pygame.draw.rect(screen, theme.BORDER, rect, width=1, border_radius=9)
        theme.text(screen, libelle, rect.center, taille, encre, bold=principal, anchor="center")
        if actif:
            self._zone(rect, action)
        return rect

    def _barre(self, screen, rect, fraction, couleur=None) -> None:
        rect = pygame.Rect(rect)
        pygame.draw.rect(screen, theme.PANEL_SOFT, rect, border_radius=rect.height // 2)
        plein = pygame.Rect(rect.x, rect.y, int(rect.width * max(0.0, min(1.0, fraction))), rect.height)
        if plein.width:
            pygame.draw.rect(screen, couleur or theme.ACCENT, plein, border_radius=rect.height // 2)

    def _panneau(self, screen, rect, titre=None) -> None:
        pygame.draw.rect(screen, theme.PANEL, rect, border_radius=12)
        if titre:
            theme.text(screen, titre, (rect.x + 16, rect.y + 14), 13, theme.TEXT_DIM, bold=True)

    # ------------------------------------------------------------------ rendu
    def draw(self, screen) -> None:
        self._lire_etat()
        self._zones = []
        L = self.app.L
        screen.fill(theme.BG)
        mode = self.mode()
        theme.text(screen, "Tournoi", (L.margin, 28), 30, theme.TEXT, bold=True)
        en_route = tournoi.en_cours(self.etat)
        attente = len(self.file())
        preparer = ("Un tournoi tourne : celui-ci ira dans la file d'attente" if en_route else
                    "%d tournoi%s en file d'attente : ils démarreront après celui que tu lances"
                    % (attente, "s" if attente > 1 else "") if attente else
                    "Choisis les moteurs et les réglages, le programme se calcule en direct")
        sous_titre = {
            "preparer": preparer,
            "demarrage": "Démarrage du tournoi…",
            "suivre": "Le tournoi tourne dans son propre processus : tu peux fermer l'application",
            "bilan": "Le dernier tournoi",
        }[mode]
        theme.text(screen, sous_titre, (L.margin, 66), 17, theme.TEXT_DIM)
        self._bouton(screen, (L.width - L.margin - 120, 28, 120, 38), "Retour",
                     lambda: setattr(self.app, "view", "board"))
        if mode == "preparer" and en_route:
            self._bouton(screen, (L.width - L.margin - 120 - 10 - 190, 28, 190, 38),
                         "Revenir au suivi", lambda: setattr(self, "vers_preparer", False))

        contenu = pygame.Rect(L.margin, 100, L.width - 2 * L.margin, L.height - 100 - L.margin - 26)
        if mode == "preparer":
            self._preparer(screen, contenu)
        elif mode == "suivre":
            self._suivre(screen, contenu)
        elif mode == "bilan":
            self._bilan(screen, contenu)
        else:
            self._panneau(screen, contenu)
            theme.text(screen, "Calibrage des moteurs, puis les premières parties…",
                       contenu.center, 20, theme.TEXT_DIM, anchor="center")

        aide = {"preparer": "Coche au moins deux moteurs · Échap pour revenir",
                "suivre": "Espace : pause / reprise · molette pour faire défiler · Échap pour revenir",
                "bilan": "Échap pour revenir", "demarrage": ""}[mode]
        theme.text(screen, self.message or aide, (L.margin, L.height - L.margin + 4), 16,
                   theme.BAD if self.message else theme.TEXT_DIM)

    # ---------------------------------------------------------- preparer
    def _preparer(self, screen, contenu) -> None:
        gauche = pygame.Rect(contenu.x, contenu.y, int(contenu.width * 0.36), contenu.height)
        droite_x = gauche.right + 16
        reglages = pygame.Rect(droite_x, contenu.y, contenu.right - droite_x, 254)
        prog = pygame.Rect(droite_x, reglages.bottom + 12, reglages.width,
                           contenu.bottom - reglages.bottom - 12 - 58)
        self._moteurs(screen, gauche)
        self._reglages(screen, reglages)
        duels = self._programme_panneau(screen, prog)

        a_jouer = sum(d["a_jouer"] for d in duels) if duels else 0
        pret = len(self.selection) >= 2 and a_jouer > 0
        en_route = tournoi.en_cours(self.etat)
        if not pret:
            libelle = "Choisis au moins deux moteurs" if len(self.selection) < 2 else "Rien à jouer"
        else:
            libelle = "Ajouter à la file" if en_route else "Lancer le tournoi"
        self._bouton(screen, (contenu.right - 300, contenu.bottom - 46, 300, 46), libelle,
                     self.ajouter if en_route else self.lancer, actif=pret, principal=True, taille=17)
        attente = len(self.file())
        if attente and not en_route:
            self._bouton(screen, (contenu.right - 300 - 12 - 240, contenu.bottom - 46, 240, 46),
                         "Lancer la file (%d)" % attente, self.lancer_file, taille=16)

    def _moteurs(self, screen, rect) -> None:
        self._panneau(screen, rect, "MOTEURS · %d CHOISIS" % len(self.selection))
        nos = [c for c in ENGINES if c not in etalons()]
        groupes = [("Rapides", ["random", "greedy", "minimax2"]), ("Les nôtres", nos),
                   ("Étalons", list(etalons())), ("Aucun", [])]
        x = rect.x + 14
        for libelle, cles in groupes:
            largeur = theme.font(14).size(libelle)[0] + 22
            puce = pygame.Rect(x, rect.y + 40, largeur, 26)
            survol = puce.collidepoint(self.app.mouse)
            pygame.draw.rect(screen, (58, 64, 78) if survol else theme.PANEL_SOFT, puce, border_radius=13)
            theme.text(screen, libelle, puce.center, 14, theme.TEXT, anchor="center")
            self._zone(puce, lambda c=cles: self.choisir_groupe(c))
            x += largeur + 6

        # Un moteur de plus a chaque episode : les lignes se resserrent, puis la
        # liste passe sur deux colonnes (sans la colonne des temps) si besoin.
        nombre = max(1, len(ENGINES))
        colonnes, par_colonne = 1, nombre
        hauteur = (rect.height - 86) // nombre
        if hauteur < 20:
            colonnes, par_colonne = 2, -(-nombre // 2)
            hauteur = (rect.height - 86) // par_colonne
        hauteur = max(18, min(34, hauteur))
        taille = 16 if hauteur >= 24 else 14
        largeur = (rect.width - 16) // colonnes
        for index, (cle, cls) in enumerate(ENGINES.items()):
            ligne = pygame.Rect(rect.x + 8 + (index // par_colonne) * largeur,
                                rect.y + 78 + (index % par_colonne) * hauteur, largeur, hauteur - 2)
            dispo = cls.disponible()
            coche = cle in self.selection
            if ligne.collidepoint(self.app.mouse) and dispo:
                pygame.draw.rect(screen, (46, 51, 62), ligne, border_radius=7)
            case = pygame.Rect(ligne.x + 8, ligne.centery - 9, 18, 18)
            pygame.draw.rect(screen, theme.ACCENT if coche else theme.PANEL_SOFT, case, border_radius=4)
            pygame.draw.rect(screen, theme.BORDER, case, width=1, border_radius=4)
            if coche:
                pygame.draw.lines(screen, (18, 20, 24), False,
                                  [(case.x + 4, case.centery), (case.x + 8, case.bottom - 5),
                                   (case.right - 4, case.y + 4)], 3)
            place = ligne.right - case.right - 16
            if colonnes == 1:
                note = _par_coup(self.vitesses.get(cle)) if dispo else "indisponible"
                theme.text(screen, note, (ligne.right - 8, ligne.centery), 14,
                           theme.BAD if not dispo else theme.TEXT_DIM, anchor="midright")
                place -= theme.font(14).size(note)[0] + 10
            nom = cls.name if colonnes == 1 else nom_court(cle)
            theme.text(screen, self.app._fit(nom, taille, place),
                       (case.right + 10, ligne.centery), taille,
                       theme.TEXT if dispo else theme.TEXT_DIM, anchor="midleft")
            if dispo:
                self._zone(ligne, lambda c=cle: self.basculer(c))

    def _reglages(self, screen, rect) -> None:
        self._panneau(screen, rect, "RÉGLAGES")
        c = self.config
        auto = c.get("parties") is None
        lignes = [
            ("Parties par duel", "selon le budget" if auto else "%d" % c["parties"],
             "parties", CHOIX_PARTIES, True),
            ("Budget par duel", "%g min" % c["budget"], "budget", CHOIX_BUDGET, auto),
            ("Parties simultanées", "%d sur %d cœurs" % (c["paralleles"], self.coeurs),
             "paralleles", list(range(1, self.coeurs + 1)), True),
            ("Limite de coups", "%d" % c["max_moves"], "max_moves", CHOIX_COUPS, True),
            ("Durée maximale", "illimitée" if not c.get("max_minutes")
             else _duree(c["max_minutes"] * 60), "max_minutes", CHOIX_DUREE, True),
        ]
        y = rect.y + 42
        for libelle, valeur, cle, choix, actif in lignes:
            self._ligne_reglage(screen, rect, y, libelle, valeur, actif,
                                lambda k=cle, ch=choix: self.regler(k, ch, -1),
                                lambda k=cle, ch=choix: self.regler(k, ch, +1))
            y += 34
        self._ligne_reglage(screen, rect, y, "Mini-plateau pendant le tournoi",
                            "oui" if self.plateau else "non", True,
                            lambda: setattr(self, "plateau", not self.plateau),
                            lambda: setattr(self, "plateau", not self.plateau))

    def _ligne_reglage(self, screen, rect, y, libelle, valeur, actif, moins, plus) -> None:
        theme.text(screen, libelle, (rect.x + 16, y + 14), 16,
                   theme.TEXT if actif else theme.TEXT_DIM, anchor="midleft")
        droite = rect.right - 16
        self._bouton(screen, (droite - 30, y, 30, 28), ">", plus, actif=actif, taille=15)
        boite = pygame.Rect(droite - 30 - 6 - 170, y, 170, 28)
        pygame.draw.rect(screen, theme.PANEL_SOFT, boite, border_radius=7)
        theme.text(screen, valeur, boite.center, 15, theme.TEXT if actif else theme.TEXT_DIM,
                   anchor="center")
        self._bouton(screen, (boite.x - 6 - 30, y, 30, 28), "<", moins, actif=actif, taille=15)

    def _programme_panneau(self, screen, rect):
        self._panneau(screen, rect, "PROGRAMME")
        if len(self.selection) < 2:
            theme.text(screen, "Coche au moins deux moteurs pour voir le programme.",
                       (rect.x + 16, rect.y + 44), 16, theme.TEXT_DIM)
            return []
        duels = self.programme()
        a_jouer = sum(d["a_jouer"] for d in duels)
        total = sum(d["estimation"] for d in duels)
        paralleles = self.config["paralleles"]
        if a_jouer:
            resume = "%d duel%s · %d partie%s à jouer · environ %s à %d en parallèle" % (
                len(duels), "s" if len(duels) > 1 else "", a_jouer, "s" if a_jouer > 1 else "",
                _duree(total / max(1, paralleles)), paralleles)
        else:
            resume = ("%d duel%s, tous déjà joués : augmente les parties par duel pour en"
                      " ajouter" % (len(duels), "s" if len(duels) > 1 else ""))
        theme.text(screen, self.app._fit(resume, 16, rect.width - 32), (rect.x + 16, rect.y + 38),
                   16, theme.TEXT, bold=True)
        if any(not d["estime"] for d in duels):
            theme.text(screen, self.app._fit("Certains moteurs n'ont jamais été calibrés :"
                       " l'estimation est grossière, ils seront mesurés au lancement.", 14,
                       rect.width - 32), (rect.x + 16, rect.y + 60), 14, theme.TEXT_DIM)

        colonnes = [("DUEL", 0.0), ("ACQUIS", 0.46), ("CIBLE", 0.60), ("À JOUER", 0.73), ("DURÉE", 0.87)]
        haut = rect.y + 86
        largeur = rect.width - 32
        for titre, part in colonnes:
            theme.text(screen, titre, (rect.x + 16 + largeur * part, haut), 12, theme.TEXT_DIM, bold=True)
        place = max(1, (rect.bottom - haut - 44) // 24)
        for index, d in enumerate(duels[:place]):
            y = haut + 20 + index * 24
            complet = d["a_jouer"] == 0
            couleur = theme.TEXT_DIM if complet else theme.TEXT
            nom = "%s  vs  %s" % (ENGINES[d["a"]].name, ENGINES[d["b"]].name)
            for valeur, part in [(self.app._fit(nom, 15, largeur * 0.45), 0.0),
                                 (str(d["acquis"]), 0.46), (str(d["parties"]), 0.60),
                                 ("—" if complet else str(d["a_jouer"]), 0.73),
                                 ("complet" if complet else _duree(d["estimation"]), 0.87)]:
                theme.text(screen, valeur, (rect.x + 16 + largeur * part, y), 15, couleur)
        if len(duels) > place:
            theme.text(screen, "+ %d autres duels" % (len(duels) - place),
                       (rect.x + 16, rect.bottom - 26), 14, theme.TEXT_DIM)
        return duels

    # ------------------------------------------------------------ suivre
    def _entete_progression(self, screen, rect, etat) -> None:
        total = max(1, etat.get("parties_total", 0))
        jouees = etat.get("parties_jouees", 0)
        duels = etat.get("duels", [])
        finis = sum(1 for d in duels if d["a_jouer"] and d["jouees"] >= d["a_jouer"])
        statut = etat.get("statut", "?")
        couleur = {"en pause": (245, 200, 80), "arret demande": theme.BAD}.get(statut, theme.GOOD)
        theme.text(screen, LIBELLES.get(statut, statut).upper(), (rect.x + 16, rect.y + 16), 14,
                   couleur, bold=True)
        self._barre(screen, (rect.x + 16, rect.y + 42, rect.width - 32, 12), jouees / total)
        restant = etat.get("restant_estime")
        ligne = "%d / %d parties · %d / %d duels · écoulé %s%s · %d en parallèle" % (
            jouees, etat.get("parties_total", 0), finis, len(duels),
            _duree(etat.get("secondes_ecoulees", 0)),
            " · reste environ %s" % _duree(restant) if restant else "",
            etat.get("limite") or etat.get("config", {}).get("paralleles", 1))
        theme.text(screen, self.app._fit(ligne, 16, rect.width - 32), (rect.x + 16, rect.y + 64), 16, theme.TEXT)
        if etat.get("message"):
            theme.text(screen, self.app._fit(etat["message"], 14, rect.width - 32),
                       (rect.x + 16, rect.y + 88), 14, theme.TEXT_DIM)

    def _suivre(self, screen, contenu) -> None:
        etat = self.etat
        entete = pygame.Rect(contenu.x, contenu.y, contenu.width, 114)
        self._panneau(screen, entete)
        self._entete_progression(screen, entete, etat)
        self._reglage_charge(screen, entete, etat)

        bas = contenu.bottom - 46
        corps = pygame.Rect(contenu.x, entete.bottom + 12, contenu.width, bas - 12 - entete.bottom - 12)
        if self.plateau:
            cote = min(int(corps.width * 0.40), corps.height)
            plateau = pygame.Rect(corps.right - cote, corps.y, cote, corps.height)
            liste = pygame.Rect(corps.x, corps.y, corps.width - cote - 12, corps.height)
            self._mini_plateau(screen, plateau, etat)
        else:
            liste = corps
        liste = self._panneau_file(screen, liste)
        if etat.get("statut") == "calibrage":
            self._calibrage(screen, liste, etat)
        else:
            self._liste_duels(screen, liste, etat.get("duels", []))

        en_pause = etat.get("statut") == "en pause"
        x = contenu.x
        for libelle, action, danger in [
            ("Reprendre" if en_pause else "Pause",
             lambda: self.commande("reprendre" if en_pause else "pause"), False),
            ("Confirmer l'arrêt ?" if self.arme_arret else "Arrêter", self.arreter, True),
            ("Mini-plateau : %s" % ("oui" if self.plateau else "non"),
             lambda: setattr(self, "plateau", not self.plateau), False),
            ("Statistiques", self.app.show_stats, False),
            ("Préparer le suivant", lambda: setattr(self, "vers_preparer", True), False),
        ]:
            largeur = 200 if libelle.startswith(("Confirmer", "Mini", "Préparer")) else 150
            actif = etat.get("statut") != "arret demande" or libelle.startswith(("Mini", "Stat", "Prép"))
            self._bouton(screen, (x, bas, largeur, 46), libelle, action, actif=actif, danger=danger)
            x += largeur + 10

    def _reglage_charge(self, screen, entete, etat) -> None:
        """Parties simultanees, reglables pendant le tournoi. Baisser soulage
        la machine des que les parties en cours se terminent."""
        maximum = etat.get("config", {}).get("paralleles", 1)
        actuelle = etat.get("limite") or maximum
        droite = entete.right - 16
        self._bouton(screen, (droite - 30, entete.y + 10, 30, 26), ">", lambda: self.charge(+1),
                     actif=actuelle < maximum, taille=14)
        boite = pygame.Rect(droite - 30 - 6 - 84, entete.y + 10, 84, 26)
        pygame.draw.rect(screen, theme.PANEL_SOFT, boite, border_radius=7)
        theme.text(screen, "%d / %d" % (actuelle, maximum), boite.center, 15, theme.TEXT, anchor="center")
        self._bouton(screen, (boite.x - 6 - 30, entete.y + 10, 30, 26), "<", lambda: self.charge(-1),
                     actif=actuelle > 1, taille=14)
        theme.text(screen, "Parties simultanées", (boite.x - 6 - 30 - 12, entete.y + 23), 14,
                   theme.TEXT_DIM, anchor="midright")

    def _panneau_file(self, screen, rect):
        """La file d'attente, sous la liste des duels. Renvoie la place restante."""
        entrees = self.file()
        if not entrees:
            return rect
        visibles = entrees[:3]
        hauteur = 40 + 26 * len(visibles) + (18 if len(entrees) > 3 else 0)
        bloc = pygame.Rect(rect.x, rect.bottom - hauteur, rect.width, hauteur)
        self._panneau(screen, bloc, "FILE D'ATTENTE · %d TOURNOI%s ENSUITE"
                      % (len(entrees), "S" if len(entrees) > 1 else ""))
        for numero, (fichier, config) in enumerate(visibles, 1):
            y = bloc.y + 36 + (numero - 1) * 26
            noms = ", ".join(nom_court(c) for c in config.get("moteurs", []))
            detail = ("%s parties par duel" % config["parties"] if config.get("parties")
                      else "budget %g min" % config.get("budget", 10))
            texte = "%d. %s · %s · %d en parallèle" % (numero, noms, detail, config.get("paralleles", 1))
            theme.text(screen, self.app._fit(texte, 14, bloc.width - 80), (bloc.x + 16, y + 10), 14,
                       theme.TEXT, anchor="midleft")
            self._bouton(screen, (bloc.right - 50, y, 34, 22), "x",
                         lambda f=fichier: self.retirer(f), danger=True, taille=13)
        if len(entrees) > 3:
            theme.text(screen, "+ %d autres" % (len(entrees) - 3), (bloc.x + 16, bloc.bottom - 20), 13,
                       theme.TEXT_DIM)
        return pygame.Rect(rect.x, rect.y, rect.width, rect.height - hauteur - 10)

    def _calibrage(self, screen, rect, etat) -> None:
        self._panneau(screen, rect, "CALIBRAGE SUR CETTE MACHINE")
        mesures = etat.get("calibrage", {})
        moteurs = etat.get("config", {}).get("moteurs", [])
        for index, cle in enumerate(moteurs):
            y = rect.y + 46 + index * 28
            valeur = mesures.get(cle)
            theme.text(screen, ENGINES[cle].name if cle in ENGINES else cle, (rect.x + 16, y), 16,
                       theme.TEXT if valeur is not None else theme.TEXT_DIM)
            theme.text(screen, _par_coup(valeur) if valeur is not None else "…",
                       (rect.right - 16, y), 16, theme.TEXT_DIM, anchor="topright")

    def _liste_duels(self, screen, rect, duels, actif: bool = True) -> None:
        self._panneau(screen, rect, "DUELS")
        en_cours = [d for d in duels if d["en_cours"] or 0 < d["jouees"] < d["a_jouer"]]
        interrompus = [] if actif else en_cours
        if not actif:
            en_cours = []
        termines = [d for d in duels if d["a_jouer"] and d["jouees"] >= d["a_jouer"] and not d["en_cours"]]
        a_venir = [d for d in duels if d["a_jouer"] and d["jouees"] == 0 and not d["en_cours"]]
        lignes = [("en cours", d) for d in en_cours] + [("interrompu", d) for d in interrompus] \
            + [("termine", d) for d in termines] + [("a venir", d) for d in a_venir]
        place = max(1, (rect.height - 50) // 34)
        self.defilement = min(self.defilement, max(0, len(lignes) - place))
        largeur = rect.width - 32
        for index, (sorte, d) in enumerate(lignes[self.defilement:self.defilement + place]):
            y = rect.y + 42 + index * 34
            if sorte == "en cours":
                pygame.draw.rect(screen, (40, 48, 64), (rect.x + 8, y - 4, rect.width - 16, 30),
                                 border_radius=7)
            couleur = theme.TEXT_DIM if sorte == "a venir" else theme.TEXT
            nom = "%s  vs  %s" % (nom_court(d["a"]), nom_court(d["b"]))
            theme.text(screen, self.app._fit(nom, 15, largeur * 0.40), (rect.x + 16, y + 11), 15,
                       couleur, bold=sorte == "en cours", anchor="midleft")
            if sorte == "a venir":
                theme.text(screen, "%d parties %s" % (d["a_jouer"], "à jouer" if actif else "non jouées"),
                           (rect.x + 16 + largeur * 0.42, y + 11), 14, theme.TEXT_DIM, anchor="midleft")
                continue
            theme.text(screen, "%d - %d - %d" % (d["victoires_a"], d["nulles"], d["victoires_b"]),
                       (rect.x + 16 + largeur * 0.42, y + 11), 15, theme.TEXT, anchor="midleft")
            self._barre(screen, (rect.x + 16 + largeur * 0.54, y + 6, largeur * 0.11, 10),
                        d["jouees"] / max(1, d["a_jouer"]),
                        (245, 200, 80) if sorte == "interrompu" else None)
            jouees = d["victoires_a"] + d["nulles"] + d["victoires_b"]
            if jouees:
                score = (d["victoires_a"] + 0.5 * d["nulles"]) / jouees
                ecart = donnees.ecart_elo(donnees.score_corrige(d["victoires_a"], d["nulles"], jouees))
                texte = "%d/%d · %.0f %% · %+.0f" % (d["jouees"], d["a_jouer"], 100 * score, ecart)
            else:
                texte = "%d/%d" % (d["jouees"], d["a_jouer"])
            if d["en_cours"]:
                texte += " · %d en jeu" % d["en_cours"]
            if sorte == "interrompu":
                texte += " · interrompu"
            theme.text(screen, self.app._fit(texte, 14, largeur * 0.33),
                       (rect.right - 16, y + 11), 14, theme.TEXT_DIM, anchor="midright")
        if len(lignes) > place:
            theme.text(screen, "%d-%d / %d · molette" % (self.defilement + 1,
                       min(len(lignes), self.defilement + place), len(lignes)),
                       (rect.right - 16, rect.y + 14), 12, theme.TEXT_DIM, anchor="topright")

    def _mini_plateau(self, screen, rect, etat) -> None:
        self._panneau(screen, rect, "PARTIE EN DIRECT")
        parties = etat.get("parties_en_cours", [])
        if not parties:
            theme.text(screen, "En attente d'une partie…", rect.center, 16, theme.TEXT_DIM,
                       anchor="center")
            return
        self.partie_vue %= len(parties)
        partie = parties[self.partie_vue]
        if len(parties) > 1:
            self._bouton(screen, (rect.right - 76, rect.y + 8, 30, 26), "<",
                         lambda: setattr(self, "partie_vue", self.partie_vue - 1), taille=14)
            self._bouton(screen, (rect.right - 42, rect.y + 8, 30, 26), ">",
                         lambda: setattr(self, "partie_vue", self.partie_vue + 1), taille=14)
            theme.text(screen, "%d / %d" % (self.partie_vue + 1, len(parties)),
                       (rect.right - 84, rect.y + 21), 13, theme.TEXT_DIM, anchor="midright")
        case = max(12, min((rect.width - 32) // 8, (rect.height - 120) // 8))
        plateau = pygame.Rect(0, 0, 8 * case, 8 * case)
        plateau.midtop = (rect.centerx, rect.y + 66)
        board = chess.Board(partie["fen"])
        dernier = chess.Move.from_uci(partie["dernier_coup"]) if partie.get("dernier_coup") else None
        for carre in chess.SQUARES:
            colonne, rangee = chess.square_file(carre), chess.square_rank(carre)
            r = pygame.Rect(plateau.x + colonne * case, plateau.y + (7 - rangee) * case, case, case)
            couleur = theme.LIGHT_SQ if (colonne + rangee) % 2 else theme.DARK_SQ
            screen.fill(couleur, r)
            if dernier and carre in (dernier.from_square, dernier.to_square):
                teinte = pygame.Surface((case, case), pygame.SRCALPHA)
                teinte.fill(theme.LAST_MOVE)
                screen.blit(teinte, r)
            piece = board.piece_at(carre)
            if piece:
                screen.blit(piece_surface(piece, case), r)
        nom = lambda cle: ENGINES[cle].name if cle in ENGINES else cle
        theme.text(screen, "%s (noirs)" % nom(partie["noirs"]), (plateau.x, plateau.y - 6), 14,
                   theme.TEXT, anchor="bottomleft")
        theme.text(screen, "%s (blancs)" % nom(partie["blancs"]), (plateau.x, plateau.bottom + 6), 14,
                   theme.TEXT, anchor="topleft")
        theme.text(screen, "coup %d" % ((partie.get("demi_coups", 0) + 1) // 2),
                   (plateau.right, plateau.bottom + 6), 14, theme.TEXT_DIM, anchor="topright")

    # ------------------------------------------------------------- bilan
    def _bilan(self, screen, contenu) -> None:
        etat = self.etat
        statut = etat.get("statut", "?")
        mort = statut in ACTIFS        # actif dans le fichier, mais plus personne ne l'ecrit
        titre = {"termine": "Tournoi terminé", "arrete": "Tournoi arrêté",
                 "erreur": "Le tournoi a planté"}.get(statut, "Le tournoi s'est interrompu")
        entete = pygame.Rect(contenu.x, contenu.y, contenu.width, 114)
        self._panneau(screen, entete)
        theme.text(screen, titre, (entete.x + 16, entete.y + 14), 24,
                   theme.BAD if statut == "erreur" or mort else theme.TEXT, bold=True)
        detail = "%d / %d parties jouées en %s" % (etat.get("parties_jouees", 0),
                                                  etat.get("parties_total", 0),
                                                  _duree(etat.get("secondes_ecoulees", 0)))
        if mort:
            detail += " · le processus s'est arrêté sans prévenir (machine éteinte ?)"
        if etat.get("erreur"):
            detail += " · %s" % etat["erreur"]
        theme.text(screen, self.app._fit(detail, 16, entete.width - 32), (entete.x + 16, entete.y + 52),
                   16, theme.TEXT_DIM)
        if statut != "termine":
            theme.text(screen, "Relancer reprend la suite : les parties déjà jouées ne sont pas rejouées.",
                       (entete.x + 16, entete.y + 78), 15, theme.TEXT_DIM)

        bas = contenu.bottom - 46
        liste = pygame.Rect(contenu.x, entete.bottom + 12, contenu.width, bas - 12 - entete.bottom - 12)
        liste = self._panneau_file(screen, liste)
        self._liste_duels(screen, liste, etat.get("duels", []), actif=False)

        x = contenu.x
        self._bouton(screen, (x, bas, 220, 46), "Voir les statistiques", self.app.show_stats,
                     principal=True)
        x += 230
        if statut != "termine" and etat.get("config"):
            self._bouton(screen, (x, bas, 200, 46), "Reprendre la suite",
                         lambda: self.lancer(dict(etat["config"])))
            x += 210
        self._bouton(screen, (x, bas, 200, 46), "Nouveau tournoi",
                     lambda: setattr(self, "bilan_vu", True))
        x += 210
        attente = len(self.file())
        if attente:
            self._bouton(screen, (x, bas, 220, 46), "Lancer la file (%d)" % attente, self.lancer_file)
