"""Le moteur de tournoi : ce que partagent le terminal et l'application.

Jusqu'ici les tournois se lancaient en terminal, une partie apres l'autre.
Ce module fait trois choses de plus :

* **il joue plusieurs parties a la fois**, une par coeur. Une ligue de trois
  heures tombe a une fraction ;
* **il tourne dans son propre processus.** Lance depuis l'application, il
  survit si on la ferme, et ne la ralentit pas : nos moteurs sont du Python qui
  calcule fort, et dans un thread ils se disputeraient le processeur avec la
  fenetre ;
* **il ecrit son etat dans un fichier**, `logs/tournoi_en_cours.json`. La page
  Tournoi de l'application et la commande `tools/tournoi.py --suivre` lisent
  ce meme fichier : les deux affichent exactement la meme chose, et on peut
  passer de l'un a l'autre en cours de route.

On le pilote en ecrivant dans `logs/tournoi_commande.json` (pause, reprendre,
arreter). « Arreter » laisse finir les parties en cours puis s'arrete
proprement : comme pour la ligue, relancer reprend la ou on s'est arrete.

Rien de nouveau n'est ecrit pour les resultats : chaque duel produit un
`logs/tournoi_*.csv` au format de `tools/arena.py`, que la page Statistiques
lit deja.

Un piege a connaitre : les parties tournent dans des processus lances en mode
`spawn`, qui **reimportent le script principal**. Tout script qui appelle
`Tournoi.executer()` doit donc proteger son code par
`if __name__ == "__main__":`, sinon chaque processus de travail relance le
script entier. C'est le cas de `tools/tournoi.py` et du smoke test.
"""

from __future__ import annotations

import csv
import glob
import itertools
import json
import os
import queue
import signal
import subprocess
import sys
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional

import chess

from engine import ENGINES

RACINE = os.path.dirname(os.path.abspath(__file__))
DOSSIER = "logs"
ETAT = "tournoi_en_cours.json"
COMMANDE = "tournoi_commande.json"
CONFIG = "tournoi_config.json"
JOURNAL = "tournoi_en_cours.log"
VITESSES = "vitesses.csv"

#: Les colonnes de `tools/arena.py` : la page Statistiques les lit deja.
COLONNES = ["partie", "blancs", "noirs", "resultat", "challenger", "issue", "raison",
            "coups", "secondes"]

RAISONS = {
    chess.Termination.CHECKMATE: "mat",
    chess.Termination.STALEMATE: "pat",
    chess.Termination.INSUFFICIENT_MATERIAL: "materiel insuffisant",
    chess.Termination.SEVENTYFIVE_MOVES: "75 coups",
    chess.Termination.FIVEFOLD_REPETITION: "5 repetitions",
    chess.Termination.FIFTY_MOVES: "50 coups",
    chess.Termination.THREEFOLD_REPETITION: "3 repetitions",
}

#: Une partie dure environ 96 demi-coups, soit 48 coups par camp. Mesure sur les
#: tournois deja joues, pas devinee.
COUPS_PAR_CAMP = 48

#: Les positions du calibrage. Une ouverture et un milieu de partie : un moteur
#: n'est pas aussi rapide dans les deux.
CALIBRAGE = [
    chess.STARTING_FEN,
    "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
]

#: Les paliers, definis par la vitesse mesuree et non par des noms ecrits en dur.
PALIERS = [(1, 0.020, "rapides"), (2, 0.500, "moyens"), (3, float("inf"), "profonds")]

#: Sans nouvelle du tournoi depuis ce delai, on le considere comme mort. Il
#: ecrit son etat au moins toutes les deux secondes, meme quand rien ne bouge.
SILENCE_MAX = 20.0

STATUTS_ACTIFS = ("calibrage", "en cours", "en pause", "arret demande")


def chemin(nom: str, dossier: str = DOSSIER) -> str:
    return os.path.join(dossier, nom)


