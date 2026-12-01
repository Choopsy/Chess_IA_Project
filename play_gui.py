"""Etape 2 : jouer aux echecs dans une vraie fenetre.

Usage :
    python play_gui.py                              # tu joues les blancs contre Random v0
    python play_gui.py --black human --white random # tu joues les noirs
    python play_gui.py --white random --black random --think 0.4   # demo automatique
    python play_gui.py --replay logs/partie.pgn     # revoir une partie enregistree
    python play_gui.py --list-engines               # les moteurs disponibles

A la souris : clique une piece puis sa destination, ou fais-la glisser.
Clique sur un nom de joueur pour changer de moteur, meme en pleine partie.
Clique un coup de la liste pour revenir a cette position.

Au clavier : N nouvelle partie, U annuler, F retourner le plateau, P la page des
parties, fleches gauche/droite pour naviguer, Debut/Fin pour les extremites.

La fenetre s'ouvre presque pleine ecran et se redimensionne librement.

Tu peux aussi deposer un fichier .pgn sur la fenetre pour le rejouer.
"""

import argparse
import sys
from typing import Optional

import chess

from engine import ENGINES
from engine.base import Engine


def build_player(spec: str, seed: Optional[int]) -> Optional[Engine]:
    return None if spec == "human" else ENGINES[spec](seed=seed)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Interface graphique du projet.")
    choices = ["human"] + sorted(ENGINES)
    parser.add_argument("--white", default="human", choices=choices, help="qui joue les blancs")
    parser.add_argument("--black", default="random", choices=choices, help="qui joue les noirs")
    parser.add_argument("--fen", default=None, help="position de depart (FEN)")
    parser.add_argument("--seed", type=int, default=None, help="graine aleatoire des moteurs")
    parser.add_argument("--think", type=float, default=0.35,
                        help="duree minimale d'un coup du moteur, en secondes")
    parser.add_argument("--replay", default=None, help="fichier PGN a rejouer")
    parser.add_argument("--no-log", action="store_true", help="ne pas ecrire de journal CSV")
    parser.add_argument("--fullscreen", action="store_true", help="ouvrir en vrai plein ecran")
    parser.add_argument("--list-engines", action="store_true", help="lister les moteurs et quitter")
    args = parser.parse_args(argv)

    if args.list_engines:
        print("Moteurs disponibles :")
        for key, cls in ENGINES.items():
            print("  %-10s %s" % (key, cls.name))
        return 0

    players = {
        chess.WHITE: build_player(args.white, args.seed),
        chess.BLACK: build_player(args.black, args.seed),
    }
    from ui.app import ChessApp  # importe pygame seulement quand on en a besoin

    # L'orientation du plateau est deduite des joueurs par ChessApp.
    ChessApp(players, start_fen=args.fen, min_think=args.think, seed=args.seed,
             log=not args.no_log, replay=args.replay, fullscreen=args.fullscreen).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
