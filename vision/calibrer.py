"""Etape vision 1 : calibrer la webcam au-dessus du plateau.

    python -m vision.calibrer --source 0                  # la webcam
    python -m vision.calibrer --source plateau.jpg        # une photo
    python -m vision.calibrer --verifier                  # la webcam a-t-elle bouge ?

Pose le plateau en position de depart, puis clique ses 4 coins (les coins de
la zone de jeu, pas ceux du cadre), dans n'importe quel ordre. La vue de
dessus s'affiche avec le nom des cases et a1 en rouge.

    clic gauche      pose un coin, ou attrape un coin deja pose pour le deplacer
    clic droit       retire le dernier coin (Retour arriere aussi)
    R                tourne le plateau d'un quart de tour
    M                miroir (a1 et h1 echangent leur place)
    A                relance la detection automatique du sens
    Entree           sauvegarde
    Echap / Q        quitte sans sauvegarder

Sans fenetre (pour un test ou un script), on donne les coins directement :

    python -m vision.calibrer --source plateau.jpg --coins "412,88;905,95;1010,640;300,632" \\
        --sans-fenetre --apercu vision/donnees/apercu.png
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Tuple

import cv2
import numpy as np

from .calibration import CHEMIN_DEFAUT, Calibration, miroir, orientation_pour, tourner
from .dessin import (bandeau, dessiner_coins, dessiner_grille_image,
                     dessiner_grille_vue, loupe)
from .orientation import detecter_orientation
from .source import ecrire_image, lire_resolution, ouvrir_source

FENETRE = "Calibration : clique les 4 coins de la zone de jeu"
FENETRE_VUE = "Vue de dessus"
AFFICHAGE_MAX = (1280, 760)
RAYON_ATTRAPE = 15          # pixels d'ecran : a cette distance, on attrape un coin

TOUCHE_ENTREE = (13, 10)
TOUCHE_ECHAP = 27
TOUCHE_RETOUR = 8


def lire_coins(texte: str) -> List[Tuple[float, float]]:
    """'x,y;x,y;x,y;x,y' -> [(x, y), ...]"""
    coins = []
    for morceau in texte.replace(" ", "").split(";"):
        if morceau:
            x, y = morceau.split(",")
            coins.append((float(x), float(y)))
    if len(coins) != 4:
        raise ValueError("--coins attend 4 points, pas %d" % len(coins))
    return coins


# ---------------------------------------------------------------------------
# Ce que l'on calibre, independamment de l'affichage

class Session:
    """Les coins cliques et le sens du plateau, et ce qu'on en deduit."""

    def __init__(self, taille_image: Tuple[int, int], taille_vue: int, source: str):
        self.taille_image = taille_image
        self.taille_vue = taille_vue
        self.source = source
        self.coins: List[List[float]] = []
        self.a1, self.h1 = "bas-gauche", "bas-droite"
        self.methode = "manuel"
        self.confiance: Optional[float] = None
        self.message = ""
        self.a_confirmer = False        # sens incertain : il faut le regarder avant de sauver

    def reprendre(self, calib: Calibration) -> None:
        calib = calib.pour_taille(*self.taille_image)
        self.coins = [list(p) for p in calib.coins_image]
        self.a1, self.h1 = calib.a1, calib.h1
        self.methode, self.confiance = calib.methode_orientation, calib.confiance_orientation
        self.message = "Calibration precedente chargee : ajuste les coins ou Entree."

    def calibration(self) -> Optional[Calibration]:
        if len(self.coins) != 4:
            return None
        return Calibration(coins_image=[tuple(p) for p in self.coins],
                           taille_image=self.taille_image, taille_vue=self.taille_vue,
                           a1=self.a1, h1=self.h1, source=self.source,
                           methode_orientation=self.methode,
                           confiance_orientation=self.confiance)

    def detecter(self, image: np.ndarray) -> None:
        """Devine le sens. S'il est incertain, on garde le sens actuel et on le dit."""
        calib = self.calibration()
        if calib is None:
            return
        o = detecter_orientation(calib.redresser(image))
        if o.sure:
            self.a1, self.h1 = o.a1, o.h1
            self.methode, self.confiance = "auto", o.confiance
            self.a_confirmer = False
            self.message = "Sens detecte (confiance %.2f). Verifie a1 en rouge, puis Entree." % o.confiance
        else:
            self.methode, self.confiance = "manuel", None
            self.a_confirmer = True
            self.message = ("Sens INCERTAIN (confiance %.2f) : mets a1 au bon endroit "
                            "avec R et M, puis Entree." % o.confiance)

    def corriger(self, nouveau: Tuple[str, str]) -> None:
        self.a1, self.h1 = nouveau
        self.methode, self.confiance = "manuel", None
        self.a_confirmer = False
        self.message = "Sens choisi a la main : Blancs en %s." % self.calibration().cote_blancs


# ---------------------------------------------------------------------------
# La fenetre