def ouvrir_nouveau_tournoi(dossier: str, a: str, b: str):
    """Cree le CSV d'un duel **sans jamais en ecraser un**.

    Les noms sont horodates a la minute. Arreter puis relancer dans la meme
    minute ouvrait le meme nom en ecriture et effacait les parties deja
    jouees. On cree donc le fichier en mode exclusif, et on ajoute -2, -3...
    au besoin. Le format du nom reste lisible par la page Statistiques.
    """
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%M")
    for numero in range(1, 1000):
        suffixe = "" if numero == 1 else "-%d" % numero
        nom = "tournoi_%s%s_%s_vs_%s.csv" % (stamp, suffixe, a, b)
        try:
            return nom, open(os.path.join(dossier, nom), "x", newline="", encoding="utf-8")
        except FileExistsError:
            continue
    raise RuntimeError("impossible de creer un fichier de tournoi neuf")


# ---------------------------------------------------------------------------
# Le calibrage et le programme (repris de la ligue, sans changement de sens)
# ---------------------------------------------------------------------------

def calibrer(cles, verbeux=True, rappel: Optional[Callable[[str, float], None]] = None):
    """Chronometre chaque moteur sur les positions de calibrage.

    Renvoie {cle: secondes par coup}. C'est la mesure qui decide de l'ordre des
    duels, donc elle se fait sur la machine qui va jouer, pas ailleurs.
    """
    vitesses = {}
    for cle in cles:
        moteur = ENGINES[cle](seed=1)
        # Un coup d'echauffement, non chronometre. Sans lui, le premier coup de
        # Stockfish comptait le lancement de son processus et le chargement de
        # son reseau de neurones : il apparaissait a 370 ms par coup pour 100
        # reellement joues. Nos moteurs Python n'y perdent rien.
        moteur.choose_move(chess.Board())
        total = 0.0
        for fen in CALIBRAGE:
            board = chess.Board(fen)
            debut = time.perf_counter()
            moteur.choose_move(board)
            total += time.perf_counter() - debut
        vitesses[cle] = total / len(CALIBRAGE)
        if verbeux:
            from gamelog import format_duration
            print("  %-10s %s par coup" % (cle, format_duration(vitesses[cle])), flush=True)
        if rappel is not None:
            rappel(cle, vitesses[cle])
    return vitesses


def lire_vitesses(dossier: str = DOSSIER) -> Dict[str, float]:
    """Le dernier calibrage conserve, sans rien mesurer : c'est ce qu'utilise
    l'application pour estimer un programme instantanement."""
    mesures: Dict[str, float] = {}
    try:
        with open(chemin(VITESSES, dossier), newline="", encoding="utf-8") as handle:
            for ligne in csv.DictReader(handle, delimiter=";"):
                try:
                    mesures[ligne["moteur"]] = float(ligne["secondes_par_coup"])
                except (KeyError, TypeError, ValueError):
                    pass
    except OSError:
        pass
    return mesures


def enregistrer_vitesses(vitesses, dossier: str = DOSSIER, verbeux: bool = True):
    """Ecrit le calibrage dans `logs/vitesses.csv`, en fusionnant avec l'ancien.

    Un moteur absent de cette execution garde sa derniere mesure : on ne perd
    pas le calibrage de `ab5` parce qu'on vient de relancer un palier 1.
    """
    os.makedirs(dossier, exist_ok=True)
    fichier = chemin(VITESSES, dossier)
    lignes = {}
    try:
        with open(fichier, newline="", encoding="utf-8") as handle:
            for ligne in csv.DictReader(handle, delimiter=";"):
                lignes[ligne["moteur"]] = ligne
    except (OSError, KeyError):
        pass
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    for cle, secondes in vitesses.items():
        lignes[cle] = {"moteur": cle, "secondes_par_coup": "%.6f" % secondes, "mesure": stamp}
    with open(fichier, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, ["moteur", "secondes_par_coup", "mesure"], delimiter=";")
        writer.writeheader()
        for cle in sorted(lignes):
            writer.writerow(lignes[cle])
    if verbeux:
        print("  calibrage conserve dans %s" % fichier)


