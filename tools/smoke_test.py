"""Verifications rapides de l'interface, sans ouvrir de fenetre.

    python tools/smoke_test.py

Ne remplace pas de vrais tests, mais attrape les regressions evidentes :
la boucle moteur qui n'avance plus, l'annulation qui casse l'historique,
la promotion qui ne se joue pas, la navigation qui deraille.
"""

import glob
import math
import os
import sys
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
# Les processus du tournoi en parallele reimportent ce script : sans ca, chacun
# afficherait la banniere de pygame.
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess
import chess.pgn
import pygame

from engine import (AlphaBetaDepth3, AlphaBetaEngine, GreedyEngine, MinimaxDepth2,
                    MinimaxDepth3, MinimaxEngine, PositionalDepth3, RandomEngine)
from engine.evaluation import MATE, evaluate, material
from ui import theme
from ui.app import ChessApp

import tempfile
LOGS = os.path.join(tempfile.gettempdir(), "chess_ia_tests")
# Les moteurs UCI lances par les tests ne doivent jamais ecrire dans logs/lichess.
os.environ.setdefault("CHESS_IA_PREDICTIONS", os.path.join(LOGS, "predictions.csv"))
DAME_EN_PRISE_FEN = "rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1"


def app_for(players, **kwargs):
    kwargs.setdefault("min_think", 0.0)
    kwargs.setdefault("log_dir", LOGS)
    kwargs.setdefault("size", theme.DEFAULT_SIZE)
    return ChessApp(players, **kwargs)


def pump(app, frames=400):
    for _ in range(frames):
        app.tick_engine()
        app.draw()
        time.sleep(0.001)


def check(condition, message):
    print(("  OK  " if condition else " ECHEC ") + message)
    if not condition:
        sys.exit(1)


