"""Un match entre deux moteurs UCI, avec de vraies pendules.

    python tools/match_uci.py ttpendule2 ttpendule -n 30 --cadence 60+1
    python tools/match_uci.py ttpendule2 ttpendule2 --ponder-a -n 30

Nos tournois (tools/tournoi.py) donnent a chaque moteur un budget par coup.
Ici, chaque moteur tourne dans son propre programme, parle UCI, et recoit une
vraie pendule : c'est la seule facon de mesurer ce qui depend du temps reel --
la gestion de la pendule, ou la reflexion sur le temps adverse (`--ponder-a`,
`--ponder-b`), qui travaille pendant que l'autre programme reflechit.

Chaque ouverture de la liste est jouee deux fois, couleurs inversees. Les
resultats vont dans un fichier `match_*.csv` (hors de la page Stats, qui ne
lit que les tournois a budget fixe).
"""

import argparse
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess
import chess.engine

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Des debuts varies (quelques demi-coups), pour ne pas rejouer dix fois la
#: meme partie : chacun est joue avec les deux couleurs.
OUVERTURES = [
    "e2e4 e7e5 g1f3 b8c6", "e2e4 c7c5 g1f3 d7d6", "d2d4 d7d5 c2c4 e7e6",
    "d2d4 g8f6 c2c4 g7g6", "e2e4 e7e6 d2d4 d7d5", "c2c4 e7e5 b1c3 g8f6",
    "e2e4 c7c6 d2d4 d7d5", "g1f3 d7d5 g2g3 g8f6", "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4",
    "e2e4 d7d5 e4d5 d8d5", "e2e4 e7e5 f1c4 g8f6", "d2d4 d7d5 c1f4 g8f6",
    "e2e4 g7g6 d2d4 f8g7", "c2c4 c7c5 b1c3 b8c6", "e2e4 e7e5 g1f3 g8f6",
]


def lancer(cle: str, graine: int, dossier: str) -> chess.engine.SimpleEngine:
    # les predictions de ces parties ne se melangent pas a celles de Lichess
    env = dict(os.environ, CHESS_IA_PREDICTIONS=os.path.join(dossier, "predictions_matchs.csv"))
    moteur = chess.engine.SimpleEngine.popen_uci([sys.executable, os.path.join(RACINE, "uci.py")],
                                                 env=env)
    moteur.configure({"Moteur": cle, "Graine": graine})
    return moteur


def partie(cles, ponders, ouverture, base, increment, graine, dossier, max_coups=300):
    """Une partie ; cles/ponders indexes par couleur (True = blancs)."""
    moteurs = {couleur: lancer(cles[couleur], graine + int(couleur), dossier) for couleur in (True, False)}
    pendules = {True: float(base), False: float(base)}
    predictions = {True: None, False: None}
    board = chess.Board()
    for uci in ouverture.split():
        board.push_uci(uci)
    raison = None
    try:
        while not board.is_game_over(claim_draw=True) and len(board.move_stack) < max_coups:
            camp = board.turn
            limite = chess.engine.Limit(white_clock=pendules[True], black_clock=pendules[False],
                                        white_inc=increment, black_inc=increment)
            debut = time.perf_counter()
            jeu = moteurs[camp].play(board, limite, ponder=ponders[camp], info=chess.engine.INFO_ALL)
            pendules[camp] -= time.perf_counter() - debut
            if pendules[camp] < 0:
                raison = "temps"
                resultat = "0-1" if camp else "1-0"
                break
            pendules[camp] += increment
            if jeu.info.get("string", "").startswith("prediction"):
                predictions[camp] = jeu.info["string"].split()[1]
            board.push(jeu.move)
        else:
            issue = board.outcome(claim_draw=True)
            resultat = issue.result() if issue else "1/2-1/2"
            raison = issue.termination.name.lower() if issue else "limite de coups"
    finally:
        for moteur in moteurs.values():
            moteur.quit()
    return resultat, raison, len(board.move_stack), pendules, predictions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Match UCI avec vraies pendules.")
    parser.add_argument("a")
    parser.add_argument("b")
    parser.add_argument("-n", "--parties", type=int, default=30)
    parser.add_argument("--cadence", default="60+1", help="base+increment en secondes (defaut 60+1)")
    parser.add_argument("--ponder-a", action="store_true", help="A reflechit sur le temps adverse")
    parser.add_argument("--ponder-b", action="store_true", help="B reflechit sur le temps adverse")
    parser.add_argument("--dossier", default=os.path.join(RACINE, "logs", "matchs"))
    args = parser.parse_args(argv)
    base, increment = (float(x) for x in args.cadence.split("+"))
    nom_a = args.a + ("+ponder" if args.ponder_a else "")
    nom_b = args.b + ("+ponder" if args.ponder_b else "")

    os.makedirs(args.dossier, exist_ok=True)
    chemin = os.path.join(args.dossier, "match_%s_%s_vs_%s.csv" % (
        datetime.now().strftime("%Y-%m-%d_%Hh%M"), nom_a.replace("+", "-"), nom_b.replace("+", "-")))
    with open(chemin, "x", encoding="utf-8") as fichier:
        fichier.write("partie;blancs;noirs;resultat;score_a;raison;demi_coups;"
                      "pendule_blancs;pendule_noirs;predictions_a\n")

    print("Match %s contre %s, %d parties en %s\n" % (nom_a, nom_b, args.parties, args.cadence))
    total = 0.0
    for numero in range(args.parties):
        a_blancs = numero % 2 == 0
        ouverture = OUVERTURES[(numero // 2) % len(OUVERTURES)]
        cles = {True: args.a if a_blancs else args.b, False: args.b if a_blancs else args.a}
        ponders = {True: args.ponder_a if a_blancs else args.ponder_b,
                   False: args.ponder_b if a_blancs else args.ponder_a}
        resultat, raison, demi, pendules, predictions = partie(
            cles, ponders, ouverture, base, increment, graine=1000 + numero, dossier=args.dossier)
        score = {"1-0": 1.0, "0-1": 0.0}.get(resultat, 0.5)
        score_a = score if a_blancs else 1 - score
        total += score_a
        pred_a = predictions[a_blancs] or ""
        with open(chemin, "a", encoding="utf-8") as fichier:
            fichier.write("%d;%s;%s;%s;%.1f;%s;%d;%.1f;%.1f;%s\n" % (
                numero + 1, nom_a if a_blancs else nom_b, nom_b if a_blancs else nom_a,
                resultat, score_a, raison, demi, pendules[True], pendules[False], pred_a))
        print("  %2d  %-22s %-22s %-7s %-22s  A : %.1f / %d" % (
            numero + 1, nom_a if a_blancs else nom_b, nom_b if a_blancs else nom_a,
            resultat, raison, total, numero + 1), flush=True)
    print("\n%s : %.1f / %d (%.0f %%)" % (nom_a, total, args.parties, 100 * total / args.parties))
    print("resultats : %s" % chemin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
