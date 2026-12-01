"""Etape 7 (2/2) : il arrete de choisir une profondeur, on lui donne un budget.

Jusqu'ici, on fixait la profondeur : 3 demi-coups, quoi qu'il arrive. Or le
cout d'une profondeur varie enormement d'une position a l'autre -- quelques
centaines de positions en finale, des dizaines de milliers en plein milieu de
partie. Un humain fait l'inverse : il a une pendule, et il regarde aussi loin
que son temps le permet.

L'**approfondissement iteratif** fait exactement ca. Il cherche a profondeur 1,
puis 2, puis 3... et s'arrete quand le budget est epuise. Il joue alors le
meilleur coup de la derniere profondeur terminee.

Ca a l'air de gaspiller (on refait les profondeurs 1 a d-1 avant d), mais :

- chaque profondeur coute plusieurs fois la precedente, donc les iterations
  d'avant ne representent qu'une petite fraction du total ;
- elles servent : le meilleur coup de l'iteration d-1 est examine **en
  premier** a l'iteration d, tout le long de sa variante. C'est le meilleur tri
  possible pour l'alpha-beta, qui elague alors beaucoup plus tot.

Deux sortes de budget :

- **en positions examinees** : le meme budget donne exactement la meme partie
  sur toutes les machines. C'est celui qu'on utilise pour mesurer ;
- **en secondes** : c'est celui d'une vraie partie, contre un humain. Plus la
  machine est rapide, plus il voit loin.

Quand le budget tombe au milieu d'une iteration, on interrompt tout. Ce qui a
ete trouve n'est pas entierement perdu : si un coup a deja battu, a cette
profondeur, le coup de l'iteration precedente (examine en premier), c'est une
vraie decouverte, et on le garde.

La feuille reste la quiescence de l'etape 7 (1/2), et l'evaluation celle de
l'etape 6.
"""

import time
from typing import List, Optional, Tuple

import chess

from .alphabeta_engine import INFINI
from .base import SearchInfo
from .evaluation import MATE, EvalConfig
from .quiescence_engine import QuiescenceEngine

#: Au-dela, on s'arrete meme si le budget n'est pas epuise (finales tres
#: simples, ou il n'y a plus rien a calculer).
PROFONDEUR_MAX = 30

#: On ne lit l'horloge que toutes les N positions : c'est un appel systeme, et
#: on examine plusieurs milliers de positions par seconde.
VERIF_TEMPS = 256

#: Budget en temps : on ne commence pas une iteration si on a deja consomme
#: cette part du budget. La suivante couterait plusieurs fois tout ce qui a
#: ete fait jusque-la : on la lancerait pour l'abandonner a coup sur.
PART_AVANT_NOUVELLE = 0.4


class Epuise(Exception):
    """Le budget est consomme : on remonte d'un coup jusqu'a la racine."""


