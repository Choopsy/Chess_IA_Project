"""Etape 0 bis : deux joueurs au hasard, une partie complete.

    python examples/01_partie_aleatoire.py

Huit lignes suffisent pour une partie legale du debut a la fin. Elle est
epouvantable -- c'est tout l'interet : c'est le niveau zero qu'il va falloir
depasser.
"""

import random

import chess

random.seed(7)

board = chess.Board()
while not board.is_game_over():
    board.push(random.choice(list(board.legal_moves)))

print(board)
print("\nCoups joues :", board.fullmove_number)
print("Resultat :", board.result())
print("Fin de partie :", board.outcome(claim_draw=True).termination.name)
