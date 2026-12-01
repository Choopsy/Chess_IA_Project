"""Dessine l'arbre de recherche du minimax, calcule par le vrai moteur.

    python tools/tree_shot.py [dossier_de_sortie]

La position est celle du piege de l'episode 3 : les noirs peuvent gagner un pion
avec leur dame. Glouton v1 le prenait. Ici on voit l'etage du dessous, celui qui
lui manquait -- et pourquoi le coup est rejete.

Rien n'est ecrit a la main : les scores viennent de `MinimaxEngine._negamax`,
exactement la fonction qui tourne en partie.
"""

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import chess
import pygame

from engine import AlphaBetaEngine, MinimaxDepth2
from ui import theme
from ui.pieces import piece_surface, preload

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "shots")
FEN = "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"
COUPS = ["Na6", "Qxc2", "Qxb2", "Qb6"]   # 4 coups choisis parmi les 43 legaux
REPONSES = 3                              # meilleures reponses blanches montrees

CANVAS = (1920, 1080)
BACKDROP = (14, 16, 20)
CARD = (32, 35, 42)
CARD_SOFT = (42, 46, 56)
LINE = (70, 77, 92)
SQUARE = 22


def collect():
    """Fait tourner le vrai moteur et renvoie l'arbre."""
    board = chess.Board(FEN)
    engine = MinimaxDepth2(seed=1)
    branches = []
    for san in COUPS:
        move = board.parse_san(san)
        board.push(move)
        replies = []
        for reply in board.legal_moves:
            board.push(reply)
            score, _ = engine._negamax(board, 0, 2)  # score du point de vue des noirs
            board.pop()
            replies.append((board.san(reply), score))
        board.pop()
        replies.sort(key=lambda item: item[1])       # les blancs minimisent
        branches.append({"san": san, "score": replies[0][1], "replies": replies[:REPONSES]})
    total = board.legal_moves.count()
    best = max(branch["score"] for branch in branches)
    return board, branches, best, total


def collect_elague():
    """Le meme arbre, mais en appliquant l'elagage sur les coups affiches.

    On simule l'alpha-beta sur ces quatre coups seulement : les scores et les
    coupures sont ceux du vrai moteur, la vue est simplement restreinte.
    """
    board = chess.Board(FEN)
    engine = AlphaBetaEngine(seed=1, depth=2)
    moves = [board.parse_san(san) for san in COUPS]
    moves.sort(key=lambda move: -AlphaBetaEngine._move_score(board, move))

    alpha = None
    branches = []
    for move in moves:
        san_move = board.san(move)
        board.push(move)
        reponses = engine._ordered(board)
        examinees, meilleur, coupe = [], None, 0
        for index, reponse in enumerate(reponses):
            san = board.san(reponse)
            board.push(reponse)
            score, _ = engine._search(board, 0, -10 ** 9, 10 ** 9, 2)
            board.pop()
            examinees.append((san, score))
            meilleur = score if meilleur is None else min(meilleur, score)
            if alpha is not None and meilleur <= alpha:
                coupe = len(reponses) - index - 1
                break
        board.pop()
        branches.append({"san": san_move, "score": meilleur, "replies": examinees,
                         "coupees": coupe, "alpha": alpha})
        if alpha is None or meilleur > alpha:
            alpha = meilleur
    return board, branches, alpha


def pions(score):
    return "%+.2f" % (score / 100)


def draw_board(surface, board, x, y):
    for square in chess.SQUARES:
        file, rank = chess.square_file(square), chess.square_rank(square)
        rect = pygame.Rect(x + file * SQUARE, y + (7 - rank) * SQUARE, SQUARE, SQUARE)
        light = (file + rank) % 2 == 1
        surface.fill(theme.LIGHT_SQ if light else theme.DARK_SQ, rect)
        piece = board.piece_at(square)
        if piece:
            surface.blit(piece_surface(piece, SQUARE), rect)
    pygame.draw.rect(surface, LINE, (x - 1, y - 1, SQUARE * 8 + 2, SQUARE * 8 + 2), width=1)


