"""Etape 8 : donner une empreinte a chaque position.

Pour reconnaitre une position deja vue, il faut pouvoir la ranger dans un
dictionnaire, donc la resumer en un nombre. L'idee d'Albert Zobrist (1970) :

1. on tire au hasard, une fois pour toutes, un nombre de 64 bits pour chaque
   « fait » possible : *un cavalier blanc en f3*, *une tour noire en a8*... (768
   combinaisons piece x case), plus un pour chaque droit de roque, un pour
   chaque colonne de prise en passant, et un pour « les blancs ont le trait » ;
2. l'empreinte d'une position est le XOR de tous les nombres des faits qui y
   sont vrais.

Le XOR a deux proprietes qui font tout l'interet :

- l'ordre ne compte pas : `e4 Nc6 Nf3` et `Nf3 Nc6 e4` donnent la meme
  empreinte, puisqu'on arrive aux memes faits ;
- il s'annule lui-meme (a ^ b ^ b == a) : jouer un coup ne demande pas de tout
  recalculer. On « retire » le cavalier de g1 et on le « pose » en f3 avec deux
  XOR, quelle que soit la taille de la position.

Les nombres utilises ici sont ceux du format Polyglot, le standard des livres
d'ouverture : ca permet de verifier notre calcul contre une reference
(`chess.polyglot.zobrist_hash`). Le test le fait sur des milliers de positions.

Deux positions differentes peuvent-elles avoir la meme empreinte ? Oui, mais
avec 2^64 valeurs possibles, il faudrait examiner environ quatre milliards de
positions pour avoir une chance sur deux d'en croiser une seule paire. Nos
moteurs en examinent quelques dizaines de milliers par coup.
"""

import chess
from chess.polyglot import POLYGLOT_RANDOM_ARRAY as NOMBRES

ROQUES = 768          # 4 nombres : petit et grand roque blancs, puis noirs
PRISE_EN_PASSANT = 772  # 8 nombres, un par colonne
TRAIT_AUX_BLANCS = 780


def piece(type_piece: chess.PieceType, couleur: chess.Color, case: chess.Square) -> int:
    """Le nombre du fait « telle piece est sur telle case »."""
    return NOMBRES[64 * (2 * (type_piece - 1) + int(couleur)) + case]


def roques(board: chess.Board) -> int:
    cle = 0
    droits = board.clean_castling_rights()
    for index, case in enumerate((chess.H1, chess.A1, chess.H8, chess.A8)):
        if droits & chess.BB_SQUARES[case]:
            cle ^= NOMBRES[ROQUES + index]
    return cle


def en_passant(board: chess.Board) -> int:
    """La colonne de prise en passant ne compte que si un pion peut prendre :
    sinon deux positions identiques en pratique auraient deux empreintes."""
    if board.ep_square is None:
        return 0
    rangee = chess.square_rank(board.ep_square) + (-1 if board.turn == chess.WHITE else 1)
    colonne = chess.square_file(board.ep_square)
    for voisine in (colonne - 1, colonne + 1):
        if 0 <= voisine < 8:
            p = board.piece_at(chess.square(voisine, rangee))
            if p is not None and p.piece_type == chess.PAWN and p.color == board.turn:
                return NOMBRES[PRISE_EN_PASSANT + colonne]
    return 0


def trait(board: chess.Board) -> int:
    return NOMBRES[TRAIT_AUX_BLANCS] if board.turn == chess.WHITE else 0


def empreinte(board: chess.Board) -> int:
    """L'empreinte calculee de zero : un XOR par piece sur l'echiquier."""
    cle = 0
    for case, p in board.piece_map().items():
        cle ^= piece(p.piece_type, p.color, case)
    return cle ^ roques(board) ^ en_passant(board) ^ trait(board)


def jouer(board: chess.Board, coup: chess.Move, cle: int) -> int:
    """Joue `coup` sur `board` et renvoie la nouvelle empreinte, a partir de
    l'ancienne `cle`, sans rien recalculer d'autre que ce qui change."""
    camp = board.turn
    p = board.piece_at(coup.from_square)
    # ce qui va changer de toute facon : droits de roque, prise en passant, trait
    cle ^= roques(board) ^ en_passant(board) ^ NOMBRES[TRAIT_AUX_BLANCS]

    if board.is_en_passant(coup):
        prise = coup.to_square + (-8 if camp == chess.WHITE else 8)
        cle ^= piece(chess.PAWN, not camp, prise)
    else:
        victime = board.piece_at(coup.to_square)
        if victime is not None:
            cle ^= piece(victime.piece_type, victime.color, coup.to_square)

    cle ^= piece(p.piece_type, camp, coup.from_square)              # la piece part...
    cle ^= piece(coup.promotion or p.piece_type, camp, coup.to_square)  # ... et arrive

    if board.is_castling(coup):
        rangee = chess.square_rank(coup.from_square)
        if board.is_kingside_castling(coup):
            depart, arrivee = chess.square(7, rangee), chess.square(5, rangee)
        else:
            depart, arrivee = chess.square(0, rangee), chess.square(3, rangee)
        cle ^= piece(chess.ROOK, camp, depart) ^ piece(chess.ROOK, camp, arrivee)

    board.push(coup)
    return cle ^ roques(board) ^ en_passant(board)
