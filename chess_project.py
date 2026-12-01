"""Etape 1 : jouer une partie d'echecs dans le terminal, contre un moteur.

Usage :
    python chess_project.py                      # tu joues les blancs contre Random v0
    python chess_project.py --black human --white random
    python chess_project.py --white random --black random --delay 0.2
    python chess_project.py --fen "8/8/8/8/8/5k2/6q1/7K b - - 0 1"
    python chess_project.py --list-engines

Commandes pendant la partie :
    e4, Nf3, O-O ...  un coup en notation algebrique (SAN)
    e2e4              un coup en notation UCI
    moves             liste les coups legaux
    board             reaffiche le plateau
    fen               affiche la position au format FEN
    undo              annule ton dernier coup (et la reponse du moteur)
    quit              abandonne et quitte

Chaque coup est chronometre et archive dans logs/ au format CSV.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Optional

import chess
import chess.pgn

from engine import ENGINES
from gamelog import GameLog, MoveRecord, format_duration

FILES = "abcdefgh"

# Sentinelles renvoyees par la saisie humaine.
UNDO = object()
QUIT = object()

HELP = """
Coups   : notation SAN (e4, Nf3, exd5, O-O, e8=Q+) ou UCI (e2e4, e7e8q)
Commandes : moves | board | fen | undo | quit | help
Sur le plateau : MAJUSCULES = blancs, minuscules = noirs, '.' = case vide,
                 (parentheses) = cases du dernier coup joue.