class Souris:
    def __init__(self, session: Session, echelle: float):
        self.session = session
        self.echelle = echelle
        self.position: Optional[Tuple[float, float]] = None
        self.attrape: Optional[int] = None
        self.coins_changes = False      # le 4e coin vient d'etre pose

    def __call__(self, evenement, x, y, flags, _param):
        px, py = x / self.echelle, y / self.echelle
        self.position = (px, py)
        coins = self.session.coins
        if evenement == cv2.EVENT_LBUTTONDOWN:
            proche = self._proche(px, py)
            if proche is not None:
                self.attrape = proche
            elif len(coins) < 4:
                coins.append([px, py])
                self.coins_changes = len(coins) == 4
        elif evenement == cv2.EVENT_MOUSEMOVE and self.attrape is not None:
            coins[self.attrape] = [px, py]
        elif evenement == cv2.EVENT_LBUTTONUP:
            self.attrape = None
        elif evenement == cv2.EVENT_RBUTTONDOWN and coins:
            coins.pop()

    def _proche(self, px, py) -> Optional[int]:
        rayon = RAYON_ATTRAPE / self.echelle
        meilleur, distance = None, rayon
        for i, (cx, cy) in enumerate(self.session.coins):
            d = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
            if d <= distance:
                meilleur, distance = i, d
        return meilleur


def _fenetre_ouverte(nom: str) -> bool:
    try:
        return cv2.getWindowProperty(nom, cv2.WND_PROP_VISIBLE) >= 1
    except cv2.error:
        return False


def _affichage(image: np.ndarray, session: Session, souris: Souris) -> np.ndarray:
    echelle = souris.echelle
    calib = session.calibration()
    fond = dessiner_grille_image(image, calib, noms=False) if calib else image
    ecran = cv2.resize(fond, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA) \
        if echelle != 1 else fond.copy()
    dessiner_coins(ecran, session.coins, echelle, souris.attrape)
    # La loupe, pendant qu'on pose ou qu'on deplace un coin, du cote oppose
    # au curseur pour ne pas le cacher.
    en_train_de_viser = len(session.coins) < 4 or souris.attrape is not None
    if souris.position is not None and en_train_de_viser:
        zoom = loupe(image, souris.position)
        t = zoom.shape[0]
        x = 10 if souris.position[0] * echelle > ecran.shape[1] / 2 else ecran.shape[1] - t - 10
        if t + 10 < ecran.shape[0]:
            ecran[10:10 + t, x:x + t] = zoom
    lignes = []
    if len(session.coins) < 4:
        lignes.append("Clique le coin %d sur 4 de la zone de jeu (pas le cadre). "
                      "Clic droit : annuler." % (len(session.coins) + 1))
    else:
        lignes.append(session.message or "Glisse un coin pour l'ajuster.")
        lignes.append("R : tourner   M : miroir   A : detecter   Entree : sauver   Echap : quitter")
    bandeau(ecran, lignes)
    return ecran


def _vue(image: np.ndarray, calib: Calibration) -> np.ndarray:
    vue = dessiner_grille_vue(calib.redresser(image), calib)
    conf = "" if calib.confiance_orientation is None else " (%.2f)" % calib.confiance_orientation
    # Le bandeau au-dessus du plateau, pour ne cacher aucune case.
    entete = np.zeros((32, vue.shape[1], 3), dtype=vue.dtype)
    bandeau(entete, ["Blancs en %s - a1 en rouge - %s%s"
                     % (calib.cote_blancs, calib.methode_orientation, conf)], en_haut=True)
    return np.vstack([entete, vue])