def palier_de(secondes):
    for niveau, limite, _ in PALIERS:
        if secondes < limite:
            return niveau
    return PALIERS[-1][0]


def deja_joue(a, b, dossier: str = DOSSIER):
    """Nombre de parties deja enregistrees pour ce duel, dans les deux sens.

    Les tournois d'une meme paire s'additionnent : aucune version de moteur
    n'est jamais ecrasee dans ce projet, donc un Glouton v1 de septembre est le
    meme que celui d'aujourd'hui.
    """
    total = 0
    for gauche, droite in ((a, b), (b, a)):
        for fichier in glob.glob(os.path.join(dossier, "tournoi_*_%s_vs_%s.csv" % (gauche, droite))):
            with open(fichier, encoding="utf-8") as handle:
                total += max(0, sum(1 for _ in handle) - 1)
    return total


def programme(cles, vitesses, budget, parties_max, parties_min, palier_max=3,
              dossier: str = DOSSIER):
    """La liste des duels a jouer, du moins cher au plus cher.

    `vitesses` peut etre incomplet (un moteur jamais calibre) : on prend alors
    une valeur prudente, et le duel est marque `estime=False`.
    """
    duels = []
    for a, b in itertools.combinations(sorted(cles), 2):
        connu = a in vitesses and b in vitesses
        va, vb = vitesses.get(a, 1.0), vitesses.get(b, 1.0)
        niveau = max(palier_de(va), palier_de(vb))
        if niveau > palier_max:
            continue
        par_partie = COUPS_PAR_CAMP * (va + vb)
        voulu = parties_max if par_partie <= 0 else int(budget / par_partie)
        parties = max(parties_min, min(parties_max, voulu))
        acquis = deja_joue(a, b, dossier)
        a_jouer = max(0, parties - acquis)
        duels.append({
            "a": a, "b": b, "palier": niveau, "parties": parties,
            "par_partie": par_partie, "acquis": acquis, "a_jouer": a_jouer,
            "estimation": a_jouer * par_partie, "estime": connu,
        })
    duels.sort(key=lambda d: d["estimation"])
    return duels


def a_faire(duel, refaire):
    """Combien de parties ce duel doit encore jouer."""
    return duel["parties"] if refaire else duel["a_jouer"]


# ---------------------------------------------------------------------------
# Une partie, jouee dans un processus de travail
# ---------------------------------------------------------------------------

_positions = None          # file vers le processus principal, propre a chaque travailleur


def _initialiser(file_positions) -> None:
    """Prepare un processus de travail.

    Ctrl+C est ignore ici : dans un terminal, il est envoye a tous les
    processus a la fois. C'est le processus principal qui le recoit et qui
    decide -- laisser finir les parties en cours plutot que de les couper net.
    """
    global _positions
    _positions = file_positions
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except (ValueError, OSError):
        pass