"""


def render_board(board, perspective=chess.WHITE, last_move=None) -> str:
    """Dessine le plateau en ASCII, vu du cote `perspective`."""
    ranks = range(7, -1, -1) if perspective == chess.WHITE else range(8)
    files = range(8) if perspective == chess.WHITE else range(7, -1, -1)
    highlight = {last_move.from_square, last_move.to_square} if last_move else set()

    edge = "   +" + "-" * 24 + "+"
    lines = [edge]
    for rank in ranks:
        cells = []
        for file in files:
            square = chess.square(file, rank)
            piece = board.piece_at(square)
            symbol = piece.symbol() if piece else "."
            cells.append("(%s)" % symbol if square in highlight else " %s " % symbol)
        lines.append(" %d |%s|" % (rank + 1, "".join(cells)))
    lines.append(edge)
    lines.append("    " + "".join(" %s " % FILES[f] for f in files))
    return "\n".join(lines)


def show(board, perspective, last_move) -> None:
    print()
    print(render_board(board, perspective, last_move))
    trait = "blancs" if board.turn == chess.WHITE else "noirs"
    etat = "  -- ECHEC !" if board.is_check() else ""
    print("\nCoup n%d, trait aux %s%s" % (board.fullmove_number, trait, etat))


def parse_input(board, raw: str):
    """Transforme une saisie en coup legal, en sentinelle, ou en None."""
    text = raw.strip()
    if not text:
        return None

    command = text.lower()
    if command in ("q", "quit", "exit"):
        return QUIT
    if command in ("h", "help", "?"):
        print(HELP)
        return None
    if command == "undo":
        return UNDO
    if command == "fen":
        print(board.fen())
        return None
    if command == "board":
        return None  # le plateau est reaffiche par la boucle appelante
    if command == "moves":
        legal = sorted(board.san(m) for m in board.legal_moves)
        print("%d coups legaux : %s" % (len(legal), " ".join(legal)))
        return None

    # Le roque est souvent tape avec des zeros : O-O est la notation officielle.
    san = text.replace("0", "O") if text.replace("0", "O").startswith("O-O") else text
    try:
        return board.parse_san(san)
    except ValueError:
        pass
    try:
        move = chess.Move.from_uci(command)
    except ValueError:
        move = None
    if move is not None and move in board.legal_moves:
        return move

    print("Saisie invalide ou coup illegal : %r  (tape 'moves' ou 'help')" % text)
    return None


def ask_human(board, perspective, last_move):
    while True:
        try:
            raw = input("Ton coup > ")
        except (EOFError, KeyboardInterrupt):
            print()
            return QUIT
        result = parse_input(board, raw)
        if raw.strip().lower() == "board":
            show(board, perspective, last_move)
            continue
        if result is not None:
            return result


def finish(board, players, pgn_path, log) -> None:
    outcome = board.outcome(claim_draw=True)
    raison = "partie interrompue"
    print()
    if outcome is None:
        print("Partie interrompue.")
    else:
        raisons = {
            chess.Termination.CHECKMATE: "echec et mat",
            chess.Termination.STALEMATE: "pat",
            chess.Termination.INSUFFICIENT_MATERIAL: "materiel insuffisant",
            chess.Termination.SEVENTYFIVE_MOVES: "regle des 75 coups",
            chess.Termination.FIVEFOLD_REPETITION: "quintuple repetition",
            chess.Termination.FIFTY_MOVES: "regle des 50 coups",
            chess.Termination.THREEFOLD_REPETITION: "triple repetition",
        }
        raison = raisons.get(outcome.termination, str(outcome.termination))
        if outcome.winner is None:
            print("Partie nulle (%s) -- %s" % (raison, outcome.result()))
        else:
            gagnant = "Les blancs" if outcome.winner == chess.WHITE else "Les noirs"
            print("%s gagnent par %s -- %s" % (gagnant, raison, outcome.result()))

    log.finish(outcome.result() if outcome else "*", raison)

    game = chess.pgn.Game.from_board(board)
    game.headers["Event"] = "Chess_IA_Project"
    game.headers["White"] = players[chess.WHITE]
    game.headers["Black"] = players[chess.BLACK]

    print("\nPartie :")
    print(game.mainline_moves() or "(aucun coup joue)")

    lines = log.summary_lines()
    if lines:
        print("\nChronometrage :")
        for line in lines:
            print("  " + line)
    if log.path:
        print("Journal : %s" % log.path)
    log.close()

    if pgn_path:
        with open(pgn_path, "a", encoding="utf-8") as handle:
            print(game, file=handle, end="\n\n")
        print("PGN ajoute a %s" % pgn_path)


def build_player(spec: str, seed: Optional[int]):
    """Renvoie None pour un humain, une instance de moteur sinon."""
    return None if spec == "human" else ENGINES[spec](seed=seed)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Partie d'echecs en terminal.")
    choices = ["human"] + sorted(ENGINES)
    parser.add_argument("--white", default="human", choices=choices, help="qui joue les blancs")
    parser.add_argument("--black", default="random", choices=choices, help="qui joue les noirs")
    parser.add_argument("--fen", default=None, help="position de depart (FEN)")
    parser.add_argument("--seed", type=int, default=None, help="graine aleatoire des moteurs")
    parser.add_argument("--delay", type=float, default=0.5, help="pause avant le coup du moteur")
    parser.add_argument("--pgn", default=None, help="fichier ou ajouter la partie a la fin")
    parser.add_argument("--no-log", action="store_true", help="ne pas ecrire de journal CSV")
    parser.add_argument("--list-engines", action="store_true", help="lister les moteurs et quitter")
    args = parser.parse_args(argv)

    if args.list_engines:
        print("Moteurs disponibles :")
        for key, cls in ENGINES.items():
            print("  %-10s %s" % (key, cls.name))
        return 0

    board = chess.Board(args.fen) if args.fen else chess.Board()
    players = {
        chess.WHITE: build_player(args.white, args.seed),
        chess.BLACK: build_player(args.black, args.seed),
    }
    names = {color: (player.name if player else "Humain") for color, player in players.items()}
    perspective = chess.BLACK if (players[chess.WHITE] and not players[chess.BLACK]) else chess.WHITE
    log = GameLog(names[chess.WHITE], names[chess.BLACK], enabled=not args.no_log)

    print("Chess_IA_Project - partie en terminal")
    print("Blancs : %s   |   Noirs : %s" % (names[chess.WHITE], names[chess.BLACK]))
    print(HELP)

    last_move = None
    turn_started = time.perf_counter()
    while not board.is_game_over(claim_draw=True):
        show(board, perspective, last_move)
        player = players[board.turn]
        info = None

        if player is None:
            answer = ask_human(board, perspective, last_move)
            if answer is QUIT:
                break
            if answer is UNDO:
                if len(board.move_stack) >= 2:
                    board.pop()
                    board.pop()
                elif board.move_stack:
                    board.pop()
                else:
                    print("Rien a annuler.")
                last_move = board.peek() if board.move_stack else None
                turn_started = time.perf_counter()
                continue
            move = answer
            seconds = time.perf_counter() - turn_started
        else:
            if args.delay:
                time.sleep(args.delay)
            collected = {}
            started = time.perf_counter()
            move = player.choose_move(board, report=lambda data: collected.update(info=data))
            seconds = time.perf_counter() - started
            info = collected.get("info")
            detail = format_duration(seconds)
            if info is not None and info.nodes:
                detail += ", %d positions" % info.nodes
            print("%s joue %s  (%s)" % (player.name, board.san(move), detail))

        mover = board.turn
        record = MoveRecord(
            ply=len(board.move_stack) + 1,
            fullmove=board.fullmove_number,
            color="blancs" if mover == chess.WHITE else "noirs",
            player=names[mover],
            san=board.san(move),
            uci=move.uci(),
            seconds=seconds,
            nodes=info.nodes if info else 0,
            depth=info.depth if info else 0,
            score=info.score if info else None,
        )
        log.record(record)
        last_move = move
        board.push(move)
        turn_started = time.perf_counter()

    show(board, perspective, last_move)
    finish(board, names, args.pgn, log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
