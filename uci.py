"""Etape 10 : le moteur parle UCI, la langue des logiciels d'echecs.

    python uci.py                     # puis on lui parle sur l'entree standard

UCI (Universal Chess Interface) est un protocole texte, ligne par ligne. Le
logiciel (Cute Chess, Arena, En Croissant, lichess-bot...) envoie :

    uci                         -> le moteur se presente, liste ses options, « uciok »
    isready                     -> « readyok » quand il est pret
    setoption name Moteur value tt10k
    ucinewgame                  -> nouvelle partie (on oublie la table)
    position startpos moves e2e4 e7e5
    go wtime 180000 btime 175000 winc 2000 binc 2000
                                -> il cherche, publie des lignes « info », puis
                                   repond « bestmove g1f3 »
    stop                        -> repondre tout de suite avec le meilleur coup connu
    quit

Reflexion sur le temps adverse (« pondering ») : avec son coup, le moteur
annonce celui qu'il attend de l'adversaire (« bestmove g1f3 ponder b8c6 »).
Le logiciel lui fait alors chercher la position d'apres ce coup pendant que
l'adversaire reflechit (« go ponder »). Si l'adversaire joue le coup prevu
(« ponderhit »), la recherche continue avec la vraie pendule ; sinon
(« stop »), elle est abandonnee, mais la table de transposition garde ce
qu'elle a appris.

Le taux de reussite de ces predictions est suivi : une ligne « info string »
apres chaque coup de l'adversaire, et une ligne par partie dans
logs/lichess/predictions.csv.

Grace au contrat `Engine.choose_move` pose au premier episode, n'importe quel
moteur du registre peut parler UCI. Par defaut c'est `ttpendule`, celui qui sait
gerer une pendule. Les moteurs a profondeur fixe ignorent la pendule.

Rien d'autre que du UCI ne doit sortir sur la sortie standard : les messages
pour les humains vont sur la sortie d'erreur.
"""

import os
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chess

from engine import ENGINES, etalons
from engine.evaluation import MATE
from engine.iteratif_engine import PROFONDEUR_MAX, IteratifEngine
from engine.pendule_engine import PenduleEngine, temps_pour

RACINE = os.path.dirname(os.path.abspath(__file__))
#: Les tests redirigent ce fichier ailleurs : ils n'ecrivent jamais dans logs/.
FICHIER_PREDICTIONS = os.environ.get("CHESS_IA_PREDICTIONS",
                                     os.path.join(RACINE, "logs", "lichess", "predictions.csv"))

DEFAUT = "ttpendule"
NOM = "Chess_IA_Project"
AUTEUR = "Cheun"


