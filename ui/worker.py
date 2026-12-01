"""Fait reflechir un moteur dans un thread separe.

A l'etape 1 le moteur repond instantanement, mais des le minimax il prendra
plusieurs secondes. Sans ce thread, la fenetre se figerait pendant la recherche
(souris qui ne repond plus, fenetre "ne repond pas" sous Windows). En prime, le
moteur peut publier sa progression pendant qu'il cherche : c'est ce qui remplit
le panneau de reflexion en direct.
"""

import threading
import time
from typing import Optional

import chess

from engine.base import Engine, SearchInfo


class EngineWorker:
    def __init__(self):
        self._lock = threading.Lock()
        self._info = SearchInfo()
        self._move: Optional[chess.Move] = None
        self._error: Optional[BaseException] = None
        self._busy = False
        self._generation = 0
        self._started = 0.0

    # -- pilotage ------------------------------------------------------------
    def start(self, engine: Engine, board: chess.Board) -> None:
        """Lance la recherche sur une copie de la position."""
        snapshot = board.copy()
        with self._lock:
            self._generation += 1
            generation = self._generation
            self._info = SearchInfo(label="réflexion en cours")
            self._move = None
            self._error = None
            self._busy = True
            self._started = time.perf_counter()
        started = self._started

        def report(info: SearchInfo) -> None:
            info.elapsed = time.perf_counter() - started
            with self._lock:
                if generation == self._generation:
                    self._info = info

        def run() -> None:
            try:
                move = engine.choose_move(snapshot, report=report)
                error = None
            except BaseException as exc:  # on ne veut pas tuer l'UI pour un bug moteur
                move, error = None, exc
            with self._lock:
                if generation != self._generation:
                    return  # partie relancee entre-temps : ce resultat ne vaut plus rien
                self._move = move
                self._error = error
                self._busy = False
                self._info.elapsed = time.perf_counter() - started

        threading.Thread(target=run, daemon=True, name="engine-search").start()

    def cancel(self) -> None:
        """Ignore la recherche en cours (nouvelle partie, annulation...)."""
        with self._lock:
            self._generation += 1
            self._busy = False
            self._move = None
            self._error = None
            self._info = SearchInfo()

    def take_move(self) -> Optional[chess.Move]:
        """Recupere le coup trouve, une seule fois."""
        with self._lock:
            move, self._move = self._move, None
            return move

    # -- lecture -------------------------------------------------------------
    @property
    def busy(self) -> bool:
        with self._lock:
            return self._busy

    @property
    def info(self) -> SearchInfo:
        with self._lock:
            return self._info

    @property
    def error(self) -> Optional[BaseException]:
        with self._lock:
            return self._error

    @property
    def elapsed(self) -> float:
        with self._lock:
            return time.perf_counter() - self._started if self._started else 0.0
