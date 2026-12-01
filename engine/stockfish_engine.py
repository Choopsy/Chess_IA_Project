"""Etape 9 : un etalon de force connue.

Nos Elo n'ont pas d'unite : `+1723` veut dire « 1723 points de plus que
Random v0 », et ce zero est arbitraire. Pour traduire, il faut un adversaire
dont on connait la cote. Stockfish sait jouer volontairement moins bien, a une
force reglee en Elo (`UCI_Elo`) : c'est notre etalon.

Ce que vaut cet etalon, honnetement :

* son Elo est calibre sur **CCRL**, un classement de moteurs entre eux, pas sur
  des humains. Un 1400 CCRL n'est pas un 1400 chess.com ;
* il est calibre a une cadence de 2 minutes + 1 seconde, et on le fait jouer a
  0,1 seconde par coup pour que les tournois restent rapides. A cette cadence
  il n'est pas exactement a sa cote nominale ;
* bride, il tire ses coups au hasard parmi les bons : deux parties avec la meme
  graine ne sont pas identiques. Les tournois contre lui ne sont donc pas
  reproductibles coup pour coup -- ce qui ne cree pas de doublon pour autant.

C'est pour ca qu'on en prend **plusieurs**, a des forces differentes : si notre
echelle est juste, l'ecart mesure entre deux etalons doit retrouver leur ecart
nominal. Sinon, la page de statistiques le montre.

Ou est l'executable : la variable d'environnement `STOCKFISH_PATH`, sinon le
dossier `stockfish/` a la racine du projet (on y cherche, en profondeur, un
fichier dont le nom commence par `stockfish`), sinon une commande `stockfish`
dans le PATH. Sans executable, les trois etalons restent dans le registre mais
refusent de jouer, avec un message qui dit ou le mettre.
"""

import atexit
import os
import shutil
import threading
import time
from typing import Dict, Optional, Tuple

import chess
import chess.engine

from .base import Engine, Reporter, SearchInfo

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, "stockfish")

#: Une fois trouve, le chemin est garde ; `trouver(rafraichir=True)` relance la recherche.
_chemin: Optional[str] = None
_cherche = False

#: Un processus Stockfish par force, partage par toutes les instances. Le
#: tournoi cree un moteur neuf a chaque partie : lancer un processus a chaque
#: fois serait lent, et sous Windows on finirait avec des dizaines de
#: processus orphelins.
_processus: Dict[Tuple[str, int], chess.engine.SimpleEngine] = {}
_verrou = threading.Lock()


def sous_wsl() -> bool:
    """Tourne-t-on dans WSL, le Linux integre a Windows ?

    Ca change tout pour Stockfish : sous WSL, un `.exe` Windows se lance tres
    bien depuis Linux. Le projet est souvent utilise depuis WSL, avec
    l'executable Windows telecharge sur le site officiel.
    """
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        with open("/proc/version", encoding="utf-8", errors="ignore") as handle:
            return "microsoft" in handle.read().lower()
    except OSError:
        return False


def _candidats():
    """Les fichiers `stockfish*` du dossier, rangés en (natifs, windows).

    Un binaire natif passe toujours avant un `.exe` : sous WSL, lancer un
    executable Windows passe par une passerelle, un peu plus lente au demarrage.
    """
    natifs, windows = [], []
    if not os.path.isdir(DOSSIER):
        return natifs, windows
    for racine, _, fichiers in os.walk(DOSSIER):
        for fichier in fichiers:
            nom = fichier.lower()
            if not nom.startswith("stockfish"):
                continue
            chemin = os.path.join(racine, fichier)
            if nom.endswith(".exe"):
                windows.append(chemin)
            elif "." not in nom and os.access(chemin, os.X_OK):
                natifs.append(chemin)
    return sorted(natifs), sorted(windows)


def trouver(rafraichir: bool = False) -> Optional[str]:
    """Le chemin de l'executable Stockfish, ou None."""
    global _chemin, _cherche
    if _cherche and not rafraichir:
        return _chemin
    _cherche, _chemin = True, None

    variable = os.environ.get("STOCKFISH_PATH")
    if variable and os.path.isfile(variable):
        _chemin = variable
        return _chemin

    # On ne retient que ce qui peut demarrer ici : un .exe sous Windows ou sous
    # WSL, un binaire Linux ailleurs. (La premiere version refusait les .exe
    # sous WSL, ce qui etait exactement le cas d'usage du projet.)
    natifs, windows = _candidats()
    if os.name == "nt":
        utilisables = windows
    elif sous_wsl():
        utilisables = natifs + windows
    else:
        utilisables = natifs
    if utilisables:
        _chemin = utilisables[0]
        return _chemin

    _chemin = shutil.which("stockfish")
    return _chemin


def _fermer_tout() -> None:
    with _verrou:
        for moteur in _processus.values():
            try:
                moteur.quit()
            except Exception:
                pass
        _processus.clear()


