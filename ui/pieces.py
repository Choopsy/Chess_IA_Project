"""Sprites des pieces.

python-chess embarque deja un jeu de pieces vectorielles (celui de Colin M.L.
Burnett, le meme que sur Lichess) : on les recupere en SVG et pygame les
rasterise a la taille voulue. Aucune image a telecharger, et un rendu net quelle
que soit la taille des cases.

Si jamais la version de SDL_image ne sait pas lire le SVG, on retombe sur les
caracteres Unicode des pieces, puis sur de simples lettres.
"""

import io

import chess
import chess.svg
import pygame

from . import theme

_cache = {}

_UNICODE = {
    "K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
    "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟",
}


def piece_surface(piece: chess.Piece, size: int) -> pygame.Surface:
    key = (piece.symbol(), size)
    if key not in _cache:
        _cache[key] = _render(piece, size)
    return _cache[key]


def preload(*sizes: int) -> None:
    """Prepare tous les sprites d'avance pour eviter un a-coup au premier rendu."""
    for size in sizes:
        for symbol in _UNICODE:
            piece_surface(chess.Piece.from_symbol(symbol), size)


def _render(piece: chess.Piece, size: int) -> pygame.Surface:
    svg = chess.svg.piece(piece)
    svg = svg.replace("<svg ", '<svg width="%d" height="%d" ' % (size, size), 1)
    try:
        return pygame.image.load(io.BytesIO(svg.encode("utf-8")), "piece.svg").convert_alpha()
    except Exception:
        return _fallback(piece, size)


def _fallback(piece: chess.Piece, size: int) -> pygame.Surface:
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    glyph = _UNICODE[piece.symbol()]
    body = (250, 250, 250) if piece.color == chess.WHITE else (30, 30, 30)
    edge = (30, 30, 30) if piece.color == chess.WHITE else (235, 235, 235)
    police = theme.font(int(size * 0.86))
    if police.size(glyph)[0] < size * 0.2:  # la police n'a pas les symboles d'echecs
        glyph = piece.symbol().upper()
        police = theme.font(int(size * 0.6), bold=True)
    centre = (size // 2, size // 2)
    outline = police.render(glyph, True, edge)
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        surface.blit(outline, outline.get_rect(center=(centre[0] + dx, centre[1] + dy)))
    fill = police.render(glyph, True, body)
    surface.blit(fill, fill.get_rect(center=centre))
    return surface