def jouer_partie(tache: dict) -> dict:
    """Joue une partie complete et renvoie son resultat.

    Elle publie sa position au fil de l'eau (au plus quelques fois par seconde)
    pour le mini-plateau de l'application. Les graines sont celles d'arena.py :
    `1000 x graine + indice` et `2000 x graine + indice`, ou la graine repart du
    nombre de parties deja jouees pour ce duel -- c'est ce qui garantit
    qu'aucune partie ne rejoue une partie deja au dossier.
    """
    challenger = ENGINES[tache["a"]](seed=1000 * tache["graine"] + tache["indice"])
    adversaire = ENGINES[tache["b"]](seed=2000 * tache["graine"] + tache["indice"])
    blancs_challenger = tache["indice"] % 2 == 0
    moteurs = ({chess.WHITE: challenger, chess.BLACK: adversaire} if blancs_challenger
               else {chess.WHITE: adversaire, chess.BLACK: challenger})

    board = chess.Board()
    debut = time.perf_counter()
    dernier_envoi = 0.0
    dernier_coup = None
    raison = None
    while not board.is_game_over(claim_draw=True):
        if board.fullmove_number > tache["max_moves"]:
            raison = "limite de %d coups" % tache["max_moves"]
            break
        coup = moteurs[board.turn].choose_move(board)
        dernier_coup = coup.uci()
        board.push(coup)
        maintenant = time.perf_counter()
        if _positions is not None and maintenant - dernier_envoi > 0.2:
            dernier_envoi = maintenant
            try:
                _positions.put_nowait((tache["id"], board.fen(), dernier_coup, len(board.move_stack)))
            except Exception:
                pass

    if raison is not None:
        resultat = "1/2-1/2"
    else:
        issue = board.outcome(claim_draw=True)
        resultat, raison = issue.result(), RAISONS.get(issue.termination, "?")
    if _positions is not None:
        try:
            _positions.put_nowait((tache["id"], board.fen(), dernier_coup, len(board.move_stack)))
        except Exception:
            pass
    return {"id": tache["id"], "resultat": resultat, "raison": raison,
            "blancs_challenger": blancs_challenger, "coups": len(board.move_stack),
            "secondes": time.perf_counter() - debut}


# ---------------------------------------------------------------------------
# Le fichier d'etat : ce que lisent l'application et le terminal
# ---------------------------------------------------------------------------

def ecrire_json(fichier: str, donnees: dict) -> None:
    """On ecrit a cote puis on remplace.

    Sur un disque Linux, le remplacement est instantane pour un lecteur. Sur le
    disque Windows vu depuis WSL (`/mnt/c`), il ne l'est pas : un lecteur peut
    tomber sur un fichier a moitie ecrit, et Windows peut refuser le
    remplacement tant que quelqu'un lit le fichier. On reessaie donc, et les
    lecteurs, de leur cote, tolerent une lecture ratee.
    """
    temporaire = fichier + ".tmp"
    with open(temporaire, "w", encoding="utf-8") as handle:
        json.dump(donnees, handle, ensure_ascii=False)
    for essai in range(5):
        try:
            os.replace(temporaire, fichier)
            return
        except PermissionError:
            if essai == 4:
                raise
            time.sleep(0.02)