class Uci:
    def __init__(self, sortie=sys.stdout):
        self.sortie = sortie
        self.verrou = threading.Lock()
        self.cle = DEFAUT
        self.graine = None
        self.moteur = None
        self.board = chess.Board()
        self.fil = None
        self.debut = 0.0
        # reflexion sur le temps adverse
        self.pondere = False              # la recherche en cours est-elle un pari ?
        self.ponder_parametres = {}
        self.ponder_board = None
        self.libere = threading.Event()   # un pari ne repond qu'apres ponderhit/stop
        self.pari_abandonne = False
        # suivi des predictions, partie par partie
        self.prediction = None            # (longueur apres notre coup, notre coup, coup attendu)
        self.predits = 0
        self.reussis = 0
        self.a_pondere = False

    # ------------------------------------------------------------- sorties
    def envoyer(self, ligne: str) -> None:
        with self.verrou:
            self.sortie.write(ligne + "\n")
            self.sortie.flush()

    def _nouveau_moteur(self):
        self.moteur = ENGINES[self.cle](seed=self.graine)

    # ------------------------------------------------------------ commandes
    def boucle(self, entree=sys.stdin) -> None:
        for ligne in entree:
            if not self.traiter(ligne.strip()):
                break
        self._attendre()

    def traiter(self, ligne: str) -> bool:
        if not ligne:
            return True
        mots = ligne.split()
        commande = mots[0]
        if commande == "uci":
            self.envoyer("id name %s (%s)" % (NOM, self.cle))
            self.envoyer("id author %s" % AUTEUR)
            nos = [c for c in ENGINES if c not in etalons()]
            self.envoyer("option name Moteur type combo default %s %s"
                         % (DEFAUT, " ".join("var %s" % c for c in nos)))
            self.envoyer("option name Graine type spin default 0 min 0 max 1000000")
            self.envoyer("uciok")
        elif commande == "isready":
            # UCI : repondre tout de suite, meme en pleine recherche
            self.envoyer("readyok")
        elif commande == "setoption":
            self._option(mots)
        elif commande == "ucinewgame":
            self._arreter()
            self._attendre()
            self._bilan_predictions()
            self._nouveau_moteur()
        elif commande == "position":
            self._attendre()
            self._position(mots)
        elif commande == "go":
            self._attendre()
            self._go(mots)
        elif commande == "ponderhit":
            self._ponderhit()
        elif commande == "stop":
            self._arreter()
            self._attendre()
        elif commande == "quit":
            self._arreter()
            self._attendre()
            self._bilan_predictions()
            return False
        else:
            print("commande ignoree : %s" % ligne, file=sys.stderr)
        return True

    def _option(self, mots) -> None:
        if "name" not in mots or "value" not in mots:
            return
        nom = " ".join(mots[mots.index("name") + 1:mots.index("value")]).lower()
        valeur = " ".join(mots[mots.index("value") + 1:])
        if nom == "moteur" and valeur in ENGINES and valeur not in etalons():
            self.cle = valeur
            self.moteur = None
        elif nom == "graine":
            self.graine = int(valeur) or None
            self.moteur = None

    def _position(self, mots) -> None:
        if len(mots) < 2:
            return
        if mots[1] == "startpos":
            board, reste = chess.Board(), mots[2:]
        elif mots[1] == "fen":
            fin = mots.index("moves") if "moves" in mots else len(mots)
            board, reste = chess.Board(" ".join(mots[2:fin])), mots[fin:]
        else:
            return
        if reste and reste[0] == "moves":
            for uci in reste[1:]:
                board.push_uci(uci)
        self.board = board

    def _go(self, mots) -> None:
        if self.moteur is None:
            self._nouveau_moteur()
        parametres = {}
        for index, mot in enumerate(mots[1:-1], start=1):
            if mot in ("wtime", "btime", "winc", "binc", "movestogo", "movetime", "nodes", "depth"):
                try:
                    parametres[mot] = int(mots[index + 1])
                except ValueError:
                    pass
        infini = "infinite" in mots
        self.pondere = "ponder" in mots
        self.pari_abandonne = False
        self.libere.clear()
        if self.pondere:
            # On cherche la position d'apres le coup attendu, sans limite :
            # c'est ponderhit qui donnera la vraie pendule.
            self.a_pondere = True
            self.ponder_parametres = parametres
            self.ponder_board = self.board.copy()
            self._regler_budget({}, True)
        else:
            self.libere.set()
            self._noter_prediction(self.board)
            self._regler_budget(parametres, infini)
        self.debut = time.perf_counter()
        board = self.board.copy()
        self.fil = threading.Thread(target=self._chercher, args=(board,), daemon=True)
        self.fil.start()

    def _regler_budget(self, p, infini) -> None:
        moteur = self.moteur
        trait = "w" if self.board.turn == chess.WHITE else "b"
        if isinstance(moteur, IteratifEngine):
            # une limite de profondeur ne vaut que pour ce coup
            moteur.profondeur_max = PROFONDEUR_MAX
        sans_pendule = not any(c in p for c in ("movetime", "nodes", trait + "time"))
        if isinstance(moteur, PenduleEngine):
            if infini or ("depth" in p and sans_pendule):
                moteur.imposer(secondes=10 ** 9)
            elif "movetime" in p:
                moteur.imposer(secondes=p["movetime"] / 1000)
            elif "nodes" in p:
                moteur.imposer(positions=p["nodes"])
            elif trait + "time" in p:
                moteur.regler(p[trait + "time"] / 1000, p.get(trait + "inc", 0) / 1000,
                              p.get("movestogo"))
            if "depth" in p:
                moteur.profondeur_max = p["depth"]
        elif isinstance(moteur, IteratifEngine):
            # Les budgets fixes des etapes 7 et 8 : on les respecte, sauf si le
            # logiciel impose autre chose pour ce coup.
            classe = type(moteur)
            moteur.budget_temps, moteur.budget_noeuds = classe.budget_temps, classe.budget_noeuds
            if infini or ("depth" in p and sans_pendule):
                moteur.budget_temps, moteur.budget_noeuds = 10 ** 9, None
            elif "movetime" in p:
                moteur.budget_temps, moteur.budget_noeuds = p["movetime"] / 1000, None
            elif "nodes" in p:
                moteur.budget_temps, moteur.budget_noeuds = None, p["nodes"]
            if "depth" in p:
                moteur.profondeur_max = p["depth"]

    def _chercher(self, board) -> None:
        try:
            coup = self.moteur.choose_move(board, report=self._info)
            attendu = self._coup_attendu(board, coup)
        except Exception as erreur:      # un moteur qui plante ne doit pas bloquer le logiciel
            print("erreur du moteur : %r" % erreur, file=sys.stderr)
            coups = list(board.legal_moves)
            coup, attendu = (coups[0] if coups else None), None
        # UCI : pendant un pari, on ne repond qu'apres ponderhit ou stop.
        self.libere.wait()
        if coup is None:
            self.envoyer("bestmove 0000")
            return
        if not self.pari_abandonne:
            self.prediction = (len(board.move_stack) + 1, coup, attendu) if attendu else None
        if attendu is not None:
            self.envoyer("bestmove %s ponder %s" % (coup.uci(), attendu.uci()))
        else:
            self.envoyer("bestmove %s" % coup.uci())

    def _coup_attendu(self, board, coup):
        """La reponse adverse que prevoit notre variante principale."""
        ligne = list(getattr(self.moteur, "_best_line", []) or [])
        if len(ligne) < 2 or ligne[0] != coup:
            return None
        apres = board.copy(stack=False)
        apres.push(coup)
        return ligne[1] if ligne[1] in apres.legal_moves else None

    # ------------------------------------------- reflexion sur le temps adverse
    def _ponderhit(self) -> None:
        """L'adversaire a joue le coup prevu : le pari devient la vraie recherche."""
        if not self.pondere:
            return
        self.pondere = False
        self.predits += 1
        self.reussis += 1
        self._annoncer_predictions()
        moteur, p, board = self.moteur, self.ponder_parametres, self.ponder_board
        ecoule = time.perf_counter() - self.debut
        trait = "w" if board.turn == chess.WHITE else "b"
        if isinstance(moteur, PenduleEngine) and trait + "time" in p:
            moteur.reprendre_la_main(ecoule, p[trait + "time"] / 1000, p.get(trait + "inc", 0) / 1000,
                                     p.get("movestogo"), board.fullmove_number)
        elif isinstance(moteur, IteratifEngine):
            classe = type(moteur)
            if "movetime" in p:
                moteur.budget_temps = ecoule + p["movetime"] / 1000
            elif classe.budget_temps is not None:
                moteur.budget_temps = ecoule + classe.budget_temps
            else:
                moteur.budget_temps, moteur.budget_noeuds = None, classe.budget_noeuds
            moteur._seuil = 0
        self.libere.set()

    # ------------------------------------------------- suivi des predictions
    def _noter_prediction(self, board) -> None:
        """Avant une recherche normale : l'adversaire a-t-il joue le coup prevu ?"""
        prevu, self.prediction = self.prediction, None
        if prevu is None:
            return
        longueur, notre_coup, attendu = prevu
        pile = board.move_stack
        if len(pile) != longueur + 1 or pile[longueur - 1] != notre_coup:
            return                       # autre partie, ou position inattendue : on ne compte pas
        self.predits += 1
        self.reussis += pile[longueur] == attendu
        self._annoncer_predictions()

    def _annoncer_predictions(self) -> None:
        taux = 100 * self.reussis / self.predits
        self.envoyer("info string prediction %d/%d (%.0f %%)" % (self.reussis, self.predits, taux))

    def _bilan_predictions(self) -> None:
        """Une ligne par partie dans logs/lichess/predictions.csv."""
        if self.predits == 0:
            return
        try:
            os.makedirs(os.path.dirname(FICHIER_PREDICTIONS), exist_ok=True)
            nouveau = not os.path.exists(FICHIER_PREDICTIONS)
            with open(FICHIER_PREDICTIONS, "a", encoding="utf-8") as fichier:
                if nouveau:
                    fichier.write("date;moteur;reflexion_adverse;predits;reussis;taux\n")
                fichier.write("%s;%s;%s;%d;%d;%.1f\n" % (
                    datetime.now().strftime("%Y-%m-%d %H:%M"), self.cle,
                    "oui" if self.a_pondere else "non", self.predits, self.reussis,
                    100 * self.reussis / self.predits))
        except OSError as erreur:
            print("predictions non enregistrees : %r" % erreur, file=sys.stderr)
        self.predits = self.reussis = 0
        self.a_pondere = False
        self.prediction = None

    def _info(self, info) -> None:
        morceaux = ["info", "depth", str(max(1, info.depth)), "nodes", str(info.nodes),
                    "time", str(int(1000 * (time.perf_counter() - self.debut)))]
        if info.score is not None:
            centi = int(round(info.score * 100))
            if abs(centi) > MATE - 1000:
                demi_coups = MATE - abs(centi)
                coups = (demi_coups + 1) // 2
                morceaux += ["score", "mate", str(coups if centi > 0 else -coups)]
            else:
                morceaux += ["score", "cp", str(centi)]
        if info.pv:
            morceaux += ["pv"] + [coup.uci() for coup in info.pv]
        self.envoyer(" ".join(morceaux))

    def _arreter(self) -> None:
        moteur = self.moteur
        if self.pondere:
            # pari perdu (ou fin de partie) : on repond, mais ce coup ne sera
            # pas joue, et sa prediction ne compte pas
            self.pondere = False
            self.pari_abandonne = True
        self.libere.set()
        if self.fil is not None and self.fil.is_alive() and isinstance(moteur, IteratifEngine):
            # Le moteur verifie son budget toutes les quelques centaines de
            # positions : un budget a zero le fait remonter avec son meilleur coup.
            moteur.budget_temps = 0.0
            moteur._seuil = 0

    def _attendre(self) -> None:
        if self.fil is not None:
            self.fil.join()
            self.fil = None


def main() -> int:
    Uci().boucle()
    return 0


if __name__ == "__main__":
    sys.exit(main())