def interactif(args, source) -> int:
    image = source.lire()
    if image is None:
        print("La source ne donne aucune image.")
        return 1
    hauteur, largeur = image.shape[:2]
    session = Session((largeur, hauteur), args.taille, source.description)
    if os.path.exists(args.calibration) and not args.nouveau:
        try:
            session.reprendre(Calibration.charger(args.calibration))
        except (ValueError, KeyError) as erreur:
            print("Calibration existante illisible (%s) : on repart de zero." % erreur)
    if args.coins:
        session.coins = [list(p) for p in lire_coins(args.coins)]
        session.detecter(image)

    echelle = min(1.0, AFFICHAGE_MAX[0] / largeur, AFFICHAGE_MAX[1] / hauteur)
    souris = Souris(session, echelle)
    cv2.namedWindow(FENETRE, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(FENETRE, souris)
    vue_ouverte = False

    while True:
        if source.direct:
            nouvelle = source.lire()
            if nouvelle is not None:
                image = nouvelle
        if souris.coins_changes:
            souris.coins_changes = False
            session.detecter(image)
        cv2.imshow(FENETRE, _affichage(image, session, souris))

        calib = session.calibration()
        if calib is not None:
            cv2.imshow(FENETRE_VUE, _vue(image, calib))
            vue_ouverte = True
        elif vue_ouverte:
            cv2.destroyWindow(FENETRE_VUE)
            vue_ouverte = False

        touche = cv2.waitKey(30) & 0xFF
        if touche in (TOUCHE_ECHAP, ord("q")) or not _fenetre_ouverte(FENETRE):
            print("Quitte sans sauvegarder.")
            break
        if touche == TOUCHE_RETOUR and session.coins:
            session.coins.pop()
        if calib is None:
            continue
        if touche == ord("r"):
            session.corriger(tourner(session.a1, session.h1))
        elif touche == ord("m"):
            session.corriger(miroir(session.a1, session.h1))
        elif touche == ord("a"):
            session.detecter(image)
        elif touche in TOUCHE_ENTREE:
            if session.a_confirmer:
                # On ne sauve pas un sens devine sans que tu l'aies regarde.
                session.a_confirmer = False
                session.message = ("Sens incertain : es-tu sur que a1 est au bon endroit ? "
                                   "Entree pour confirmer.")
                continue
            calib = session.calibration()
            calib.sauver(args.calibration)
            print("Calibration sauvegardee : %s" % args.calibration)
            print("  " + calib.resume())
            if args.apercu:
                ecrire_image(args.apercu, _vue(image, calib))
                print("  apercu : %s" % args.apercu)
            break
    cv2.destroyAllWindows()
    return 0


def sans_fenetre(args, source) -> int:
    """Coins donnes en argument, sens detecte, sauvegarde : aucun clic."""
    if not args.coins:
        print("--sans-fenetre demande --coins.")
        return 2
    image = source.lire()
    if image is None:
        print("La source ne donne aucune image.")
        return 1
    hauteur, largeur = image.shape[:2]
    session = Session((largeur, hauteur), args.taille, source.description)
    session.coins = [list(p) for p in lire_coins(args.coins)]
    if args.blancs:
        session.corriger(orientation_pour(args.blancs, args.miroir))
    else:
        session.detecter(image)
        if session.a_confirmer:
            print(session.message)
            print("Sens incertain : relance avec --blancs bas|haut|gauche|droite (et --miroir si besoin).")
            return 3
    calib = session.calibration()
    calib.sauver(args.calibration)
    print("Calibration sauvegardee : %s" % args.calibration)
    print("  " + calib.resume())
    if args.apercu:
        ecrire_image(args.apercu, _vue(image, calib))
        print("  apercu : %s" % args.apercu)
    return 0


def verifier(args, source) -> int:
    """Recharge la calibration et affiche la grille sur l'image du moment."""
    if not os.path.exists(args.calibration):
        print("Pas de calibration : %s. Lance d'abord la calibration." % args.calibration)
        return 1
    calib0 = Calibration.charger(args.calibration)
    print(calib0.resume())
    image = source.lire()
    if image is None:
        print("La source ne donne aucune image.")
        return 1
    echelle = min(1.0, AFFICHAGE_MAX[0] / image.shape[1], AFFICHAGE_MAX[1] / image.shape[0])
    while True:
        if source.direct:
            nouvelle = source.lire()
            if nouvelle is not None:
                image = nouvelle
        calib = calib0.pour_taille(image.shape[1], image.shape[0])
        ecran = dessiner_grille_image(image, calib)
        if echelle != 1:
            ecran = cv2.resize(ecran, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_AREA)
        bandeau(ecran, ["Verification : la grille colle-t-elle aux cases ?  Echap : quitter"])
        cv2.imshow(FENETRE, ecran)
        cv2.imshow(FENETRE_VUE, _vue(image, calib))
        touche = cv2.waitKey(30) & 0xFF
        if touche in (TOUCHE_ECHAP, ord("q")) or not _fenetre_ouverte(FENETRE):
            break
    cv2.destroyAllWindows()
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Calibre la webcam au-dessus de l'echiquier.")
    p.add_argument("--source", default="0",
                   help="numero de webcam, photo, video ou dossier (defaut : 0)")
    p.add_argument("--calibration", default=CHEMIN_DEFAUT,
                   help="fichier JSON (defaut : vision/donnees/calibration.json)")
    p.add_argument("--resolution", help="resolution de la webcam, ex. 1280x720")
    p.add_argument("--taille", type=int, default=800, help="cote de la vue de dessus en pixels")
    p.add_argument("--verifier", action="store_true", help="affiche la calibration existante")
    p.add_argument("--nouveau", action="store_true", help="ignore la calibration existante")
    p.add_argument("--coins", help='4 coins "x,y;x,y;x,y;x,y", dans n\'importe quel ordre')
    p.add_argument("--blancs", choices=["bas", "haut", "gauche", "droite"],
                   help="impose le cote des Blancs (sinon : detection automatique)")
    p.add_argument("--miroir", action="store_true", help="avec --blancs : image en miroir")
    p.add_argument("--sans-fenetre", action="store_true",
                   help="aucune fenetre : coins donnes par --coins")
    p.add_argument("--apercu", help="ecrit aussi une image de la vue de dessus avec la grille")
    args = p.parse_args(argv)

    try:
        source = ouvrir_source(args.source, lire_resolution(args.resolution))
    except ValueError as erreur:
        print(erreur)
        return 1
    with source:
        if args.verifier:
            return verifier(args, source)
        if args.sans_fenetre:
            return sans_fenetre(args, source)
        return interactif(args, source)


if __name__ == "__main__":
    sys.exit(main())
