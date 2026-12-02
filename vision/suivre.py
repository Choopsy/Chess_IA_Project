"""Etape vision 2 : suivre une partie jouee sur le vrai plateau.

    python -m vision.suivre --source 1                          # webcam, detection automatique
    python -m vision.suivre --source 1 --declencheur clavier    # Espace apres chaque coup
    python -m vision.suivre --source 1 --enregistrer vision/donnees/parties/essai1
    python -m vision.suivre --source vision/donnees/parties/essai1   # rejoue des photos
    python -m vision.suivre --source 1 --noirs tt1s             # contre un robot (voir robots.py)
    python -m vision.suivre --source 1 --blancs pos4 --noirs qs3   # robot contre robot

On part de la position de depart (ou de --fen). Apres chaque coup, le
programme compare l'image a celle d'avant le coup, trouve les cases qui ont
change et en deduit le coup legal joue.

Quand prendre la photo ?
  - `auto` (defaut) : quand quelque chose a bouge au-dessus du plateau (ta
    main), puis que l'image est redevenue immobile pendant une seconde ;
  - `clavier` : quand tu appuies sur Espace.
A l'etape 4, la pendule Arduino donnera ce signal.

Avant la partie, un ecran de verification compare le plateau a la position
de depart : cases vides, pieces blanches, pieces noires. Il ne distingue pas
un roi d'une dame : il te rappelle ou ils doivent etre (voir verification.py).

Touches :
    Entree        (au depart) commencer la partie
    Espace        analyser maintenant
    Entree        (contre un robot) son coup est joue sur le plateau, meme si
                  la camera ne l'a pas vu
    1 a 5         choisir un candidat, quand la detection te le demande
    D T F C       piece de promotion (dame, tour, fou, cavalier)
    U             annuler le dernier coup (puis remets les pieces)
    R             prendre l'image actuelle comme nouvelle reference, sans coup
    I             ignorer l'alerte : le plateau est juste, la camera se trompe
                  (tant que ces pieces restent sur leurs cases)
    V             verifier que le plateau colle a la position connue
    E             corriger la position a la main (voir ci-dessous)
    Echap / Q     terminer (la partie est affichee en PGN)

Correction (E) : clique une case du plateau de droite, puis une autre : la
piece y va (les deux s'echangent si elle est occupee). Clic droit ou Retour
arriere : vider la case. Une lettre pose une piece blanche sur la case
choisie (P C F T D R), la meme lettre une 2e fois la rend noire. J change le
trait. Entree valide, Echap annule. En cours de partie, la partie jusque-la
est gardee et la suite repart de la position corrigee (avec --enregistrer,
dans un sous-dossier suite1, suite2...).

Contre un robot (--blancs / --noirs) : quand c'est son tour, il reflechit,
puis une fleche violette montre son coup. C'est toi qui le joues pour lui sur
le plateau ; la camera verifie que c'est bien ce coup-la (un autre coup est
refuse). Contre un robot, la photo se prend toujours avec Espace, apres
avoir retire ta main. Si elle ne voit pas un coup pourtant joue : Entree. Sans pendule
pour l'instant : chaque robot prend le temps qu'il lui faut.

Avec --enregistrer, chaque photo est gardee (une par coup), avec la
calibration et la partie en PGN : c'est exactement ce qu'attend
`python -m vision.evaluer` pour mesurer le taux de coups reconnus.
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from typing import Dict, List, Optional

import chess
import chess.pgn
import cv2
import numpy as np

from .calibration import CHEMIN_DEFAUT, Calibration
from .changements import mouvement, scores_cases
from .dessin import bandeau, texte
from .detection import (MAX_CASES_CHANGEES, MIN_ATTENDU, NB_CANDIDATS_DEMANDE as NB_CANDIDATS,
                        PIECES_PROMOTION, Candidat, Decision, analyser)
from .source import SourceDossier, ecrire_image, lire_resolution, ouvrir_source
from .verification import Anomalie, Edition, Modele, rappel_roi_dame, verifier
from . import robots as rb

FENETRE = "Suivi de la partie"
COTE_PANNEAU = 600              # taille a l'ecran de chaque moitie (vue, plateau)
SEUIL_MOUVEMENT = 18.0          # au-dela, quelque chose bouge au-dessus du plateau
DUREE_CALME = 1.0               # secondes d'immobilite avant de prendre la photo

ENTREE = (13, 10)
RETOUR_ARRIERE = 8
INTERVALLE_VERIFICATION = 0.4   # secondes entre deux verifications, sur l'ecran de depart

COULEUR_ROBOT = (255, 0, 200)   # violet (BGR) : le coup que le robot demande
BANDEAU_ROBOT = (110, 0, 95)

TOUCHES_PROMOTION = {ord("d"): chess.QUEEN, ord("t"): chess.ROOK,
                     ord("f"): chess.BISHOP, ord("c"): chess.KNIGHT}


# ---------------------------------------------------------------------------
# La partie, independamment de la fenetre

class Suivi:
    """La partie en cours : position, references (une image par position), journal."""

    def __init__(self, board: chess.Board, calib: Calibration, dossier: Optional[str] = None,
                 joueurs: Optional[Dict[bool, str]] = None):
        self.board = board
        self.joueurs = joueurs or {chess.WHITE: rb.NOM_HUMAIN, chess.BLACK: rb.NOM_HUMAIN}
        self.depart = board.copy()
        self.calib = calib
        self.dossier = dossier
        self.racine = dossier                       # les suites corrigees vont dans des sous-dossiers
        self.segments: List[str] = []               # PGN des parties interrompues par une correction
        self.modele: Optional[Modele] = None        # a quoi ressemblent les cases, appris au depart
        self.anomalies: List[Anomalie] = []
        #: les fausses alertes ignorees (I) : case -> piece qui y etait
        self.ignorees: Dict[chess.Square, Optional[chess.Piece]] = {}
        self.commencee = False
        self.references: List[np.ndarray] = []      # vue de dessus de chaque position
        self.fichiers: List[str] = []               # photos enregistrees, une par position
        self.derniere: Optional[Decision] = None
        self.message = ""

    @property
    def reference(self) -> np.ndarray:
        return self.references[-1]

    def commencer(self, image: np.ndarray) -> None:
        self.references = [self.calib.redresser(image)]
        self.commencee = True
        if self.dossier:
            os.makedirs(self.dossier, exist_ok=True)
            self.calib.sauver(os.path.join(self.dossier, "calibration.json"))
            if self.board.fen() != chess.STARTING_FEN:
                with open(os.path.join(self.dossier, "depart.fen"), "w", encoding="utf-8") as f:
                    f.write(self.board.fen() + "\n")
            self._enregistrer(image, "depart")

    def analyser(self, vue: np.ndarray) -> Decision:
        scores, _ = scores_cases(self.reference, vue, self.calib)
        self.derniere = analyser(self.board, scores)
        return self.derniere

    def jouer(self, coup: chess.Move, image: np.ndarray, vue: np.ndarray) -> str:
        san = self.board.san(coup)
        self.board.push(coup)
        self.references.append(vue)
        self._enregistrer(image, coup.uci())
        self.derniere = None
        if self.dossier:
            self._ecrire_pgn()
        return san

    def annuler(self) -> Optional[str]:
        if not self.board.move_stack:
            return None
        coup = self.board.pop()
        self.references.pop()
        if self.fichiers:
            fichier = self.fichiers.pop()
            if os.path.exists(fichier):
                os.remove(fichier)
        self.derniere = None
        return self.board.san(coup)

    def nouvelle_reference(self, image: np.ndarray, vue: np.ndarray) -> None:
        """Une piece a ete effleuree, la lumiere a change : on repart de cette image."""
        self.references[-1] = vue
        if self.fichiers:
            # La photo enregistree pour cette position est remplacee aussi.
            ecrire_image(self.fichiers[-1], image)

    def changer_depart(self, board: chess.Board) -> None:
        """Avant de commencer : la position de depart n'est pas celle prevue."""
        self.board = board.copy(stack=False)
        self.depart = self.board.copy()

    def apprendre(self, vue: np.ndarray) -> List[Anomalie]:
        """Au depart : apprend a quoi ressemblent les cases sur ce plateau."""
        self.anomalies, self.modele = verifier(vue, self.calib, self.board)
        return self.anomalies

    def controler(self, vue: np.ndarray) -> List[Anomalie]:
        """En cours de partie : le plateau colle-t-il toujours a la position ?"""
        anomalies = verifier(vue, self.calib, self.board, self.modele)[0] if self.modele else []
        self.anomalies = [a for a in anomalies
                          if a.case not in self.ignorees or self.ignorees[a.case] != self.board.piece_at(a.case)]
        return self.anomalies

    def ignorer(self) -> List[str]:
        """Le plateau est juste : ces alertes ne reviendront pas tant que la piece ne bouge pas."""
        cases = [chess.square_name(a.case) for a in self.anomalies]
        for a in self.anomalies:
            self.ignorees[a.case] = self.board.piece_at(a.case)
        self.anomalies = []
        return cases

    def corriger(self, board: chess.Board, image: np.ndarray) -> None:
        """En cours de partie, la position devient `board`.

        La partie jusque-la est gardee telle quelle ; la suite est une
        nouvelle partie qui part de la position corrigee (un PGN ne sait pas
        dire "ici, on a deplace des pieces a la main").
        """
        self.segments.append(self._ecrire_pgn())
        self.board = board.copy(stack=False)
        self.depart = self.board.copy()
        self.derniere = None
        self.anomalies = []
        self.fichiers = []
        if self.racine:
            self.dossier = os.path.join(self.racine, "suite%d" % len(self.segments))
        self.commencer(image)

    def _enregistrer(self, image: np.ndarray, nom: str) -> None:
        if not self.dossier:
            return
        chemin = os.path.join(self.dossier, "%03d_%s.jpg" % (len(self.board.move_stack), nom))
        ecrire_image(chemin, image)
        self.fichiers.append(chemin)

    def pgn(self) -> chess.pgn.Game:
        partie = chess.pgn.Game.from_board(self.board)
        partie.headers["Event"] = "Partie sur le vrai plateau"
        if self.segments:
            partie.headers["Event"] += " (suite %d, position corrigee)" % len(self.segments)
        partie.headers["Date"] = time.strftime("%Y.%m.%d")
        partie.headers["White"] = self.joueurs[chess.WHITE]
        partie.headers["Black"] = self.joueurs[chess.BLACK]
        if self.depart.fen() != chess.STARTING_FEN:
            partie.headers["FEN"] = self.depart.fen()
            partie.headers["SetUp"] = "1"
        return partie

    def _ecrire_pgn(self) -> str:
        texte_pgn = str(self.pgn())
        if self.dossier:
            os.makedirs(self.dossier, exist_ok=True)
            with open(os.path.join(self.dossier, "partie.pgn"), "w", encoding="utf-8") as f:
                f.write(texte_pgn + "\n")
        return texte_pgn

    def terminer(self) -> str:
        """Le PGN de toute la partie : un morceau par correction de la position."""
        return "\n\n".join(self.segments + [self._ecrire_pgn()])


