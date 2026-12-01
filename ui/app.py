"""La fenetre de jeu : plateau jouable, choix du moteur, navigation, chrono."""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

import chess
import chess.pgn
import pygame

from engine import ENGINES
from engine import evaluation as ev
from engine.base import Engine, SearchInfo
from gamelog import GameLog, MoveRecord, format_duration, load_moves

from . import theme
from .pieces import piece_surface, preload
from .library import Library
from .stats_page import StatsPage
from .tournoi_page import TournoiPage
from .worker import EngineWorker

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
ORDER = (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)
PROMOTIONS = (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
NOMS = {chess.PAWN: "Pion", chess.KNIGHT: "Cavalier", chess.BISHOP: "Fou",
        chess.ROOK: "Tour", chess.QUEEN: "Dame", chess.KING: "Roi"}
#: Comment nommer chaque terme quand on parle d'une piece en particulier.
APPORTS = {"tables": "table", "pions": "pions", "roi": "abri du roi",
           "mobilite": "mobilité"}
THINK_H = 168
ROW_H = 24

TERMINATIONS = {
    chess.Termination.CHECKMATE: "échec et mat",
    chess.Termination.STALEMATE: "pat",
    chess.Termination.INSUFFICIENT_MATERIAL: "matériel insuffisant",
    chess.Termination.SEVENTYFIVE_MOVES: "règle des 75 coups",
    chess.Termination.FIVEFOLD_REPETITION: "quintuple répétition",
    chess.Termination.FIFTY_MOVES: "règle des 50 coups",
    chess.Termination.THREEFOLD_REPETITION: "triple répétition",
}


def engine_options() -> List[Tuple[str, Optional[str]]]:
    """Les choix proposes dans le menu : un humain, puis tous les moteurs."""
    return [("Humain", None)] + [(cls.name, key) for key, cls in ENGINES.items()]


class Button:
    def __init__(self, label: str, rect, action, size: int = 17):
        self.label = label
        self.rect = pygame.Rect(rect)
        self.action = action
        self.size = size
        self.enabled = True

    def draw(self, surface, mouse) -> None:
        hover = self.enabled and self.rect.collidepoint(mouse)
        background = (58, 64, 78) if hover else theme.PANEL_SOFT
        if not self.enabled:
            background = (34, 37, 44)
        pygame.draw.rect(surface, background, self.rect, border_radius=8)
        pygame.draw.rect(surface, theme.BORDER, self.rect, width=1, border_radius=8)
        color = theme.TEXT if self.enabled else theme.TEXT_DIM
        theme.text(surface, self.label, self.rect.center, self.size, color, anchor="center")


class ChessApp:
    """Fenetre principale. `players` associe une couleur a un moteur, ou None
    pour un joueur humain. Les deux peuvent etre changes en cours de partie."""

    def __init__(
        self,
        players: Dict[chess.Color, Optional[Engine]],
        perspective: Optional[chess.Color] = None,
        start_fen: Optional[str] = None,
        min_think: float = 0.35,
        seed: Optional[int] = None,
        log: bool = True,
        log_dir: str = "logs",
        replay: Optional[str] = None,
        size: Optional[tuple] = None,
        fullscreen: bool = False,
    ):
        pygame.init()
        pygame.display.set_caption("Chess_IA_Project")
        self.L = theme.Layout(*(size or theme.initial_size()))
        self.screen = pygame.display.set_mode(
            (self.L.width, self.L.height),
            pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE)
        self.L = theme.Layout(*self.screen.get_size())
        self.clock = pygame.time.Clock()
        preload(self.L.square, self.L.captured, self.L.promo)

        self.players = dict(players)
        self.start_fen = start_fen
        # Par defaut on regarde le plateau du cote de l'humain (des blancs si
        # personne ne joue, ou si les deux camps sont tenus par un moteur).
        if perspective is None:
            perspective = chess.BLACK if (players[chess.WHITE] and not players[chess.BLACK]) \
                else chess.WHITE
        self.perspective = perspective
        self.min_think = min_think
        self.seed = seed
        self.log_enabled = log
        self.log_dir = log_dir
        self.worker = EngineWorker()
        self.running = True
        self.view = "board"          # "board", "library", "stats" ou "tournoi"
        self.library: Optional[Library] = None
        self.stats: Optional[StatsPage] = None
        self.tournoi: Optional[TournoiPage] = None
        self._tints: Dict[tuple, pygame.Surface] = {}
        self._material_cache: tuple = (None, None)
        # Etape 6 : le mode evaluation (touche E). Il ne change rien au jeu,
        # il montre ce que le moteur voit.
        self.eval_mode = False
        self.eval_pick: Optional[int] = None
        self._eval_cache: tuple = (None, None, None)

        self._build_layout()
        self.new_game()
        if replay:
            self.load_pgn(replay)

    # --------------------------------------------------------------- geometrie
    def _build_layout(self) -> None:
        y = self.L.board_y
        self.card_top = pygame.Rect(self.L.panel_x, y, self.L.panel_w, self.L.card)
        self.think_rect = pygame.Rect(self.L.panel_x, y + self.L.card + 8,
                                      self.L.panel_w, THINK_H)
        # Le panneau ne garde que les actions sur la partie. Les pages (Parties,
        # Stats, Tournoi) sont dans la barre du haut : avec deux rangees de
        # boutons, la liste des coups tombait a deux lignes en petite fenetre.
        hauteur, ecart = 44, 8
        actions_top = self.L.board_y + self.L.board - hauteur
        self.card_bottom = pygame.Rect(self.L.panel_x, actions_top - 12 - self.L.card,
                                       self.L.panel_w, self.L.card)
        list_top = self.think_rect.bottom + 8
        self.list_rect = pygame.Rect(self.L.panel_x, list_top, self.L.panel_w,
                                     self.card_bottom.top - 12 - list_top)

        actions = [("Nouvelle", self.new_game), ("Annuler", self.undo), ("Retourner", self.flip)]
        width = (self.L.panel_w - (len(actions) - 1) * ecart) // len(actions)
        self.buttons = [
            Button(label, (self.L.panel_x + index * (width + ecart), actions_top, width, hauteur),
                   action, size=16)
            for index, (label, action) in enumerate(actions)
        ]
        # La navigation entre les pages, en haut a droite, avec sa touche.
        self.onglets = []
        droite = self.L.panel_x + self.L.panel_w       # aligne sur le panneau
        for libelle, touche, action in reversed([("Parties", "P", self.show_library),
                                                 ("Stats", "S", self.show_stats),
                                                 ("Tournoi", "T", self.show_tournoi)]):
            texte = "%s  %s" % (libelle, touche)
            largeur = theme.font(15).size(texte)[0] + 28
            rect = pygame.Rect(droite - largeur, 18, largeur, 32)
            self.onglets.insert(0, (rect, libelle, touche, action))
            droite = rect.x - 8
        nav_y = self.list_rect.y + 9
        labels = [("|<", lambda: self.goto(0)), ("<", lambda: self.step(-1)),
                  (">", lambda: self.step(1)), (">|", lambda: self.goto(len(self.moves)))]
        self.nav = [
            Button(label, (self.list_rect.right - 16 - (4 - i) * 34, nav_y, 30, 22), action, size=14)
            for i, (label, action) in enumerate(labels)
        ]

    # ------------------------------------------------------------------- etat
    def new_game(self, fen: Optional[str] = None, moves: Optional[List[chess.Move]] = None) -> None:
        self.eval_pick = None
        self.root_fen = fen or self.start_fen or chess.STARTING_FEN
        self.moves: List[chess.Move] = list(moves or [])
        self.sans: List[str] = []
        board = chess.Board(self.root_fen)
        self.start_turn = board.turn
        self.start_fullmove = board.fullmove_number
        for move in self.moves:
            self.sans.append(board.san(move))
            board.push(move)
        self.board = chess.Board(self.root_fen)
        self.cursor = 0

        self.last_move: Optional[chess.Move] = None
        self.selected: Optional[int] = None
        self.targets: Dict[int, List[chess.Move]] = {}
        self.dragging: Optional[int] = None
        self.reclick = False
        self.promo: Optional[Tuple[int, int]] = None
        self.menu: Optional[chess.Color] = None  # la couleur dont le menu est ouvert
        self.status_override: Optional[str] = None
        self.scroll = 0
        self.follow = True
        self.mouse = pygame.mouse.get_pos()
        self.thinking_for: Optional[chess.Color] = None
        self.think_started = 0.0
        self.turn_started = time.perf_counter()
        self._held: Optional[chess.Move] = None
        self._pending_info: Optional[SearchInfo] = None
        self._search_fen: Optional[str] = None
        self._row_hits: List[Tuple[pygame.Rect, int]] = []
        self._summary_done = False
        self.result_dismissed = False
        self.worker.cancel()

        previous = getattr(self, "log", None)
        if previous is not None:
            previous.finish("*", "nouvelle partie")
            previous.close()
        self.log = GameLog(self.name_of(chess.WHITE), self.name_of(chess.BLACK),
                           directory=self.log_dir, enabled=self.log_enabled)

    # ------------------------------------------------------------ fenetre
    def _apply_size(self, size) -> None:
        """Recalcule toute la geometrie pour une nouvelle taille de fenetre."""
        self.L = theme.Layout(*size)
        self._tints.clear()          # les surfaces de surbrillance ont la taille des cases
        preload(self.L.square, self.L.captured, self.L.promo)
        self._build_layout()

    def _resize(self, size) -> None:
        self.screen = pygame.display.set_mode(
            (max(theme.MIN_WIDTH, size[0]), max(theme.MIN_HEIGHT, size[1])), pygame.RESIZABLE)
        self._apply_size(self.screen.get_size())

    # -------------------------------------------------------- bibliotheque
    def show_library(self) -> None:
        if self.library is None:
            self.library = Library(self)
        else:
            self.library.refresh()
        self.library.message = None
        self.view = "library"

    def show_stats(self) -> None:
        """La page des statistiques. On relit les journaux a chaque ouverture :
        un tournoi lance a cote doit apparaitre sans redemarrer l'application."""
        if self.stats is None:
            self.stats = StatsPage(self)
        else:
            self.stats.refresh()
        self.stats.message = None
        self.view = "stats"

    def show_tournoi(self) -> None:
        """La page Tournoi. Elle retrouve un tournoi deja lance, meme depuis
        une autre session de l'application ou depuis le terminal."""
        if self.tournoi is None:
            self.tournoi = TournoiPage(self)
        else:
            self.tournoi.refresh()
        self.tournoi.message = None
        self.view = "tournoi"

    def open_game(self, row) -> Optional[str]:
        """Charge une partie de l'historique en mode revue. Renvoie une erreur
        lisible si les coups ne peuvent pas etre rejoues."""
        journal = row.get("journal") or ""
        moves = load_moves(self.log_dir, journal)
        if not moves:
            return "Journal introuvable ou vide : %s" % (journal or "?")
        fen = (row.get("fen_initiale") or "").strip() or chess.STARTING_FEN
        try:
            board = chess.Board(fen)
        except ValueError:
            fen = chess.STARTING_FEN
            board = chess.Board()
        valides = []
        for move in moves:
            if move not in board.legal_moves:
                break
            board.push(move)
            valides.append(move)
        if not valides:
            return "Ces coups ne correspondent pas à la position de départ."

        self.players = {chess.WHITE: None, chess.BLACK: None}
        self.new_game(fen=fen, moves=valides)
        self.view = "board"
        self.status_override = "Revue : %s contre %s · %s" % (
            row.get("blancs", "?"), row.get("noirs", "?"), row.get("vainqueur", ""))
        return None

    def name_of(self, color: chess.Color) -> str:
        engine = self.players[color]
        return engine.name if engine else "Humain"

    def flip(self) -> None:
        self.perspective = not self.perspective

    @property
    def reviewing(self) -> bool:
        return self.cursor < len(self.moves)

    @property
    def game_over(self) -> bool:
        return not self.reviewing and self.board.is_game_over(claim_draw=True)

    @property
    def show_result(self) -> bool:
        """Le panneau de fin s'affiche tant qu'on ne l'a pas ecarte."""
        return (self.game_over and not self.result_dismissed
                and self.promo is None and self.menu is None)

    def dismiss_result(self) -> None:
        self.result_dismissed = True

    def review_from_start(self) -> None:
        self.result_dismissed = True
        self.goto(0)

    @property
    def human_turn(self) -> bool:
        return self.players[self.board.turn] is None and not self.board.is_game_over(claim_draw=True)

    def set_player(self, color: chess.Color, key: Optional[str]) -> None:
        self.players[color] = None if key is None else ENGINES[key](seed=self.seed)
        self.worker.cancel()
        self.thinking_for = None
        self._held = None
        self._pending_info = None
        self.turn_started = time.perf_counter()
        self.menu = None
        self.log.set_players(self.name_of(chess.WHITE), self.name_of(chess.BLACK))
        self.status_override = "%s joue maintenant les %s" % (
            self.name_of(color), "blancs" if color == chess.WHITE else "noirs")

    # -------------------------------------------------------------- navigation
    def goto(self, index: int) -> None:
        index = max(0, min(index, len(self.moves)))
        self.cursor = index
        self.board = chess.Board(self.root_fen)
        for move in self.moves[:index]:
            self.board.push(move)
        self.last_move = self.moves[index - 1] if index else None
        self.selected = None
        self.targets = {}
        self.dragging = None
        self.promo = None
        self.worker.cancel()
        self.thinking_for = None
        self._held = None
        self._pending_info = None
        self.turn_started = time.perf_counter()
        self.follow = True

    def step(self, delta: int) -> None:
        self.goto(self.cursor + delta)

    def load_pgn(self, path: str) -> None:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                game = chess.pgn.read_game(handle)
        except OSError as exc:
            self.status_override = "Lecture impossible : %s" % exc
            return
        if game is None:
            self.status_override = "Aucune partie trouvée dans ce fichier"
            return
        self.players = {chess.WHITE: None, chess.BLACK: None}
        board = game.board()
        self.new_game(fen=board.fen(), moves=list(game.mainline_moves()))
        white = game.headers.get("White", "?")
        black = game.headers.get("Black", "?")
        self.status_override = "Revue : %s contre %s (%d coups)" % (white, black, len(self.moves))

    # ------------------------------------------------------------------- coups
    def play(self, move: chess.Move) -> None:
        if self.reviewing:  # on repart d'une position passee : la suite est abandonnee
            del self.moves[self.cursor:]
            del self.sans[self.cursor:]
        mover = self.board.turn
        fullmove = self.board.fullmove_number
        san = self.board.san(move)
        seconds = time.perf_counter() - self.turn_started
        info, self._pending_info = self._pending_info, None

        self.moves.append(move)
        self.sans.append(san)
        self.board.push(move)
        self.cursor = len(self.moves)
        self.last_move = move
        self.selected = None
        self.targets = {}
        self.dragging = None
        self.promo = None
        self.status_override = None
        self.follow = True
        self.result_dismissed = False
        self.turn_started = time.perf_counter()

        if info is not None and info.elapsed:
            seconds = info.elapsed
        self.log.record(MoveRecord(
            ply=self.cursor,
            fullmove=fullmove,
            color="blancs" if mover == chess.WHITE else "noirs",
            player=self.name_of(mover),
            san=san,
            uci=move.uci(),
            seconds=seconds,
            nodes=info.nodes if info else 0,
            depth=info.depth if info else 0,
            score=info.score if info else None,
        ))

    def undo(self) -> None:
        """Supprime le dernier coup, jusqu'a redonner la main a l'humain."""
        self.worker.cancel()
        self.thinking_for = None
        self._held = None
        if self.reviewing:
            del self.moves[self.cursor:]
            del self.sans[self.cursor:]
        if not self.moves:
            return
        self._drop_last()
        both_engines = all(player is not None for player in self.players.values())
        while self.moves and not both_engines and self.players[self.board.turn] is not None:
            self._drop_last()
        self.last_move = self.moves[-1] if self.moves else None
        self.selected = None
        self.targets = {}
        self.promo = None
        self.status_override = None
        self.result_dismissed = False
        self.turn_started = time.perf_counter()

    def _drop_last(self) -> None:
        self.board.pop()
        self.moves.pop()
        self.sans.pop()
        self.cursor = len(self.moves)

    # -------------------------------------------------------------- geometrie
    def square_rect(self, square: int) -> pygame.Rect:
        file, rank = chess.square_file(square), chess.square_rank(square)
        col, row = (file, 7 - rank) if self.perspective == chess.WHITE else (7 - file, rank)
        return pygame.Rect(self.L.board_x + col * self.L.square, self.L.board_y + row * self.L.square,
                           self.L.square, self.L.square)

    def square_at(self, pos) -> Optional[int]:
        x, y = pos
        if not (self.L.board_x <= x < self.L.board_x + self.L.board):
            return None
        if not (self.L.board_y <= y < self.L.board_y + self.L.board):
            return None
        col = (x - self.L.board_x) // self.L.square
        row = (y - self.L.board_y) // self.L.square
        file, rank = (col, 7 - row) if self.perspective == chess.WHITE else (7 - col, row)
        return chess.square(file, rank)

    def _promotion_rects(self) -> List[Tuple[pygame.Rect, int]]:
        total = len(PROMOTIONS) * (self.L.promo + 12) + 12
        left = self.L.board_x + (self.L.board - total) // 2
        top = self.L.board_y + (self.L.board - self.L.promo - 60) // 2 + 40
        return [(pygame.Rect(left + 12 + i * (self.L.promo + 12), top, self.L.promo, self.L.promo), kind)
                for i, kind in enumerate(PROMOTIONS)]

    def _result_rects(self):
        card = pygame.Rect(0, 0, 520, 316)
        card.center = (self.L.board_x + self.L.board // 2, self.L.board_y + self.L.board // 2)
        actions = [("Nouvelle partie", self.new_game),
                   ("Revoir", self.review_from_start),
                   ("Fermer", self.dismiss_result)]
        width, gap = 152, 12
        left = card.x + (card.width - (3 * width + 2 * gap)) // 2
        buttons = [(pygame.Rect(left + index * (width + gap), card.bottom - 60, width, 44), label, action)
                   for index, (label, action) in enumerate(actions)]
        return card, buttons

    def _menu_rects(self, color: chess.Color):
        options = engine_options()
        card = self.card_top if color == (not self.perspective) else self.card_bottom
        height = 34
        marge = 8
        # Un moteur de plus a chaque episode : quand la liste ne tient plus
        # dans la hauteur de la fenetre, on la repartit sur plusieurs colonnes
        # (de haut en bas, puis de gauche a droite : l'ordre des episodes).
        colonnes, lignes = 1, len(options)
        while lignes * height + 8 > self.L.height - 2 * marge and colonnes < 4:
            colonnes += 1
            lignes = -(-len(options) // colonnes)
        largeur = self.L.panel_w - 48
        hauteur = lignes * height + 8
        top = card.bottom + 4
        if top + hauteur > self.L.height - marge:
            top = card.top - 4 - hauteur
            if top < marge:
                top = max(marge, min(self.L.height - marge - hauteur, card.centery - hauteur // 2))
        # les colonnes en plus s'ouvrent vers la gauche, par-dessus le plateau
        x = max(marge, card.x + 24 + largeur - colonnes * largeur)
        panel = pygame.Rect(x, top, colonnes * largeur, hauteur)
        rects = [(pygame.Rect(panel.x + 4 + (i // lignes) * largeur, panel.y + 4 + (i % lignes) * height,
                              largeur - 8, height), option)
                 for i, option in enumerate(options)]
        return panel, rects

    # ----------------------------------------------------------- interactions
    def select(self, square: int) -> None:
        piece = self.board.piece_at(square)
        if not piece or piece.color != self.board.turn:
            self.selected = None
            self.targets = {}
            return
        self.selected = square
        self.targets = {}
        for move in self.board.legal_moves:
            if move.from_square == square:
                self.targets.setdefault(move.to_square, []).append(move)

    def try_move(self, target: int) -> bool:
        moves = self.targets.get(target)
        if not moves:
            return False
        if any(move.promotion for move in moves):
            self.promo = (self.selected, target)
            self.dragging = None
            return True
        self.play(moves[0])
        return True

    def handle(self, event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return
        if event.type == pygame.VIDEORESIZE:
            self._resize(event.size)
            return
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
            return
        if self.view == "library" and self.library is not None:
            self.library.handle(event)
            return
        if self.view == "stats" and self.stats is not None:
            self.stats.handle(event)
            return
        if self.view == "tournoi" and self.tournoi is not None:
            self.tournoi.handle(event)
            return
        self._handle_board(event)

    def _handle_board(self, event) -> None:
        if event.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, self.scroll - event.y)
            self.follow = False
        elif event.type == pygame.DROPFILE:
            self.load_pgn(event.file)
        elif event.type == pygame.KEYDOWN:
            self._handle_key(event)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._handle_press(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._handle_release(event.pos)

    def _handle_key(self, event) -> None:
        if event.key == pygame.K_ESCAPE:
            if self.show_result:
                self.dismiss_result()
            elif self.promo:
                self.promo = None
            elif self.menu:
                self.menu = None
            else:
                self.selected = None
                self.targets = {}
        elif event.key == pygame.K_n:
            self.new_game()
        elif event.key == pygame.K_u:
            self.undo()
        elif event.key == pygame.K_f:
            self.flip()
        elif event.key == pygame.K_p:
            self.show_library()
        elif event.key == pygame.K_s:
            self.show_stats()
        elif event.key == pygame.K_t:
            self.show_tournoi()
        elif event.key == pygame.K_e:
            self.eval_mode = not self.eval_mode
        elif event.key == pygame.K_LEFT:
            self.step(-1)
        elif event.key == pygame.K_RIGHT:
            self.step(1)
        elif event.key == pygame.K_HOME:
            self.goto(0)
        elif event.key == pygame.K_END:
            self.goto(len(self.moves))

    def _handle_press(self, pos) -> None:
        self.mouse = pos
        if self.show_result:
            card, buttons = self._result_rects()
            for rect, _, action in buttons:
                if rect.collidepoint(pos):
                    action()
                    return
            if not card.collidepoint(pos):
                self.dismiss_result()
            return
        if self.promo is not None:
            for rect, piece_type in self._promotion_rects():
                if rect.collidepoint(pos):
                    target = self.promo[1]
                    for move in self.targets.get(target, []):
                        if move.promotion == piece_type:
                            self.play(move)
                            return
            self.promo = None
            return

        if self.menu is not None:
            color = self.menu
            for rect, (_, key) in self._menu_rects(color)[1]:
                if rect.collidepoint(pos):
                    self.set_player(color, key)
                    return
            self.menu = None
            return

        for button in self.nav + self.buttons:
            if button.enabled and button.rect.collidepoint(pos):
                button.action()
                return
        if not self.eval_mode:
            for rect, _, _, action in self.onglets:
                if rect.collidepoint(pos):
                    action()
                    return

        for card, color in ((self.card_top, not self.perspective), (self.card_bottom, self.perspective)):
            if card.collidepoint(pos):
                self.menu = color
                return

        for rect, ply in self._row_hits:
            if rect.collidepoint(pos):
                self.goto(ply)
                return

        square = self.square_at(pos)
        # En mode evaluation, cliquer une piece peint sa table -- meme si ce
        # n'est pas son tour, meme en revue.
        if self.eval_mode and square is not None and self.board.piece_at(square):
            self.eval_pick = square
        if square is None or not self.human_turn or self.reviewing:
            return
        if self.selected is not None and square in self.targets:
            self.try_move(square)
            return
        self.reclick = square == self.selected
        self.select(square)
        if self.selected is not None:
            self.dragging = square

    def _handle_release(self, pos) -> None:
        self.mouse = pos
        if self.dragging is None:
            return
        origin, self.dragging = self.dragging, None
        square = self.square_at(pos)
        if square is None:
            return
        if square == origin:
            if self.reclick:  # deuxieme clic sur la meme piece : on deselectionne
                self.selected = None
                self.targets = {}
            return
        if square in self.targets:
            self.try_move(square)
        else:
            self.selected = None
            self.targets = {}

    # ---------------------------------------------------------------- moteurs
    def tick_engine(self) -> None:
        if self.game_over and not self._summary_done:
            self._summary_done = True
            outcome = self.board.outcome(claim_draw=True)
            self.log.finish(outcome.result() if outcome else "*",
                            TERMINATIONS.get(outcome.termination, "") if outcome else "")
            for line in self.log.summary_lines():
                print(line)
            if self.log.path:
                print("Journal : %s" % self.log.path)
        if self.promo is not None or self.reviewing or self.board.is_game_over(claim_draw=True):
            return
        engine = self.players[self.board.turn]
        if engine is None:
            return
        if self._held is not None:
            if time.perf_counter() - self.think_started >= self.min_think:
                move, self._held = self._held, None
                self.thinking_for = None
                self.play(move)
            return
        if self.thinking_for is None:
            self.thinking_for = self.board.turn
            self.think_started = time.perf_counter()
            self._search_fen = self.board.fen()
            self.worker.start(engine, self.board)
            return
        if self.worker.busy:
            return
        move = self.worker.take_move()
        if move is not None:
            self._pending_info = self.worker.info
            self._held = move
        elif self.worker.error is not None:
            self.status_override = "Erreur du moteur : %s" % self.worker.error
            self.thinking_for = None

    # ---------------------------------------------------------------- donnees
    def material(self):
        """Les pieces prises par chaque camp, et la difference de materiel.

        On rejoue la partie pour les compter. Comparer les pieces presentes au
        materiel de depart semblait plus simple, mais mentait : une promotion
        faisait apparaitre un pion pris qui n'avait jamais ete mange, et une
        partie chargee depuis une FEN comptait des prises imaginaires.
        """
        # L'empreinte doit distinguer deux suites de coups differentes de meme
        # longueur : annuler puis rejouer autrement ramene le meme curseur.
        cle = (self.root_fen,
               tuple(m.from_square * 64 + m.to_square for m in self.moves[:self.cursor]))
        if self._material_cache[0] != cle:
            self._material_cache = (cle, self._count_material())
        return self._material_cache[1]

    def _count_material(self):
        captured = {chess.WHITE: [], chess.BLACK: []}
        board = chess.Board(self.root_fen)
        for move in self.moves[:self.cursor]:
            if board.is_en_passant(move):
                captured[board.turn].append(chess.PAWN)
            else:
                pris = board.piece_at(move.to_square)
                if pris is not None:
                    captured[board.turn].append(pris.piece_type)
            board.push(move)
        for color in (chess.WHITE, chess.BLACK):
            captured[color].sort(key=ORDER.index)

        score = 0
        for piece in self.board.piece_map().values():
            if piece.piece_type == chess.KING:
                continue
            score += VALUES[piece.piece_type] * (1 if piece.color == chess.WHITE else -1)
        return captured, score

    def rows(self):
        rows, index, number = [], 0, self.start_fullmove
        if self.start_turn == chess.BLACK and self.sans:
            rows.append((number, ("...", None), (self.sans[0], 1)))
            index, number = 1, number + 1
        while index < len(self.sans):
            white = (self.sans[index], index + 1)
            black = (self.sans[index + 1], index + 2) if index + 1 < len(self.sans) else ("", None)
            rows.append((number, white, black))
            index, number = index + 2, number + 1
        return rows

    def result_text(self) -> str:
        outcome = self.board.outcome(claim_draw=True)
        if outcome is None:
            return ""
        reason = TERMINATIONS.get(outcome.termination, "")
        if outcome.winner is None:
            return "Partie nulle · %s (%s)" % (reason, outcome.result())
        side = "Les blancs" if outcome.winner == chess.WHITE else "Les noirs"
        return "%s gagnent par %s (%s)" % (side, reason, outcome.result())

    @staticmethod
    def _duration(seconds: float) -> str:
        return format_duration(seconds)

    @staticmethod
    def _score_text(score) -> str:
        """Un mat vaut 1000 pions : on ecrit le mot plutot que le nombre."""
        if score is None:
            return "-"
        if abs(score) >= 500:
            return "mat" if score > 0 else "mat subi"
        return "%+.2f" % score

    def chrono_line(self) -> str:
        names = {self.name_of(color) for color, player in self.players.items() if player}
        records = [r for r in self.log.records if r.player in names]
        if not records:
            return "Aucun coup chronométré pour l'instant."
        last = records[-1]
        same = [r for r in records if r.player == last.player]
        average = sum(r.seconds for r in same) / len(same)
        return "%s · %s · moy. %s · %d coup%s" % (
            last.player, self._duration(last.seconds), self._duration(average),
            len(same), "s" if len(same) > 1 else "")

    # ------------------------------------------------ etape 6 : mode evaluation
    #
    # Rien ici ne touche au jeu. On rend visible ce que le moteur additionne :
    # la table de la piece qu'on regarde, ce que chaque piece marque sur sa
    # case, le score terme par terme, et la phase de la partie.

    def eval_config(self):
        """La configuration d'evaluation d'un moteur en jeu, sinon celle par
        defaut. Regarder la position avec les yeux du moteur qui joue."""
        for player in self.players.values():
            config = getattr(player, "config", None)
            if isinstance(config, ev.EvalConfig):
                return config
        return ev.DEFAUT

    def eval_detail(self) -> dict:
        """Le score decompose, recalcule seulement quand la position change."""
        fen = self.board.board_fen() + " " + ("w" if self.board.turn else "b")
        config = self.eval_config()
        if self._eval_cache[0] != fen or self._eval_cache[1] != config:
            self._eval_cache = (fen, config, ev.detail(self.board, config))
        return self._eval_cache[2]

    def eval_piece(self):
        """La piece dont on peint la table : celle qu'on a choisie au clic,
        sinon celle qui est sous la souris."""
        for square in (self.eval_pick, self.square_at(self.mouse)):
            if square is None:
                continue
            piece = self.board.piece_at(square)
            if piece is not None:
                return square, piece
        return None, None

    def _coord_color(self, file: int, rank: int):
        if self.eval_mode:
            return (228, 232, 240)
        return theme.DARK_SQ if (file + rank) % 2 else theme.LIGHT_SQ

    def draw_heatmap(self) -> None:
        """Peint la table de la piece observee sur les 64 cases, avec la valeur
        que cette piece marquerait sur chacune d'elles."""
        square, piece = self.eval_piece()
        if piece is None:
            return
        table = ev.table_de(piece, self.eval_detail()["phase"])
        petite = max(10, self.L.square // 6)
        for case in chess.SQUARES:
            rect = self.square_rect(case)
            valeur = table[case]
            self.screen.fill(theme.heat(valeur), rect)
            if self.board.piece_at(case) is None:
                theme.text(self.screen, "%+d" % valeur if valeur else "0",
                           (rect.centerx, rect.centery), petite, (222, 227, 235),
                           anchor="center")
        pygame.draw.rect(self.screen, (255, 255, 255), self.square_rect(square),
                         width=max(2, self.L.square // 22))

    def draw_badges(self) -> None:
        """Sur chaque piece, ce que sa case lui rapporte. Le signe est celui de
        son camp : un cavalier noir au coin affiche -50, comme un blanc."""
        ph = self.eval_detail()["phase"]
        taille = max(11, self.L.square // 5)
        for case, piece in self.board.piece_map().items():
            if case == self.dragging:
                continue
            valeur = ev.valeur_table(self.board, case, ph)
            rect = self.square_rect(case)
            couleur = theme.GOOD if valeur > 0 else theme.BAD if valeur < 0 else theme.TEXT_DIM
            libelle = "%+d" % valeur
            largeur = theme.font(taille, True).size(libelle)[0]
            pastille = pygame.Rect(0, 0, largeur + 8, taille + 4)
            pastille.topright = (rect.right - 2, rect.top + 2)
            fond = pygame.Surface(pastille.size, pygame.SRCALPHA)
            pygame.draw.rect(fond, (16, 18, 22, 215), fond.get_rect(), border_radius=5)
            self.screen.blit(fond, pastille)
            theme.text(self.screen, libelle, pastille.center, taille, couleur,
                       bold=True, anchor="center")

    def draw_eval(self) -> None:
        """Le panneau : total, termes, phase, et le detail de la piece observee."""
        rect = self.think_rect
        parts = self.eval_detail()
        config = self.eval_config()
        pygame.draw.rect(self.screen, theme.PANEL, rect, border_radius=10)
        theme.text(self.screen, "ÉVALUATION · VUE DES BLANCS",
                   (rect.x + 16, rect.y + 12), 13, theme.TEXT_DIM, bold=True)

        total = parts["total"]
        couleur = theme.GOOD if total > 0 else theme.BAD if total < 0 else theme.TEXT
        largeur = theme.text(self.screen, "%+.2f" % (total / 100),
                             (rect.x + 16, rect.y + 30), 28, couleur, bold=True).right
        theme.text(self.screen, "matériel %+.2f   ·   position %+.2f"
                   % (parts["materiel"] / 100, parts["position"] / 100),
                   (largeur + 14, rect.y + 42), 15, theme.TEXT_DIM)

        colonne = (self.L.panel_w - 32) // 4
        for index, (cle, court, _) in enumerate(ev.TERMES):
            cx = rect.x + 16 + index * colonne
            actif = getattr(config, cle)
            valeur = "%+.2f" % (parts[cle] / 100) if actif else "inactif"
            theme.text(self.screen, court, (cx, rect.y + 70), 13, theme.TEXT_DIM)
            theme.text(self.screen, valeur, (cx, rect.y + 86), 18,
                       theme.TEXT if actif else theme.TEXT_DIM, bold=actif)

        self.draw_phase(rect.x + 16, rect.y + 116, parts["phase"])
        theme.text(self.screen, self._fit(self.eval_line(), 15, self.L.panel_w - 32),
                   (rect.x + 16, rect.y + 140), 15, theme.ACCENT)

    def draw_phase(self, x: int, y: int, ph: float) -> None:
        """La jauge de phase. C'est elle qui fait glisser la table du roi de
        « cache-toi » a « monte au centre »."""
        droite = "roi %d %% milieu" % round(ph * 100)
        fin = self.think_rect.right - 16
        largeur = theme.font(14).size(droite)[0]
        jauge = pygame.Rect(fin - largeur - 8 - 56, y + 4, 56, 8)
        theme.text(self.screen, self._fit("Phase %.2f · %s" % (ph, ev.nom_phase(ph)),
                                          14, jauge.x - 8 - x), (x, y), 14, theme.TEXT_DIM)
        theme.text(self.screen, droite, (fin, y), 14, theme.TEXT_DIM, anchor="topright")
        pygame.draw.rect(self.screen, theme.PANEL_SOFT, jauge, border_radius=4)
        rempli = pygame.Rect(jauge.x, jauge.y, int(jauge.width * ph), jauge.height)
        pygame.draw.rect(self.screen, theme.ACCENT, rempli, border_radius=4)

    def legende(self) -> str:
        """Le rappel du haut, en mode evaluation : les deux chiffres du plateau
        ne repondent pas a la meme question, autant le dire."""
        _, piece = self.eval_piece()
        if piece is None:
            return "Mode évaluation · survole une pièce pour voir sa table · E pour quitter"
        camp = "blanc" if piece.color == chess.WHITE else "noir"
        return ("Pastille : ce que la pièce marque sur sa case · chiffre : ce que le %s %s "
                "marquerait là · E pour quitter" % (NOMS[piece.piece_type].lower(), camp))

    def eval_line(self) -> str:
        """La ligne du bas : ce que la piece observee rapporte a son camp."""
        square, piece = self.eval_piece()
        if piece is None:
            return "Survole ou clique une pièce pour voir sa table."
        apport = ev.apport(self.board, square, self.eval_config(), self.eval_detail()["phase"])
        details = ["%s %+.2f" % (APPORTS[cle], apport[cle] / 100)
                   for cle, court, _ in ev.TERMES
                   if getattr(self.eval_config(), cle) and apport.get(cle)]
        nom = NOMS[piece.piece_type]
        camp = "blanc" if piece.color == chess.WHITE else "noir"
        if not details:
            details = ["rien de notable"]
        return "%s %s en %s · %s" % (nom, camp, chess.square_name(square), " · ".join(details))

    # ------------------------------------------------------------------ rendu
    def tint(self, color) -> pygame.Surface:
        if color not in self._tints:
            surface = pygame.Surface((self.L.square, self.L.square), pygame.SRCALPHA)
            surface.fill(color)
            self._tints[color] = surface
        return self._tints[color]

    def draw(self) -> None:
        if self.view == "library" and self.library is not None:
            self.library.draw(self.screen)
            return
        if self.view == "stats" and self.stats is not None:
            self.stats.draw(self.screen)
            return
        if self.view == "tournoi" and self.tournoi is not None:
            self.tournoi.draw(self.screen)
            return
        self.screen.fill(theme.BG)
        self.draw_topbar()
        self.draw_board()
        self.draw_status()
        self.draw_panel()
        if self.promo is not None:
            self.draw_promotion()
        if self.menu is not None:
            self.draw_menu()
        if self.show_result:
            self.draw_result()

    def draw_topbar(self) -> None:
        titre = theme.text(self.screen, "Chess_IA_Project", (self.L.margin, 22), 22, theme.TEXT,
                           bold=True)
        if self.eval_mode:
            # En mode evaluation, la legende a besoin de toute la largeur : les
            # onglets s'effacent (leurs touches restent actives).
            theme.text(self.screen, self._fit(self.legende(), 15, self.L.width - titre.right - 40),
                       (self.L.width - self.L.margin, 27), 15, theme.TEXT_DIM, anchor="topright")
            return
        for rect, libelle, touche, _ in self.onglets:
            survol = rect.collidepoint(self.mouse)
            pygame.draw.rect(self.screen, (58, 64, 78) if survol else theme.PANEL, rect, border_radius=16)
            pygame.draw.rect(self.screen, theme.BORDER, rect, width=1, border_radius=16)
            nom = theme.text(self.screen, libelle, (rect.x + 14, rect.centery), 15, theme.TEXT,
                             anchor="midleft")
            theme.text(self.screen, touche, (nom.right + 6, rect.centery), 13, theme.TEXT_DIM,
                       bold=True, anchor="midleft")
        place = self.onglets[0][0].x - titre.right - 40
        if place > 120:
            rappel = "N nouvelle · U annuler · F retourner · E évaluation · flèches"
            theme.text(self.screen, self._fit(rappel, 14, place), (self.onglets[0][0].x - 16, 28),
                       14, theme.TEXT_DIM, anchor="topright")

    def draw_board(self) -> None:
        board_rect = pygame.Rect(self.L.board_x, self.L.board_y, self.L.board, self.L.board)
        pygame.draw.rect(self.screen, (18, 20, 24), board_rect.inflate(8, 8), border_radius=6)
        for square in chess.SQUARES:
            light = (chess.square_file(square) + chess.square_rank(square)) % 2 == 1
            self.screen.fill(theme.LIGHT_SQ if light else theme.DARK_SQ, self.square_rect(square))
        if self.eval_mode:
            self.draw_heatmap()

        if self.last_move is not None:
            for square in (self.last_move.from_square, self.last_move.to_square):
                self.screen.blit(self.tint(theme.LAST_MOVE), self.square_rect(square))
        if self.selected is not None:
            self.screen.blit(self.tint(theme.SELECTED), self.square_rect(self.selected))
        if self.board.is_check():
            king = self.board.king(self.board.turn)
            if king is not None:
                self.screen.blit(self.tint(theme.CHECK_GLOW), self.square_rect(king))

        self.draw_coordinates()

        for square in self.targets:
            layer = pygame.Surface((self.L.square, self.L.square), pygame.SRCALPHA)
            centre = (self.L.square // 2, self.L.square // 2)
            if self.board.piece_at(square) or self.board.is_en_passant(self.targets[square][0]):
                pygame.draw.circle(layer, theme.HINT_DOT, centre, int(self.L.square * 0.46), width=7)
            else:
                pygame.draw.circle(layer, theme.HINT_DOT, centre, int(self.L.square * 0.16))
            self.screen.blit(layer, self.square_rect(square))

        for square, piece in self.board.piece_map().items():
            if square != self.dragging:
                self.screen.blit(piece_surface(piece, self.L.square), self.square_rect(square))

        if self.eval_mode:
            self.draw_badges()

        if self.dragging is not None:
            piece = self.board.piece_at(self.dragging)
            if piece is not None:
                sprite = piece_surface(piece, self.L.square)
                self.screen.blit(sprite, sprite.get_rect(center=self.mouse))

    def draw_coordinates(self) -> None:
        files = "abcdefgh"
        for index in range(8):
            file = index if self.perspective == chess.WHITE else 7 - index
            rank = 0 if self.perspective == chess.WHITE else 7
            rect = self.square_rect(chess.square(file, rank))
            color = self._coord_color(file, rank)
            theme.text(self.screen, files[file], (rect.right - 6, rect.bottom - 4), 14, color,
                       bold=True, anchor="bottomright")
            rank = index if self.perspective == chess.WHITE else 7 - index
            file = 0 if self.perspective == chess.WHITE else 7
            rect = self.square_rect(chess.square(file, rank))
            color = self._coord_color(file, rank)
            theme.text(self.screen, str(rank + 1), (rect.left + 6, rect.top + 4), 14, color,
                       bold=True, anchor="topleft")

    def draw_status(self) -> None:
        y = self.L.board_y + self.L.board + 20
        if self.reviewing:
            message = "Revue · position après %d coups sur %d · flèches gauche et droite" % (
                self.cursor, len(self.moves))
            theme.text(self.screen, message, (self.L.board_x, y), 19, theme.ACCENT)
            return
        if self.game_over:
            theme.text(self.screen, self.result_text(), (self.L.board_x, y), 19, theme.ACCENT, bold=True)
            return
        if self.status_override:
            theme.text(self.screen, self.status_override, (self.L.board_x, y), 19, theme.TEXT_DIM)
            return
        side = "blancs" if self.board.turn == chess.WHITE else "noirs"
        if self.human_turn:
            message = "À toi de jouer (%s)" % side
        else:
            dots = "." * (1 + int(time.perf_counter() * 2) % 3)
            message = "%s réfléchit%s" % (self.name_of(self.board.turn), dots)
        color = theme.TEXT
        if self.board.is_check():
            message += "   ·   ÉCHEC !"
            color = theme.BAD
        theme.text(self.screen, message, (self.L.board_x, y), 19, color)

    # ---------------------------------------------------------------- panneau
    def draw_panel(self) -> None:
        captured, score = self.material()
        top_color = not self.perspective
        self.draw_player_card(self.card_top, top_color, captured[top_color], score)
        self.draw_player_card(self.card_bottom, self.perspective, captured[self.perspective], score)
        if self.eval_mode:
            self.draw_eval()
        else:
            self.draw_thinking()
        self.draw_move_list()
        for button in self.buttons:
            button.enabled = bool(self.moves) if button.label == "Annuler" else True
            button.draw(self.screen, self.mouse)
        for index, button in enumerate(self.nav):
            button.enabled = self.cursor > 0 if index < 2 else self.cursor < len(self.moves)
            button.draw(self.screen, self.mouse)

    def draw_player_card(self, rect, color, captured, score) -> None:
        hover = rect.collidepoint(self.mouse) and self.promo is None
        pygame.draw.rect(self.screen, (40, 44, 53) if hover else theme.PANEL, rect, border_radius=10)
        if hover:
            pygame.draw.rect(self.screen, theme.BORDER, rect, width=1, border_radius=10)
        dot = pygame.Rect(rect.x + 16, rect.y + 16, 13, 13)
        pygame.draw.rect(self.screen, (245, 245, 245) if color == chess.WHITE else (26, 26, 26),
                         dot, border_radius=7)
        pygame.draw.rect(self.screen, theme.BORDER, dot, width=1, border_radius=7)
        label = theme.text(self.screen, self.name_of(color), (rect.x + 40, rect.y + 13), 18,
                           theme.TEXT, bold=True)
        tip = label.right + 10
        middle = label.centery + 1
        pygame.draw.polygon(self.screen, theme.TEXT_DIM if not hover else theme.ACCENT,
                            [(tip, middle - 2), (tip + 10, middle - 2), (tip + 5, middle + 4)])

        advantage = score if color == chess.WHITE else -score
        if advantage > 0:
            theme.text(self.screen, "+%d" % advantage, (rect.right - 16, rect.y + 14), 18,
                       theme.GOOD, bold=True, anchor="topright")

        self.draw_captured(rect, color, captured, advantage)

    def draw_captured(self, rect, color, captured, advantage) -> None:
        """La rangee des pieces prises : une icone par type, suivie de son
        nombre. Chaque groupe est pose apres le precedent, jamais dessus."""
        taille = self.L.captured
        x = rect.x + 40
        milieu = rect.y + 36 + taille // 2
        # on s'arrete avant l'avantage materiel, sinon la rangee passe dessous
        limite = rect.right - 16
        if advantage > 0:
            limite -= theme.font(18, True).size("+%d" % advantage)[0] + 12

        for piece_type in ORDER:
            count = captured.count(piece_type)
            if not count:
                continue
            nombre = "×%d" % count if count > 1 else ""
            largeur = taille + (theme.font(14).size(nombre)[0] + 3 if nombre else 0)
            if x + largeur > limite:
                theme.text(self.screen, "…", (x, milieu), 16, theme.TEXT_DIM, anchor="midleft")
                return
            self.screen.blit(piece_surface(chess.Piece(piece_type, not color), taille),
                             (x, rect.y + 36))
            x += taille
            if nombre:
                x = theme.text(self.screen, nombre, (x + 3, milieu), 14, theme.TEXT_DIM,
                               anchor="midleft").right
            x += 9

    def draw_thinking(self) -> None:
        rect = self.think_rect
        pygame.draw.rect(self.screen, theme.PANEL, rect, border_radius=10)
        theme.text(self.screen, "RÉFLEXION DU MOTEUR", (rect.x + 16, rect.y + 12), 13,
                   theme.TEXT_DIM, bold=True)

        if not any(self.players.values()):
            theme.text(self.screen, "Aucun moteur en jeu.", (rect.x + 16, rect.y + 40), 17, theme.TEXT_DIM)
            theme.text(self.screen, "Clique sur un nom de joueur pour en choisir un.",
                       (rect.x + 16, rect.y + 66), 15, theme.TEXT_DIM)
            return

        info = self.worker.info
        live = self.thinking_for is not None
        elapsed = self.worker.elapsed if live else info.elapsed
        label = info.label if (live or self.moves) else "en attente"
        theme.text(self.screen, label or "-", (rect.x + 16, rect.y + 34), 17,
                   theme.ACCENT if live else theme.TEXT_DIM)

        cells = [
            ("Profondeur", str(info.depth) if info.depth else "-"),
            ("Nœuds", "{:,}".format(info.nodes).replace(",", " ") if info.nodes else "-"),
            ("Évaluation", self._score_text(info.score)),
            ("Temps", self._duration(elapsed) if elapsed else "-"),
        ]
        column = (self.L.panel_w - 32) // 4
        for index, (title, value) in enumerate(cells):
            cx = rect.x + 16 + index * column
            theme.text(self.screen, title, (cx, rect.y + 62), 13, theme.TEXT_DIM)
            theme.text(self.screen, value, (cx, rect.y + 80), 18, theme.TEXT, bold=True)

        theme.text(self.screen, self._fit(self.chrono_line(), 15, self.L.panel_w - 32),
                   (rect.x + 16, rect.y + 110), 15, theme.GOOD)

        line = ""
        if info.pv:
            # la variante se lit depuis la position ou la recherche a demarre
            origin = chess.Board(self._search_fen) if self._search_fen else self.board
            try:
                line = origin.variation_san(info.pv)
            except (ValueError, AssertionError):
                line = " ".join(move.uci() for move in info.pv)
        theme.text(self.screen, self._fit("Variante : " + line if line else "", 15, self.L.panel_w - 32),
                   (rect.x + 16, rect.y + 136), 15, theme.TEXT_DIM)

    def draw_move_list(self) -> None:
        rect = self.list_rect
        pygame.draw.rect(self.screen, theme.PANEL, rect, border_radius=10)
        theme.text(self.screen, "COUPS", (rect.x + 16, rect.y + 14), 13, theme.TEXT_DIM, bold=True)

        self._row_hits = []
        rows = self.rows()
        top = rect.y + 40
        visible = max(1, (rect.bottom - 36 - top) // ROW_H)
        theme.text(self.screen, "Flèches pour naviguer · clic sur un coup pour y aller",
                   (rect.x + 16, rect.bottom - 26), 14, theme.TEXT_DIM)
        maximum = max(0, len(rows) - visible)
        if self.follow:
            self.scroll = maximum
        self.scroll = min(self.scroll, maximum)

        if not rows:
            theme.text(self.screen, "La partie n'a pas encore commencé.", (rect.x + 16, top + 4),
                       16, theme.TEXT_DIM)
            return

        for index, (number, white, black) in enumerate(rows[self.scroll:self.scroll + visible]):
            row_y = top + index * ROW_H
            if (self.scroll + index) % 2 == 0:
                pygame.draw.rect(self.screen, theme.PANEL_SOFT,
                                 (rect.x + 10, row_y - 2, self.L.panel_w - 20, ROW_H - 2),
                                 border_radius=6)
            theme.text(self.screen, "%d." % number, (rect.x + 20, row_y + 1), 16, theme.TEXT_DIM)
            for (san, ply), x in ((white, rect.x + 66), (black, rect.x + 206)):
                if not san:
                    continue
                cell = pygame.Rect(x - 8, row_y - 2, 130, ROW_H - 2)
                current = ply is not None and ply == self.cursor
                if current:
                    pygame.draw.rect(self.screen, (52, 64, 88), cell, border_radius=6)
                theme.text(self.screen, san, (x, row_y + 1), 16,
                           theme.ACCENT if current else theme.TEXT, bold=current)
                if ply is not None:
                    self._row_hits.append((cell, ply))

    def draw_promotion(self) -> None:
        veil = pygame.Surface((self.L.board, self.L.board), pygame.SRCALPHA)
        veil.fill((10, 12, 15, 190))
        self.screen.blit(veil, (self.L.board_x, self.L.board_y))
        rects = self._promotion_rects()
        panel = pygame.Rect(rects[0][0].left - 12, rects[0][0].top - 56,
                            rects[-1][0].right - rects[0][0].left + 24, self.L.promo + 68)
        pygame.draw.rect(self.screen, theme.PANEL, panel, border_radius=12)
        pygame.draw.rect(self.screen, theme.BORDER, panel, width=1, border_radius=12)
        theme.text(self.screen, "Promotion", (panel.centerx, panel.top + 18), 18, theme.TEXT,
                   bold=True, anchor="midtop")
        for rect, piece_type in rects:
            hover = rect.collidepoint(self.mouse)
            pygame.draw.rect(self.screen, (58, 64, 78) if hover else theme.PANEL_SOFT, rect,
                             border_radius=8)
            self.screen.blit(piece_surface(chess.Piece(piece_type, self.board.turn), self.L.promo), rect)

    def draw_menu(self) -> None:
        panel, rects = self._menu_rects(self.menu)
        shadow = pygame.Surface((panel.width + 16, panel.height + 16), pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 90))
        self.screen.blit(shadow, (panel.x - 8, panel.y - 4))
        pygame.draw.rect(self.screen, theme.PANEL_SOFT, panel, border_radius=10)
        pygame.draw.rect(self.screen, theme.BORDER, panel, width=1, border_radius=10)
        current = self.name_of(self.menu)
        for rect, (label, _) in rects:
            hover = rect.collidepoint(self.mouse)
            if hover:
                pygame.draw.rect(self.screen, (62, 69, 84), rect, border_radius=8)
            selected = label == current
            theme.text(self.screen, label, (rect.x + 14, rect.centery), 17,
                       theme.ACCENT if selected else theme.TEXT, bold=selected, anchor="midleft")

    def draw_result(self) -> None:
        """Le panneau de fin de partie : resultat, vainqueur, et le bilan des
        deux camps. C'est l'image qu'on garde au montage."""
        outcome = self.board.outcome(claim_draw=True)
        if outcome is None:
            return

        veil = pygame.Surface((self.L.board, self.L.board), pygame.SRCALPHA)
        veil.fill((8, 10, 13, 205))
        self.screen.blit(veil, (self.L.board_x, self.L.board_y))

        card, buttons = self._result_rects()
        shadow = pygame.Surface((card.width + 40, card.height + 40), pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 120), shadow.get_rect(), border_radius=28)
        self.screen.blit(shadow, (card.x - 20, card.y - 14))
        pygame.draw.rect(self.screen, theme.PANEL, card, border_radius=16)
        pygame.draw.rect(self.screen, theme.BORDER, card, width=1, border_radius=16)

        raison = TERMINATIONS.get(outcome.termination, "fin de partie")
        theme.text(self.screen, raison.capitalize(), (card.centerx, card.y + 26), 30,
                   theme.ACCENT, bold=True, anchor="midtop")

        if outcome.winner is None:
            verdict = "Personne ne gagne"
        else:
            verdict = "%s gagne avec les %s" % (
                self.name_of(outcome.winner),
                "blancs" if outcome.winner == chess.WHITE else "noirs")
        theme.text(self.screen, self._fit(verdict, 19, card.width - 48),
                   (card.centerx, card.y + 70), 19, theme.TEXT, anchor="midtop")
        theme.text(self.screen, "%s  ·  %d coups" % (outcome.result(), self.board.fullmove_number - 1),
                   (card.centerx, card.y + 98), 16, theme.TEXT_DIM, anchor="midtop")

        pygame.draw.line(self.screen, theme.BORDER, (card.x + 40, card.y + 132),
                         (card.right - 40, card.y + 132))

        for index, color in enumerate((chess.WHITE, chess.BLACK)):
            x = card.x + 44 + index * (card.width - 88) // 2
            pastille = pygame.Rect(x, card.y + 152, 11, 11)
            pygame.draw.rect(self.screen, (245, 245, 245) if color == chess.WHITE else (26, 26, 26),
                             pastille, border_radius=6)
            pygame.draw.rect(self.screen, theme.BORDER, pastille, width=1, border_radius=6)
            theme.text(self.screen, self._fit(self.name_of(color), 17, 170),
                       (x + 20, card.y + 148), 17, theme.TEXT, bold=True)
            for line_index, line in enumerate(self._side_report(color)):
                theme.text(self.screen, line, (x, card.y + 180 + line_index * 22), 15, theme.TEXT_DIM)

        for rect, label, _ in buttons:
            hover = rect.collidepoint(self.mouse)
            pygame.draw.rect(self.screen, (58, 64, 78) if hover else theme.PANEL_SOFT, rect,
                             border_radius=9)
            pygame.draw.rect(self.screen, theme.BORDER, rect, width=1, border_radius=9)
            theme.text(self.screen, label, rect.center, 17, theme.TEXT, anchor="center")

    def _side_report(self, color: chess.Color):
        """Les deux ou trois lignes de bilan d'un camp."""
        camp = "blancs" if color == chess.WHITE else "noirs"
        records = [r for r in self.log.records if r.color == camp]
        if not records:
            return ["aucun coup"]
        total = sum(r.seconds for r in records)
        lines = ["%d coups joues" % len(records),
                 "%s par coup" % self._duration(total / len(records))]
        nodes = sum(r.nodes for r in records)
        if nodes:
            lines.append("%s positions examinees" % "{:,}".format(nodes).replace(",", " "))
        return lines

    def _fit(self, message: str, size: int, max_width: int) -> str:
        police = theme.font(size)
        if police.size(message)[0] <= max_width:
            return message
        while message and police.size(message + "...")[0] > max_width:
            message = message[:-1]
        return message + "..."

    # ----------------------------------------------------------------- boucle
    def run(self) -> None:
        while self.running:
            for event in pygame.event.get():
                self.handle(event)
            self.tick_engine()
            self.draw()
            pygame.display.flip()
            self.clock.tick(60)
        self.log.finish("*", "fenêtre fermée")
        self.log.close()
        pygame.quit()