# Le piege : le fil de fond de python-chess n'est pas un fil demon. A la sortie,
# Python attend la fin des fils non demons **avant** d'executer `atexit`. Or
# c'est `atexit` qui fermait Stockfish, donc qui aurait arrete ce fil : chacun
# attendait l'autre, et le programme ne se terminait jamais. On s'inscrit donc
# au crochet que Python appelle juste avant d'attendre les fils (celui
# qu'utilise `concurrent.futures`) ; `atexit` reste en filet de securite.
try:
    threading._register_atexit(_fermer_tout)
except (AttributeError, RuntimeError):
    def _guetteur():
        threading.main_thread().join()
        _fermer_tout()
    threading.Thread(target=_guetteur, name="fermeture-stockfish", daemon=True).start()
atexit.register(_fermer_tout)


class StockfishEngine(Engine):
    """Stockfish bride a une force donnee. A ne pas confondre avec nos moteurs :
    il ne fait pas partie de la serie, il sert a la mesurer."""

    name = "Stockfish · étalon"
    etiquette = "étalon externe"
    elo = 1400
    temps = 0.1          #: secondes par coup

    def __init__(self, seed: Optional[int] = None):
        # La graine est acceptee pour respecter le contrat commun, mais
        # Stockfish bride tire ses coups lui-meme : elle n'a pas d'effet.
        self.seed = seed
        self._partie = object()

    # ------------------------------------------------------------ disponibilite
    @classmethod
    def disponible(cls) -> bool:
        return trouver() is not None

    @classmethod
    def pourquoi_indisponible(cls) -> str:
        if trouver() is not None:
            return ""
        natifs, windows = _candidats()
        if windows and os.name != "nt":
            # Le cas le plus deroutant : le fichier est la, mais pas pour ce
            # systeme. On le dit plutot que de pretendre qu'il manque.
            return ("Stockfish trouve (%s), mais c'est un executable Windows et ce"
                    " Python tourne sous Linux. Lance le projet depuis Windows ou WSL,"
                    " ou pose la version Linux de Stockfish dans %s."
                    % (os.path.basename(windows[0]), DOSSIER))
        return ("Stockfish introuvable. Telecharge-le sur stockfishchess.org et pose"
                " l'executable dans %s (ou indique son chemin dans la variable"
                " d'environnement STOCKFISH_PATH)." % DOSSIER)

    # ----------------------------------------------------------------- moteur
    def _moteur(self) -> chess.engine.SimpleEngine:
        chemin = trouver()
        if chemin is None:
            raise RuntimeError(self.pourquoi_indisponible())
        cle = (chemin, self.elo)
        with _verrou:
            moteur = _processus.get(cle)
            if moteur is None:
                moteur = chess.engine.SimpleEngine.popen_uci(chemin)
                option = moteur.options.get("UCI_Elo")
                if option is None:
                    moteur.quit()
                    raise RuntimeError("Cette version de Stockfish ne sait pas jouer a un"
                                       " Elo donne (option UCI_Elo absente).")
                if not option.min <= self.elo <= option.max:
                    moteur.quit()
                    raise RuntimeError("Ta version de Stockfish ne descend pas a %d : elle"
                                       " accepte de %d a %d." % (self.elo, option.min, option.max))
                # Un seul fil de calcul : en tournoi parallele, chaque partie a
                # son coeur, et un Stockfish qui en prendrait huit fausserait tout.
                moteur.configure({"UCI_LimitStrength": True, "UCI_Elo": self.elo,
                                  "Threads": 1})
                _processus[cle] = moteur
            return moteur

    def choose_move(self, board: chess.Board, report: Optional[Reporter] = None) -> chess.Move:
        moteur = self._moteur()
        debut = time.perf_counter()
        # `game` signale a Stockfish qu'une nouvelle partie commence quand on
        # change d'instance : il vide alors sa memoire de la partie precedente.
        with _verrou:
            resultat = moteur.play(board, chess.engine.Limit(time=self.temps),
                                   game=self._partie, info=chess.engine.INFO_ALL)
        if report is not None:
            info = resultat.info or {}
            score = info.get("score")
            valeur = None
            if score is not None:
                vu = score.pov(board.turn)
                valeur = (100.0 if vu.mate() and vu.mate() > 0 else -100.0) if vu.is_mate() \
                    else vu.score() / 100.0
            report(SearchInfo(depth=info.get("depth", 0), nodes=info.get("nodes", 0),
                              score=valeur, pv=list(info.get("pv", [])),
                              elapsed=time.perf_counter() - debut,
                              label="Stockfish bridé à %d Elo" % self.elo))
        return resultat.move


class Stockfish1400(StockfishEngine):
    name = "Stockfish · 1400"
    elo = 1400


class Stockfish1700(StockfishEngine):
    name = "Stockfish · 1700"
    elo = 1700


class Stockfish2000(StockfishEngine):
    name = "Stockfish · 2000"
    elo = 2000