def elbow(surface, start, end, milieu):
    pygame.draw.line(surface, LINE, start, (start[0], milieu), 2)
    pygame.draw.line(surface, LINE, (start[0], milieu), (end[0], milieu), 2)
    pygame.draw.line(surface, LINE, (end[0], milieu), end, 2)


def rendre_elague(board, branches, meilleur):
    surface = pygame.Surface(CANVAS)
    surface.fill(BACKDROP)
    examinees = sum(len(b["replies"]) for b in branches)
    coupees = sum(b["coupees"] for b in branches)

    theme.text(surface, "Le même arbre, avec l'élagage alpha-bêta",
               (60, 44), 32, theme.TEXT, bold=True)
    theme.text(surface, "Les coups sont examinés dans l'ordre du moteur : les captures d'abord. "
                        "Dès qu'une réponse suffit à condamner un coup, on s'arrête.",
               (60, 88), 19, theme.TEXT_DIM)

    root = pygame.Rect(0, 0, 560, 236)
    root.midtop = (CANVAS[0] // 2, 140)
    pygame.draw.rect(surface, CARD, root, border_radius=14)
    pygame.draw.rect(surface, LINE, root, width=1, border_radius=14)
    draw_board(surface, board, root.x + 28, root.y + 30)
    tx = root.x + 28 + SQUARE * 8 + 32
    theme.text(surface, "Trait aux noirs", (tx, root.y + 36), 22, theme.TEXT, bold=True)
    theme.text(surface, "%d réponses examinées" % examinees, (tx, root.y + 76), 17, theme.TEXT)
    theme.text(surface, "%d jamais regardées" % coupees, (tx, root.y + 100), 17, theme.BAD)
    theme.text(surface, "Résultat identique :", (tx, root.y + 142), 16, theme.TEXT_DIM)
    theme.text(surface, pions(meilleur), (tx, root.y + 166), 26, theme.GOOD, bold=True)

    largeur, gap, top = 400, 66, 420
    for index, branch in enumerate(branches):
        x = 60 + index * (largeur + gap)
        gagnant = branch["score"] == meilleur
        accent = theme.GOOD if gagnant else theme.BAD
        card = pygame.Rect(x, top, largeur, 104)
        elbow(surface, (root.centerx, root.bottom), (card.centerx, card.top), top - 40)
        pygame.draw.rect(surface, CARD, card, border_radius=12)
        pygame.draw.rect(surface, accent if gagnant else LINE, card,
                         width=2 if gagnant else 1, border_radius=12)
        theme.text(surface, branch["san"], (card.x + 22, card.y + 18), 30, theme.TEXT, bold=True)
        theme.text(surface, pions(branch["score"]), (card.right - 22, card.y + 22), 28,
                   accent, bold=True, anchor="topright")
        seuil = "premier coup examiné" if branch["alpha"] is None else "à battre : %s" % pions(branch["alpha"])
        theme.text(surface, seuil, (card.x + 22, card.y + 64), 16, theme.TEXT_DIM)

        spine = card.x + 26
        rows_top = card.bottom + 44
        lignes = branch["replies"][:3]
        total_lignes = len(lignes) + (1 if branch["coupees"] else 0)
        pygame.draw.line(surface, LINE, (card.centerx, card.bottom), (card.centerx, card.bottom + 22), 2)
        pygame.draw.line(surface, LINE, (card.centerx, card.bottom + 22), (spine, card.bottom + 22), 2)
        pygame.draw.line(surface, LINE, (spine, card.bottom + 22),
                         (spine, rows_top + (total_lignes - 1) * 76 + 31), 2)

        for row, (san, score) in enumerate(lignes):
            rect = pygame.Rect(x + 44, rows_top + row * 76, largeur - 44, 62)
            pygame.draw.line(surface, LINE, (spine, rect.centery), (rect.x, rect.centery), 2)
            decisive = row == 0
            pygame.draw.rect(surface, CARD_SOFT if decisive else CARD, rect, border_radius=10)
            if decisive:
                pygame.draw.rect(surface, accent, (rect.x, rect.y, 4, rect.height),
                                 border_top_left_radius=10, border_bottom_left_radius=10)
            theme.text(surface, san, (rect.x + 20, rect.centery), 21,
                       theme.TEXT if decisive else theme.TEXT_DIM, bold=decisive, anchor="midleft")
            theme.text(surface, pions(score), (rect.right - 20, rect.centery), 21,
                       accent if decisive else theme.TEXT_DIM, bold=decisive, anchor="midright")

        if branch["coupees"]:
            rect = pygame.Rect(x + 44, rows_top + len(lignes) * 76, largeur - 44, 62)
            pygame.draw.line(surface, LINE, (spine, rect.centery), (rect.x, rect.centery), 2)
            pygame.draw.rect(surface, (34, 30, 32), rect, border_radius=10)
            pygame.draw.rect(surface, theme.BAD, rect, width=1, border_radius=10)
            theme.text(surface, "%d réponses coupées" % branch["coupees"],
                       (rect.x + 20, rect.centery), 20, theme.BAD, bold=True, anchor="midleft")
            pygame.draw.line(surface, theme.BAD, (rect.x + 14, rect.centery + 16),
                             (rect.right - 14, rect.centery + 16), 1)

    y = 900
    pygame.draw.line(surface, LINE, (60, y - 24), (CANVAS[0] - 60, y - 24), 1)
    theme.text(surface, "Une seule réponse suffit à condamner un coup : inutile de regarder "
                        "les autres. Le score final est le même qu'à l'étape 4.",
               (60, y), 20, theme.TEXT)
    theme.text(surface, "Sur la recherche complète — les 43 coups, pas seulement ces quatre — "
                        "le minimax examine 35 194 positions, l'alpha-bêta trié 1 894.",
               (60, y + 32), 18, theme.TEXT_DIM)
    theme.text(surface, "Même coup joué, même évaluation, dix-huit fois moins de travail.",
               (60, y + 60), 18, theme.TEXT_DIM)

    chemin = os.path.join(OUT, "25_arbre_elague.png")
    pygame.image.save(surface, chemin)
    print("->", os.path.basename(chemin))


def main():
    pygame.init()
    pygame.display.set_mode((10, 10))
    preload(SQUARE)
    os.makedirs(OUT, exist_ok=True)

    board, branches, best, total = collect()
    surface = pygame.Surface(CANVAS)
    surface.fill(BACKDROP)

    theme.text(surface, "Minimax, profondeur 2 : ce que le moteur calcule avant de jouer",
               (60, 44), 32, theme.TEXT, bold=True)
    theme.text(surface, "%d des %d coups légaux des noirs. Sous chacun, les %d meilleures "
                        "réponses des blancs." % (len(COUPS), total, REPONSES),
               (60, 88), 19, theme.TEXT_DIM)

    # --- la position de depart -------------------------------------------
    root = pygame.Rect(0, 0, 560, 236)
    root.midtop = (CANVAS[0] // 2, 140)
    pygame.draw.rect(surface, CARD, root, border_radius=14)
    pygame.draw.rect(surface, LINE, root, width=1, border_radius=14)
    draw_board(surface, board, root.x + 28, root.y + 30)
    tx = root.x + 28 + SQUARE * 8 + 32
    theme.text(surface, "Trait aux noirs", (tx, root.y + 36), 22, theme.TEXT, bold=True)
    theme.text(surface, "Leur dame peut gagner un pion.", (tx, root.y + 70), 16, theme.TEXT_DIM)
    theme.text(surface, "Glouton v1 le prenait.", (tx, root.y + 92), 16, theme.TEXT_DIM)
    theme.text(surface, "Les noirs retiennent", (tx, root.y + 142), 16, theme.TEXT_DIM)
    theme.text(surface, "le maximum : %s" % pions(best), (tx, root.y + 166), 26, theme.GOOD, bold=True)

    # --- les branches -----------------------------------------------------
    width, gap, top = 400, 66, 420
    for index, branch in enumerate(branches):
        x = 60 + index * (width + gap)
        gagnant = branch["score"] == best
        accent = theme.GOOD if gagnant else theme.BAD
        card = pygame.Rect(x, top, width, 104)
        elbow(surface, (root.centerx, root.bottom), (card.centerx, card.top), top - 40)

        pygame.draw.rect(surface, CARD, card, border_radius=12)
        pygame.draw.rect(surface, accent if gagnant else LINE, card,
                         width=2 if gagnant else 1, border_radius=12)
        theme.text(surface, branch["san"], (card.x + 22, card.y + 18), 30, theme.TEXT, bold=True)
        theme.text(surface, pions(branch["score"]), (card.right - 22, card.y + 22), 28,
                   accent, bold=True, anchor="topright")
        theme.text(surface, "pire suite : %s" % branch["replies"][0][0],
                   (card.x + 22, card.y + 64), 16, theme.TEXT_DIM)

        spine = card.x + 26
        rows_top = card.bottom + 44
        pygame.draw.line(surface, LINE, (card.centerx, card.bottom),
                         (card.centerx, card.bottom + 22), 2)
        pygame.draw.line(surface, LINE, (card.centerx, card.bottom + 22), (spine, card.bottom + 22), 2)
        last = rows_top + (len(branch["replies"]) - 1) * 76 + 31
        pygame.draw.line(surface, LINE, (spine, card.bottom + 22), (spine, last), 2)

        for row, (san, score) in enumerate(branch["replies"]):
            rect = pygame.Rect(x + 44, rows_top + row * 76, width - 44, 62)
            pygame.draw.line(surface, LINE, (spine, rect.centery), (rect.x, rect.centery), 2)
            decisive = row == 0
            pygame.draw.rect(surface, CARD_SOFT if decisive else CARD, rect, border_radius=10)
            if decisive:
                pygame.draw.rect(surface, accent, (rect.x, rect.y, 4, rect.height),
                                 border_top_left_radius=10, border_bottom_left_radius=10)
            theme.text(surface, san, (rect.x + 20, rect.centery), 21,
                       theme.TEXT if decisive else theme.TEXT_DIM, bold=decisive, anchor="midleft")
            theme.text(surface, pions(score), (rect.right - 20, rect.centery), 21,
                       accent if decisive else theme.TEXT_DIM, bold=decisive, anchor="midright")
        if branch["replies"]:
            theme.text(surface, "les blancs gardent le minimum",
                       (x + 44, rows_top + len(branch["replies"]) * 76 - 6), 15, theme.TEXT_DIM)

    # --- legende ----------------------------------------------------------
    y = 900
    pygame.draw.line(surface, LINE, (60, y - 24), (CANVAS[0] - 60, y - 24), 1)
    theme.text(surface, "Les noirs choisissent le maximum ; une ligne plus bas, les blancs "
                        "choisissent le minimum. D'où le nom.", (60, y), 20, theme.TEXT)
    theme.text(surface, "Score en pions, vu des noirs — qui partent déjà avec un pion de moins. "
                        "Le coup retenu est celui dont la pire suite reste la meilleure.",
               (60, y + 32), 18, theme.TEXT_DIM)
    theme.text(surface, "Glouton v1 ne voyait que la première ligne : il jouait Qxc2 et perdait "
                        "sa dame au coup suivant.", (60, y + 60), 18, theme.TEXT_DIM)

    path = os.path.join(OUT, "20_arbre_minimax.png")
    pygame.image.save(surface, path)
    print("->", os.path.basename(path))

    plateau, coupes, meilleur = collect_elague()
    rendre_elague(plateau, coupes, meilleur)


if __name__ == "__main__":
    main()
