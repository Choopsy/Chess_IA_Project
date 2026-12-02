"""D'ou viennent les images : webcam, photo, video ou dossier de photos.

Tous les scripts de la vision passent par `ouvrir_source`, ce qui permet de
tout tester sans webcam :

    ouvrir_source("0")              # la webcam numero 0
    ouvrir_source("plateau.jpg")    # une photo
    ouvrir_source("partie.mp4")     # une video
    ouvrir_source("photos/")        # les images d'un dossier, par ordre de nom

`lire()` renvoie une image OpenCV (tableau numpy, couleurs en BGR) :
  - webcam : l'image du moment ;
  - photo : toujours la meme image (une webcam qui ne bouge jamais) ;
  - video, dossier : l'image suivante, puis None quand c'est fini.
"""

from __future__ import annotations

import os
from typing import List, Optional, Tuple

import cv2
import numpy as np

EXTENSIONS_IMAGE = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")

#: Resolution demandee a la webcam quand on n'en precise pas (--resolution).
RESOLUTION_WEBCAM = (1920, 1080)


def _pilotes() -> List[int]:
    """Les pilotes video a essayer, dans l'ordre.

    Sous Windows, Media Foundation (MSMF) d'abord : avec OpenCV 5, DirectShow
    ne sait plus ouvrir une webcam par son numero. On le garde en secours
    pour OpenCV 4, ou il demarre parfois plus vite.
    """
    if os.name == "nt":
        return [cv2.CAP_MSMF, cv2.CAP_DSHOW, cv2.CAP_ANY]
    return [cv2.CAP_ANY]


def lire_image(chemin: str) -> np.ndarray:
    """cv2.imread, mais qui accepte les chemins avec accents sous Windows."""
    donnees = np.fromfile(chemin, dtype=np.uint8)
    image = cv2.imdecode(donnees, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Impossible de lire l'image : %s" % chemin)
    return image


def ecrire_image(chemin: str, image: np.ndarray) -> None:
    """cv2.imwrite, mais qui accepte les chemins avec accents sous Windows."""
    dossier = os.path.dirname(chemin)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    extension = os.path.splitext(chemin)[1] or ".png"
    ok, donnees = cv2.imencode(extension, image)
    if not ok:
        raise ValueError("Impossible d'ecrire l'image : %s" % chemin)
    donnees.tofile(chemin)


class Source:
    """Interface commune. `direct` : les images changent toutes seules (webcam)."""

    description = "source"
    direct = False

    def lire(self) -> Optional[np.ndarray]:
        raise NotImplementedError

    def fermer(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()

    def __str__(self) -> str:
        return self.description


class SourceImage(Source):
    def __init__(self, chemin: str):
        self.image = lire_image(chemin)
        self.description = chemin

    def lire(self) -> Optional[np.ndarray]:
        return self.image.copy()


class SourceDossier(Source):
    def __init__(self, chemin: str):
        noms = sorted(n for n in os.listdir(chemin)
                      if n.lower().endswith(EXTENSIONS_IMAGE))
        if not noms:
            raise ValueError("Aucune image dans le dossier : %s" % chemin)
        self.fichiers: List[str] = [os.path.join(chemin, n) for n in noms]
        self.position = 0
        self.description = chemin

    def lire(self) -> Optional[np.ndarray]:
        if self.position >= len(self.fichiers):
            return None
        image = lire_image(self.fichiers[self.position])
        self.position += 1
        return image


class SourceVideo(Source):
    def __init__(self, chemin: str):
        self.capture = cv2.VideoCapture(chemin)
        if not self.capture.isOpened():
            raise ValueError("Impossible d'ouvrir la video : %s" % chemin)
        self.description = chemin

    def lire(self) -> Optional[np.ndarray]:
        ok, image = self.capture.read()
        return image if ok else None

    def fermer(self) -> None:
        self.capture.release()


class SourceWebcam(Source):
    direct = True

    def __init__(self, numero: int, resolution: Optional[Tuple[int, int]] = None):
        # Sans resolution demandee, beaucoup de webcams (et Iriun, le
        # telephone utilise comme webcam) livrent du 640x480. On demande du
        # 1920x1080 : la camera donne ce qu'elle peut de plus proche.
        resolution = resolution or RESOLUTION_WEBCAM
        self.capture = None
        for pilote in _pilotes():
            capture = cv2.VideoCapture(numero, pilote)
            if capture.isOpened():
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, resolution[0])
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, resolution[1])
                if capture.read()[0]:
                    self.capture = capture
                    break
            capture.release()
        if self.capture is None:
            raise ValueError("Webcam %d introuvable. Est-elle branchee ? "
                             "Essaie --source 1 si tu en as plusieurs." % numero)
        # Les premieres images d'une webcam sont souvent sombres : le reglage
        # automatique de l'exposition n'a pas encore converge.
        for _ in range(10):
            self.capture.read()
        self.description = "webcam:%d" % numero

    def lire(self) -> Optional[np.ndarray]:
        ok, image = self.capture.read()
        return image if ok else None

    def fermer(self) -> None:
        self.capture.release()


def ouvrir_source(spec: str, resolution: Optional[Tuple[int, int]] = None) -> Source:
    """Ouvre une webcam (un nombre), une photo, une video ou un dossier."""
    spec = str(spec).strip()
    if spec.isdigit():
        return SourceWebcam(int(spec), resolution)
    if os.path.isdir(spec):
        return SourceDossier(spec)
    if not os.path.exists(spec):
        raise ValueError("Source introuvable : %s" % spec)
    if spec.lower().endswith(EXTENSIONS_IMAGE):
        return SourceImage(spec)
    return SourceVideo(spec)


def lire_resolution(texte: Optional[str]) -> Optional[Tuple[int, int]]:
    """'1280x720' -> (1280, 720)."""
    if not texte:
        return None
    largeur, hauteur = texte.lower().split("x")
    return int(largeur), int(hauteur)
