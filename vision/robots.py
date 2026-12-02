"""Les robots qu'on peut affronter sur le vrai plateau.

Le registre `engine.ENGINES` garde toutes les versions de la serie (21
entrees) : c'est voulu pour mesurer les progres, mais c'est trop pour choisir
un adversaire. Ici, une echelle de niveaux : un representant par etape, sans
les doublons de budget (10k / 50k positions servent a mesurer, pas a jouer)
ni les moteurs a pendule (on joue sans temps pour l'instant).

Rien n'est retire du registre : on choisit seulement ce qu'on montre.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from engine import ENGINES
from engine.base import Engine

HUMAIN = "humain"
NOM_HUMAIN = "Humain"

#: (cle dans ENGINES, ce qu'il faut en attendre), du plus faible au plus fort.
ECHELLE: List[Tuple[str, str]] = [
    ("random", "joue au hasard"),
    ("greedy", "prend tout ce qui traine, ne voit pas la riposte"),
    ("minimax3", "anticipe 3 demi-coups (lent)"),
    ("ab4", "anticipe 4 demi-coups"),
    ("pos4", "regarde aussi ou sont les pieces"),
    ("qs3", "ne s'arrete plus au milieu d'un echange"),
    ("tt1s", "le meilleur de la serie, 1 s par coup"),
    ("tt3s", "le meilleur de la serie, 3 s par coup"),
    ("sf1400", "Stockfish bride a 1400 Elo"),
    ("sf1700", "Stockfish bride a 1700 Elo"),
    ("sf2000", "Stockfish bride a 2000 Elo"),
]

DESCRIPTIONS = dict(ECHELLE)


def robots() -> List[Tuple[str, str, str]]:
    """(cle, nom, description) des robots jouables sur cette machine.

    Stockfish n'apparait que s'il est installe.
    """
    return [(cle, ENGINES[cle].name, desc) for cle, desc in ECHELLE if ENGINES[cle].disponible()]


def choix() -> List[str]:
    """Les valeurs acceptees par --blancs / --noirs."""
    return [HUMAIN] + [cle for cle, _ in ECHELLE]


def nom(cle: str) -> str:
    return NOM_HUMAIN if cle == HUMAIN else ENGINES[cle].name


def creer(cle: str, seed: Optional[int] = None) -> Optional[Engine]:
    """Le moteur de ce joueur, ou None pour un humain."""
    return None if cle == HUMAIN else ENGINES[cle](seed=seed)