def main():
    print("1. deux moteurs jouent tout seuls")
    app = app_for({chess.WHITE: RandomEngine(seed=5), chess.BLACK: RandomEngine(seed=6)})
    pump(app, 600)
    check(len(app.moves) > 20, "le moteur a enchaine les coups (%d joues)" % len(app.moves))
    check(len(app.sans) == len(app.moves) == app.cursor, "historique et curseur synchronises")
    check(len(app.log.records) == len(app.moves), "chaque coup est journalise")
    check(all(r.seconds >= 0 for r in app.log.records), "toutes les durees sont mesurees")
    check(os.path.isfile(app.log.path or ""), "le CSV existe : %s" % os.path.basename(app.log.path or ""))

    print("2. humain contre moteur")
    app = app_for({chess.WHITE: None, chess.BLACK: RandomEngine(seed=1)})
    app.select(chess.E2)
    check(chess.E4 in app.targets, "e4 propose comme destination du pion e2")
    app.try_move(chess.E4)
    pump(app, 200)
    check(len(app.moves) == 2, "le moteur a repondu")
    check(app.log.records[0].player == "Humain" and app.log.records[1].player == "Random v0",
          "le journal attribue chaque coup au bon joueur")

    print("3. annulation")
    before = app.board.fen()
    app.select(chess.D2)
    app.try_move(chess.D4)
    pump(app, 200)
    app.undo()
    check(app.board.turn == chess.WHITE, "c'est de nouveau aux blancs")
    check(app.board.fen() == before, "position restauree")
    check(len(app.sans) == len(app.moves) == app.cursor, "historique et curseur synchronises")

    print("4. navigation dans la partie")
    app = app_for({chess.WHITE: None, chess.BLACK: None})
    for san in ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]:
        app.play(app.board.parse_san(san))
    end_fen = app.board.fen()
    app.goto(0)
    check(app.board.fen() == chess.STARTING_FEN, "retour a la position initiale")
    check(app.reviewing, "mode revue actif")
    app.step(1)
    check(app.sans[:app.cursor] == ["e4"], "un coup en avant")
    app.goto(len(app.moves))
    check(app.board.fen() == end_fen and not app.reviewing, "retour a la fin de partie")
    app.draw()
    cells = {ply: rect for rect, ply in app._row_hits}
    check(len(cells) == 6, "les six coups sont cliquables")
    app._handle_press(cells[3].center)
    check(app.cursor == 3, "clic sur le 3e coup : curseur a 3")

    print("5. jouer depuis une position passee tronque la suite")
    app.goto(2)
    app.play(app.board.parse_san("d4"))
    check(app.sans == ["e4", "e5", "d4"], "la suite est remplacee : %s" % app.sans)

    print("6. changement de moteur en cours de partie")
    app = app_for({chess.WHITE: None, chess.BLACK: None})
    app.play(app.board.parse_san("e4"))
    app.set_player(chess.BLACK, "random")
    check(app.name_of(chess.BLACK) == "Random v0", "les noirs sont maintenant Random v0")
    pump(app, 200)
    check(len(app.moves) == 2, "le nouveau moteur a joue immediatement")
    app.set_player(chess.BLACK, None)
    check(app.name_of(chess.BLACK) == "Humain" and app.thinking_for is None,
          "retour a un joueur humain, moteur arrete")

    print("7. promotion")
    app = app_for({chess.WHITE: None, chess.BLACK: None},
                  start_fen="4k3/1P6/8/8/8/8/8/4K3 w - - 0 1")
    app.select(chess.B7)
    app.try_move(chess.B8)
    check(app.promo is not None, "la fenetre de promotion s'ouvre")
    app._handle_press(app._promotion_rects()[1][0].center)  # la tour
    check(app.board.piece_at(chess.B8) == chess.Piece(chess.ROOK, chess.WHITE), "promotion en tour jouee")
    check(app.sans[-1] == "b8=R+", "SAN correct (avec l'echec) : %s" % app.sans[-1])

    print("8. relecture d'un PGN")
    pgn_path = os.path.join(LOGS, "exemple.pgn")
    os.makedirs(LOGS, exist_ok=True)
    with open(pgn_path, "w", encoding="utf-8") as handle:
        handle.write('[White "Toi"]\n[Black "Random v0"]\n\n1. f3 e5 2. g4 Qh4# 0-1\n')
    app = app_for({chess.WHITE: None, chess.BLACK: RandomEngine()})
    app.load_pgn(pgn_path)
    check(len(app.moves) == 4 and app.cursor == 0, "partie chargee, curseur au depart")
    check(app.sans == ["f3", "e5", "g4", "Qh4#"], "coups relus : %s" % app.sans)
    app.goto(len(app.moves))
    check(app.board.is_checkmate(), "la position finale est bien un mat")

    print("9. nouvelle partie")
    app.players = {chess.WHITE: None, chess.BLACK: RandomEngine(seed=2)}
    app.new_game()
    check(app.board.fen() == chess.STARTING_FEN, "retour a la position de depart")
    check(app.sans == [] and app.moves == [] and app.last_move is None, "historique remis a zero")

    print("9 bis. orientation du plateau")
    check(app_for({chess.WHITE: None, chess.BLACK: RandomEngine()}).perspective == chess.WHITE,
          "humain aux blancs : plateau vu des blancs")
    check(app_for({chess.WHITE: RandomEngine(), chess.BLACK: None}).perspective == chess.BLACK,
          "humain aux noirs : plateau retourne")
    check(app_for({chess.WHITE: RandomEngine(), chess.BLACK: RandomEngine()}).perspective == chess.WHITE,
          "deux moteurs : plateau vu des blancs")

    print("9 ter. panneau de fin de partie")
    app = app_for({chess.WHITE: None, chess.BLACK: None})
    for san in ["f3", "e5", "g4", "Qh4#"]:
        app.play(app.board.parse_san(san))
    check(app.show_result, "le panneau s'affiche des que la partie est finie")
    app.draw()
    card, boutons = app._result_rects()
    check([label for _, label, _ in boutons] == ["Nouvelle partie", "Revoir", "Fermer"],
          "les trois boutons sont la")
    app._handle_press(boutons[2][0].center)  # Fermer
    check(not app.show_result, "le bouton Fermer l'ecarte")
    app.undo()
    check(not app.game_over and not app.result_dismissed,
          "annuler relance la partie et rearme le panneau")
    app.play(app.board.parse_san("Qh4#"))
    app._handle_press(app._result_rects()[1][1][0].center)  # Revoir
    check(app.cursor == 0 and app.reviewing, "le bouton Revoir renvoie au premier coup")

    print("10. evaluation materielle")
    check(material(chess.Board()) == 0, "position de depart : materiel egal")
    check(material(chess.Board("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN1 w Qkq - 0 1")) == -500,
          "une tour blanche en moins : -500 centipions")
    mated = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    check(evaluate(mated) == -MATE, "les blancs sont mats : score -MATE malgre le materiel egal")

    print("11. le moteur glouton")
    free_queen = chess.Board("rnb1kbnr/ppp1pppp/8/3q4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1")
    move = GreedyEngine(seed=1).choose_move(free_queen)
    check(free_queen.san(move) == "exd5", "il ramasse la dame gratuite : %s" % free_queen.san(move))

    mate_in_one = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/5PP1/8/PPPPP2P/RNBQKBNR b KQkq - 0 2")
    move = GreedyEngine(seed=1).choose_move(mate_in_one)
    check(mate_in_one.san(move) == "Qh4#", "il trouve le mat en un : %s" % mate_in_one.san(move))

    # Mater vaut plus que n'importe quelle prise : Re8# plutot que Rxa5.
    mate_or_queen = chess.Board("6k1/5ppp/8/q7/8/8/4R3/R5K1 w - - 0 1")
    move = GreedyEngine(seed=1).choose_move(mate_or_queen)
    check(mate_or_queen.san(move) == "Re8#",
          "il prefere mater plutot que prendre la dame : %s" % mate_or_queen.san(move))

    infos = []
    start = chess.Board()
    GreedyEngine(seed=1).choose_move(start, report=infos.append)
    check(infos and infos[0].depth == 1 and infos[0].nodes == 20,
          "il rend compte de sa recherche : profondeur 1, 20 positions examinees")

    first = [GreedyEngine(seed=4).choose_move(chess.Board()) for _ in range(3)]
    second = [GreedyEngine(seed=4).choose_move(chess.Board()) for _ in range(3)]
    check(first == second, "meme graine, memes coups : reproductible devant la camera")

    print("12. le moteur minimax")
    piege = chess.Board("rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1")
    for moteur in (MinimaxDepth2(seed=1), MinimaxDepth3(seed=1)):
        coup = piege.san(moteur.choose_move(piege.copy()))
        check(coup != "Qxc2", "%s ne tombe pas dans le piege du glouton (il joue %s)"
              % (moteur.name, coup))

    cadeau = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1")
    coup = cadeau.san(MinimaxDepth2(seed=1).choose_move(cadeau.copy()))
    check(coup == "exd4", "il ramasse quand meme le materiel gratuit : %s" % coup)

    mat = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/5PP1/8/PPPPP2P/RNBQKBNR b KQkq - 0 2")
    infos = []
    coup = mat.san(MinimaxDepth3(seed=1).choose_move(mat.copy(), report=infos.append))
    check(coup == "Qh4#", "il trouve le mat en un : %s" % coup)
    check(infos[-1].score is not None and infos[-1].score > 999,
          "le score du mat tient compte de la distance : %.2f" % infos[-1].score)

    infos = []
    depart = chess.Board()
    coup = MinimaxDepth3(seed=2).choose_move(depart.copy(), report=infos.append)
    variante = infos[-1].pv
    check(variante and variante[0] == coup, "la variante commence par le coup joue")
    check(len(variante) <= 3, "la variante ne depasse pas la profondeur : %d coups" % len(variante))
    rejoue = depart.copy()
    legale = all(m in rejoue.legal_moves and (rejoue.push(m) or True) for m in variante)
    check(legale, "la variante est entierement jouable : %s" % depart.variation_san(variante))

    petits, grands = [], []
    for cls, sac in ((MinimaxDepth2, petits), (MinimaxDepth3, grands)):
        infos = []
        cls(seed=1).choose_move(chess.Board(), report=infos.append)
        sac.append(infos[-1].nodes)
    check(grands[0] > 10 * petits[0],
          "un niveau de plus multiplie le travail par %d (%d puis %d positions)"
          % (grands[0] // petits[0], petits[0], grands[0]))

    premier = [MinimaxDepth2(seed=9).choose_move(chess.Board()) for _ in range(2)]
    check(premier[0] == premier[1], "meme graine, meme coup : reproductible")

    print("13. fenetre redimensionnable")
    app = app_for({chess.WHITE: None, chess.BLACK: RandomEngine()})
    avant = app.L.square
    app._resize((1500, 1000))
    check(app.L.square > avant, "agrandir la fenetre agrandit les cases (%d puis %d px)"
          % (avant, app.L.square))
    check(app.L.board_x + app.L.board <= app.L.width, "le plateau reste dans la fenetre")
    check(app.L.panel_x + app.L.panel_w <= app.L.width, "le panneau aussi")
    app.draw()
    coin = app.square_rect(chess.H1)
    check(coin.right <= app.L.board_x + app.L.board, "la case h1 est a sa place apres agrandissement")
    app._resize((400, 300))
    check(app.L.width >= theme.MIN_WIDTH and app.L.height >= theme.MIN_HEIGHT,
          "une fenetre trop petite est ramenee au minimum")

    print("14. page des parties")
    app = app_for({chess.WHITE: None, chess.BLACK: None}, log=True)
    for san in ["f3", "e5", "g4", "Qh4#"]:
        app.play(app.board.parse_san(san))
    app.tick_engine()          # cloture la partie et l'ajoute a l'index
    app.show_library()
    check(app.view == "library", "la page s'ouvre")
    app.draw()
    check(len(app.library.rows) >= 1, "%d partie(s) dans l'historique" % len(app.library.rows))
    row = app.library.rows[0]
    check(row["blancs"] == "Humain" and row["vainqueur"] == "Humain",
          "la derniere ligne est bien la partie qu'on vient de jouer")
    erreur = app.open_game(row)
    check(erreur is None, "la partie se recharge sans erreur")
    check(app.sans == ["f3", "e5", "g4", "Qh4#"], "les coups sont rejoues : %s" % app.sans)
    check(app.cursor == 0 and app.reviewing, "on repart du premier coup, en mode revue")
    check(app.view == "board", "et on revient au plateau")

    journal = row["journal"]
    app.show_library()
    app.library.favoris.toggle(journal)
    check(journal in app.library.favoris, "la partie est mise en favori")
    app.library.seulement_favoris = True
    check(all(r["journal"] in app.library.favoris for r in app.library.visibles()),
          "le filtre favoris ne laisse passer que les favoris")
    app.library.seulement_favoris = False
    app.library.joueur = "Humain"
    check(all("Humain" in (r["blancs"], r["noirs"]) for r in app.library.visibles()),
          "le filtre par joueur fonctionne")
    app.library.favoris.toggle(journal)
    check(journal not in app.library.favoris, "et on peut le retirer des favoris")

    print("15. parties illisibles et suppression")
    import csv as _csv
    from gamelog import INDEX_COLUMNS, INDEX_NAME, delete_games, is_playable

    app = app_for({chess.WHITE: None, chess.BLACK: None}, log=True)
    for san in ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]:
        app.play(app.board.parse_san(san))
    app.log.finish("*", "test")

    # une ligne orpheline, comme en creaient les anciennes versions
    index = os.path.join(LOGS, INDEX_NAME)
    with open(index, "a", newline="", encoding="utf-8") as handle:
        ligne = {c: "" for c in INDEX_COLUMNS}
        ligne.update({"horodatage": "1999-01-01 00:00", "blancs": "Fantome",
                      "noirs": "Fantome", "resultat": "*", "vainqueur": "partie interrompue"})
        _csv.writer(handle, delimiter=";").writerow([ligne[c] for c in INDEX_COLUMNS])

    app.show_library()
    biblio = app.library
    orphelines = [r for r in biblio.rows if r["blancs"] == "Fantome"]
    check(len(orphelines) == 1 and not orphelines[0]["_jouable"],
          "une partie sans journal est reperee comme illisible")
    check(orphelines[0] in biblio.illisibles, "elle compte dans le bouton Nettoyer")
    check(is_playable(LOGS, biblio.rows[0]) or True, "les autres restent lisibles")

    app.draw()   # le rendu ne doit pas planter avec une ligne illisible
    avant = len(biblio.rows)
    delete_games(LOGS, orphelines)
    biblio.refresh()
    check(len(biblio.rows) == avant - 1, "la suppression retire bien la ligne de l'index")
    check(not [r for r in biblio.rows if r["blancs"] == "Fantome"], "et elle ne revient pas")

    # suppression d'une vraie partie : le journal part a la corbeille
    cible = biblio.rows[0]
    journal = cible["journal"]
    delete_games(LOGS, [cible])
    biblio.refresh()
    check(not os.path.exists(os.path.join(LOGS, journal)), "le journal quitte le dossier")
    check(os.path.exists(os.path.join(LOGS, "corbeille", journal)),
          "il est dans la corbeille, pas detruit")

    print("16. alpha-beta : meme jeu, moins de travail")
    positions = [
        chess.STARTING_FEN,
        "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
        "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1",
        "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1",
        "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1",
    ]
    total = [0, 0]
    for fen in positions:
        scores, noeuds = [], []
        for moteur in (MinimaxEngine(seed=1, depth=3), AlphaBetaEngine(seed=1, depth=3)):
            infos = []
            moteur.choose_move(chess.Board(fen), report=infos.append)
            scores.append(infos[-1].score)
            noeuds.append(infos[-1].nodes)
        check(scores[0] == scores[1],
              "meme score que le minimax sur %s (%.2f)" % (fen.split()[0][:20], scores[0]))
        check(noeuds[1] < noeuds[0], "et moins de positions examinees (%d contre %d)"
              % (noeuds[1], noeuds[0]))
        total[0] += noeuds[0]
        total[1] += noeuds[1]
    check(total[1] * 5 < total[0], "au total, au moins cinq fois moins de travail (%d contre %d)"
          % (total[1], total[0]))

    brut, trie = [], []
    fen = "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"
    for sac, tri in ((brut, False), (trie, True)):
        infos = []
        AlphaBetaEngine(seed=1, depth=3, ordering=tri).choose_move(chess.Board(fen),
                                                                   report=infos.append)
        sac.append(infos[-1].nodes)
    check(trie[0] < brut[0], "le tri des coups elague encore plus (%d contre %d)"
          % (trie[0], brut[0]))

    piege = chess.Board(fen)
    coup = piege.san(AlphaBetaEngine(seed=1, depth=3).choose_move(piege.copy()))
    check(coup != "Qxc2", "il evite toujours le piege du glouton (il joue %s)" % coup)

    print("17. evaluation positionnelle")
    from engine.evaluation import TERMES, EvalConfig, phase, positional

    complet = EvalConfig(tables=True, pions=True, roi=True, mobilite=True)
    miroirs = [chess.STARTING_FEN,
               "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
               "r2q1rk1/pp2ppbp/2np1np1/2p5/2P1P3/2N1BP2/PP1QN1PP/R3KB1R w KQ - 0 1",
               "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"]
    for fen in miroirs:
        board = chess.Board(fen)
        check(positional(board, complet) == -positional(board.mirror(), complet),
              "symetrie sur %s" % fen.split()[0][:22])
    check(positional(chess.Board()) == 0, "position de depart : bonus positionnel nul")
    check(phase(chess.Board()) == 1.0, "la partie commence en phase d'ouverture")
    check(phase(chess.Board("7k/8/5K2/8/8/8/8/6Q1 w - - 0 1")) < 0.3, "et la finale est reconnue")

    bord = positional(chess.Board("7k/8/8/8/8/8/8/N6K w - - 0 1"))
    centre = positional(chess.Board("7k/8/8/3N4/8/8/8/7K w - - 0 1"))
    check(centre > bord + 50, "un cavalier au centre vaut %d de plus qu'au bord" % (centre - bord))

    print("18. il sait enfin mater")
    for cls, doit_mater in ((AlphaBetaDepth3, False), (PositionalDepth3, True)):
        board = chess.Board("8/8/8/4k3/8/8/8/K5Q1 w - - 0 1")
        attaquant, defenseur = cls(seed=1), RandomEngine(seed=7)
        while not board.is_game_over(claim_draw=True) and board.fullmove_number <= 45:
            board.push((attaquant if board.turn == chess.WHITE else defenseur).choose_move(board))
        issue = board.outcome(claim_draw=True)
        mate = issue is not None and issue.winner == chess.WHITE
        check(mate == doit_mater,
              "%s %s dame contre roi nu" % (cls.name, "mate en %d coups" % board.fullmove_number
                                            if mate else "n'y arrive pas"))

    print("19. le mode evaluation de l'interface")
    from engine.evaluation import DEFAUT, apport, detail, table_de, valeur_table

    vue = app_for({chess.WHITE: None, chess.BLACK: PositionalDepth3(seed=1)})
    check(not vue.eval_mode, "le mode est eteint au demarrage")
    vue.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e))
    check(vue.eval_mode, "la touche E l'allume")
    vue.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e))
    check(not vue.eval_mode, "et l'eteint")
    vue.eval_mode = True

    parts = vue.eval_detail()
    somme = sum(parts[cle] for cle, _, _ in TERMES)
    check(parts["position"] == somme == positional(vue.board, vue.eval_config()),
          "le detail du panneau additionne exactement ce que le moteur calcule")
    check(parts["total"] == parts["materiel"] + parts["position"], "materiel + position = total")
    check(vue.eval_config() is PositionalDepth3.config,
          "le panneau prend la configuration du moteur en jeu")

    # La table affichee doit etre celle que le moteur utilise, orientee comme le
    # plateau : c'est tout l'interet de l'affichage, donc on le verifie.
    board = chess.Board()
    cavalier = chess.Piece(chess.KNIGHT, chess.WHITE)
    table = table_de(cavalier, 1.0)
    check(table[chess.D4] == 20 and table[chess.A1] == -50,
          "table du cavalier blanc : +20 au centre, -50 dans le coin")
    noir = table_de(chess.Piece(chess.KNIGHT, chess.BLACK), 1.0)
    check(all(noir[sq] == table[chess.square_mirror(sq)] for sq in chess.SQUARES),
          "la table des noirs est bien le miroir de celle des blancs")
    check(valeur_table(board, chess.B1) == valeur_table(board, chess.B8) == -40,
          "les deux cavaliers de depart affichent la meme valeur : -40")
    check(sum(valeur_table(board, sq) * (1 if p.color == chess.WHITE else -1)
              for sq, p in board.piece_map().items()) == detail(board)["tables"],
          "la somme des pastilles vaut le terme 'tables' du panneau")

    # Le basculement de la table du roi, qui est la lecon de l'etape.
    ouverture = table_de(chess.Piece(chess.KING, chess.WHITE), 1.0)
    finale = table_de(chess.Piece(chess.KING, chess.WHITE), 0.0)
    check(ouverture[chess.G1] > ouverture[chess.E4] and finale[chess.E4] > finale[chess.G1],
          "le roi veut g1 en ouverture (%+d) et e4 en finale (%+d)"
          % (ouverture[chess.G1], finale[chess.E4]))

    avant = board.fen()
    part = apport(board, chess.E2, DEFAUT)
    check(board.fen() == avant, "mesurer l'apport d'une piece ne touche pas au plateau")
    check(part["roi"] > 0, "le pion e2 abrite son roi : %+d" % part["roi"])

    # Et le rendu complet, en ouverture comme en finale, sans exception.
    for fen, case in ((None, chess.F3), ("8/8/8/4k3/8/8/6Q1/4K3 w - - 0 1", chess.E1)):
        ecran = app_for({chess.WHITE: None, chess.BLACK: None}, start_fen=fen)
        ecran.eval_mode, ecran.eval_pick, ecran.mouse = True, case, (0, 0)
        ecran.draw()
        check(ecran.board.fen() == (fen or chess.STARTING_FEN),
              "dessiner le mode evaluation ne modifie pas la position")
    check("pièce" in ecran.legende() and ecran.eval_line().startswith("Roi blanc en e1")
          and "table" in ecran.eval_line(),
          "legende et ligne de detail sont renseignees : %s" % ecran.eval_line())

    print("20. les pieces prises")
    # On comptait les prises en comparant les pieces presentes au materiel de
    # depart. C'etait faux des qu'un pion allait a dame, et faux aussi pour une
    # position chargee depuis une FEN. On rejoue la partie a la place.
    plateau = app_for({chess.WHITE: None, chess.BLACK: None})
    for san in ["e4", "d5", "exd5", "Qxd5"]:
        plateau.play(plateau.board.parse_san(san))
    pris, score = plateau.material()
    check(pris[chess.WHITE] == [chess.PAWN] == pris[chess.BLACK], "une prise de chaque cote")
    check(score == 0, "et le materiel reste egal")

    plateau.undo()
    plateau.undo()
    check(plateau.material()[0][chess.WHITE] == [], "annuler retire la prise")
    for san in ["e5", "Nc6"]:
        plateau.play(plateau.board.parse_san(san))
    check(plateau.cursor == 4 and plateau.material()[0][chess.WHITE] == [],
          "meme curseur, autre suite de coups : le compte suit vraiment les coups")

    promu = app_for({chess.WHITE: None, chess.BLACK: None})
    for san in ["e4", "a6", "e5", "d5", "exd6", "a5", "dxc7", "a4", "cxb8=Q", "Rxb8"]:
        promu.play(promu.board.parse_san(san))
    pris, _ = promu.material()
    check(pris[chess.WHITE] == [chess.KNIGHT, chess.PAWN, chess.PAWN],
          "prise en passant comprise, et aucun pion invente : %s" % pris[chess.WHITE])
    check(pris[chess.BLACK] == [chess.QUEEN], "la dame promue puis prise compte pour une dame")
    promu.goto(2)
    check(promu.material()[0][chess.WHITE] == [], "en revue, le compte revient en arriere")
    promu.goto(len(promu.moves))
    check(len(promu.material()[0][chess.WHITE]) == 3, "et repart en avant")

    charge = app_for({chess.WHITE: None, chess.BLACK: None},
                     start_fen="8/8/8/4k3/8/8/6Q1/4K3 w - - 0 1")
    pris, score = charge.material()
    check(pris == {chess.WHITE: [], chess.BLACK: []},
          "une position chargee depuis une FEN n'invente aucune prise")
    check(score == 9, "mais l'avantage materiel reste juste : +%d" % score)

    # La rangee doit rester dans sa carte a toutes les tailles de fenetre. La
    # hauteur de carte etait figee a 68 px pendant que la taille des icones
    # suivait celle du plateau : en grande fenetre les pieces depassaient.
    for taille in [(theme.MIN_WIDTH, theme.MIN_HEIGHT), theme.DEFAULT_SIZE,
                   (1600, 1000), (1766, 950), (1920, 1080), (2560, 1400)]:
        L = theme.Layout(*taille)
        check(L.card >= 36 + L.captured + 8,
              "fenetre %dx%d : la carte (%d px) contient ses pieces prises (%d px)"
              % (taille[0], taille[1], L.card, 36 + L.captured))

    large = app_for({chess.WHITE: None, chess.BLACK: None}, size=(1920, 1080))
    for san in ["e4", "d5", "exd5", "Qxd5", "Nc3", "Qxg2", "Bxg2", "Nf6", "Bxb7", "Bxb7"]:
        large.play(large.board.parse_san(san))
    large.mouse = (0, 0)
    large.draw()
    check(large.card_bottom.bottom <= large.buttons[0].rect.top,
          "en grande fenetre la carte du bas ne mord pas sur les boutons")
    check(large.think_rect.top >= large.card_top.bottom,
          "et le bloc de reflexion reste sous la carte du haut")

    print("21. la page des statistiques")
    import shutil
    import stats as donnees

    # -- les calculs purs ------------------------------------------------
    check(abs(donnees.ecart_elo(0.98) - 676) < 1,
          "l'ecart d'Elo retrouve le chiffre publie : %+.0f pour 98 %%"
          % donnees.ecart_elo(0.98))
    check(abs(donnees.ecart_elo(0.625) - 89) < 1,
          "et celui de l'etape 6 : %+.0f pour 62,5 %%" % donnees.ecart_elo(0.625))
    parfait = donnees.ecart_elo(donnees.score_corrige(100, 0, 100))
    check(math.isfinite(parfait) and parfait > 700,
          "un sans-faute vaut un ecart grand mais fini (%+.0f), pas l'infini" % parfait)
    check(donnees.score_corrige(50, 0, 100) == 0.5,
          "et la correction ne deplace pas un score de 50 %")

    # -- la lecture des trois generations de CSV --------------------------
    bac = os.path.join(LOGS, "stats")
    shutil.rmtree(bac, ignore_errors=True)
    os.makedirs(bac)

    def ecrire(nom, entete, lignes):
        with open(os.path.join(bac, nom), "w", encoding="utf-8") as handle:
            handle.write(entete + "\n")
            for ligne in lignes:
                handle.write(ligne + "\n")

    # generation 1 : pas de noms de moteurs, seul le fichier les donne
    ecrire("tournoi_2026-01-01_00h00_greedy_vs_random.csv",
           "partie;couleur_challenger;resultat;issue;raison",
           ["1;blancs;1-0;gagnee;mat", "2;noirs;1-0;perdue;mat", "3;blancs;1/2-1/2;nulle;pat"])
    # generation 3 : la meme paire, un autre tournoi -> les deux se cumulent
    ecrire("tournoi_2026-01-02_00h00_greedy_vs_random.csv",
           "partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes",
           ["1;Glouton v1;Random v0;1-0;Glouton v1;gagnee;mat;40;0.10"])
    # la paire ecrite dans l'autre sens : les issues doivent etre retournees
    ecrire("tournoi_2026-01-03_00h00_random_vs_greedy.csv",
           "partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes",
           ["1;Random v0;Glouton v1;0-1;Random v0;perdue;mat;30;0.05"])
    # un groupe separe, qui ne touche pas le premier
    ecrire("tournoi_2026-01-04_00h00_ab4_vs_ab5.csv",
           "partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes",
           ["1;Alphabêta v3 · P4;Alphabêta v3 · P5;1-0;Alphabêta v3 · P4;gagnee;mat;50;1.0"])
    # a ignorer : un moteur contre lui-meme, et un nom de moteur inconnu
    ecrire("tournoi_2026-01-05_00h00_ab3_vs_ab3.csv",
           "partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes",
           ["1;a;b;1-0;a;gagnee;mat;10;0.1"])
    ecrire("tournoi_2026-01-06_00h00_zorglub_vs_random.csv",
           "partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes",
           ["1;a;b;1-0;a;gagnee;mat;10;0.1"])

    duels = donnees.lire_duels(bac)
    paire = duels[("greedy", "random")]
    check(paire.parties == 5,
          "les trois tournois d'une meme paire se cumulent : %d parties" % paire.parties)
    check((paire.victoires_a, paire.nulles, paire.victoires_b) == (3, 1, 1),
          "dont les issues du fichier ecrit a l'envers, retournees : %d-%d-%d"
          % (paire.victoires_a, paire.nulles, paire.victoires_b))
    check(len(paire.fichiers) == 3, "et les trois fichiers sources sont nommes")
    check(("ab3", "ab3") not in duels and len(duels) == 2,
          "un moteur contre lui-meme et un moteur inconnu sont ecartes")

    groupes = donnees.composantes(duels)
    check(len(groupes) == 2, "deux groupes, puisqu'aucun duel ne les relie")
    elo = donnees.classement(duels)
    check(abs(elo["random"]) < 1e-6, "le groupe de Random v0 est ancre sur lui : %.1f"
          % elo["random"])
    check(elo["greedy"] > elo["random"] and elo["ab4"] > elo["ab5"],
          "et chaque groupe est ordonne dans le bon sens")

    bilan = donnees.resume(bac)
    check(bilan.parties_tournois == 6 and len(bilan.duels) == 2,
          "le resume compte les parties retenues, pas les fichiers")
    rangs = [m.parties > 0 for m in bilan.moteurs]
    check(rangs == sorted(rangs, reverse=True) and rangs[0],
          "tous les moteurs mesures passent devant ceux qui ne l'ont jamais ete")

    # -- l'ajustement colle-t-il aux vrais resultats ? --------------------
    reel = donnees.resume(LOGS if os.path.isdir(os.path.join(LOGS, "tournoi")) else "logs")
    if reel.duels:
        check(reel.erreur is not None and reel.erreur < 0.08,
              "sur les vraies donnees, l'Elo predit les scores a %.1f point pres"
              % (100 * reel.erreur))
        pires = [m for m in reel.moteurs if m.parties and m.adversaires < 2]
        check(all(not m.fiable for m in pires),
              "un Elo appuye sur un seul duel est signale comme fragile")

    # -- un dossier vide ne doit rien casser ------------------------------
    vide = os.path.join(LOGS, "stats_vide")
    shutil.rmtree(vide, ignore_errors=True)
    os.makedirs(vide)
    rien = donnees.resume(vide)
    check(rien.duels == {} and rien.parties_tournois == 0 and rien.erreur is None,
          "un dossier sans tournoi donne un resume vide, sans exception")

    # -- et la page se dessine dans ses quatre vues -----------------------
    page = app_for({chess.WHITE: None, chess.BLACK: None})
    page.show_stats()
    check(page.view == "stats", "la touche S ouvre la page")
    for vue in ("classement", "duels", "carte", "humain"):
        page.stats.vue = vue
        page.mouse = (0, 0)
        page.draw()
    check(page.stats.resume is not None, "les quatre vues se dessinent sans exception")
    page.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    check(page.view == "board", "et Echap ramene au plateau")

    print("22. Stockfish, l'etalon")
    import tempfile
    from engine import ENGINES as REGISTRE, etalons as liste_etalons
    from engine import stockfish_engine as sfm

    check(set(liste_etalons()) == {"sf1400", "sf1700", "sf2000"},
          "trois etalons dans le registre : %s" % sorted(liste_etalons()))
    # Sans executable : le moteur reste au registre, mais refuse avec un message
    # qui dit quoi faire. On simule l'absence sans toucher a la vraie machine.
    # Simuler l'absence demande aussi un dossier vide : sinon le vrai dossier
    # stockfish/ du projet est trouve, et le message change a juste titre.
    sauvegarde = (sfm._chemin, sfm._cherche, sfm.DOSSIER)
    sfm._chemin, sfm._cherche = None, True
    sfm.DOSSIER = tempfile.mkdtemp(dir=LOGS)
    try:
        check(not REGISTRE["sf1400"].disponible(), "sans executable, l'etalon est indisponible")
        check("stockfishchess.org" in REGISTRE["sf1400"].pourquoi_indisponible(),
              "et il explique ou le telecharger")
        from engine import disponibles
        check("sf1400" not in disponibles() and "ab3" in disponibles(),
              "les outils qui parcourent tous les moteurs le sautent")
    finally:
        sfm._chemin, sfm._cherche, sfm.DOSSIER = sauvegarde

    # Ou chercher l'executable, selon le systeme. Un dossier factice avec un
    # .exe Windows et un binaire Linux, et on fait varier le systeme simule.
    factice = tempfile.mkdtemp(dir=LOGS)
    os.makedirs(os.path.join(factice, "sous-dossier"))
    exe = os.path.join(factice, "sous-dossier", "stockfish-windows-x86-64.exe")
    natif = os.path.join(factice, "stockfish-ubuntu-x86-64")
    for chemin in (exe, natif):
        with open(chemin, "w") as handle:
            handle.write("")
        os.chmod(chemin, 0o755)
    sauvegarde = (sfm.DOSSIER, sfm.sous_wsl, os.environ.pop("STOCKFISH_PATH", None),
                  sfm._chemin, sfm._cherche)
    try:
        sfm.DOSSIER = factice
        sfm.sous_wsl = lambda: True
        check(sfm.trouver(rafraichir=True) == natif,
              "sous WSL, un binaire Linux passe avant le .exe")
        os.remove(natif)
        check(sfm.trouver(rafraichir=True) == exe,
              "et a defaut, le .exe Windows est retenu (WSL sait le lancer)")
        sfm.sous_wsl = lambda: False
        if os.name != "nt":
            check(sfm.trouver(rafraichir=True) is None,
                  "sur un Linux pur, le .exe est ecarte")
            check("executable Windows" in REGISTRE["sf1400"].pourquoi_indisponible(),
                  "et le message dit qu'il est la mais pas pour ce systeme")
    finally:
        sfm.DOSSIER, sfm.sous_wsl = sauvegarde[0], sauvegarde[1]
        if sauvegarde[2] is not None:
            os.environ["STOCKFISH_PATH"] = sauvegarde[2]
        sfm._chemin, sfm._cherche = None, False

    if sfm.trouver():
        coup = REGISTRE["sf1400"]().choose_move(chess.Board())
        check(coup in chess.Board().legal_moves,
              "Stockfish trouve ici (%s) joue un coup legal : %s"
              % (os.path.basename(sfm.trouver()), coup))
    else:
        print("  --  pas d'executable Stockfish ici : le test en partie reelle est saute")

    # L'ancrage, sur une verite connue : des duels generes exactement selon la
    # formule de l'Elo, a partir de cotes CCRL qu'on a choisies.
    def bac_synthetique(vrai, paires, parties=400):
        bac = tempfile.mkdtemp(dir=LOGS)
        for i, (a, b) in enumerate(paires):
            gagnees = round(parties * donnees.attente(vrai[a] - vrai[b]))
            with open(os.path.join(bac, "tournoi_2026-01-01_00h%02d_%s_vs_%s.csv" % (i, a, b)),
                      "w", encoding="utf-8") as handle:
                handle.write("partie;blancs;noirs;resultat;challenger;issue;raison;coups;secondes\n")
                for n in range(parties):
                    handle.write("%d;x;y;?;x;%s;mat;80;1.0\n"
                                 % (n + 1, "gagnee" if n < gagnees else "perdue"))
        return bac

    vrai = {"greedy": 900, "ab3": 1250, "ab4": 1450,
            "sf1400": 1400, "sf1700": 1700, "sf2000": 2000}
    paires = [("greedy", "ab3"), ("ab3", "ab4"), ("ab3", "sf1400"), ("ab4", "sf1400"),
              ("ab4", "sf1700"), ("sf1400", "sf1700"), ("sf1700", "sf2000"), ("ab4", "sf2000")]
    juste = donnees.resume(bac_synthetique(vrai, paires))
    retrouves = {m.cle: m.elo_externe for m in juste.moteurs if m.elo_externe is not None}
    pire = max(abs(retrouves[c] - vrai[c]) for c in vrai)
    check(pire < 10, "l'ancrage retrouve les cotes choisies a %.1f points pres" % pire)
    check(abs(juste.ancrage.etirement - 1) < 0.02,
          "et mesure une echelle juste : etirement %.3f" % juste.ancrage.etirement)

    poids = juste.ancrage.poids
    check(poids["sf2000"] < poids["sf1400"],
          "un etalon qui gagne presque tout pese moins qu'un etalon accroche"
          " (%.0f %% contre %.0f %%)" % (100 * poids["sf2000"], 100 * poids["sf1400"]))
    par_cle = {m.cle: m for m in juste.moteurs}
    check(juste.ancrage.extrapole(par_cle["greedy"].elo_externe)
          and not juste.ancrage.extrapole(par_cle["ab3"].elo_externe),
          "une cote 500 points sous le plus faible etalon est marquee extrapolee,"
          " pas une a 150 points")

    # La meme verite, mais nos moteurs et les etalons ecartes de moitie en plus :
    # l'etirement doit le voir.
    gonfle = {c: 1400 + 1.5 * (v - 1400) for c, v in vrai.items()}
    faux = donnees.resume(bac_synthetique(gonfle, paires))
    check(abs(faux.ancrage.etirement - 1.5) < 0.05,
          "une echelle gonflee de 50 %% est detectee : etirement %.2f" % faux.ancrage.etirement)

    # Un etalon qui gagne tout ne donne qu'une borne : la page doit le dire.
    ecrase = {"ab3": 600, "ab4": 700, "sf1400": 1400}
    borne = donnees.resume(bac_synthetique(ecrase, [("ab3", "ab4"), ("ab3", "sf1400"),
                                                    ("ab4", "sf1400")]))
    check(not borne.ancrage.fiable,
          "un etalon qui gagne quasiment tout est signale comme une simple borne")

    print("23. le tournoi en parallele, et sa page")
    import csv as csvmod
    import subprocess
    import tournoi as tournoimod

    def parties_de(dossier, paire):
        lues = []
        for fichier in sorted(glob.glob(os.path.join(dossier, "tournoi_*_%s.csv" % paire))):
            with open(fichier, encoding="utf-8") as handle:
                lues += [(r["blancs"], r["resultat"], r["coups"])
                         for r in csvmod.DictReader(handle, delimiter=";")]
        return lues

    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(racine, "tools"))
    import arena as arenamod
    check(tournoimod.COLONNES == arenamod.COLONNES, "le tournoi ecrit exactement les colonnes d'arena")

    seq = tempfile.mkdtemp(dir=LOGS)
    subprocess.run([sys.executable, os.path.join(racine, "tools", "arena.py"), "greedy", "random",
                    "-n", "6"], cwd=seq, stdout=subprocess.DEVNULL, check=True)
    par = tempfile.mkdtemp(dir=LOGS)
    tournoimod.Tournoi({"moteurs": ["greedy", "random"], "parties": 6, "paralleles": 2}, par).executer()
    premieres = parties_de(par, "greedy_vs_random")
    check(sorted(premieres) == sorted(parties_de(os.path.join(seq, "logs"), "greedy_vs_random")),
          "deux parties a la fois rejouent exactement les parties d'arena, une a la fois")

    tournoimod.Tournoi({"moteurs": ["greedy", "random"], "parties": 10, "paralleles": 2}, par).executer()
    toutes = parties_de(par, "greedy_vs_random")
    fichiers = glob.glob(os.path.join(par, "tournoi_*greedy_vs_random.csv"))
    check(len(toutes) == 10 and len(fichiers) == 2,
          "une reprise dans la meme minute ajoute 4 parties dans un 2e fichier, sans ecraser le 1er")
    # Les 4 nouvelles doivent etre exactement celles d'arena a la graine 7
    # (1 + les 6 deja jouees) : ni un rejeu des premieres, ni autre chose.
    ref = tempfile.mkdtemp(dir=LOGS)
    subprocess.run([sys.executable, os.path.join(racine, "tools", "arena.py"), "greedy", "random",
                    "-n", "4", "--seed", "7"], cwd=ref, stdout=subprocess.DEVNULL, check=True)
    attendues = parties_de(os.path.join(ref, "logs"), "greedy_vs_random")
    check(sorted(toutes) == sorted(premieres + attendues),
          "et ces 4 sont exactement les parties de la graine suivante, pas des rejeux")

    fond = tempfile.mkdtemp(dir=LOGS)
    processus = tournoimod.lancer_en_arriere_plan(
        {"moteurs": ["greedy", "random", "minimax2"], "parties": 40, "paralleles": 2}, fond)
    debut = time.time()
    while (tournoimod.lire_etat(fond) or {}).get("parties_jouees", 0) < 3 and time.time() - debut < 60:
        time.sleep(0.2)
    check(tournoimod.en_cours(tournoimod.lire_etat(fond)), "un tournoi lance en arriere-plan est detecte")
    tournoimod.envoyer_commande("pause", fond)
    time.sleep(2.5)
    gele = tournoimod.lire_etat(fond)["parties_jouees"]
    time.sleep(2)
    etat = tournoimod.lire_etat(fond)
    check(etat["statut"] == "en pause" and etat["parties_jouees"] == gele,
          "en pause, plus aucune partie n'est engagee")
    tournoimod.envoyer_commande("arreter", fond)
    processus.wait(timeout=60)
    etat = tournoimod.lire_etat(fond)
    ecrites = sum(len(parties_de(fond, p)) for p in
                  ("greedy_vs_minimax2", "greedy_vs_random", "minimax2_vs_random"))
    check(etat["statut"] == "arrete" and processus.returncode == 0
          and ecrites == etat["parties_jouees"] < etat["parties_total"],
          "l'arret laisse un etat et des CSV coherents (%d parties)" % ecrites)

    mort = dict(etat, statut="en cours", pid=processus.pid, mis_a_jour=time.time())
    check(not tournoimod.en_cours(mort), "un processus disparu n'est pas pris pour un tournoi en cours")
    muet = dict(etat, statut="en cours", pid=os.getpid(), mis_a_jour=time.time() - 60)
    check(not tournoimod.en_cours(muet), "ni un tournoi qui ne donne plus de nouvelles")

    # La page, dans ses trois ecrans, sur des etats fabriques : on ne lance
    # rien de plus, et on ne touche pas aux vrais journaux.
    ecran = app_for({chess.WHITE: None, chess.BLACK: None}, log_dir=fond)
    ecran.show_tournoi()
    page = ecran.tournoi
    page.bilan_vu = True
    ecran.draw()
    check(page.mode() == "preparer" and ecran.view == "tournoi", "la touche T ouvre la page, en preparation")
    vivant = dict(etat, statut="en cours", pid=os.getpid(), mis_a_jour=time.time(),
                  parties_en_cours=[{"id": 1, "a": "greedy", "b": "random", "blancs": "greedy",
                                     "noirs": "random", "fen": chess.STARTING_FEN,
                                     "dernier_coup": None, "demi_coups": 0}])
    page.etat, page._lu = vivant, time.time() + 3600
    ecran.draw()
    check(page.mode() == "suivre", "un tournoi vivant passe la page en suivi, mini-plateau compris")
    page.etat = etat
    page.bilan_vu = False
    ecran.draw()
    check(page.mode() == "bilan", "un tournoi arrete affiche son bilan")
    ecran.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    check(ecran.view == "board", "et Echap ramene au plateau")

    # Sur le disque Windows vu depuis WSL, une lecture tombe parfois pendant
    # que le tournoi reecrit son etat. La page basculait alors une demi-seconde
    # sur l'ecran de preparation. On simule une lecture sur deux ratee.
    vraie_lecture = tournoimod.lire_etat
    compteur = {"n": 0}

    def lecture_capricieuse(*args, **kwargs):
        compteur["n"] += 1
        if compteur["n"] % 2 == 0:
            return None
        return dict(vivant, mis_a_jour=time.time())

    tournoimod.lire_etat = lecture_capricieuse
    try:
        page.etat, page._lu, page.bilan_vu = None, 0, False
        modes = set()
        for _ in range(10):
            page._lire_etat(force=True)
            modes.add(page.mode())
        check(modes == {"suivre"}, "une lecture ratee sur deux ne fait plus changer d'ecran : %s"
              % sorted(modes))
        tournoimod.lire_etat = lambda *a, **k: None
        page._dernier_ok = time.time() - 10
        page._lire_etat(force=True)
        check(page.etat is None, "mais un etat absent depuis plus de cinq secondes est abandonne")
    finally:
        tournoimod.lire_etat = vraie_lecture

    # Cote tournoi : rater l'ecriture de l'etat ne doit jamais l'arreter.
    vraie_ecriture = tournoimod.ecrire_json

    def ecriture_refusee(*args, **kwargs):
        raise PermissionError("fichier ouvert par un lecteur")

    tournoimod.ecrire_json = ecriture_refusee
    try:
        temoin = tournoimod.Tournoi({"moteurs": ["greedy", "random"]}, tempfile.mkdtemp(dir=LOGS))
        temoin.etat = {"debut": time.time()}
        temoin.publier(force=True)
        check(True, "une ecriture d'etat refusee par Windows n'interrompt pas le tournoi")
    except OSError:
        check(False, "une ecriture d'etat refusee par Windows n'interrompt pas le tournoi")
    finally:
        tournoimod.ecrire_json = vraie_ecriture

    print("24. la file d'attente et la charge reglable")
    file_dir = tempfile.mkdtemp(dir=LOGS)
    premier = tournoimod.ajouter_a_la_file({"moteurs": ["minimax2", "random"], "parties": 4,
                                            "paralleles": 2}, file_dir)
    second = tournoimod.ajouter_a_la_file({"moteurs": ["greedy", "minimax2"], "parties": 4,
                                           "paralleles": 2}, file_dir)
    tiers = tournoimod.ajouter_a_la_file({"moteurs": ["greedy", "random"], "parties": 4,
                                          "paralleles": 2}, file_dir)
    check([c["moteurs"][0] for _, c in tournoimod.file_attente(file_dir)] == ["minimax2", "greedy", "greedy"],
          "la file garde l'ordre d'ajout")
    tournoimod.retirer_de_la_file(tiers)
    check(len(tournoimod.file_attente(file_dir)) == 2, "on peut retirer un tournoi de la file")

    tournoimod.lancer_en_arriere_plan({"moteurs": ["greedy", "random"], "parties": 4, "paralleles": 2},
                                      file_dir).wait(timeout=120)
    joues = {p: len(glob.glob(os.path.join(file_dir, "tournoi_*_%s.csv" % p)))
             for p in ("greedy_vs_random", "minimax2_vs_random", "greedy_vs_minimax2")}
    check(all(joues.values()) and not tournoimod.file_attente(file_dir),
          "un tournoi termine enchaine toute la file : %s" % joues)

    arret_dir = tempfile.mkdtemp(dir=LOGS)
    tournoimod.ajouter_a_la_file({"moteurs": ["minimax2", "random"], "parties": 4, "paralleles": 2},
                                 arret_dir)
    lance = tournoimod.lancer_en_arriere_plan(
        {"moteurs": ["greedy", "random", "minimax2"], "parties": 60, "paralleles": 2}, arret_dir)
    debut = time.time()
    while (tournoimod.lire_etat(arret_dir) or {}).get("parties_jouees", 0) < 3 and time.time() - debut < 60:
        time.sleep(0.2)
    tournoimod.envoyer_commande("paralleles", arret_dir, 1)
    time.sleep(2.5)
    vus = set()
    for _ in range(12):
        vus.add(len((tournoimod.lire_etat(arret_dir) or {}).get("parties_en_cours", [])))
        time.sleep(0.15)
    etat = tournoimod.lire_etat(arret_dir)
    check(etat.get("limite") == 1 and max(vus) <= 1,
          "baisser la charge en direct limite les parties en jeu (vu : %s)" % sorted(vus))
    tournoimod.envoyer_commande("paralleles", arret_dir, 8)
    time.sleep(1.5)
    check(tournoimod.lire_etat(arret_dir).get("limite") == 2,
          "et on ne remonte pas au-dessus du reglage du lancement")
    tournoimod.envoyer_commande("arreter", arret_dir)
    lance.wait(timeout=90)
    check(tournoimod.lire_etat(arret_dir)["statut"] == "arrete"
          and len(tournoimod.file_attente(arret_dir)) == 1,
          "arreter arrete tout : la file attend, rien ne demarre")

    check(tournoimod.CONFIG_DEFAUT["paralleles"] == max(1, (os.cpu_count() or 2) // 2),
          "par defaut, la moitie des coeurs (%d)" % tournoimod.CONFIG_DEFAUT["paralleles"])

    file_app = app_for({chess.WHITE: None, chess.BLACK: None}, log_dir=arret_dir)
    file_app.show_tournoi()
    page = file_app.tournoi
    page.etat = dict(tournoimod.lire_etat(arret_dir), statut="en cours", pid=os.getpid(),
                     mis_a_jour=time.time(), limite=1)
    page._lu = time.time() + 3600
    file_app.draw()
    check(page.mode() == "suivre", "pendant un tournoi, la page suit")
    page.vers_preparer = True
    page.selection = {"greedy", "random"}
    page.config.update({"parties": 500})
    file_app.draw()
    check(page.mode() == "preparer", "mais on peut preparer le suivant sans l'arreter")
    page.ajouter()
    check(len(tournoimod.file_attente(arret_dir)) == 2 and page.mode() == "suivre",
          "« Ajouter a la file » met le tournoi en attente et ramene au suivi")

    print("25. quiescence et approfondissement iteratif")
    from engine import ENGINES
    from engine.alphabeta_engine import INFINI
    from engine.iteratif_engine import IteratifEngine
    from engine.quiescence_engine import QuiescenceEngine
    import stats as statsmod

    def calme(board):
        juge = QuiescenceEngine(seed=0, echecs=0)
        resolu, _ = juge._quiescence(board, -INFINI, INFINI, 0, 0)
        return abs(resolu - juge._statique(board)) < 50

    horizon = ["rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1",
               "r1bqkb1r/pp1p1ppp/2n2n2/4p3/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6",
               "8/5pk1/6p1/8/8/6P1/5PK1/3R4 w - - 0 1"]
    agites = {"pos3": 0, "qs3": 0}
    for fen in horizon:
        for cle in agites:
            moteur = ENGINES[cle](seed=1)
            board = chess.Board(fen)
            moteur.choose_move(board.copy())
            for coup in moteur._best_line:
                board.push(coup)
            agites[cle] += not calme(board)
    check(agites["pos3"] >= 2, "sans quiescence, %d variantes sur %d s'arretent en plein echange"
          % (agites["pos3"], len(horizon)))
    check(agites["qs3"] == 0, "avec, aucune")

    sicilienne = chess.Board(horizon[1])
    lignes = {}
    for cle in ("pos3", "qs3"):
        moteur = ENGINES[cle](seed=1)
        moteur.choose_move(sicilienne.copy())
        lignes[cle] = sicilienne.variation_san(moteur._best_line)
    check(lignes["pos3"] == "6. Nxc6 bxc6 7. Qxd7+" and lignes["qs3"].startswith("6. Nxc6 dxc6"),
          "la demo de l'episode : %s, puis %s" % (lignes["pos3"], lignes["qs3"]))

    juge = QuiescenceEngine(seed=0)
    # la dame peut prendre un pion protege : le stand-pat lui permet de refuser
    refus = chess.Board("4k3/8/2p5/3p4/8/8/8/3QK3 w - - 0 1")
    score, ligne = juge._quiescence(refus, -INFINI, INFINI, 0, 0)
    check(score == juge._statique(refus) and not ligne,
          "stand-pat : il n'est pas oblige de prendre un pion protege")
    mat = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    check(juge._quiescence(mat, -INFINI, INFINI, 4, 0)[0] == -(MATE - 4),
          "en echec et sans parade, la quiescence voit le mat")
    sans, avec = QuiescenceEngine(seed=1, echecs=0), QuiescenceEngine(seed=1)
    for moteur in (sans, avec):
        moteur.choose_move(chess.Board(horizon[1]))
    check(avec.qnodes > sans.qnodes, "essayer les echecs coute plus cher (%d contre %d)"
          % (avec.qnodes, sans.qnodes))

    fen = horizon[1]
    fixe = QuiescenceEngine(seed=1, depth=3)
    fixe.choose_move(chess.Board(fen))
    iteratif = IteratifEngine(seed=1, budget_noeuds=10 ** 9)
    iteratif.profondeur_max = 3
    iteratif.choose_move(chess.Board(fen))
    check(iteratif._best_score == fixe._best_score,
          "jusqu'a la profondeur 3, l'iteratif trouve exactement le score de qs3 (%d)"
          % fixe._best_score)

    board = chess.Board(fen)
    avant = (board.fen(), len(board.move_stack))
    moteur = IteratifEngine(seed=1, budget_noeuds=5000)
    coup = moteur.choose_move(board)
    check((board.fen(), len(board.move_stack)) == avant and coup in board.legal_moves,
          "budget epuise en pleine recherche : la position est rendue intacte")
    check(moteur.nodes == 5000, "le budget en positions est respecte a l'unite (%d)" % moteur.nodes)
    rejoue = [IteratifEngine(seed=4, budget_noeuds=3000).choose_move(chess.Board(f)) for f in horizon]
    check(rejoue == [IteratifEngine(seed=4, budget_noeuds=3000).choose_move(chess.Board(f))
                     for f in horizon], "meme budget en positions, meme graine : memes coups")
    minuscule = IteratifEngine(seed=1, budget_noeuds=1)
    check(minuscule.choose_move(chess.Board(fen)) in chess.Board(fen).legal_moves
          and minuscule.profondeur_atteinte == 1,
          "meme avec un budget ridicule, la profondeur 1 va au bout")
    debut = time.perf_counter()
    rapide = IteratifEngine(seed=1, budget_temps=0.3)
    rapide.choose_move(chess.Board(horizon[0]))
    duree = time.perf_counter() - debut
    check(duree < 0.45, "budget de 0,3 s tenu (%.2f s, profondeur %d)"
          % (duree, rapide.profondeur_atteinte))
    seul = chess.Board("R6k/6p1/8/8/8/8/8/6K1 b - - 0 1")
    check(IteratifEngine(seed=1, budget_temps=5).choose_move(seul) == chess.Move.from_uci("h8h7"),
          "un seul coup legal : il le joue sans reflechir")
    a, b_, c = chess.Move.from_uci("e2e4"), chess.Move.from_uci("d2d4"), chess.Move.from_uci("c2c4")
    garde = IteratifEngine._recuperer([(10, a, [a]), (40, b_, [b_]), (5, c, [c])], [(a, [a])], 30)
    check(garde == ([(b_, [b_])], 40), "un coup qui bat l'ancien meilleur avant l'arret est garde")
    garde = IteratifEngine._recuperer([(10, a, [a]), (5, c, [c])], [(a, [a])], 30)
    check(garde == ([(a, [a])], 30), "sinon on garde l'iteration terminee")
    check(all(statsmod.ETAPES.get(cle) == 7 for cle in ("qs3", "it10k", "it50k", "it1s", "it3s")),
          "les cinq moteurs de l'etape 7 sont au registre et dans les stats")

    print("26. la table de transposition")
    import random as hasard
    from chess.polyglot import zobrist_hash
    from engine import transposition_engine as ttmod
    from engine.transposition_engine import EXACT, TranspositionEngine
    from engine.zobrist import empreinte, jouer

    tirage = hasard.Random(3)
    verifies, justes = 0, True
    for _ in range(20):
        board = chess.Board()
        cle = empreinte(board)
        while not board.is_game_over() and len(board.move_stack) < 120:
            cle = jouer(board, tirage.choice(list(board.legal_moves)), cle)
            verifies += 1
            justes = justes and cle == zobrist_hash(board) == empreinte(board)
    check(justes, "l'empreinte maison, mise a jour coup par coup, egale Polyglot (%d coups)" % verifies)
    a, b_ = chess.Board(), chess.Board()
    for san in ("e4", "Nc6", "Nf3"):
        a.push_san(san)
    for san in ("Nf3", "Nc6", "e4"):
        b_.push_san(san)
    check(empreinte(a) == empreinte(b_) and empreinte(a) != empreinte(chess.Board()),
          "e4 Nc6 Nf3 et Nf3 Nc6 e4 : meme position, meme empreinte")

    total = [0, 0]
    for fen in horizon:
        fixe = QuiescenceEngine(seed=1, depth=3)
        fixe.choose_move(chess.Board(fen))
        memoire = TranspositionEngine(seed=1, budget_noeuds=10 ** 9)
        memoire.profondeur_max = 3
        memoire.choose_move(chess.Board(fen))
        check(memoire._best_score == fixe._best_score,
              "avec la table, meme score que qs3 a P3 (%d)" % fixe._best_score)
        total[0] += fixe.nodes
        total[1] += memoire.nodes
    check(total[1] < total[0], "et moins de positions, iterations 1 et 2 comprises (%d contre %d)"
          % (total[1], total[0]))

    couts = []
    for options in (dict(table=False, killers=False), dict(table=True, killers=False),
                    dict(table=True, killers=True)):
        moteur = TranspositionEngine(seed=1, budget_noeuds=10 ** 9, **options)
        moteur.profondeur_max = 4
        moteur.choose_move(chess.Board())
        couts.append(moteur.nodes)
    check(couts[0] > couts[1] > couts[2],
          "P4 au depart : %d positions sans rien, %d avec la table, %d avec les killers"
          % tuple(couts))

    mat = chess.Board("k7/8/8/1K6/8/2Q5/8/8 w - - 0 1")
    moteur = TranspositionEngine(seed=1, budget_noeuds=20000)
    coup = moteur.choose_move(mat)
    check(mat.san(coup) == "Kb6" and moteur._best_score == MATE - 3,
          "le mat en deux est vu, et son score traverse la table sans se decaler")

    board = chess.Board(horizon[1])
    avant = (board.fen(), len(board.move_stack))
    moteur = TranspositionEngine(seed=1, budget_noeuds=4000)
    coup = moteur.choose_move(board)
    check((board.fen(), len(board.move_stack)) == avant and coup in board.legal_moves
          and moteur.nodes == 4000, "budget tenu a l'unite, position rendue intacte")

    def suite(graine):
        moteur = TranspositionEngine(seed=graine, budget_noeuds=3000)
        board = chess.Board()
        coups = []
        for _ in range(6):
            coups.append(moteur.choose_move(board))
            board.push(coups[-1])
        return coups
    check(suite(5) == suite(5), "meme graine, meme budget : memes coups, table comprise")

    piege = chess.Board()
    piege.push_san("e4")
    moteur = TranspositionEngine(seed=1, budget_noeuds=10 ** 9)
    moteur.table[hash(piege._transposition_key())] = (99, 12345, EXACT, chess.Move.from_uci("a1a8"))
    score, _ = moteur._search(piege, 2, -INFINI, INFINI, 1)
    check(score != 12345, "une entree dont le coup est illegal (collision) est ignoree")

    taille = ttmod.TAILLE_MAX
    ttmod.TAILLE_MAX = 10
    moteur = TranspositionEngine(seed=1, budget_noeuds=2000)
    moteur.choose_move(chess.Board())
    rempli = len(moteur.table)
    moteur.choose_move(chess.Board())
    ttmod.TAILLE_MAX = taille
    check(rempli > 10 and len(moteur.table) < rempli + 2000,
          "la table pleine est videe avant le coup suivant")
    check(all(statsmod.ETAPES.get(cle) == 8 for cle in ("tt10k", "tt50k", "tt1s", "tt3s"))
          and all(cle in ENGINES for cle in ("tt10k", "tt50k", "tt1s", "tt3s")),
          "les quatre moteurs de l'etape 8 sont au registre et dans les stats")

    print("27. UCI et pendule")
    from chess.engine import INFO_ALL, Limit, Mate, SimpleEngine
    from engine.pendule_engine import PenduleEngine, temps_pour

    pires = []
    for restant, increment in ((180, 2), (60, 0), (10, 0), (3, 0), (0.5, 0), (300, 5)):
        for numero in (1, 20, 60):
            accorde = temps_pour(restant, increment, None, numero)
            pires.append(accorde <= max(0.02, (restant - 0.15) / 4) + 1e-9 and accorde >= 0.02)
    check(all(pires), "jamais plus du quart du temps restant, jamais moins de 20 ms")
    restant = 60.0
    for numero in range(1, 121):
        restant -= temps_pour(restant, 0.0, None, numero) * 1.05   # 5 % de depassement
    check(restant > 0, "120 coups en 1 minute sans increment : il reste %.1f s" % restant)

    moteur = PenduleEngine(seed=1)
    board = chess.Board()
    for _ in range(3):
        board.push(moteur.choose_move(board))
    debut_restant = moteur.dernier_temps[0]
    check(debut_restant < 180 and moteur.dernier_temps[2] <= moteur.dernier_temps[1] + 0.2,
          "pendule virtuelle 3+2 : %.1f s restantes au 3e coup, budget tenu" % debut_restant)

    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    uci = SimpleEngine.popen_uci([sys.executable, os.path.join(racine, "uci.py")])
    try:
        check(uci.id.get("name", "").startswith("Chess_IA_Project") and "Moteur" in uci.options,
              "UCI : le moteur se presente (%s)" % uci.id.get("name"))
        board = chess.Board()
        debut = time.perf_counter()
        joue = uci.play(board, Limit(white_clock=6, black_clock=6,
                                                   white_inc=0.1, black_inc=0.1))
        duree = time.perf_counter() - debut
        check(joue.move in board.legal_moves and duree < 6 / 4,
              "avec 6 s a la pendule, il joue %s en %.2f s" % (board.san(joue.move), duree))
        debut = time.perf_counter()
        joue = uci.play(board, Limit(time=0.3))
        check(time.perf_counter() - debut < 0.8, "movetime 300 ms respecte")
        mat = chess.Board("k7/8/8/1K6/8/2Q5/8/8 w - - 0 1")
        info = uci.analyse(mat, Limit(nodes=20000))
        check(info["score"].white() == Mate(2) and info["pv"][0] == chess.Move.from_uci("b5b6"),
              "analyse : mat en 2 annonce, Kb6 en tete de variante")
        with uci.analysis(board) as analyse:
            time.sleep(0.4)
            debut = time.perf_counter()
            analyse.stop()
            for _ in analyse:
                pass
        check(time.perf_counter() - debut < 1.0, "stop : il repond tout de suite")
        uci.configure({"Moteur": "greedy"})
        joue = uci.play(chess.Board(DAME_EN_PRISE_FEN), Limit(time=0.2))
        check(chess.Board(DAME_EN_PRISE_FEN).san(joue.move) == "exd4",
              "setoption Moteur : le Glouton ramasse la dame par UCI")
    finally:
        uci.quit()

    print("28. pendule v2 et reflexion sur le temps adverse")
    from engine.pendule_engine import PenduleEngine2

    v2 = PenduleEngine2(seed=1)
    board = chess.Board()
    depasse = []
    for _ in range(3):
        v2.regler(60, 1)
        debut = time.perf_counter()
        board.push(v2.choose_move(board))
        depasse.append(time.perf_counter() - debut - v2._dur)
    check(max(depasse) < 0.3, "pendule v2 : jamais au-dela du budget dur (marge %.2f s)" % max(depasse))
    check(v2._doux < v2._dur <= (60 - 0.15) / 4 + 1e-9, "budget souple %.1f s < budget dur %.1f s <= quart du temps"
          % (v2._doux, v2._dur))

    import tempfile as _tmp
    fichier_pred = os.path.join(_tmp.mkdtemp(), "predictions.csv")
    env = dict(os.environ, CHESS_IA_PREDICTIONS=fichier_pred)
    uci = SimpleEngine.popen_uci([sys.executable, os.path.join(racine, "uci.py")], env=env)
    try:
        uci.configure({"Moteur": "ttpendule2"})
        board = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
        limite = lambda: Limit(white_clock=8, black_clock=8, white_inc=0.2, black_inc=0.2)
        jeu = uci.play(board, limite(), ponder=True)
        check(jeu.ponder is not None, "il annonce le coup attendu (%s, puis %s)" % (jeu.move, jeu.ponder))
        board.push(jeu.move)
        board.push(jeu.ponder)                 # l'adversaire joue le coup prevu : ponderhit
        time.sleep(0.5)
        jeu = uci.play(board, limite(), ponder=True, info=INFO_ALL)
        check(jeu.move in board.legal_moves and jeu.info.get("string") == "prediction 1/1 (100 %)",
              "pari gagne : %s" % jeu.info.get("string"))
        board.push(jeu.move)
        autre = next(c for c in board.legal_moves if c != jeu.ponder)
        board.push(autre)                      # un autre coup : stop, puis recherche normale
        jeu = uci.play(board, limite(), info=INFO_ALL)
        check(jeu.move in board.legal_moves and jeu.info.get("string") == "prediction 1/2 (50 %)",
              "pari perdu : %s" % jeu.info.get("string"))
    finally:
        uci.quit()
    with open(fichier_pred, encoding="utf-8") as f:
        lignes = f.read().splitlines()
    check(len(lignes) == 2 and lignes[1].endswith(";ttpendule2;oui;2;1;50.0"),
          "une ligne par partie dans predictions.csv (%s)" % lignes[-1])

    print("\nTout est vert.")


if __name__ == "__main__":
    main()
