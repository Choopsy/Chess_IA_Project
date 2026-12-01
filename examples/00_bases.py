"""Etape 0 : ce que python-chess sait deja faire, en une quinzaine de lignes.

    python examples/00_bases.py

Aucun code a nous ici : la bibliotheque connait deja les regles, les coups
legaux, le roque, la prise en passant, la notation. Notre travail commencera
la ou elle s'arrete : choisir *quel* coup jouer.
"""

import random

import chess

random.seed(7)  # pour que la sortie soit toujours la meme

board = chess.Board()
print(board)

coups = list(board.legal_moves)
print("\nTrait aux blancs :", board.turn == chess.WHITE)
print("Coups legaux :", len(coups))
print("Les huit premiers :", " ".join(board.san(coup) for coup in coups[:8]))

coup = random.choice(coups)
print("\nJe joue au hasard :", board.san(coup))
board.push(coup)

print(board)
print("\nFEN :", board.fen())
print("Echec ?", board.is_check(), "| Partie finie ?", board.is_game_over())
