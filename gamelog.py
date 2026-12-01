"""Chronometrage des coups et journal de partie.

Une ligne par coup dans un CSV, et un resume en fin de partie. C'est la
matiere premiere des graphiques de fin de serie : combien de temps met chaque
version du moteur, combien de positions elle examine, et a quelle vitesse.
"""

from __future__ import annotations

import csv
import os
import re

import chess
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

#: Le detail coup par coup. `blancs` et `noirs` sont repetes sur chaque ligne :
#: le fichier reste lisible tout seul, et on peut concatener plusieurs parties
#: sans perdre l'affiche.
COLUMNS = [
    "blancs", "noirs", "ply", "coup", "camp", "joueur", "san", "uci",
    "secondes", "noeuds", "profondeur", "evaluation", "noeuds_par_seconde",
]

#: Une ligne par partie terminee, toutes parties confondues : c'est le tableau
#: qui dit qui a gagne, contre qui, comment, et en combien de temps.
INDEX_COLUMNS = [
    "horodatage", "blancs", "noirs", "resultat", "vainqueur", "raison", "coups",
    "temps_moyen_blancs", "temps_moyen_noirs", "noeuds_blancs", "noeuds_noirs",
    "journal", "fen_initiale",
]
INDEX_NAME = "parties.csv"
FAVORIS_NAME = "favoris.txt"
CORBEILLE = "corbeille"


@dataclass
class MoveRecord:
    ply: int                        #: numero du demi-coup, a partir de 1
    fullmove: int                   #: numero du coup au sens des echecs
    color: str                      #: "blancs" ou "noirs"
    player: str                     #: nom du joueur ou du moteur
    san: str
    uci: str
    seconds: float
    nodes: int = 0
    depth: int = 0
    score: Optional[float] = None

    @property
    def nps(self) -> Optional[float]:
        if self.nodes and self.seconds > 0:
            return self.nodes / self.seconds
        return None

    def as_row(self):
        return [
            self.ply, self.fullmove, self.color, self.player, self.san, self.uci,
            "%.4f" % self.seconds, self.nodes or "", self.depth or "",
            "" if self.score is None else "%.2f" % self.score,
            "" if self.nps is None else "%.0f" % self.nps,
        ]


def format_duration(seconds: float) -> str:
    """Duree lisible : les moteurs rapides se comptent en fractions de milliseconde,
    les moteurs profonds en secondes."""
    if seconds < 0.01:
        return "%.2f ms" % (seconds * 1000)
    if seconds < 1:
        return "%d ms" % round(seconds * 1000)
    if seconds < 60:
        return "%.2f s" % seconds
    minutes, rest = divmod(int(seconds), 60)
    return "%d min %d s" % (minutes, rest)


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "joueur"


class GameLog:
    """Ecrit le journal d'une partie au fil de l'eau.

    Le fichier n'est cree qu'au premier coup : pas de CSV vide si on lance le
    programme pour le refermer aussitot.
    """

    def __init__(self, white: str, black: str, directory: str = "logs", enabled: bool = True,
                 start_fen: str = chess.STARTING_FEN):
        self.white = white
        self.black = black
        self.start_fen = start_fen
        self.directory = directory
        self.enabled = enabled
        self.records: List[MoveRecord] = []
        self.path: Optional[str] = None
        self._file = None
        self._writer = None
        self._finished = False

    def _ensure_file(self) -> None:
        if self._file is not None or not self.enabled:
            return
        os.makedirs(self.directory, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%Hh%M")
        name = "%s_%s_vs_%s.csv" % (stamp, _slug(self.white), _slug(self.black))
        self.path = os.path.join(self.directory, name)
        self._file = open(self.path, "w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file, delimiter=";")
        self._writer.writerow(COLUMNS)

    def set_players(self, white: str, black: str) -> None:
        """Les joueurs peuvent changer en cours de partie (menu de l'interface)."""
        self.white, self.black = white, black

    def record(self, entry: MoveRecord) -> None:
        self.records.append(entry)
        self._ensure_file()
        if self._writer is not None:
            self._writer.writerow([self.white, self.black] + entry.as_row())
            self._file.flush()

    def finish(self, result: str, reason: str = "") -> None:
        """Ajoute la partie a l'index `logs/parties.csv`. Sans effet si aucun
        coup n'a ete joue, ou si la partie a deja ete cloturee."""
        if self._finished or not self.records or not self.enabled:
            # Sans journalisation, il n'y a pas de fichier de coups : inscrire la
            # partie dans l'index creerait une ligne impossible a rejouer.
            return
        self._finished = True

        winner = {"1-0": self.white, "0-1": self.black}.get(result)
        if winner is None:
            winner = "nulle" if result == "1/2-1/2" else "partie interrompue"

        def side(camp):
            return [r for r in self.records if r.color == camp]

        def mean(entries):
            return "%.4f" % (sum(r.seconds for r in entries) / len(entries)) if entries else ""

        blancs, noirs = side("blancs"), side("noirs")
        os.makedirs(self.directory, exist_ok=True)
        index = os.path.join(self.directory, INDEX_NAME)
        migrate_index(self.directory)
        fresh = not os.path.exists(index)
        with open(index, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, delimiter=";")
            if fresh:
                writer.writerow(INDEX_COLUMNS)
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                self.white, self.black, result, winner, reason,
                max((r.fullmove for r in self.records), default=0),
                mean(blancs), mean(noirs),
                sum(r.nodes for r in blancs) or "",
                sum(r.nodes for r in noirs) or "",
                os.path.basename(self.path) if self.path else "",
                self.start_fen,
            ])
        self.index_path = index

    # -- lecture -------------------------------------------------------------
    def for_player(self, player: str) -> List[MoveRecord]:
        return [r for r in self.records if r.player == player]

    def last(self, player: str) -> Optional[MoveRecord]:
        entries = self.for_player(player)
        return entries[-1] if entries else None

    def average(self, player: str) -> Optional[float]:
        entries = self.for_player(player)
        return sum(r.seconds for r in entries) / len(entries) if entries else None

    def summary_lines(self) -> List[str]:
        lines = []
        if self._finished:
            lines.append("%s contre %s" % (self.white, self.black))
        for player in dict.fromkeys(r.player for r in self.records):
            entries = self.for_player(player)
            total = sum(r.seconds for r in entries)
            slowest = max(entries, key=lambda r: r.seconds)
            line = "%s : %d coups, %s en moyenne (max %s au coup %d)" % (
                player, len(entries), format_duration(total / len(entries)),
                format_duration(slowest.seconds), slowest.fullmove,
            )
            nodes = sum(r.nodes for r in entries)
            if nodes and total > 0:
                line += ", %s noeuds soit %s/s" % (
                    "{:,}".format(nodes).replace(",", " "),
                    "{:,}".format(int(nodes / total)).replace(",", " "),
                )
            lines.append(line)
        return lines

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
            self._writer = None


