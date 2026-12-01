"""Fait s'affronter deux moteurs et donne le score.

    python tools/arena.py greedy random --games 100
    python tools/arena.py ab4 minimax3 -n 100        # plusieurs heures : voir le suivi

Les couleurs sont alternees a chaque partie pour que l'avantage des blancs ne
fausse rien, et chaque partie a sa propre graine : le tournoi est reproductible
a l'identique d'une execution a l'autre.

Le detail est ecrit **au fil de l'eau** dans `logs/` : le fichier existe des la
premiere partie et se remplit ligne par ligne. On peut donc suivre un tournoi
en direct, et une interruption au clavier (Ctrl+C) ne fait rien perdre -- le
resume s'affiche sur les parties deja jouees.
"""

import argparse
import csv
import math
import os
import shutil
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES
from gamelog import format_duration

RAISONS = {
    chess.Termination.CHECKMATE: "mat",
    chess.Termination.STALEMATE: "pat",
    chess.Termination.INSUFFICIENT_MATERIAL: "materiel insuffisant",
    chess.Termination.SEVENTYFIVE_MOVES: "75 coups",
    chess.Termination.FIVEFOLD_REPETITION: "5 repetitions",
    chess.Termination.FIFTY_MOVES: "50 coups",
    chess.Termination.THREEFOLD_REPETITION: "3 repetitions",
}

COLONNES = ["partie", "blancs", "noirs", "resultat", "challenger", "issue", "raison",
            "coups", "secondes"]


def play_game(engines, max_moves):
    """Joue une partie complete et renvoie (resultat, raison, temps, demi-coups)."""
    board = chess.Board()
    seconds = {chess.WHITE: 0.0, chess.BLACK: 0.0}
    plies = {chess.WHITE: 0, chess.BLACK: 0}

    while not board.is_game_over(claim_draw=True):
        if board.fullmove_number > max_moves:
            return "1/2-1/2", "limite de %d coups" % max_moves, seconds, plies
        side = board.turn
        started = time.perf_counter()
        move = engines[side].choose_move(board)
        seconds[side] += time.perf_counter() - started
        plies[side] += 1
        board.push(move)

    outcome = board.outcome(claim_draw=True)
    return outcome.result(), RAISONS.get(outcome.termination, "?"), seconds, plies


def victoires(count: int) -> str:
    return "%3d victoire%s" % (count, "s" if count > 1 else " ")


def elo_gap(score: float) -> str:
    if score <= 0 or score >= 1:
        return "hors echelle (aucune contre-performance)"
    return "%+.0f Elo" % (-400 * math.log10(1 / score - 1))


def barre(fraction: float, largeur: int = 26) -> str:
    """Barre de progression en ASCII : lisible dans n'importe quel terminal."""
    plein = max(0, min(largeur, int(round(fraction * largeur))))
    return "[" + "#" * plein + "." * (largeur - plein) + "]"


