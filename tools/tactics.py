"""Banc de tactiques : qu'est-ce que chaque version sait trouver ?

    python tools/tactics.py                 # tous les moteurs
    python tools/tactics.py minimax3 ab4    # seulement ceux-la
    python tools/tactics.py --parties       # 16 positions tirees de nos parties (etape 7)

Huit positions ou il existe un coup tactique net. Aucun moteur du projet ne
connait le mot « fourchette » ni le mot « enfilade » : s'il trouve, c'est par le
calcul, et donc uniquement si le gain tient dans son horizon. La colonne
`prof` donne le nombre de demi-coups necessaires pour voir la solution -- c'est
elle qui explique les cases vides.

Chaque position a ete verifiee avec python-chess : les coups acceptes sont ceux
qui gagnent vraiment.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES, disponibles

POSITIONS = [
    {
        "nom": "prendre la dame gratuite",
        "fen": "rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1",
        "attendus": {"exd4"},
        "profondeur": 1,
    },
    {
        "nom": "mat en un",
        "fen": "rnbqkbnr/pppp1ppp/8/4p3/5PP1/8/PPPPP2P/RNBQKBNR b KQkq - 0 2",
        "attendus": {"Qh4#"},
        "profondeur": 1,
    },
    {
        "nom": "mater plutot que prendre",
        "fen": "6k1/5ppp/8/q7/8/8/4R3/R5K1 w - - 0 1",
        "attendus": {"Re8#"},
        "profondeur": 1,
    },
    {
        "nom": "refuser le pion empoisonne",
        "fen": "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1",
        "eviter": {"Qxc2", "Qxb2"},
        "profondeur": 2,
    },
    {
        "nom": "parer le mat du couloir",
        "fen": "4r1k1/p4ppp/8/8/8/8/5PPP/R5K1 w - - 0 1",
        "attendus": {"Kh1", "Kf1", "Rf1", "Rd1", "Rc1", "Rb1", "h3", "g3", "f3", "h4", "g4", "f4"},
        "profondeur": 2,
    },
    {
        "nom": "fourchette de cavalier",
        "fen": "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1",
        "attendus": {"Nc7+"},
        "profondeur": 3,
    },
    {
        "nom": "enfilade au fou",
        "fen": "7q/6k1/8/8/8/8/8/1KB5 w - - 0 1",
        "attendus": {"Bb2+"},
        "profondeur": 3,
    },
    {
        # 1.Kb6 Kb8 2.Qc7# : la solution est un coup de roi tranquille, unique
        # parmi les 33 coups legaux. Aucune prise, aucun echec : impossible a
        # deviner sans regarder trois demi-coups plus loin.
        "nom": "mat en deux",
        "fen": "k7/8/8/1K6/8/2Q5/8/8 w - - 0 1",
        "attendus": {"Kb6"},
        "profondeur": 3,
    },
]


#: Etape 7 : le premier banc sature des la profondeur 3, et ses positions ont
#: ete construites a la main. Celui-ci est tire de
#: vraies parties entre nos moteurs (Alphabeta et Positionnel P3, ouvertures
#: tirees au hasard). Stockfish a analyse chaque position, et on a garde celles
#: ou il existe un coup qui :
#:
#: - donne au moins +2,5 pions (profondeur 22) ;
#: - vaut au moins 2 pions de plus que le deuxieme meilleur coup : la solution
#:   est unique ;
#: - sans lequel la position n'est pas deja gagnee (deuxieme coup sous +3).
#:
#: 52 positions ont passe ces filtres ; les 16 ci-dessous ont ete tirees au
#: sort parmi elles (graine 7), sans regarder ce que nos moteurs y jouent : un
#: banc construit a partir des erreurs d'un moteur serait biaise contre lui.
#: `gain` = ce que la solution rapporte de plus que le deuxieme coup, en pions.
POSITIONS_DURES = [
    {"nom": "coup 9, aux blancs", "attendus": {"exd4"}, "gain": 2.7,
     "fen": "rnb2b1r/pp1pkpp1/4p3/q5Pp/3p2n1/2N1P3/PPP1QPBP/R1B2KNR w - - 0 9"},
    {"nom": "coup 24, aux blancs", "attendus": {"d5"}, "gain": 2.5,
     "fen": "1r2kb2/pppqpr2/2npbn1p/1Q3p1p/1PPP1P2/N3P3/P2B1NPR/R2K1B2 w - - 1 24"},
    {"nom": "coup 20, aux noirs", "attendus": {"Qxc7"}, "gain": 10.3,
     "fen": "1rbqk1r1/1pBpn3/p1n2p2/2P5/4P3/1QP5/P5PP/RN2KB1R b KQ - 0 20"},
    {"nom": "coup 21, aux noirs", "attendus": {"axb6"}, "gain": 3.4,
     "fen": "rnb1kb1r/ppq1n1pp/1N2pp2/3p4/3P2PP/2N1BP1R/P1P1K3/1R1Q1B2 b kq - 1 21"},
    {"nom": "coup 29, aux blancs", "attendus": {"Qxd7+"}, "gain": 5.8,
     "fen": "2r1kb2/1ppqpr2/p3bn1p/2Pp1p1p/QP1n1P2/4P2R/P4NP1/RNBK1B2 w - - 0 29"},
    {"nom": "coup 20, aux blancs", "attendus": {"bxc3"}, "gain": 6.1,
     "fen": "r4rk1/ppp4p/3pb1p1/P1nn1p2/2B5/Nqb1PP1N/1P1Q2PP/R1B1K2R w KQ - 0 20"},
    {"nom": "coup 13, aux blancs", "attendus": {"Nxh8"}, "gain": 3.1,
     "fen": "rnb1kbnr/p3pNpp/2p5/8/p2PP2P/2N2P2/PP1P2P1/R1B1K2R w KQkq - 0 13"},
    {"nom": "coup 11, aux blancs", "attendus": {"Rxh2"}, "gain": 4.7,
     "fen": "rn1qkbQ1/pbppp3/5p1r/1p4p1/3P4/2P1P3/PP3PPp/RN2KBNR w KQq - 0 11"},
    {"nom": "coup 39, aux noirs", "attendus": {"Rxe5+"}, "gain": 11.2,
     "fen": "2k5/8/1p4p1/p1r1P3/2PQ2b1/1PN3P1/P2P4/1R2K1Nq b - - 0 39"},
    {"nom": "coup 22, aux noirs", "attendus": {"Bxd2+"}, "gain": 5.0,
     "fen": "r3k2r/ppp5/7p/P3pbp1/Nb2qP2/1P6/2PBQ2N/R3K1R1 b Qkq - 4 22"},
    {"nom": "coup 10, aux noirs", "attendus": {"Be7"}, "gain": 2.3,
     "fen": "rnbqk1nr/p2p1pp1/1p6/4p1B1/1b6/R1PP1N2/4P2P/1N1QKB1R b Kkq - 0 10"},
    {"nom": "coup 12, aux blancs", "attendus": {"Bxd3"}, "gain": 11.1,
     "fen": "r1b1kb1r/ppp2pp1/3pp2p/1P1P4/3P1P2/BP1q2P1/P6P/RN2KBNR w KQkq - 0 12"},
    {"nom": "coup 8, aux noirs", "attendus": {"Bg7"}, "gain": 3.6,
     "fen": "rn1q1bnr/ppp1pk2/3pb1pp/5p2/Q1P2P1P/1P1P4/P3P1P1/RNB1KBNR b KQ - 1 8"},
    {"nom": "coup 21, aux noirs", "attendus": {"Bh3"}, "gain": 4.2,
     "fen": "3rr1k1/p4pbp/1p2bnp1/1P6/8/P4PP1/1B1P3P/RN1B2KR b - - 2 21"},
    {"nom": "coup 29, aux noirs", "attendus": {"Qxa1"}, "gain": 3.4,
     "fen": "1rb1k3/1p1pn3/2n5/2P5/Q3P3/2P5/Pq3RK1/RN6 b - - 2 29"},
    {"nom": "coup 48, aux blancs", "attendus": {"Rxc3"}, "gain": 11.2,
     "fen": "8/p6p/1p2kp1P/8/P7/2rR4/4pK2/8 w - - 1 48"},
]


def reussi(position, san: str) -> bool:
    if "eviter" in position:
        return san not in position["eviter"]
    return san in position["attendus"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ce que chaque moteur trouve comme tactiques.")
    parser.add_argument("engines", nargs="*", metavar="MOTEUR",
                        help="moteurs a tester parmi %s (tous par defaut)" % ", ".join(ENGINES))
    parser.add_argument("--seed", type=int, default=1, help="graine des moteurs")
    parser.add_argument("--parties", action="store_true",
                        help="16 positions tirees de nos parties, verifiees par Stockfish (etape 7)")
    args = parser.parse_args(argv)
    cles = args.engines or disponibles()
    inconnus = [c for c in cles if c not in ENGINES]
    if inconnus:
        parser.error("moteur inconnu : %s" % ", ".join(inconnus))
    positions = POSITIONS_DURES if args.parties else POSITIONS
    colonne = "gain" if args.parties else "prof"

    print("Banc de tactiques%s : %d positions\n" % (" tirees de nos parties" if args.parties else "", len(positions)))
    entete = "  %-26s %4s  " % ("position", colonne)
    entete += " ".join("%-9s" % cle for cle in cles)
    print(entete)
    print("  " + "-" * (len(entete) - 2))

    scores = {cle: 0 for cle in cles}
    for position in positions:
        if args.parties:
            ligne = "  %-26s %4.1f  " % (position["nom"], position["gain"])
        else:
            ligne = "  %-26s %4d  " % (position["nom"], position["profondeur"])
        for cle in cles:
            board = chess.Board(position["fen"])
            san = board.san(ENGINES[cle](seed=args.seed).choose_move(board.copy()))
            ok = reussi(position, san)
            scores[cle] += ok
            ligne += "%-9s " % ("OK" if ok else san[:9])
        print(ligne)

    print("  " + "-" * (len(entete) - 2))
    total = "  %-26s %4s  " % ("TROUVEES", "")
    total += " ".join("%-9s" % ("%d/%d" % (scores[cle], len(positions))) for cle in cles)
    print(total)
    print("\n  Quand un moteur echoue, la case affiche le coup qu'il a joue a la place.")
    if args.parties:
        print("  `gain` : ce que la solution rapporte de plus que le deuxieme coup, en pions (Stockfish).")
        print("  Positions tirees au sort dans nos parties, solution unique verifiee par Stockfish.")
    else:
        print("  Aucun moteur ne connait les motifs : tout vient de la profondeur de recherche.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