# ---------------------------------------------------------------------------
# Relecture de l'historique
# ---------------------------------------------------------------------------

def migrate_index(directory: str = "logs") -> None:
    """Ajoute les colonnes manquantes a un index ecrit par une version anterieure.

    On n'ecrase jamais de donnees : les anciennes lignes sont simplement
    completees par des valeurs vides.
    """
    path = os.path.join(directory, INDEX_NAME)
    if not os.path.exists(path):
        return
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle, delimiter=";"))
    if not rows or rows[0] == INDEX_COLUMNS:
        return
    ancien = rows[0]
    corps = []
    for row in rows[1:]:
        donnees = dict(zip(ancien, row))
        corps.append([donnees.get(colonne, "") for colonne in INDEX_COLUMNS])
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(INDEX_COLUMNS)
        writer.writerows(corps)


def read_index(directory: str = "logs") -> List[dict]:
    """Toutes les parties terminees, de la plus recente a la plus ancienne."""
    migrate_index(directory)
    path = os.path.join(directory, INDEX_NAME)
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as handle:
        rows = [dict(row) for row in csv.DictReader(handle, delimiter=";")]
    rows.reverse()
    return rows


def load_moves(directory: str, journal: str) -> List[chess.Move]:
    """Reconstruit les coups d'une partie a partir de son journal detaille."""
    path = os.path.join(directory, journal)
    moves = []
    if not journal or not os.path.exists(path):
        return moves
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter=";"):
            uci = (row.get("uci") or "").strip()
            if uci:
                try:
                    moves.append(chess.Move.from_uci(uci))
                except ValueError:
                    break
    return moves


class Favorites:
    """Les parties mises de cote, dans un simple fichier texte.

    Volontairement separe de `parties.csv` : l'index reste en ecriture seule,
    jamais reecrit pendant que tu joues.
    """

    def __init__(self, directory: str = "logs", name: str = FAVORIS_NAME):
        self.path = os.path.join(directory, name)
        self.items = set()
        self.reload()

    def reload(self) -> None:
        self.items = set()
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as handle:
                self.items = {ligne.strip() for ligne in handle if ligne.strip()}

    def __contains__(self, journal: str) -> bool:
        return journal in self.items

    def toggle(self, journal: str) -> bool:
        if not journal:
            return False
        if journal in self.items:
            self.items.discard(journal)
        else:
            self.items.add(journal)
        self.save()
        return journal in self.items

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as handle:
            for journal in sorted(self.items):
                handle.write(journal + "\n")


def _cle(row: dict):
    """De quoi reconnaitre une ligne de l'index sans ambiguite."""
    return tuple((row.get(colonne) or "") for colonne in ("horodatage", "blancs", "noirs", "journal"))


def is_playable(directory: str, row: dict) -> bool:
    """Une partie est rejouable si son journal de coups existe encore."""
    journal = row.get("journal") or ""
    return bool(journal) and os.path.exists(os.path.join(directory, journal))


def delete_games(directory: str, rows: List[dict]) -> int:
    """Retire des parties de l'index et met leur journal a la corbeille.

    Rien n'est efface pour de bon : les journaux partent dans `logs/corbeille/`,
    on peut donc toujours revenir en arriere a la main.
    """
    if not rows:
        return 0
    migrate_index(directory)
    path = os.path.join(directory, INDEX_NAME)
    if not os.path.exists(path):
        return 0

    cibles = {_cle(row) for row in rows}
    with open(path, newline="", encoding="utf-8") as handle:
        lues = list(csv.DictReader(handle, delimiter=";"))
    gardees = [row for row in lues if _cle(row) not in cibles]
    supprimees = len(lues) - len(gardees)
    if not supprimees:
        return 0

    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(INDEX_COLUMNS)
        for row in gardees:
            writer.writerow([row.get(colonne) or "" for colonne in INDEX_COLUMNS])

    corbeille = os.path.join(directory, CORBEILLE)
    for row in rows:
        journal = row.get("journal") or ""
        source = os.path.join(directory, journal)
        if journal and os.path.exists(source):
            os.makedirs(corbeille, exist_ok=True)
            try:
                os.replace(source, os.path.join(corbeille, journal))
            except OSError:
                pass
    return supprimees
