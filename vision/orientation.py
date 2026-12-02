"""De quel cote sont les Blancs ? On le devine sur la position de depart.

Trois indices, sur la vue de dessus :

1. **Les rangees pleines.** Au depart, seules les deux rangees de chaque bord
   sont occupees. Une case vide est unie (peu de variations de gris), une case
   occupee ne l'est pas. On cherche donc l'axe (lignes ou colonnes de la vue)
   ou les bords sont pleins et le milieu vide.
2. **Les pieces les plus claires.** Dans chaque case occupee, on compare le
   centre (la piece) au pourtour (le fond de la case) : une piece blanche
   ressort en clair, une noire en sombre. La bande ou les pieces ressortent
   le plus en clair est celle des Blancs. On ne compare pas la luminosite
   brute des deux bandes : une lampe posee d'un cote suffit a la renverser.
3. **a1 est une case foncee.** Dans le milieu vide, on voit le damier : on sait
   quelles cases de la vue sont foncees. Des deux coins du cote des Blancs,
   a1 est celui qui tombe sur une case foncee. C'est ce qui detecte une image
   en miroir.

Chaque indice donne une confiance entre 0 et 1 ; la confiance finale est la
plus faible des trois. En dessous de `SEUIL`, on ne devine pas : on demande.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple

import cv2
import numpy as np

from .calibration import COIN_CELLULE

#: En dessous, l'orientation est jugee incertaine : on la fait confirmer.
SEUIL = 0.6


@dataclass
class Orientation:
    a1: str
    h1: str
    confiance: float
    details: Dict[str, float] = field(default_factory=dict)

    @property
    def sure(self) -> bool:
        return self.confiance >= SEUIL


def mesurer_cases(vue: np.ndarray, marge: float = 0.15
                  ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pour chaque case de la vue (8x8, [ligne, colonne]) : agitation,
    luminosite et relief.

    - L'agitation mesure les contours nets a l'interieur de la case : faible
      sur une case vide, forte sur une piece. On retire d'abord les variations
      lentes de lumiere (un filtre passe-haut) : sur un vrai plateau verni, un
      reflet couvre plusieurs cases vides d'une tache claire, qui n'est pas un
      contour. On retire aussi `marge` sur chaque bord, pour ne pas compter
      les lignes du damier.
    - La luminosite est la moyenne des gris a l'interieur de la case.
    - Le relief compare le centre de la case (la piece) a son pourtour (le
      fond de la case), en proportion : positif pour une piece plus claire
      que sa case, negatif pour une plus foncee. Comme on compare deux zones
      voisines, une lampe posee d'un cote ne le fausse pas.
    """
    gris = cv2.cvtColor(vue, cv2.COLOR_BGR2GRAY) if vue.ndim == 3 else vue
    gris = cv2.GaussianBlur(gris, (5, 5), 0).astype(np.float32)
    n = gris.shape[0]
    c = n / 8
    m = c * marge
    contours = np.abs(gris - cv2.GaussianBlur(gris, (0, 0), c * 0.05))
    agitation = np.zeros((8, 8), dtype=np.float32)
    luminosite = np.zeros((8, 8), dtype=np.float32)
    relief = np.zeros((8, 8), dtype=np.float32)
    for lig in range(8):
        for col in range(8):
            y0, x0 = lig * c, col * c
            interieur_case = (slice(int(y0 + m), int(y0 + c - m)), slice(int(x0 + m), int(x0 + c - m)))
            agitation[lig, col] = contours[interieur_case].mean()
            luminosite[lig, col] = gris[interieur_case].mean()
            # Le pourtour : une bande juste a l'interieur des lignes du damier.
            case = gris[int(y0 + 0.05 * c):int(y0 + 0.95 * c), int(x0 + 0.05 * c):int(x0 + 0.95 * c)]
            interieur = np.zeros(case.shape, dtype=bool)
            k = int(0.15 * c)
            interieur[k:-k, k:-k] = True
            centre = gris[int(y0 + 0.3 * c):int(y0 + 0.7 * c), int(x0 + 0.3 * c):int(x0 + 0.7 * c)]
            fond = float(case[~interieur].mean())
            relief[lig, col] = (float(centre.mean()) - fond) / (fond + 1.0)
    return agitation, luminosite, relief


