"""Etape 8 : ce que rapporte la memoire, mesure piece par piece.

    python tools/transposition.py                 # tout (plusieurs minutes)
    python tools/transposition.py zobrist         # seulement les empreintes
    python tools/transposition.py table budgets   # seulement la recherche
    python tools/transposition.py table --p5      # ... jusqu'a la profondeur 5 (plusieurs minutes)
    python tools/transposition.py budgets --lourds  # avec les budgets 50k et 3 s
    python tools/transposition.py partie          # la meme partie, coup par coup (2 a 3 minutes)
    python tools/transposition.py partie --coups=20

Trois tableaux :

1. **zobrist** -- l'empreinte maison (engine/zobrist.py) comparee a la
   reference Polyglot sur des milliers de coups, et ce que coute chaque facon
   d'obtenir une empreinte ;
2. **table** -- le nombre de positions examinees pour terminer les profondeurs
   1 a 4 (ou 5), en ajoutant les morceaux un a un : rien (l'etape 7), la table,
   les killer moves, l'historique. Le score trouve est le meme a chaque fois :
   on ne change pas ce que le moteur pense, seulement ce qu'il lui en coute ;
3. **budgets** -- a budget egal, la profondeur atteinte par l'etape 7 et par
   l'etape 8, sur un coup isole ;
4. **partie** -- la meme chose en situation reelle : une partie de
   `Transposition v6 · 10k` contre lui-meme, puis chaque position de cette
   partie redonnee a `Iteratif v5 · 10k`. En partie, la table garde ce
   qu'elle a appris aux coups precedents.
"""

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chess
import chess.polyglot

from engine import ENGINES
from engine.transposition_engine import TranspositionEngine
from engine.zobrist import empreinte, jouer
from horizon import POSITIONS  # noqa: E402  (les memes six positions)

VARIANTES = [
    ("etape 7 (rien)", dict(table=False, killers=False, historique=False)),
    ("+ table", dict(table=True, killers=False, historique=False)),
    ("+ killers", dict(table=True, killers=True, historique=False)),
    ("+ historique", dict(table=True, killers=True, historique=True)),
]


def espace(n: int) -> str:
    return format(n, ",").replace(",", " ")


def zobrist() -> None:
    print("Empreintes de Zobrist\n")
    rng = random.Random(1)
    coups, positions = 0, []
    for _ in range(100):
        board = chess.Board()
        cle = empreinte(board)
        while not board.is_game_over() and len(board.move_stack) < 160:
            cle = jouer(board, rng.choice(list(board.legal_moves)), cle)
            coups += 1
            if cle != chess.polyglot.zobrist_hash(board) or cle != empreinte(board):
                print("  ERREUR sur", board.fen())
                return
            positions.append(board.copy(stack=False))
    print("  %s coups joues au hasard : l'empreinte maison, mise a jour coup par coup," % espace(coups))
    print("  est identique a chaque fois a la reference Polyglot.\n")

    echantillon = positions[:20000]
    mesures = []
    for nom, fonction in (("maison, calculee de zero", empreinte),
                          ("Polyglot (python-chess), de zero", chess.polyglot.zobrist_hash),
                          ("cle interne de python-chess", lambda b: hash(b._transposition_key()))):
        debut = time.perf_counter()
        for board in echantillon:
            fonction(board)
        mesures.append((nom, (time.perf_counter() - debut) / len(echantillon)))

    # la mise a jour incrementale : ce qu'elle ajoute au simple push
    parties = []
    for graine in range(150):
        r = random.Random(graine)
        board, suite = chess.Board(), []
        while not board.is_game_over() and len(suite) < 60:
            coup = r.choice(list(board.legal_moves))
            suite.append(coup)
            board.push(coup)
        parties.append(suite)
    debut = time.perf_counter()
    for suite in parties:
        board = chess.Board()
        for coup in suite:
            board.push(coup)
    seul = time.perf_counter() - debut
    debut = time.perf_counter()
    for suite in parties:
        board = chess.Board()
        cle = empreinte(board)
        for coup in suite:
            cle = jouer(board, coup, cle)
    avec = time.perf_counter() - debut
    total = sum(len(s) for s in parties)
    mesures.insert(1, ("maison, mise a jour coup par coup", (avec - seul) / total))

    print("  %-40s %12s" % ("facon d'obtenir l'empreinte", "par position"))
    print("  " + "-" * 54)
    for nom, secondes in mesures:
        print("  %-40s %9.1f us" % (nom, secondes * 1e6))
    print("\n  Le moteur utilise la cle interne : la mise a jour maison est rapide, mais")
    print("  il faudrait l'enchainer a chaque coup joue dans la recherche, en Python.\n")