def lire_etat(dossier: str = DOSSIER, essais: int = 3) -> Optional[dict]:
    """L'etat du tournoi, ou None. Une lecture qui tombe pendant une ecriture
    (fichier absent ou JSON coupe) est retentee quelques millisecondes plus tard."""
    for essai in range(essais):
        try:
            with open(chemin(ETAT, dossier), encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            if not os.path.exists(chemin(ETAT, dossier) + ".tmp"):
                return None          # vraiment aucun tournoi, inutile d'insister
        except (OSError, ValueError):
            pass
        time.sleep(0.01)
    return None


def processus_vivant(pid: Optional[int]) -> bool:
    """Le processus existe-t-il encore ?

    Sous Windows on ne teste pas : `os.kill(pid, 0)` y envoie un Ctrl+C au
    lieu de simplement verifier. On se fie alors au seul battement de coeur.
    """
    if not pid:
        return False
    if os.name == "nt":
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def en_cours(etat: Optional[dict]) -> bool:
    """Un tournoi tourne-t-il vraiment ? Il faut un statut actif, un
    processus vivant, et des nouvelles recentes."""
    if not etat or etat.get("statut") not in STATUTS_ACTIFS:
        return False
    if time.time() - etat.get("mis_a_jour", 0) > SILENCE_MAX:
        return False
    return processus_vivant(etat.get("pid"))


def envoyer_commande(commande: str, dossier: str = DOSSIER, valeur=None) -> None:
    """Pause, reprendre, arreter, ou `paralleles` avec une valeur. Chaque
    commande porte un numero : le tournoi n'applique qu'une fois la meme."""
    precedente = 0
    try:
        with open(chemin(COMMANDE, dossier), encoding="utf-8") as handle:
            precedente = json.load(handle).get("numero", 0)
    except (OSError, ValueError):
        pass
    os.makedirs(dossier, exist_ok=True)
    ecrire_json(chemin(COMMANDE, dossier), {"commande": commande, "valeur": valeur,
                                            "numero": precedente + 1, "envoyee": time.time()})


# ---------------------------------------------------------------------------
# La file d'attente
# ---------------------------------------------------------------------------
#
# Un fichier par tournoi en attente, dans logs/file_tournois/. Pas une liste
# dans un seul fichier : l'application qui ajoute et le tournoi qui retire
# pourraient alors s'ecraser l'un l'autre -- et sur le disque Windows vu depuis
# WSL, on a vu qu'un fichier reecrit peut etre lu a moitie. Ici, ajouter c'est
# creer un fichier, retirer c'est le supprimer : aucune ecriture concurrente.

FILE = "file_tournois"


def file_attente(dossier: str = DOSSIER) -> List[tuple]:
    """Les tournois en attente, du plus ancien au plus recent : (chemin, config)."""
    repertoire = chemin(FILE, dossier)
    try:
        noms = sorted(n for n in os.listdir(repertoire) if n.endswith(".json"))
    except OSError:
        return []
    entrees = []
    for nom in noms:
        fichier = os.path.join(repertoire, nom)
        try:
            with open(fichier, encoding="utf-8") as handle:
                entrees.append((fichier, json.load(handle)))
        except (OSError, ValueError):
            continue          # en cours d'ecriture ou deja retire : on le verra au tour suivant
    return entrees


def ajouter_a_la_file(config: dict, dossier: str = DOSSIER) -> str:
    """Met un tournoi en attente. Le nom, horodate a la nanoseconde, donne l'ordre."""
    repertoire = chemin(FILE, dossier)
    os.makedirs(repertoire, exist_ok=True)
    while True:
        fichier = os.path.join(repertoire, "%020d.json" % time.time_ns())
        try:
            with open(fichier, "x", encoding="utf-8") as handle:
                json.dump(dict(config), handle, ensure_ascii=False)
            return fichier
        except FileExistsError:
            continue


def retirer_de_la_file(fichier: str) -> bool:
    try:
        os.remove(fichier)
        return True
    except OSError:
        return False


def prendre_dans_la_file(dossier: str = DOSSIER) -> Optional[dict]:
    """Retire et renvoie le plus ancien tournoi en attente, ou None.

    Celui qui reussit a supprimer le fichier l'a pris : si l'application vient
    de le retirer de la file au meme instant, on passe simplement au suivant.
    """
    for fichier, config in file_attente(dossier):
        if retirer_de_la_file(fichier):
            return config
    return None


def lancer_en_arriere_plan(config: Optional[dict], dossier: str = DOSSIER,
                          enchainer: bool = True) -> subprocess.Popen:
    """Lance le tournoi dans un processus a part, qui survit a l'application.

    Avec `enchainer`, quand il se termine normalement, il prend le suivant dans
    la file d'attente, et ainsi de suite. Sans `config`, il commence directement
    par la file. Sa sortie va dans `logs/tournoi_en_cours.log` : si quelque
    chose plante, c'est la qu'on regarde.
    """
    os.makedirs(dossier, exist_ok=True)
    journal = open(chemin(JOURNAL, dossier), "w", encoding="utf-8")
    commande = [sys.executable, os.path.join(RACINE, "tools", "tournoi.py"),
                "--dossier", os.path.abspath(dossier), "--silencieux"]
    if config is not None:
        fichier_config = os.path.abspath(chemin(CONFIG, dossier))
        ecrire_json(fichier_config, config)
        commande += ["--config", fichier_config]
    else:
        commande += ["--file"]
    if enchainer:
        commande += ["--enchainer"]
    options = dict(cwd=RACINE, stdout=journal, stderr=subprocess.STDOUT,
                   stdin=subprocess.DEVNULL)
    if os.name == "nt":
        options["creationflags"] = 0x00000008 | 0x00000200   # DETACHED | NOUVEAU GROUPE
    else:
        options["start_new_session"] = True                 # hors du groupe de l'appli
    return subprocess.Popen(commande, **options)


# ---------------------------------------------------------------------------
# L'execution
# ---------------------------------------------------------------------------

CONFIG_DEFAUT = {
    "moteurs": [], "budget": 10.0, "parties": None, "min": 20, "max": 300,
    # La moitie des coeurs : nos moteurs calculent a 100 % d'un coeur chacun,
    # et « tous sauf un » faisait chauffer la machine pendant des heures.
    "paralleles": max(1, (os.cpu_count() or 2) // 2), "max_moves": 200,
    "max_minutes": None, "refaire": False, "palier": 3,
}


class Tournoi:
    """Un tournoi en train de se jouer. `executer` le mene du calibrage au bilan."""

    def __init__(self, config: dict, dossier: str = DOSSIER,
                 rappel: Optional[Callable[[dict], None]] = None):
        self.config = dict(CONFIG_DEFAUT, **config)
        self.dossier = dossier
        self.rappel = rappel
        self.etat: dict = {}
        self._derniere_ecriture = 0.0
        self._commande_vue = self._numero_commande()
        self._fichiers: Dict[int, tuple] = {}

    # -------------------------------------------------------------- etat
    def _numero_commande(self) -> int:
        try:
            with open(chemin(COMMANDE, self.dossier), encoding="utf-8") as handle:
                return json.load(handle).get("numero", 0)
        except (OSError, ValueError):
            return 0

    def _lire_commande(self) -> tuple:
        try:
            with open(chemin(COMMANDE, self.dossier), encoding="utf-8") as handle:
                donnees = json.load(handle)
        except (OSError, ValueError):
            return None, None
        if donnees.get("numero", 0) <= self._commande_vue:
            return None, None
        self._commande_vue = donnees.get("numero", 0)
        return donnees.get("commande"), donnees.get("valeur")

    def publier(self, force: bool = False) -> None:
        maintenant = time.time()
        if not force and maintenant - self._derniere_ecriture < 0.25:
            return
        self._derniere_ecriture = maintenant
        self.etat["mis_a_jour"] = maintenant
        self.etat["secondes_ecoulees"] = maintenant - self.etat["debut"]
        try:
            ecrire_json(chemin(ETAT, self.dossier), self.etat)
        except OSError:
            # Le fichier d'etat n'est qu'une vitrine : rater une ecriture ne
            # doit jamais arreter le tournoi. Les resultats, eux, sont dans
            # les CSV. On reessaiera au prochain battement.
            self._derniere_ecriture = 0.0
        if self.rappel is not None:
            self.rappel(self.etat)

    def _restant(self) -> Optional[float]:
        """Le temps restant, corrige par ce qu'on a observe.

        Les duels vont du moins cher au plus cher : extrapoler le temps moyen
        des premieres parties sous-estimerait enormement la fin. On garde donc
        les estimations du calibrage, multipliees par le rapport entre le temps
        reel et le temps estime des parties deja finies.
        """
        estime = observe = reste = 0.0
        for duel in self.etat["duels"]:
            estime += duel["jouees"] * duel["par_partie"]
            observe += duel["secondes"]
            reste += (duel["a_jouer"] - duel["jouees"]) * duel["par_partie"]
        if reste <= 0:
            return 0.0
        rapport = observe / estime if estime > 0 and observe > 0 else 1.0
        return rapport * reste / max(1, self.etat.get("limite") or self.config["paralleles"])

    # ------------------------------------------------------------ fichiers
    def _ecrire_partie(self, index: int, duel: dict, tache: dict, resultat: dict) -> None:
        if index not in self._fichiers:
            nom, handle = ouvrir_nouveau_tournoi(self.dossier, duel["a"], duel["b"])
            ecrivain = csv.writer(handle, delimiter=";")
            ecrivain.writerow(COLONNES)
            self._fichiers[index] = (handle, ecrivain)
            duel["fichier"] = nom
        handle, ecrivain = self._fichiers[index]
        nom_a, nom_b = ENGINES[duel["a"]].name, ENGINES[duel["b"]].name
        blancs_a = resultat["blancs_challenger"]
        if resultat["resultat"] == "1/2-1/2":
            issue = "nulle"
        elif (resultat["resultat"] == "1-0") == blancs_a:
            issue = "gagnee"
        else:
            issue = "perdue"
        ecrivain.writerow([duel["jouees"], nom_a if blancs_a else nom_b, nom_b if blancs_a else nom_a,
                           resultat["resultat"], nom_a, issue, resultat["raison"],
                           resultat["coups"], "%.2f" % resultat["secondes"]])
        handle.flush()
        cle = {"gagnee": "victoires_a", "perdue": "victoires_b", "nulle": "nulles"}[issue]
        duel[cle] += 1

    # ------------------------------------------------------------- execution
    def executer(self, verbeux: bool = False) -> dict:
        import multiprocessing

        config = self.config
        os.makedirs(self.dossier, exist_ok=True)
        self.etat = {
            "version": 1, "pid": os.getpid(), "statut": "calibrage", "debut": time.time(),
            "config": config, "duels": [], "parties_en_cours": [], "calibrage": {},
            "parties_total": 0, "parties_jouees": 0, "restant_estime": None,
            "limite": config["paralleles"],
            "message": "Calibrage des moteurs sur cette machine…", "erreur": None,
        }
        self.publier(force=True)

        def note_calibrage(cle, secondes):
            self.etat["calibrage"][cle] = secondes
            self.etat["message"] = "Calibrage : %s mesuré" % ENGINES[cle].name
            self.publier(force=True)

        vitesses = calibrer(config["moteurs"], verbeux=verbeux, rappel=note_calibrage)
        enregistrer_vitesses(vitesses, self.dossier, verbeux=verbeux)

        parties_max = config["parties"] or config["max"]
        parties_min = config["parties"] or config["min"]
        duels = programme(config["moteurs"], vitesses, config["budget"] * 60, parties_max,
                          parties_min, config["palier"], self.dossier)
        taches = []
        for index, duel in enumerate(duels):
            reste = a_faire(duel, config["refaire"])
            duel.update({"nom_a": ENGINES[duel["a"]].name, "nom_b": ENGINES[duel["b"]].name,
                         "a_jouer": reste, "jouees": 0, "victoires_a": 0, "nulles": 0,
                         "victoires_b": 0, "en_cours": 0, "secondes": 0.0, "fichier": None})
            for indice in range(reste):
                taches.append({"id": len(taches), "duel": index, "a": duel["a"], "b": duel["b"],
                               "graine": 1 + duel["acquis"], "indice": indice,
                               "max_moves": config["max_moves"]})
        self.etat.update({"statut": "en cours", "duels": duels, "parties_total": len(taches),
                          "message": "%d parties à jouer" % len(taches)})
        self.publier(force=True)

        contexte = multiprocessing.get_context("spawn")
        file_positions = contexte.Queue()
        positions: Dict[int, dict] = {}
        en_vol: Dict[int, object] = {}
        attente = list(reversed(taches))
        arret = False
        pause = False
        interruptions = 0
        debut = time.time()

        reserve = contexte.Pool(processes=max(1, config["paralleles"]),
                                initializer=_initialiser, initargs=(file_positions,))
        termine_de_force = False
        try:
            while attente or en_vol:
                try:
                    commande, valeur = self._lire_commande()
                    if commande == "paralleles" and valeur:
                        # On ne peut pas agrandir la reserve de processus en
                        # route : on borne au reglage du lancement. Baisser
                        # prend effet a mesure que les parties en cours finissent.
                        self.etat["limite"] = max(1, min(int(valeur), config["paralleles"]))
                        self.etat["message"] = "%d partie(s) simultanée(s) désormais" \
                            % self.etat["limite"]
                    elif commande == "pause":
                        pause = True
                    elif commande == "reprendre":
                        pause = False
                    elif commande == "arreter":
                        arret = True
                    if (config["max_minutes"] and not arret
                            and time.time() - debut > config["max_minutes"] * 60):
                        arret = True
                        self.etat["message"] = "Durée maximale atteinte : on laisse finir les parties en cours"

                    while (attente and not arret and not pause
                           and len(en_vol) < self.etat["limite"]):
                        tache = attente.pop()
                        en_vol[tache["id"]] = (tache, reserve.apply_async(jouer_partie, (tache,)))
                        duels[tache["duel"]]["en_cours"] += 1
                        positions[tache["id"]] = {"id": tache["id"], "a": tache["a"], "b": tache["b"],
                                                  "fen": chess.STARTING_FEN, "dernier_coup": None,
                                                  "demi_coups": 0,
                                                  "blancs": tache["a"] if tache["indice"] % 2 == 0 else tache["b"],
                                                  "noirs": tache["b"] if tache["indice"] % 2 == 0 else tache["a"]}

                    for ident in [i for i, (_, r) in en_vol.items() if r.ready()]:
                        tache, attendu = en_vol.pop(ident)
                        duel = duels[tache["duel"]]
                        duel["en_cours"] -= 1
                        positions.pop(ident, None)
                        resultat = attendu.get()
                        duel["jouees"] += 1
                        duel["secondes"] += resultat["secondes"]
                        self.etat["parties_jouees"] += 1
                        if self.etat["parties_jouees"] == 1:
                            # « N parties a jouer » n'a plus de sens une fois
                            # la premiere jouee : la barre le dit mieux.
                            self.etat["message"] = ""
                        self._ecrire_partie(tache["duel"], duel, tache, resultat)
                        self.publier(force=True)

                    while True:
                        try:
                            ident, fen, coup, demi = file_positions.get_nowait()
                        except queue.Empty:
                            break
                        if ident in positions:
                            positions[ident].update({"fen": fen, "dernier_coup": coup,
                                                     "demi_coups": demi})

                    statut = ("arret demande" if arret else "en pause" if pause else "en cours")
                    self.etat.update({"statut": statut,
                                      "parties_en_cours": sorted(positions.values(), key=lambda p: p["id"]),
                                      "restant_estime": self._restant()})
                    if arret and not en_vol:
                        break
                    self.publier()
                    time.sleep(0.05)
                except KeyboardInterrupt:
                    # Premier Ctrl+C : on n'engage plus rien et on laisse finir.
                    # Deuxieme : on coupe tout, les parties en cours sont perdues.
                    interruptions += 1
                    arret = True
                    if interruptions >= 2:
                        reserve.terminate()
                        termine_de_force = True
                        self.etat["message"] = "Interrompu : parties en cours abandonnées"
                        break
                    self.etat["message"] = ("Arrêt demandé : on laisse finir %d partie(s)."
                                            " Ctrl+C à nouveau pour couper net." % len(en_vol))
                    self.publier(force=True)
        except Exception as erreur:
            # D'abord arreter les processus de travail : si l'ecriture de l'etat
            # echoue a son tour, ils ne doivent pas rester orphelins.
            reserve.terminate()
            termine_de_force = True
            self.etat.update({"statut": "erreur", "erreur": "%s: %s" % (type(erreur).__name__, erreur)})
            try:
                self.publier(force=True)
            except Exception:
                pass
            raise
        finally:
            for handle, _ in self._fichiers.values():
                handle.close()
            if not termine_de_force:
                reserve.close()
            reserve.join()

        complet = self.etat["parties_jouees"] == self.etat["parties_total"]
        self.etat.update({"statut": "termine" if complet else "arrete", "parties_en_cours": [],
                          "restant_estime": 0.0 if complet else None})
        if complet:
            self.etat["message"] = "Tournoi terminé"
        elif not self.etat.get("message", "").startswith(("Durée", "Interrompu")):
            self.etat["message"] = "Tournoi arrêté : relancer reprend la suite"
        self.publier(force=True)
        return self.etat
