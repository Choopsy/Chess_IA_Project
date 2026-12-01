"""L'effet d'horizon, mesure : ou s'arrete la variante principale ?

    python tools/horizon.py                  # pos3, qs3 sans echecs, qs3
    python tools/horizon.py pos3 pos4 qs3    # au choix

Pour chaque position, on demande un coup au moteur et on regarde la derniere
position de sa variante principale -- celle qu'il a effectivement evaluee.
Puis on la laisse « se calmer » : on joue toutes les prises jusqu'au bout et
on compare. Si l'evaluation change beaucoup, le moteur a note une position au
milieu d'un echange : il a cru gagner (ou perdre) du materiel qu'il allait
rendre au coup suivant.

Colonnes :

- `fin` : le dernier coup de la variante (`x` = une prise) ;
- `ecart` : ce que change la resolution de l'echange, en centipions ;
- `positions` / `dont qs` : le travail total, et la part due a la quiescence.

C'est la mesure de l'etape 7 : avant, presque toutes les variantes s'arretent
sur une prise ; apres, aucune ne devrait.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES
from engine.alphabeta_engine import INFINI
from engine.quiescence_engine import QuiescenceEngine

POSITIONS = [
    ("depart", chess.STARTING_FEN),
    ("italienne", "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
    ("pion empoisonne", "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"),
    # 1.e4 c5 2.Nf3 Nc6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 e5
    ("sicilienne", "r1bqkb1r/pp1p1ppp/2n2n2/4p3/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6"),
    # gambit dame refuse : les noirs viennent de prendre en c4, tout est en prise
    ("milieu tendu", "r1bq1rk1/pp1nbppp/2p1pn2/6B1/2pP4/2NBPN2/PP3PPP/2RQK2R w K - 0 9"),
    ("finale", "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"),
]

#: Variantes de mesure qui ne sont pas des moteurs du registre.
VARIANTES = {
    "qs3-prises": ("qs3 prises seules", lambda: QuiescenceEngine(seed=1, depth=3, echecs=0)),
}

#: Au-dela de cet ecart, on considere que la variante s'arrete en plein echange.
SEUIL = 50


def resolu(board: chess.Board) -> int:
    """Score de la position apres resolution des prises, pour le camp au trait."""
    juge = QuiescenceEngine(seed=0, echecs=0)
    score, _ = juge._quiescence(board, -INFINI, INFINI, 0, 0)
    return score


def statique(board: chess.Board) -> int:
    return QuiescenceEngine(seed=0)._statique(board)


def fabrique(cle):
    if cle in VARIANTES:
        return VARIANTES[cle]
    return cle, lambda: ENGINES[cle](seed=1)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ou s'arrete la variante principale ?")
    parser.add_argument("engines", nargs="*", metavar="MOTEUR",
                        help="moteurs parmi %s, ou %s" % (", ".join(ENGINES), ", ".join(VARIANTES)))
    args = parser.parse_args(argv)
    cles = args.engines or ["pos3", "qs3-prises", "qs3"]
    inconnus = [c for c in cles if c not in ENGINES and c not in VARIANTES]
    if inconnus:
        parser.error("moteur inconnu : %s" % ", ".join(inconnus))

    print("Effet d'horizon : la derniere position evaluee est-elle calme ?\n")
    print("  %-16s %-18s %-8s %-30s %7s %10s %8s %7s" % (
        "position", "moteur", "coup", "variante", "ecart", "positions", "dont qs", "temps"))
    print("  " + "-" * 112)

    bilan = {}
    for titre, fen in POSITIONS:
        for cle in cles:
            nom, construire = fabrique(cle)
            moteur = construire()
            board = chess.Board(fen)
            debut = time.perf_counter()
            coup = moteur.choose_move(board.copy())
            duree = time.perf_counter() - debut

            fin = board.copy()
            sans = []
            for c in moteur._best_line:
                sans.append(fin.san(c))
                fin.push(c)
            ecart = 0 if fin.is_game_over() else resolu(fin) - statique(fin)
            # l'ecart est du point de vue du camp au trait en fin de variante ;
            # on le ramene au camp qui a joue le coup, pour qu'un signe moins
            # veuille toujours dire « il s'est cru mieux qu'il n'est ».
            if fin.turn != board.turn:
                ecart = -ecart
            qnodes = getattr(moteur, "qnodes", 0)

            b = bilan.setdefault(nom, [0, 0, 0, 0.0, 0])
            b[0] += abs(ecart) >= SEUIL
            b[1] += moteur.nodes
            b[2] += qnodes
            b[3] += duree
            b[4] += 1

            variante = " ".join(sans)
            if len(variante) > 30:
                variante = "…" + variante[-29:]
            print("  %-16s %-18s %-8s %-30s %+7d %10d %7d%% %6.2fs" % (
                titre, nom, board.san(coup), variante, ecart, moteur.nodes,
                round(100 * qnodes / max(1, moteur.nodes)), duree))
        print()

    print("  " + "-" * 112)
    print("  %-18s %22s %12s %10s" % ("moteur", "en plein echange", "positions", "temps"))
    for nom, (horizon, noeuds, qn, duree, n) in bilan.items():
        print("  %-18s %18d/%d %12d %9.2fs" % (nom, horizon, n, noeuds, duree))
    print("\n  « en plein echange » : resoudre les prises change le score d'au moins %d cp." % SEUIL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