def ligne_suivi(noms, tally, jouees, total, restant) -> str:
    """Le suivi d'un tournoi, en une ligne : qui joue, ou en est le score,
    combien de parties, combien de temps encore.

    La barre s'adapte a la largeur de la fenetre : sur un terminal etroit elle
    retrecit, et disparait plutot que de faire passer la ligne a la suivante --
    une ligne qui deborde ne peut plus etre reecrite proprement."""
    score = "  %s  %d - %d  %s" % (noms[0], tally["win"], tally["loss"], noms[1])
    if tally["draw"]:
        score += "  (%d nulle%s)" % (tally["draw"], "s" if tally["draw"] > 1 else "")
    fin = "   %d/%d   ~%s restant" % (jouees, total, format_duration(restant))
    place = shutil.get_terminal_size((100, 24)).columns - len(score) - len(fin) - 4
    if place >= 12:
        return score + "  " + barre(jouees / total, min(26, place)) + fin
    return score + fin


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tournoi entre deux moteurs.")
    parser.add_argument("challenger", choices=sorted(ENGINES), help="le moteur teste")
    parser.add_argument("opponent", choices=sorted(ENGINES), help="son adversaire")
    parser.add_argument("-n", "--games", type=int, default=20, help="nombre de parties")
    parser.add_argument("--seed", type=int, default=1, help="graine de base du tournoi")
    parser.add_argument("--max-moves", type=int, default=200, help="limite avant partie nulle")
    parser.add_argument("--no-csv", action="store_true", help="ne pas ecrire le detail dans logs/")
    # Le detail est desormais ecrit par defaut ; on accepte encore --csv en
    # silence pour ne pas casser les commandes deja tapees.
    parser.add_argument("--csv", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    challenger_cls, opponent_cls = ENGINES[args.challenger], ENGINES[args.opponent]
    names = (challenger_cls.name, opponent_cls.name)
    width = max(len(name) for name in names)

    print("Tournoi : %s contre %s" % names)
    print("%d parties, couleurs alternees, limite %d coups" % (args.games, args.max_moves))

    # Le fichier est ouvert des maintenant et vide apres chaque partie : on peut
    # le suivre en direct, et une interruption ne fait rien perdre.
    handle = writer = chemin = None
    if not args.no_csv:
        os.makedirs("logs", exist_ok=True)
        # Jamais d'ecrasement : deux tournois lances dans la meme minute avaient
        # le meme nom, et le second effacait le premier.
        from tournoi import ouvrir_nouveau_tournoi
        nom, handle = ouvrir_nouveau_tournoi("logs", args.challenger, args.opponent)
        chemin = os.path.join("logs", nom)
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(COLONNES)
        handle.flush()
        print("detail ecrit au fil de l'eau : %s" % chemin)
    print()

    interactif = sys.stdout.isatty()
    tally = {"win": 0, "loss": 0, "draw": 0}
    seconds = {names[0]: 0.0, names[1]: 0.0}
    plies = {names[0]: 0, names[1]: 0}
    started = time.perf_counter()
    jouees = 0

    try:
        for index in range(args.games):
            debut = time.perf_counter()
            challenger_white = index % 2 == 0
            challenger = challenger_cls(seed=1000 * args.seed + index)
            opponent = opponent_cls(seed=2000 * args.seed + index)
            engines = ({chess.WHITE: challenger, chess.BLACK: opponent} if challenger_white
                       else {chess.WHITE: opponent, chess.BLACK: challenger})

            result, reason, game_seconds, game_plies = play_game(engines, args.max_moves)
            jouees = index + 1

            colour = chess.WHITE if challenger_white else chess.BLACK
            seconds[names[0]] += game_seconds[colour]
            seconds[names[1]] += game_seconds[not colour]
            plies[names[0]] += game_plies[colour]
            plies[names[1]] += game_plies[not colour]

            if result == "1/2-1/2":
                tally["draw"] += 1
                issue = "nulle"
            elif (result == "1-0") == challenger_white:
                tally["win"] += 1
                issue = "gagnee"
            else:
                tally["loss"] += 1
                issue = "perdue"

            if writer is not None:
                writer.writerow([
                    jouees,
                    names[0] if challenger_white else names[1],
                    names[1] if challenger_white else names[0],
                    result, names[0], issue, reason,
                    game_plies[chess.WHITE] + game_plies[chess.BLACK],
                    "%.2f" % (time.perf_counter() - debut),
                ])
                handle.flush()

            ecoule = time.perf_counter() - started
            restant = (ecoule / jouees) * (args.games - jouees)
            ligne = ligne_suivi(names, tally, jouees, args.games, restant)
            if interactif:
                print("\r" + ligne + "      ", end="", flush=True)
            elif jouees % 10 == 0 or jouees == args.games:
                print(ligne, flush=True)
    except KeyboardInterrupt:
        print("\n\n  Interrompu apres %d partie%s." % (jouees, "s" if jouees > 1 else ""))
    finally:
        if interactif:
            print()
        if handle is not None:
            handle.close()

    if not jouees:
        print("Aucune partie jouee.")
        return 1

    total = time.perf_counter() - started
    score = (tally["win"] + 0.5 * tally["draw"]) / jouees

    print("\nResultat sur %d partie%s" % (jouees, "s" if jouees > 1 else ""))
    print("  %-*s  %s" % (width, names[0], victoires(tally["win"])))
    print("  %-*s  %s" % (width, names[1], victoires(tally["loss"])))
    print("  %-*s  %3d" % (width, "nulles", tally["draw"]))
    print("\n  score de %s : %.1f %%   (ecart estime : %s)" % (names[0], 100 * score, elo_gap(score)))
    print("\n  temps par coup : %s %s  |  %s %s" % (
        names[0], format_duration(seconds[names[0]] / max(1, plies[names[0]])),
        names[1], format_duration(seconds[names[1]] / max(1, plies[names[1]]))))
    print("  duree du tournoi : %s pour %d coups joues" % (
        format_duration(total), plies[names[0]] + plies[names[1]]))
    if chemin:
        print("  detail : %s" % chemin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