def table(profondeur: int) -> None:
    print("Positions examinees pour terminer les profondeurs 1 a %d\n" % profondeur)
    print("  %-16s" % "position" + "".join("%16s" % nom for nom, _ in VARIANTES))
    print("  " + "-" * (16 + 16 * len(VARIANTES)))
    totaux = [0] * len(VARIANTES)
    temps = [0.0] * len(VARIANTES)
    for titre, fen in POSITIONS:
        ligne, scores = "  %-16s" % titre, set()
        for index, (_, options) in enumerate(VARIANTES):
            moteur = TranspositionEngine(seed=1, budget_noeuds=10 ** 9, **options)
            moteur.profondeur_max = profondeur
            debut = time.perf_counter()
            moteur.choose_move(chess.Board(fen))
            temps[index] += time.perf_counter() - debut
            totaux[index] += moteur.nodes
            scores.add(moteur._best_score)
            ligne += "%16s" % espace(moteur.nodes)
        print(ligne + ("" if len(scores) == 1 else "   (scores differents !)"))
    print("  " + "-" * (16 + 16 * len(VARIANTES)))
    print("  %-16s" % "total" + "".join("%16s" % espace(t) for t in totaux))
    print("  %-16s" % "par rapport a 7" + "".join(
        "%16s" % ("%+.0f %%" % (100 * (t - totaux[0]) / totaux[0])) for t in totaux))
    print("  %-16s" % "temps" + "".join("%15.1fs" % t for t in temps))
    print("\n  Meme score dans chaque colonne : la table ne change pas l'avis du moteur,")
    print("  seulement ce qu'il lui en coute.\n")


def budgets(lourds: bool) -> None:
    print("A budget egal : la profondeur atteinte, etape 7 contre etape 8\n")
    print("  %-34s %-16s %10s %10s" % ("moteur", "profondeurs", "positions", "temps"))
    print("  " + "-" * 74)
    paires = [("it10k", "tt10k"), ("it1s", "tt1s")]
    if lourds:
        paires += [("it50k", "tt50k"), ("it3s", "tt3s")]
    for paire in paires:
        for cle in paire:
            profondeurs, noeuds, duree = [], 0, 0.0
            for _, fen in POSITIONS:
                moteur = ENGINES[cle](seed=1)
                debut = time.perf_counter()
                moteur.choose_move(chess.Board(fen))
                duree += time.perf_counter() - debut
                profondeurs.append(moteur.profondeur_atteinte)
                noeuds += moteur.nodes
            print("  %-34s %-16s %10s %9.2fs" % (
                ENGINES[cle].name, " ".join(map(str, profondeurs)),
                espace(noeuds // len(POSITIONS)), duree / len(POSITIONS)))
        print()
    print("  Un coup isole, table vide. En partie, la table garde ce qu'elle a appris")
    print("  au coup precedent : l'iteration abandonnee n'est plus perdue.")


def partie(coups: int) -> None:
    print("En partie : profondeur atteinte coup apres coup, budget 10 000 positions\n")
    depart = chess.Board(POSITIONS[1][1])
    board = depart.copy()
    moteurs = {chess.WHITE: ENGINES["tt10k"](seed=1), chess.BLACK: ENGINES["tt10k"](seed=2)}
    positions, avec = [], []
    while len(avec) < coups and not board.is_game_over():
        positions.append(board.copy())
        moteur = moteurs[board.turn]
        board.push(moteur.choose_move(board))
        avec.append(moteur.profondeur_atteinte)
    sans = []
    temoins = {chess.WHITE: ENGINES["it10k"](seed=1), chess.BLACK: ENGINES["it10k"](seed=2)}
    for position in positions:
        moteur = temoins[position.turn]
        moteur.choose_move(position.copy())
        sans.append(moteur.profondeur_atteinte)
    for nom, serie in (("Iteratif v5 · 10k", sans), ("Transposition v6 · 10k", avec)):
        print("  %-24s moyenne %.2f   %s" % (nom, sum(serie) / len(serie), " ".join(map(str, serie))))
    print("\n  Les memes %d positions (la partie jouee par Transposition v6, depuis l'italienne)." % len(positions))
    print("  Chaque moteur garde sa table d'un coup a l'autre, comme en vraie partie.")


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    parties = [a for a in args if not a.startswith("--")] or ["zobrist", "table", "budgets", "partie"]
    if "zobrist" in parties:
        zobrist()
    if "table" in parties:
        table(5 if "--p5" in args else 4)
    if "budgets" in parties:
        budgets("--lourds" in args)
    if "partie" in parties:
        nombre = [a.split("=", 1)[1] for a in args if a.startswith("--coups=")]
        partie(int(nombre[0]) if nombre else 30)
    return 0


if __name__ == "__main__":
    sys.exit(main())