# ---------------------------------------------------------------------------
# Le dessin

def _plateau_virtuel(board: chess.Board, a1: str, h1: str) -> np.ndarray:
    """La position connue du programme, dessinee comme la vue de dessus."""
    from .fausse_photo import rendre_plateau      # charge pygame : seulement ici
    return rendre_plateau(board, a1, h1, case=COTE_PANNEAU // 8, cadre=0)


#: Les couleurs (BGR) des coups proposes quand la detection hesite : une par numero.
PALETTE_CANDIDATS = [(255, 190, 0), (0, 210, 0), (0, 140, 255), (220, 90, 255), (0, 230, 230)]
COULEUR_DERNIER = (0, 215, 255)     # jaune : le dernier coup joue
COULEUR_ECHEC = (0, 0, 255)         # rouge : le roi en echec

#: La barre d'etat, sous les plateaux : une phrase, une couleur.
VERT, ROUGE, ORANGE, GRIS = (0, 110, 0), (0, 0, 160), (0, 100, 210), (90, 90, 90)


def _px(calib: Calibration, case: chess.Square, echelle: float):
    x, y = calib.centre_case(case)
    return int(x * echelle), int(y * echelle)


def _fleche(image: np.ndarray, calib: Calibration, coup: chess.Move, echelle: float,
            couleur=(0, 200, 0), epaisseur: int = 3) -> None:
    """Une fleche fine, cerclee de noir, a pointe de taille fixe (pas proportionnelle)."""
    a, b = _px(calib, coup.from_square, echelle), _px(calib, coup.to_square, echelle)
    longueur = max(float(np.hypot(b[0] - a[0], b[1] - a[1])), 1.0)
    pointe = min(0.5, 16.0 / longueur)
    cv2.arrowedLine(image, a, b, (0, 0, 0), epaisseur + 2, cv2.LINE_AA, tipLength=pointe)
    cv2.circle(image, a, epaisseur + 3, (0, 0, 0), -1, cv2.LINE_AA)
    cv2.arrowedLine(image, a, b, couleur, epaisseur, cv2.LINE_AA, tipLength=pointe)
    cv2.circle(image, a, epaisseur + 2, couleur, -1, cv2.LINE_AA)


def _teinter(image: np.ndarray, calib: Calibration, case: chess.Square, echelle: float,
             couleur, alpha: float = 0.45) -> None:
    """La case passe en couleur, en transparence : on voit encore la piece."""
    x0, y0, x1, y1 = (int(v * echelle) for v in calib.rect_case(case))
    zone = image[y0:y1, x0:x1]
    zone[:] = (zone * (1 - alpha) + np.array(couleur, dtype=np.float32) * alpha).astype(np.uint8)


def _cadrer(image: np.ndarray, calib: Calibration, case: chess.Square, echelle: float,
            couleur, epaisseur: int) -> None:
    x0, y0, x1, y1 = calib.rect_case(case)
    cv2.rectangle(image, (int(x0 * echelle), int(y0 * echelle)),
                  (int(x1 * echelle), int(y1 * echelle)), couleur, epaisseur)


def _pastille(image: np.ndarray, centre, numero: int, couleur) -> None:
    """Un rond de couleur avec le numero a taper."""
    x, y = int(centre[0]), int(centre[1])
    cv2.circle(image, (x, y), 14, (0, 0, 0), -1, cv2.LINE_AA)
    cv2.circle(image, (x, y), 12, couleur, -1, cv2.LINE_AA)
    cv2.putText(image, str(numero), (x - 7, y + 7), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2, cv2.LINE_AA)


def _replier(lignes: List[str], largeur: int, echelle: float = 0.55) -> List[str]:
    """Coupe les lignes trop longues pour la fenetre (sinon la fin disparait)."""
    import re
    from .dessin import sans_accents
    resultat = []
    for ligne in lignes:
        courante = ""
        for morceau in re.split(r"(\s+)", ligne):
            essai = courante + morceau
            if courante.strip() and cv2.getTextSize(sans_accents(essai), cv2.FONT_HERSHEY_SIMPLEX,
                                                    echelle, 1)[0][0] > largeur:
                resultat.append(courante.rstrip())
                courante = "    " + morceau.lstrip()
            else:
                courante = essai
        resultat.append(courante.rstrip())
    return resultat


class Affichage:
    def __init__(self, calib: Calibration):
        self.calib = calib
        self.echelle = COTE_PANNEAU / calib.taille_vue
        self._plateau_pour = None
        self._plateau = None

    def plateau(self, board: chess.Board) -> np.ndarray:
        cle = board.fen()
        if cle != self._plateau_pour:
            self._plateau = _plateau_virtuel(board, self.calib.a1, self.calib.h1)
            self._plateau_pour = cle
        return self._plateau.copy()

    def case_cliquee(self, x: int, y: int) -> Optional[chess.Square]:
        """La case du plateau de droite sous la souris, ou None."""
        if not (COTE_PANNEAU <= x < 2 * COTE_PANNEAU and 0 <= y < COTE_PANNEAU):
            return None
        c = COTE_PANNEAU / 8
        return self.calib.case_en(int((x - COTE_PANNEAU) / c), int(y / c))

    def dessiner(self, vue: np.ndarray, suivi: Suivi, lignes: List[str],
                 candidats: Optional[List[Candidat]] = None,
                 edition: Optional[Edition] = None, titre: Optional[str] = None,
                 couleur_bandeau=None, robot: Optional[chess.Move] = None,
                 statut=None) -> np.ndarray:
        e = self.echelle
        gauche = cv2.resize(vue, (COTE_PANNEAU, COTE_PANNEAU), interpolation=cv2.INTER_AREA)
        board = edition.board if edition else suivi.board
        droite = self.plateau(board)
        # Les cases qui ne collent pas a la position : des deux cotes.
        for a in suivi.anomalies:
            _cadrer(gauche, self.calib, a.case, e, (0, 0, 255), 3)
            _cadrer(droite, self.calib, a.case, e, (0, 0, 255), 3)
            x0, y0, _, y1 = self.calib.rect_case(a.case)
            texte(gauche, a.court().split(" ", 1)[1], (x0 * e + 4, y1 * e - 6), 0.45, (0, 0, 255))
        if edition is not None:
            if edition.selection is not None:
                _cadrer(droite, self.calib, edition.selection, e, (0, 255, 255), 5)
            texte(gauche, "camera", (8, 22), 0.6)
            texte(droite, titre or "correction de la position", (8, 22), 0.6, (0, 255, 255))
            return self._assembler(gauche, droite, lignes, couleur_bandeau, statut)

        # A droite, la position connue : dernier coup en jaune, roi en echec en rouge.
        if robot is not None:
            for case in (robot.from_square, robot.to_square):
                _teinter(droite, self.calib, case, e, COULEUR_ROBOT, 0.35)
        elif board.move_stack and not candidats:
            dernier = board.peek()
            for case in (dernier.from_square, dernier.to_square):
                _teinter(droite, self.calib, case, e, COULEUR_DERNIER, 0.4)
        if board.is_check():
            _teinter(droite, self.calib, board.king(board.turn), e, COULEUR_ECHEC, 0.55)

        # A gauche, la camera : seulement les cases qui ont nettement change.
        d = suivi.derniere
        if d is not None and d.force is not None:
            for sq in chess.SQUARES:
                if d.force[sq] >= 1:
                    _cadrer(gauche, self.calib, sq, e, (0, 0, 255), 2)

        if candidats:
            # Les coups proposes : une couleur et un numero chacun, sur le plateau
            # de droite (plus lisible que sur la photo) ; la pastille dans le coin
            # de la case d'arrivee, decalee si deux coups arrivent au meme endroit.
            deja: Dict[chess.Square, int] = {}
            for i, c in enumerate(candidats):
                couleur = PALETTE_CANDIDATS[i % len(PALETTE_CANDIDATS)]
                _fleche(droite, self.calib, c.coup(), e, couleur, 2)
                arrivee = c.coup().to_square
                x0, y0, _, _ = self.calib.rect_case(arrivee)
                n = deja.get(arrivee, 0)
                deja[arrivee] = n + 1
                _pastille(droite, (x0 * e + 16 + 28 * n, y0 * e + 16), i + 1, couleur)
                _pastille(gauche, (x0 * e + 16 + 28 * n, y0 * e + 16), i + 1, couleur)
        if robot is not None:
            # Le coup a jouer pour le robot : sur la camera (ou poser la main)
            # et sur le plateau (ce qu'il doit devenir).
            _fleche(gauche, self.calib, robot, e, COULEUR_ROBOT)
            _fleche(droite, self.calib, robot, e, COULEUR_ROBOT)
            titre = titre or "coup du robot : " + board.san(robot)

        conclusion = _fin_de_partie(board)
        if conclusion:
            # La partie est finie : impossible de le rater.
            h = COTE_PANNEAU
            bande = droite[h // 2 - 60:h // 2 + 60]
            bande[:] = (bande * 0.25).astype(np.uint8)
            grand, petit = conclusion.split(" : ", 1) if " : " in conclusion else (conclusion, "")
            taille = cv2.getTextSize(grand.upper(), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 3)[0][0]
            texte(droite, grand.upper(), ((COTE_PANNEAU - taille) // 2, h // 2 - 5), 1.4, (80, 80, 255), 3)
            taille = cv2.getTextSize(petit, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)[0][0]
            texte(droite, petit, ((COTE_PANNEAU - taille) // 2, h // 2 + 40), 0.8, (255, 255, 255), 2)

        texte(gauche, "camera", (8, 22), 0.6)
        texte(droite, titre or "ce que le programme a compris", (8, 22), 0.6,
              COULEUR_ROBOT if robot is not None else (255, 255, 255))
        return self._assembler(gauche, droite, lignes, couleur_bandeau, statut)

    @staticmethod
    def _assembler(gauche, droite, lignes, couleur=None, statut=None) -> np.ndarray:
        haut = np.hstack([gauche, droite])
        largeur = haut.shape[1]
        morceaux = [haut]
        if statut:
            phrase, fond = statut
            barre = np.zeros((48, largeur, 3), dtype=np.uint8)
            barre[:] = fond
            texte(barre, phrase, (14, 34), 0.95, (255, 255, 255), 2)
            morceaux.append(barre)
        lignes = _replier(lignes, largeur - 24)
        bas = np.zeros((22 * max(len(lignes), 1) + 14, largeur, 3), dtype=np.uint8)
        if couleur is not None:
            bas[:] = couleur
        bandeau(bas, lignes, en_haut=True)
        morceaux.append(bas)
        return np.vstack(morceaux)


def statut_partie(board: chess.Board, robot=None, attendu: Optional[chess.Move] = None,
                  attente: float = 0.0, question=None, promotion=None, anomalies=None,
                  robot_en_panne: bool = False):
    """La phrase de la barre d'etat, et sa couleur : ce qu'il faut faire maintenant."""
    conclusion = _fin_de_partie(board)
    if conclusion:
        return conclusion.upper().rstrip(".") + "   (Echap pour terminer, U pour annuler)", ROUGE
    echec = "  -  ECHEC au roi %s !" % ("blanc" if board.turn == chess.WHITE else "noir") if board.is_check() else ""
    if anomalies:
        return "Le plateau ne colle pas : I ignorer, E corriger, U annuler" + echec, ROUGE
    if question:
        return "Pas sur du coup : tape son numero (1 a %d)" % len(question) + echec, ORANGE
    if promotion:
        return "Promotion : D dame, T tour, F fou, C cavalier", ORANGE
    if robot is not None:
        if robot_en_panne:
            return "Le robot n'a pas pu jouer", ROUGE
        if attendu is None:
            return "%s reflechit... %.0f s" % (robot.name, attente) + echec, BANDEAU_ROBOT
        return "Joue pour le robot : %s" % board.san(attendu) + echec, BANDEAU_ROBOT
    return "A toi : %s" % _trait(board) + echec, ORANGE if echec else VERT


# ---------------------------------------------------------------------------
# La boucle

def _trait_couleur(couleur: bool) -> str:
    return "Blancs" if couleur == chess.WHITE else "Noirs"


def _trait(board: chess.Board) -> str:
    return _trait_couleur(board.turn)


def _fin_de_partie(board: chess.Board) -> Optional[str]:
    if board.is_checkmate():
        return "Echec et mat : les %s gagnent." % ("Noirs" if board.turn == chess.WHITE else "Blancs")
    if board.is_stalemate():
        return "Pat : partie nulle."
    if board.is_insufficient_material():
        return "Materiel insuffisant : partie nulle."
    if board.is_seventyfive_moves():
        return "75 coups sans prise ni pion : partie nulle."
    if board.is_fivefold_repetition():
        return "Position repetee 5 fois : partie nulle."
    return None


NOMS_PIECES = {chess.PAWN: "le pion", chess.KNIGHT: "le cavalier", chess.BISHOP: "le fou",
               chess.ROOK: "la tour", chess.QUEEN: "la dame", chess.KING: "le roi"}


def decrire(board: chess.Board, coup: chess.Move) -> str:
    """Ce qu'il faut faire de ses mains pour jouer `coup` sur le vrai plateau."""
    de, en = chess.square_name(coup.from_square), chess.square_name(coup.to_square)
    if board.is_castling(coup):
        rang = chess.square_rank(coup.from_square)
        petit = chess.square_file(coup.to_square) > chess.square_file(coup.from_square)
        tour_de = chess.square(7 if petit else 0, rang)
        tour_en = chess.square(5 if petit else 3, rang)
        return "%s roque : le roi de %s en %s, la tour de %s en %s" % (
            "petit" if petit else "grand", de, en, chess.square_name(tour_de), chess.square_name(tour_en))
    piece = board.piece_at(coup.from_square)
    texte_coup = "%s de %s en %s" % (NOMS_PIECES[piece.piece_type], de, en)
    if board.is_en_passant(coup):
        pris = chess.square(chess.square_file(coup.to_square), chess.square_rank(coup.from_square))
        texte_coup += ", prise en passant : retire le pion de %s" % chess.square_name(pris)
    elif board.is_capture(coup):
        texte_coup += ", en prenant %s" % NOMS_PIECES[board.piece_at(coup.to_square).piece_type]
    if coup.promotion:
        texte_coup += ", promu en %s" % NOMS_PIECES[coup.promotion].split(" ", 1)[1]
    return texte_coup


def _lignes_verification(suivi: Suivi, confirmer: bool) -> List[str]:
    lignes = ["VERIFICATION DE LA POSITION DE DEPART (%s au trait)" % _trait(suivi.board),
              "La camera ne distingue pas roi et dame, verifie-les : " + rappel_roi_dame(suivi.board)]
    if suivi.anomalies:
        lignes.append("%d case(s) ne collent pas : " % len(suivi.anomalies)
                      + ", ".join(a.court() for a in suivi.anomalies[:8]))
        lignes.append("Range les pieces : la verification se refait toute seule.")
        if confirmer:
            lignes.append("Entree encore une fois : commencer quand meme.   E : corriger la position attendue")
        else:
            lignes.append("Entree : commencer quand meme (confirmation demandee)   E : corriger la position attendue")
    else:
        lignes.append("Cases vides et couleurs des pieces : tout colle.")
        lignes.append("Entree : commencer la partie   E : corriger la position attendue   Echap : quitter")
    return lignes


def _lignes_edition(edition: Edition) -> List[str]:
    return [
        "CORRECTION (%s au trait)   %s" % (_trait(edition.board), edition.message),
        "Clic sur une case puis sur une autre : la piece y va (echange si occupee).  "
        "Clic droit / Retour arriere : vider",
        "Lettre P C F T D R : poser une piece blanche sur la case choisie, 2e fois : noire.  J : trait",
        "Entree : valider   Echap : annuler la correction",
    ]


def boucle(args, source, calib: Calibration) -> int:
    image = source.lire()
    if image is None:
        print("La source ne donne aucune image.")
        return 1
    calib = calib.pour_taille(image.shape[1], image.shape[0])
    board = chess.Board(args.fen) if args.fen else chess.Board()
    cles = {chess.WHITE: args.blancs, chess.BLACK: args.noirs}
    joueurs = {couleur: rb.creer(cle) for couleur, cle in cles.items()}
    suivi = Suivi(board, calib, args.enregistrer,
                  {c: m.name if m else rb.NOM_HUMAIN for c, m in joueurs.items()})
    for couleur, cle in cles.items():
        if cle != rb.HUMAIN:
            print("%s : %s" % (_trait_couleur(couleur), rb.nom(cle)))
    affichage = Affichage(calib)
    photos = isinstance(source, SourceDossier)      # une photo = une position
    # Contre un robot, la photo se prend avec Espace : une main posee sur le
    # plateau pendant une seconde ne doit pas passer pour un coup joue.
    avec_robot = args.blancs != rb.HUMAIN or args.noirs != rb.HUMAIN
    auto = args.declencheur == "auto" and not photos and not avec_robot

    # Les clics de souris, lus par la boucle (le rappel d'OpenCV ne fait que les noter).
    clics: List[tuple] = []

    def souris(evenement, x, y, _drapeaux, _param):
        if evenement in (cv2.EVENT_LBUTTONDOWN, cv2.EVENT_RBUTTONDOWN):
            clics.append((evenement, x, y))

    recentes = collections.deque(maxlen=3)          # les dernieres vues, pour lisser le bruit
    precedente = image
    agite = False
    calme_depuis = time.time()
    question: Optional[List[Candidat]] = None        # candidats proposes, en attente de ta reponse
    promotion: Optional[Candidat] = None             # promotion en attente de la piece
    # "verification" (avant la partie), "jeu", ou "edition" (correction a la main).
    mode = "jeu" if args.sans_verification else "verification"
    edition: Optional[Edition] = None
    retour = mode                                    # le mode ou revenir apres une correction
    confirmer = False                                # Entree deja pressee malgre des anomalies
    derniere_verification = 0.0
    if mode == "jeu":
        suivi.commencer(image)
        suivi.apprendre(calib.redresser(image))
        suivi.anomalies = []
        etat = "Partie commencee. Joue le premier coup."
    else:
        etat = "Verifie la position de depart."
    print(etat)
    fin = False
    souris_branchee = False

    # Le robot dont c'est le tour reflechit dans un fil a part : la camera
    # continue de tourner pendant ce temps.
    from ui.worker import EngineWorker          # importe le moteur, pas pygame
    reflexion = EngineWorker()
    calcule_pour: Optional[str] = None           # la position (FEN) que le robot a recue
    attendu: Optional[chess.Move] = None         # le coup qu'il demande, a jouer pour lui
    robot_en_panne = False

    def robot_au_trait():
        if mode != "jeu" or suivi.board.is_game_over(claim_draw=False):
            return None
        return joueurs[suivi.board.turn]

    def coup_joue(coup: chess.Move, vue_coup: np.ndarray, prefixe: str = "Joue") -> str:
        """Joue le coup, puis verifie que le plateau colle a la nouvelle position."""
        san = suivi.jouer(coup, image, vue_coup)
        message = "%s : %s" % (prefixe, san)
        conclusion = _fin_de_partie(suivi.board)
        if suivi.controler(vue_coup):
            message += ("   ATTENTION, le plateau ne colle pas : %s. I : ignorer (le plateau est juste), "
                        "U : annuler ce coup, E : corriger" % ", ".join(a.court() for a in suivi.anomalies[:4]))
        elif conclusion:
            message += "   " + conclusion + " Echap pour terminer."
        print(message)
        return message

    while True:
        if source.direct or (not photos and not fin):
            nouvelle = source.lire()
            if nouvelle is None:
                if not fin:
                    etat = "Fin de la video. Echap pour terminer."
                fin = True
            else:
                image = nouvelle
        vue = calib.redresser(image)
        recentes.append(vue)

        # -- Le robot : lancer sa reflexion, ou recuperer son coup.
        robot = robot_au_trait()
        if robot is None:
            if calcule_pour is not None:
                reflexion.cancel()
                calcule_pour, attendu, robot_en_panne = None, None, False
        elif calcule_pour != suivi.board.fen():
            # Nouvelle position (coup joue, annule, corrige) : on recommence.
            reflexion.start(robot, suivi.board)
            calcule_pour, attendu, robot_en_panne = suivi.board.fen(), None, False
            question = None
        elif attendu is None and not robot_en_panne and not reflexion.busy:
            coup = reflexion.take_move()
            if coup is not None and coup in suivi.board.legal_moves:
                attendu = coup
                etat = "%s joue %s." % (robot.name, suivi.board.san(coup))
                print("%s demande %s" % (robot.name, suivi.board.san(coup)))
            else:
                robot_en_panne = True
                etat = "Le robot n'a pas pu jouer (%s). E : corriger, Echap : terminer." % (
                    reflexion.error or "coup illegal : %s" % coup)
                print(etat)

        # Le declencheur automatique : du mouvement, puis une seconde de calme.
        analyser_maintenant = False
        if auto and not fin:
            agitation = mouvement(precedente, image)
            precedente = image
            if agitation > SEUIL_MOUVEMENT:
                agite, calme_depuis = True, time.time()
            elif agite and time.time() - calme_depuis >= DUREE_CALME:
                agite = False
                analyser_maintenant = mode == "jeu"

        # -- L'ecran de depart : on reverifie en continu, pendant que tu ranges.
        if mode == "verification" and time.time() - derniere_verification >= INTERVALLE_VERIFICATION:
            avant = [a.case for a in suivi.anomalies]
            suivi.apprendre(np.mean(recentes, axis=0).astype(np.uint8))
            if [a.case for a in suivi.anomalies] != avant:
                confirmer = False
            derniere_verification = time.time()

        couleur_bandeau = None
        titre = None
        statut = None
        if mode == "verification":
            lignes = _lignes_verification(suivi, confirmer)
            titre = "position attendue au depart"
            couleur_bandeau = (0, 0, 90) if suivi.anomalies else (0, 70, 0)
        elif mode == "edition":
            lignes = _lignes_edition(edition)
            couleur_bandeau = (70, 50, 0)
        else:
            lignes = ["%s au trait - coup %d - %s" % (_trait(suivi.board), suivi.board.fullmove_number, etat)]
            if robot is not None:
                couleur_bandeau = BANDEAU_ROBOT
                if attendu is not None:
                    lignes.append("JOUE POUR LUI : %s (%s)" % (decrire(suivi.board, attendu),
                                                              suivi.board.san(attendu)))
                    lignes.append("Joue-le, retire ta main, puis Espace.  Entree : joue sans la camera   "
                                  "U : annuler   E : corriger   Echap : terminer")
                elif not robot_en_panne:
                    lignes.append("%s reflechit... %.1f s   (ne touche pas au plateau)"
                                  % (robot.name, reflexion.elapsed))
            elif question:
                lignes.append("Coups possibles :   " + "     ".join(
                    "[%d] %s" % (i + 1, c.san(suivi.board)) for i, c in enumerate(question)))
                lignes.append("Pourquoi : %s.   Aucun n'est bon ? Corrige le plateau puis Espace.   "
                              "U : annuler le coup precedent" % suivi.derniere.raison)
            elif promotion:
                lignes.append("Promotion : D = dame, T = tour, F = fou, C = cavalier")
            else:
                mode_photo = "photo suivante : Espace" if photos else (
                    "detection auto (ou Espace)" if auto else "Espace apres chaque coup")
                lignes.append("%s   U : annuler   R : nouvelle reference   V : verifier   "
                              "E : corriger   Echap : terminer" % mode_photo)
            if suivi.anomalies:
                couleur_bandeau = (0, 0, 90)
            statut = statut_partie(suivi.board, robot, attendu, reflexion.elapsed, question, promotion,
                                   suivi.anomalies, robot_en_panne)
        cv2.imshow(FENETRE, affichage.dessiner(vue, suivi, lignes, question if mode == "jeu" else None,
                                                edition if mode == "edition" else None, titre,
                                                couleur_bandeau, attendu if mode == "jeu" else None,
                                                statut))
        if not souris_branchee:
            cv2.setMouseCallback(FENETRE, souris)
            souris_branchee = True

        touche = cv2.waitKey(1 if not photos else 30) & 0xFF
        if cv2.getWindowProperty(FENETRE, cv2.WND_PROP_VISIBLE) < 1:
            break                                    # la croix de la fenetre : on termine

        # -- Correction a la main
        if mode == "edition":
            while clics:
                evenement, x, y = clics.pop(0)
                case = affichage.case_cliquee(x, y)
                if case is None:
                    continue
                if evenement == cv2.EVENT_RBUTTONDOWN:
                    edition.vider(case)
                else:
                    edition.cliquer(case)
            if touche == 27:
                mode, edition = retour, None
                etat = "Correction annulee."
            elif touche in ENTREE:
                ok, message = edition.valider()
                if not ok:
                    edition.message = message
                    continue
                if retour == "verification":
                    suivi.changer_depart(edition.board)
                    derniere_verification = 0.0
                    confirmer = False
                    etat = "Position de depart corrigee."
                else:
                    vue_stable = np.mean(recentes, axis=0).astype(np.uint8)
                    suivi.corriger(edition.board, image)
                    question = promotion = None
                    etat = "Position corrigee : la partie continue d'ici."
                    if suivi.controler(vue_stable):
                        etat += "  Le plateau ne colle toujours pas : %s" % ", ".join(
                            a.court() for a in suivi.anomalies[:4])
                print(etat)
                mode, edition = retour, None
            elif touche in (RETOUR_ARRIERE, ord("x")) and edition.selection is not None:
                edition.vider(edition.selection)
            elif touche == ord("j"):
                edition.changer_trait()
            elif 32 < touche < 127:
                if not edition.poser(chr(touche)) and edition.selection is None:
                    edition.message = "Choisis d'abord une case (clic)."
            continue
        clics.clear()

        if touche in (27, ord("q")):
            break
        if touche == ord("e") and promotion is None:
            retour, mode = mode, "edition"
            edition = Edition(suivi.board)
            edition.message = "Les cases encadrees de rouge ne collent pas a la camera." if suivi.anomalies else ""
            question = None
            continue

        # -- L'ecran de depart
        if mode == "verification":
            if touche in ENTREE:
                if suivi.anomalies and not confirmer:
                    confirmer = True
                    continue
                vue_stable = np.mean(recentes, axis=0).astype(np.uint8)
                suivi.commencer(image)
                suivi.apprendre(vue_stable)
                suivi.anomalies = []
                mode = "jeu"
                etat = "Partie commencee. Joue le premier coup."
                print(etat)
            elif touche == ord(" ") and photos:
                nouvelle = source.lire()
                if nouvelle is not None:
                    image = nouvelle
                    recentes.clear()
                    derniere_verification = 0.0
            continue

        # -- La partie
        if touche == ord(" "):
            analyser_maintenant = True
            if photos:
                nouvelle = source.lire()
                if nouvelle is None:
                    etat = "Plus de photos. Echap pour terminer."
                    continue
                image = nouvelle
                vue = calib.redresser(image)
                recentes.clear()
                recentes.append(vue)
        elif touche == ord("u"):
            annule = suivi.annuler()
            question = promotion = None
            suivi.anomalies = []
            etat = ("Coup annule : %s. Remets les pieces comme avant ce coup." % annule) if annule else "Rien a annuler."
            print(etat)
            continue
        elif touche == ord("r"):
            suivi.nouvelle_reference(image, vue)
            question = promotion = None
            suivi.anomalies = []
            etat = "Nouvelle reference prise."
            continue
        elif touche == ord("i") and suivi.anomalies and promotion is None:
            etat = "Alerte ignoree (%s) : la partie continue." % ", ".join(suivi.ignorer())
            print(etat)
            continue
        elif touche == ord("v"):
            if suivi.controler(np.mean(recentes, axis=0).astype(np.uint8)):
                etat = "Le plateau ne colle pas : %s. E : corriger, I : ignorer." % ", ".join(
                    a.court() for a in suivi.anomalies[:6])
            else:
                etat = "Verification : cases vides et couleurs des pieces collent."
            print(etat)
            continue
        elif touche in ENTREE and attendu is not None:
            vue_stable = np.mean(recentes, axis=0).astype(np.uint8)
            etat = coup_joue(attendu, vue_stable, "%s a joue (Entree)" % robot.name)
            continue
        elif promotion is not None and touche in TOUCHES_PROMOTION:
            piece = TOUCHES_PROMOTION[touche]
            etat = coup_joue(promotion.coup(piece), np.mean(recentes, axis=0).astype(np.uint8),
                             "Joue (%s)" % PIECES_PROMOTION[piece])
            promotion = None
            continue
        elif question and ord("1") <= touche < ord("1") + len(question):
            choisi = question[touche - ord("1")]
            question = None
            if choisi.promotion and args.promotion == "demander":
                promotion = choisi
                continue
            etat = coup_joue(choisi.coup(), np.mean(recentes, axis=0).astype(np.uint8), "Joue (choisi)")
            continue

        if not analyser_maintenant or promotion is not None or (fin and not photos):
            continue

        if robot is not None and attendu is None:
            if not robot_en_panne:
                etat = "Attends : %s n'a pas encore choisi son coup." % robot.name
            continue

        # On analyse la moyenne des dernieres vues : moins de bruit.
        vue_stable = np.mean(recentes, axis=0).astype(np.uint8)
        d = suivi.analyser(vue_stable)
        if d.rien:
            etat = "Rien n'a change."
            continue
        if attendu is not None:
            # Le coup est connu d'avance : il suffit que la camera ne le
            # contredise pas. Un autre coup net est refuse.
            le_sien = next((c for c in d.candidats if attendu in c.coups), None)
            net = (le_sien is not None and le_sien.plus_faible >= MIN_ATTENDU
                   and len(d.changees) <= MAX_CASES_CHANGEES)
            if net and (not d.sure or attendu in d.meilleur.coups):
                etat = coup_joue(attendu, vue_stable, "%s a joue" % robot.name)
            elif d.sure:
                etat = ("La camera voit %s, mais %s a demande %s. Remets la piece et joue son coup "
                        "(Entree si c'est deja fait)." % (d.meilleur.san(suivi.board), robot.name,
                                                          suivi.board.san(attendu)))
                print(etat)
            else:
                etat = ("Je ne vois pas %s (%s). Joue-le, retire ta main, puis Espace ; "
                        "Entree si c'est fait." % (suivi.board.san(attendu), d.raison or "cases pas toutes changees"))
            continue
        if d.sure:
            question = None
            m = d.meilleur
            if m.promotion and args.promotion == "demander":
                promotion = m
                etat = "Promotion detectee."
                continue
            etat = coup_joue(m.coup(), vue_stable)
            if m.promotion and not suivi.anomalies:
                etat += "  (promotion en dame ; U si ce n'est pas ca)"
        else:
            # Jamais de devinette silencieuse : on montre et on demande.
            question = d.candidats[:NB_CANDIDATS]
            etat = "Je ne suis pas sur."
            print("Incertain (%s) : %s" % (d.raison, ", ".join(c.san(suivi.board) for c in question)))

    reflexion.cancel()
    for moteur in joueurs.values():
        if moteur is not None:
            moteur.close()
    cv2.destroyAllWindows()
    print()
    if not suivi.commencee:
        print("Partie non commencee.")
        return 0
    print(suivi.terminer())
    if args.enregistrer:
        print("\nPhotos et partie enregistrees dans %s" % args.enregistrer)
        print("Pour mesurer la detection : python -m vision.evaluer --dossier %s" % args.enregistrer)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Suit une partie jouee sur le vrai plateau.")
    p.add_argument("--source", default="0", help="webcam, video ou dossier de photos (defaut : 0)")
    p.add_argument("--calibration", default=CHEMIN_DEFAUT, help="fichier de calibration")
    p.add_argument("--resolution", help="resolution de la webcam, ex. 1920x1080")
    p.add_argument("--fen", help="position de depart (defaut : position initiale)")
    p.add_argument("--declencheur", choices=["auto", "clavier"], default="auto",
                   help="quand prendre la photo (defaut : auto)")
    p.add_argument("--promotion", choices=["dame", "demander"], default="dame",
                   help="promotion : dame d'office, ou demander la piece")
    p.add_argument("--enregistrer", help="dossier ou garder les photos et la partie")
    p.add_argument("--blancs", choices=rb.choix(), default=rb.HUMAIN,
                   help="qui joue les blancs : humain (defaut) ou un robot de vision/robots.py")
    p.add_argument("--noirs", choices=rb.choix(), default=rb.HUMAIN,
                   help="qui joue les noirs : humain (defaut) ou un robot")
    p.add_argument("--sans-verification", action="store_true",
                   help="commencer tout de suite, sans l'ecran de verification du depart")
    args = p.parse_args(argv)

    if not os.path.exists(args.calibration):
        print("Pas de calibration (%s) : lance d'abord python -m vision.calibrer" % args.calibration)
        return 1
    calib = Calibration.charger(args.calibration)
    if args.enregistrer and os.path.isdir(args.enregistrer) and os.listdir(args.enregistrer):
        print("Le dossier %s n'est pas vide : choisis-en un autre." % args.enregistrer)
        return 1
    from engine import ENGINES
    for cle in (args.blancs, args.noirs):
        if cle != rb.HUMAIN and not ENGINES[cle].disponible():
            print(ENGINES[cle].pourquoi_indisponible())
            return 1
    try:
        source = ouvrir_source(args.source, lire_resolution(args.resolution))
    except ValueError as erreur:
        print(erreur)
        return 1
    with source:
        return boucle(args, source, calib)


if __name__ == "__main__":
    sys.exit(main())