def _borne(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def detecter_orientation(vue: np.ndarray) -> Orientation:
    """Devine (a1, h1) sur une vue de dessus de la position de depart."""
    agitation, luminosite, relief = mesurer_cases(vue)

    # 1. Quel axe ? Hypothese "lignes" : Blancs en haut ou en bas de la vue.
    #    Hypothese "colonnes" : Blancs a gauche ou a droite. On transpose pour
    #    n'ecrire le calcul qu'une fois.
    def contraste(a: np.ndarray) -> Tuple[float, float]:
        par_rangee = a.mean(axis=1)
        bords = par_rangee[[0, 1, 6, 7]]
        milieu = par_rangee[2:6]
        global_ = (bords.mean() - milieu.mean()) / (bords.mean() + milieu.mean() + 1e-6)
        separation = bords.min() / (milieu.max() + 1e-6)
        return float(global_), float(separation)

    contraste_l, separation_l = contraste(agitation)
    contraste_c, separation_c = contraste(agitation.T)
    en_lignes = contraste_l >= contraste_c
    if en_lignes:
        rel, separation = relief, separation_l
        cotes = ("haut", "bas")
    else:
        rel, separation = relief.T, separation_c
        cotes = ("gauche", "droite")
    conf_axe = _borne(abs(contraste_l - contraste_c) / 0.4)
    # separation : rangee du bord la plus calme / rangee du milieu la plus
    # agitee. Sur un vrai plateau verni, les reflets laissent un peu
    # d'agitation au milieu : un rapport de 2 est deja une separation nette.
    conf_occupation = _borne(separation - 1.0)

    # 2. Quelle bande a les pieces les plus claires ? (index 0 = haut ou gauche)
    #    On compare le relief (piece contre fond de sa case), pas la
    #    luminosite brute, qu'une lampe de cote suffit a renverser.
    ecart = float(rel[0:2].mean() - rel[6:8].mean())
    cote = cotes[0] if ecart > 0 else cotes[1]
    conf_lumiere = _borne(abs(ecart) / 0.15)

    # 3. Le damier, dans le milieu vide : les cases (col + lig) paires de la
    #    vue sont-elles foncees ? Les coordonnees sont celles de la vue, d'ou
    #    le detour par une grille de parites non transposee.
    lig, col = np.indices((8, 8))
    pair = (lig + col) % 2 == 0
    milieu = np.zeros((8, 8), dtype=bool)
    if en_lignes:
        milieu[2:6, :] = True
    else:
        milieu[:, 2:6] = True
    damier = float(luminosite[milieu & pair].mean() - luminosite[milieu & ~pair].mean())
    parite_foncee = 0 if damier < 0 else 1
    conf_damier = _borne(abs(damier) / 15.0)

    # Les deux coins du cote des Blancs ; a1 est celui sur une case foncee.
    coins = [nom for nom in COIN_CELLULE if cote in nom.split("-")]
    a1 = next((nom for nom in coins if sum(COIN_CELLULE[nom]) % 2 == parite_foncee), coins[0])
    h1 = next(nom for nom in coins if nom != a1)

    details = {
        "axe": conf_axe, "occupation": conf_occupation,
        "lumiere": conf_lumiere, "damier": conf_damier,
        "ecart_lumiere": ecart, "ecart_damier": damier,
    }
    confiance = min(conf_axe, conf_occupation, conf_lumiere, conf_damier)
    return Orientation(a1=a1, h1=h1, confiance=confiance, details=details)
