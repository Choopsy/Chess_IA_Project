"""Etape vision 2 : suivre une partie jouee sur le vrai plateau.

    python -m vision.suivre --source 1                          # webcam, detection automatique
    python -m vision.suivre --source 1 --declencheur clavier    # Espace apres chaque coup
    python -m vision.suivre --source 1 --enregistrer vision/donnees/parties/essai1
    python -m vision.suivre --source vision/donnees/parties/essai1   # rejoue des photos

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
    1 a 5         choisir un candidat, quand la detection te le demande
    D T F C       piece de promotion (dame, tour, fou, cavalier)
    U             annuler le dernier coup (puis remets les pieces)
    R             prendre l'image actuelle comme nouvelle reference, sans coup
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
from typing import List, Optional

import chess
import chess.pgn
import cv2
import numpy as np

from .calibration import CHEMIN_DEFAUT, Calibration
from .changements import mouvement, scores_cases
from .dessin import bandeau, texte
from .detection import (NB_CANDIDATS_DEMANDE as NB_CANDIDATS, PIECES_PROMOTION, Candidat,
                        Decision, analyser)
from .source import SourceDossier, ecrire_image, lire_resolution, ouvrir_source
from .verification import Anomalie, Edition, Modele, rappel_roi_dame, verifier

FENETRE = "Suivi de la partie"
COTE_PANNEAU = 600              # taille a l'ecran de chaque moitie (vue, plateau)
SEUIL_MOUVEMENT = 18.0          # au-dela, quelque chose bouge au-dessus du plateau
DUREE_CALME = 1.0               # secondes d'immobilite avant de prendre la photo

ENTREE = (13, 10)
RETOUR_ARRIERE = 8
INTERVALLE_VERIFICATION = 0.4   # secondes entre deux verifications, sur l'ecran de depart

TOUCHES_PROMOTION = {ord("d"): chess.QUEEN, ord("t"): chess.ROOK,
                     ord("f"): chess.BISHOP, ord("c"): chess.KNIGHT}


# ---------------------------------------------------------------------------
# La partie, independamment de la fenetre

class Suivi:
    """La partie en cours : position, references (une image par position), journal."""

    def __init__(self, board: chess.Board, calib: Calibration, dossier: Optional[str] = None):
        self.board = board
        self.depart = board.copy()
        self.calib = calib
        self.dossier = dossier
        self.racine = dossier                       # les suites corrigees vont dans des sous-dossiers
        self.segments: List[str] = []               # PGN des parties interrompues par une correction
        self.modele: Optional[Modele] = None        # a quoi ressemblent les cases, appris au depart
        self.anomalies: List[Anomalie] = []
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
        self.anomalies = verifier(vue, self.calib, self.board, self.modele)[0] if self.modele else []
        return self.anomalies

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


def _fleche(image: np.ndarray, calib: Calibration, coup: chess.Move, echelle: float,
            couleur=(0, 200, 0)) -> None:
    a = calib.centre_case(coup.from_square)
    b = calib.centre_case(coup.to_square)
    cv2.arrowedLine(image, (int(a[0] * echelle), int(a[1] * echelle)),
                    (int(b[0] * echelle), int(b[1] * echelle)), couleur, 4, cv2.LINE_AA,
                    tipLength=0.25)


def _cadrer(image: np.ndarray, calib: Calibration, case: chess.Square, echelle: float,
            couleur, epaisseur: int) -> None:
    x0, y0, x1, y1 = calib.rect_case(case)
    cv2.rectangle(image, (int(x0 * echelle), int(y0 * echelle)),
                  (int(x1 * echelle), int(y1 * echelle)), couleur, epaisseur)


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
                 couleur_bandeau=None) -> np.ndarray:
        e = self.echelle
        gauche = cv2.resize(vue, (COTE_PANNEAU, COTE_PANNEAU), interpolation=cv2.INTER_AREA)
        droite = self.plateau(edition.board if edition else suivi.board)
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
            return self._assembler(gauche, droite, lignes, couleur_bandeau)
        d = suivi.derniere
        if d is not None and d.force is not None:
            # Les cases qui ont change, plus ou moins epaisses selon la force.
            for sq in chess.SQUARES:
                if d.force[sq] >= 0.5:
                    _cadrer(gauche, self.calib, sq, e, (0, 0, 255), 4 if d.force[sq] >= 1 else 1)
        if candidats:
            for i, c in enumerate(candidats):
                _fleche(gauche, self.calib, c.coup(), e, (0, 165, 255))
                a = self.calib.centre_case(c.coup().to_square)
                texte(gauche, str(i + 1), (a[0] * e + 8, a[1] * e - 8), 0.8, (0, 165, 255), 2)
        if suivi.board.move_stack:
            dernier = suivi.board.peek()
            _fleche(droite, self.calib, dernier, e)
        texte(gauche, "camera", (8, 22), 0.6)
        texte(droite, titre or "ce que le programme a compris", (8, 22), 0.6)
        return self._assembler(gauche, droite, lignes, couleur_bandeau)

    @staticmethod
    def _assembler(gauche, droite, lignes, couleur=None) -> np.ndarray:
        haut = np.hstack([gauche, droite])
        bas = np.zeros((22 * max(len(lignes), 1) + 14, haut.shape[1], 3), dtype=np.uint8)
        if couleur is not None:
            bas[:] = couleur
        bandeau(bas, lignes, en_haut=True)
        return np.vstack([haut, bas])


# ---------------------------------------------------------------------------
# La boucle

def _trait(board: chess.Board) -> str:
    return "Blancs" if board.turn == chess.WHITE else "Noirs"


def _fin_de_partie(board: chess.Board) -> Optional[str]:
    if board.is_checkmate():
        return "Echec et mat : %s gagnent." % ("Noirs" if board.turn == chess.WHITE else "Blancs")
    if board.is_stalemate():
        return "Pat : partie nulle."
    if board.is_insufficient_material():
        return "Materiel insuffisant : partie nulle."
    return None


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
    suivi = Suivi(board, calib, args.enregistrer)
    affichage = Affichage(calib)
    photos = isinstance(source, SourceDossier)      # une photo = une position
    auto = args.declencheur == "auto" and not photos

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

    def coup_joue(coup: chess.Move, vue_coup: np.ndarray, prefixe: str = "Joue") -> str:
        """Joue le coup, puis verifie que le plateau colle a la nouvelle position."""
        san = suivi.jouer(coup, image, vue_coup)
        message = "%s : %s" % (prefixe, san)
        conclusion = _fin_de_partie(suivi.board)
        if suivi.controler(vue_coup):
            message += ("   ATTENTION, le plateau ne colle pas : %s. U : annuler ce coup, "
                        "E : corriger la position" % ", ".join(a.court() for a in suivi.anomalies[:4]))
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
        if mode == "verification":
            lignes = _lignes_verification(suivi, confirmer)
            titre = "position attendue au depart"
            couleur_bandeau = (0, 0, 90) if suivi.anomalies else (0, 70, 0)
        elif mode == "edition":
            lignes = _lignes_edition(edition)
            couleur_bandeau = (70, 50, 0)
        else:
            lignes = ["%s au trait - coup %d - %s" % (_trait(suivi.board), suivi.board.fullmove_number, etat)]
            if question:
                lignes.append("Incertain (%s). Choisis : " % suivi.derniere.raison
                              + "   ".join("%d = %s" % (i + 1, c.san(suivi.board)) for i, c in enumerate(question)))
                lignes.append("ou corrige le plateau puis Espace.  U : annuler le coup precedent")
            elif promotion:
                lignes.append("Promotion : D = dame, T = tour, F = fou, C = cavalier")
            else:
                mode_photo = "photo suivante : Espace" if photos else (
                    "detection auto (ou Espace)" if auto else "Espace apres chaque coup")
                lignes.append("%s   U : annuler   R : nouvelle reference   V : verifier   "
                              "E : corriger   Echap : terminer" % mode_photo)
            if suivi.anomalies:
                couleur_bandeau = (0, 0, 90)
        cv2.imshow(FENETRE, affichage.dessiner(vue, suivi, lignes, question if mode == "jeu" else None,
                                                edition if mode == "edition" else None, titre,
                                                couleur_bandeau))
        if not souris_branchee:
            cv2.setMouseCallback(FENETRE, souris)
            souris_branchee = True

        touche = cv2.waitKey(1 if not photos else 30) & 0xFF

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
        elif touche == ord("v"):
            if suivi.controler(np.mean(recentes, axis=0).astype(np.uint8)):
                etat = "Le plateau ne colle pas : %s. E pour corriger la position." % ", ".join(
                    a.court() for a in suivi.anomalies[:6])
            else:
                etat = "Verification : cases vides et couleurs des pieces collent."
            print(etat)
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

        # On analyse la moyenne des dernieres vues : moins de bruit.
        vue_stable = np.mean(recentes, axis=0).astype(np.uint8)
        d = suivi.analyser(vue_stable)
        if d.rien:
            etat = "Rien n'a change."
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
    try:
        source = ouvrir_source(args.source, lire_resolution(args.resolution))
    except ValueError as erreur:
        print(erreur)
        return 1
    with source:
        return boucle(args, source, calib)


if __name__ == "__main__":
    sys.exit(main())