class IteratifEngine(QuiescenceEngine):
    """Quiescence + approfondissement iteratif, sous budget."""

    name = "Itératif v5"
    etiquette = "approfondissement itératif"
    #: Budget en positions examinees (None = pas de limite de ce cote).
    budget_noeuds: Optional[int] = None
    #: Budget en secondes par coup (None = pas de limite de ce cote).
    budget_temps: Optional[float] = None
    profondeur_max = PROFONDEUR_MAX

    def __init__(self, seed: Optional[int] = None,
                 budget_noeuds: Optional[int] = None,
                 budget_temps: Optional[float] = None,
                 config: Optional[EvalConfig] = None,
                 echecs: Optional[int] = None):
        super().__init__(seed=seed, config=config, echecs=echecs)
        if budget_noeuds is not None:
            self.budget_noeuds = budget_noeuds
        if budget_temps is not None:
            self.budget_temps = budget_temps
        if self.budget_noeuds is None and self.budget_temps is None:
            raise ValueError("il faut un budget, en positions ou en secondes")
        #: Profondeur de la derniere iteration terminee, au dernier coup.
        self.profondeur_atteinte = 0
        #: Positions examinees dans l'iteration abandonnee (le « gaspillage »).
        self.noeuds_perdus = 0
        self._pv_precedente: List[chess.Move] = []
        self._debut = 0.0
        self._interruptible = False
        self._seuil = 0
        self._iteration = 0

    # ------------------------------------------------------------------ public
    def choose_move(self, board: chess.Board, report=None) -> chess.Move:
        self.nodes = self.cuts = self.qnodes = 0
        self._report = report
        self._next_report = 4000
        self._best_score, self._best_line = None, []
        self._debut = time.perf_counter()
        self._interruptible = False
        self._seuil = self._prochain_seuil()
        self.profondeur_atteinte = 0
        self.noeuds_perdus = 0
        self._pv_precedente = []

        coups = self._ordered(board)
        if not coups:
            raise ValueError("aucun coup legal : la partie est deja finie")
        if len(coups) == 1:
            # Un seul coup legal : rien a reflechir, on garde le budget.
            self._best_line = coups[:1]
            self._publish(final=True)
            return coups[0]

        hauteur = len(board.move_stack)
        retenus: List[Tuple[chess.Move, List[chess.Move]]] = []
        score_retenu: Optional[int] = None

        for profondeur in range(1, self.profondeur_max + 1):
            if profondeur > 1 and self._budget_presque_vide():
                break
            self._iteration = profondeur
            # La profondeur 1 doit toujours aboutir : c'est elle qui garantit
            # qu'on a un coup a jouer, meme avec un budget ridicule.
            self._interruptible = profondeur > 1
            noeuds_avant = self.nodes
            partiel: List[Tuple[int, chess.Move, List[chess.Move]]] = []
            try:
                meilleurs, score = self._racine(board, profondeur, coups, partiel)
            except Epuise:
                while len(board.move_stack) > hauteur:
                    board.pop()
                self.noeuds_perdus = self.nodes - noeuds_avant
                retenus, score_retenu = self._recuperer(partiel, retenus, score_retenu)
                break

            retenus, score_retenu = meilleurs, score
            self.profondeur_atteinte = profondeur
            self._pv_precedente = retenus[0][1]
            # Iteration suivante : le meilleur coup d'abord, les autres ensuite.
            premier = retenus[0][0]
            coups = [premier] + [c for c in coups if c != premier]
            if abs(score) >= MATE - 1000:
                # Un mat force est trouve (pour ou contre nous) : chercher plus
                # loin ne le fera pas disparaitre.
                break

        choix, ligne = self.rng.choice(retenus)
        self._best_score, self._best_line = score_retenu, ligne
        self._iteration = self.profondeur_atteinte
        self._publish(final=True)
        return choix

    # ----------------------------------------------------------------- racine
    def _racine(self, board: chess.Board, profondeur: int, coups: List[chess.Move],
                partiel: list) -> Tuple[List[Tuple[chess.Move, List[chess.Move]]], int]:
        """Une iteration complete. Meme boucle que l'alpha-beta de l'etape 5."""
        meilleur: Optional[int] = None
        meilleurs: List[Tuple[chess.Move, List[chess.Move]]] = []
        for coup in coups:
            alpha = -INFINI if meilleur is None else meilleur - 1
            board.push(coup)
            score, ligne = self._search(board, profondeur - 1, -INFINI, -alpha, 1)
            board.pop()
            score = -score
            partiel.append((score, coup, [coup] + ligne))
            if meilleur is None or score > meilleur:
                meilleur = score
                meilleurs = [(coup, [coup] + ligne)]
                self._best_score, self._best_line = score, meilleurs[0][1]
            elif score == meilleur:
                meilleurs.append((coup, [coup] + ligne))
            self._publish()
        return meilleurs, meilleur

    @staticmethod
    def _recuperer(partiel, retenus, score_retenu):
        """Ce qu'on peut sauver d'une iteration interrompue.

        Le premier coup examine est celui de l'iteration precedente. S'il a ete
        evalue entierement, et qu'un autre coup a fait mieux a cette nouvelle
        profondeur, l'autre coup est une vraie decouverte : on le prend.
        """
        if len(partiel) < 2:
            return retenus, score_retenu
        reference = partiel[0][0]
        score, coup, ligne = max(partiel[1:], key=lambda t: t[0])
        if score > reference:
            return [(coup, ligne)], score
        return retenus, score_retenu

    # ---------------------------------------------------------- tri des coups
    def _ordonner(self, board: chess.Board, ply: int) -> List[chess.Move]:
        coups = self._ordered(board)
        pv = self._pv_precedente
        # Si on est toujours sur la variante principale de l'iteration
        # precedente, son coup suivant passe devant tous les autres.
        if ply < len(pv) and list(board.move_stack[-ply:]) == pv[:ply]:
            suivant = pv[ply]
            if suivant in coups:
                coups.remove(suivant)
                coups.insert(0, suivant)
        return coups

    # ----------------------------------------------------------------- budget
    def _search(self, board, depth, alpha, beta, ply):
        if self.nodes >= self._seuil:
            self._verifier()
        return super()._search(board, depth, alpha, beta, ply)

    def _quiescence(self, board, alpha, beta, ply, qply):
        if self.nodes >= self._seuil:
            self._verifier()
        return super()._quiescence(board, alpha, beta, ply, qply)

    def _prochain_seuil(self) -> int:
        """Nombre de positions auquel on refera le point sur le budget."""
        seuils = []
        if self.budget_noeuds is not None:
            seuils.append(self.budget_noeuds)
        if self.budget_temps is not None:
            seuils.append(self.nodes + VERIF_TEMPS)
        return min(seuils)

    def _verifier(self) -> None:
        if self._interruptible:
            if self.budget_noeuds is not None and self.nodes >= self.budget_noeuds:
                raise Epuise()
            if self.budget_temps is not None and self._ecoule() >= self.budget_temps:
                raise Epuise()
        self._seuil = self.nodes + VERIF_TEMPS if self.budget_temps is not None \
            else max(self._seuil, self.nodes + 1)
        if self.budget_noeuds is not None:
            self._seuil = min(self._seuil, max(self.budget_noeuds, self.nodes + 1))

    def _budget_presque_vide(self) -> bool:
        if self.budget_noeuds is not None and self.nodes >= self.budget_noeuds:
            return True
        if self.budget_temps is not None and \
                self._ecoule() >= PART_AVANT_NOUVELLE * self.budget_temps:
            return True
        return False

    def _ecoule(self) -> float:
        return time.perf_counter() - self._debut

    # ---------------------------------------------------------------- rapport
    def description_budget(self) -> str:
        morceaux = []
        if self.budget_noeuds is not None:
            morceaux.append("%s positions" % format(self.budget_noeuds, ",").replace(",", " "))
        if self.budget_temps is not None:
            morceaux.append("%g s" % self.budget_temps)
        return " ou ".join(morceaux)

    def _publish(self, final: bool = False) -> None:
        if self._report is None:
            return
        suffixe = "" if final else "…"
        self._report(SearchInfo(
            depth=self._iteration,
            nodes=self.nodes,
            score=None if self._best_score is None else self._best_score / 100,
            pv=list(self._best_line),
            elapsed=self._ecoule(),
            label="%s, profondeur %d, budget %s%s" % (
                self.etiquette, self._iteration, self.description_budget(), suffixe),
        ))


class Iteratif10k(IteratifEngine):
    name = "Itératif v5 · 10k positions"
    budget_noeuds = 10_000


class Iteratif50k(IteratifEngine):
    name = "Itératif v5 · 50k positions"
    budget_noeuds = 50_000


class Iteratif1s(IteratifEngine):
    name = "Itératif v5 · 1 s"
    budget_temps = 1.0


class Iteratif3s(IteratifEngine):
    name = "Itératif v5 · 3 s"
    budget_temps = 3.0
