"""Quelles cases ont change entre deux images ?

On compare deux vues de dessus (avant et apres le coup), case par case. La
mesure est la distance de couleur moyenne a l'interieur de la case, dans
l'espace Lab : une distance de 1 est a peine visible, une piece blanche qui
arrive sur une case bleue en donne plusieurs dizaines.

Sur le vrai plateau, a camera immobile, une case qui n'a pas bouge change de
2 en moyenne (3,5 au pire) : c'est le bruit du capteur. Le seuil de
`SEUIL_CHANGEMENT` est pose bien au-dessus.

Le telephone ajuste tout seul son exposition : entre deux photos, tout le
plateau peut s'eclaircir d'un coup. On compense d'abord ce decalage global
(la mediane des differences, puisque presque toutes les cases sont inchangees).
"""

from __future__ import annotations

from typing import Tuple

import chess
import cv2
import numpy as np

from .calibration import Calibration

#: Distance de couleur (Lab) a partir de laquelle une case a "clairement" change.
SEUIL_CHANGEMENT = 8.0

#: Fraction du cote retiree sur chaque bord de case : on ne mesure pas les
#: lignes du damier, ou le moindre decalage de quelques pixels se voit.
MARGE = 0.12


def preparer(vue: np.ndarray) -> np.ndarray:
    """Vue de dessus -> image Lab en flottants, legerement lissee (bruit du capteur)."""
    k = max(3, int(vue.shape[0] / 160) | 1)
    lisse = cv2.GaussianBlur(vue, (k, k), 0)
    lab = cv2.cvtColor(lisse, cv2.COLOR_BGR2LAB).astype(np.float32)
    # OpenCV code L de 0 a 255 : on le remet de 0 a 100, comme a et b le
    # sont a peu pres (a l'echelle pres), pour une distance equilibree.
    lab[:, :, 0] *= 100.0 / 255.0
    return lab


#: Au-dela de ce decalage (en pixels de la vue de dessus), on ne recale pas :
#: ce n'est plus un petit choc, il faut refaire la calibration.
DECALAGE_MAX = 20.0


def recaler(avant: np.ndarray, apres: np.ndarray) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Compense un petit decalage de la camera entre deux vues.

    Un coup de coude dans la table, le support du telephone qui flechit : la
    vue glisse de quelques pixels, et toutes les cases ont l'air d'avoir
    change. La correlation de phase retrouve ce glissement (presque tout le
    plateau est identique d'une image a l'autre), et on le retire.
    """
    a = cv2.cvtColor(avant, cv2.COLOR_BGR2GRAY).astype(np.float32)
    b = cv2.cvtColor(apres, cv2.COLOR_BGR2GRAY).astype(np.float32)
    fenetre = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (dx, dy), _ = cv2.phaseCorrelate(a, b, fenetre)
    if abs(dx) < 0.5 and abs(dy) < 0.5 or max(abs(dx), abs(dy)) > DECALAGE_MAX:
        return apres, (0.0, 0.0)
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    recalee = cv2.warpAffine(apres, m, (apres.shape[1], apres.shape[0]),
                             borderMode=cv2.BORDER_REPLICATE)
    return recalee, (float(dx), float(dy))


def carte_difference(avant: np.ndarray, apres: np.ndarray, recalage: bool = True) -> np.ndarray:
    """Distance de couleur pixel par pixel entre deux vues (meme taille)."""
    if recalage:
        apres, _ = recaler(avant, apres)
    lab_avant, lab_apres = preparer(avant), preparer(apres)
    # L'exposition automatique : on retire le decalage median de chaque canal.
    decalage = np.median((lab_apres - lab_avant).reshape(-1, 3), axis=0)
    return np.linalg.norm(lab_apres - decalage - lab_avant, axis=2)


def scores_cases(avant: np.ndarray, apres: np.ndarray, calib: Calibration,
                 marge: float = MARGE, recalage: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """Le changement de chaque case, indexe par case python-chess (0 = a1 ... 63 = h8).

    Renvoie (scores, carte) : les 64 scores, et la carte pixel par pixel
    (pratique pour l'afficher).
    """
    carte = carte_difference(avant, apres, recalage)
    scores = np.zeros(64, dtype=np.float32)
    for case in chess.SQUARES:
        x0, y0, x1, y1 = calib.rect_case(case, marge)
        scores[case] = float(carte[y0:y1, x0:x1].mean())
    return scores, carte


def mouvement(precedente: np.ndarray, actuelle: np.ndarray) -> float:
    """Combien l'image bouge entre deux images successives (une main, un bras).

    On travaille en petit (80 x 80 pixels) : c'est rapide, et on ne cherche
    qu'a savoir si quelque chose passe au-dessus du plateau.
    """
    a = cv2.resize(cv2.cvtColor(precedente, cv2.COLOR_BGR2GRAY), (80, 80), interpolation=cv2.INTER_AREA)
    b = cv2.resize(cv2.cvtColor(actuelle, cv2.COLOR_BGR2GRAY), (80, 80), interpolation=cv2.INTER_AREA)
    diff = np.abs(a.astype(np.float32) - b.astype(np.float32))
    # Le 98e centile plutot que la moyenne : une main qui couvre 5 % du
    # plateau doit compter, meme si le reste ne bouge pas.
    return float(np.percentile(diff, 98))
