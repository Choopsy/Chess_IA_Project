"""Etape 8 : il reconnait les positions qu'il a deja vues.

Les memes positions reviennent sans arret dans l'arbre, par des chemins
differents : `Nf3 Nc6 e4` et `e4 Nc6 Nf3` arrivent au meme endroit. Et
l'approfondissement iteratif de l'etape 7 refait, a chaque profondeur, tout ce
que la precedente avait deja fait. La **table de transposition** est une
memoire : pour chaque position examinee, on note

- jusqu'a quelle profondeur on l'a cherchee ;
- le score trouve, et sa nature. Avec l'alpha-beta, un score n'est pas toujours
  exact : quand une branche est coupee, on sait seulement « au moins tant »
  (borne basse) ou « au plus tant » (borne haute) ;
- le meilleur coup trouve.

Quand la position revient, deux cas :

- elle a ete cherchee au moins aussi profond, et le score suffit a conclure :
  on le reprend tel quel, sans rien recalculer ;
- sinon, on recherche, mais en essayant **d'abord** le coup que la table
  donne. C'est ce second usage qui rend chaque iteration presque gratuite :
  tout l'arbre de l'iteration precedente sert de tri a la suivante.

Deux aides au tri, pour les coups calmes (ni prise ni promotion), qu'aucune
regle MVV-LVA ne sait classer :

- les **killer moves** : un coup calme qui a fait couper une branche a cette
  profondeur a de bonnes chances de faire couper la branche voisine ;
- l'**historique** : on compte, sur toute la recherche, quels coups calmes
  provoquent des coupures, et on les essaie en priorite.

La cle de la table est l'empreinte de la position : `engine/zobrist.py`
explique et verifie le hachage de Zobrist. Ici, pour la vitesse, on prend
l'empreinte que Python calcule sur la cle interne de python-chess -- un nombre
de 64 bits lui aussi, trente fois moins cher a obtenir en Python.
"""

from typing import Dict, List, Optional, Tuple

import chess

from .evaluation import MATE, EvalConfig
from .iteratif_engine import IteratifEngine

#: Nature du score range dans la table.
EXACT, BASSE, HAUTE = 0, 1, 2

#: Au-dela, on vide la table : une entree coute de l'ordre de 200 octets, et un
#: tournoi fait tourner plusieurs moteurs en parallele.
TAILLE_MAX = 300_000

#: Un score de mat depend de la distance a la racine : on le range relatif a la
#: position elle-meme, pour qu'il reste juste quand on la retrouve ailleurs.
SEUIL_MAT = MATE - 1000


class TranspositionEngine(IteratifEngine):
    """Approfondissement iteratif + table de transposition + killers (+ historique, en option)."""

    name = "Transposition v6"
    etiquette = "table de transposition"
    table_active = True
    killers_actifs = True
    #: Mesure (tools/transposition.py) : a nos profondeurs, l'historique
    #: n'economise qu'environ 1 % de positions et ralentit chaque position de
    #: plus de 10 %. Il reste disponible, mais les moteurs du registre s'en passent.
    historique_actif = False

    def __init__(self, seed: Optional[int] = None,
                 budget_noeuds: Optional[int] = None,
                 budget_temps: Optional[float] = None,
                 config: Optional[EvalConfig] = None,
                 echecs: Optional[int] = None,
                 table: Optional[bool] = None,
                 killers: Optional[bool] = None,
                 historique: Optional[bool] = None):
        super().__init__(seed=seed, budget_noeuds=budget_noeuds, budget_temps=budget_temps,
                         config=config, echecs=echecs)
        if table is not None:
            self.table_active = table
        if killers is not None:
            self.killers_actifs = killers
        if historique is not None:
            self.historique_actif = historique
        #: empreinte -> (profondeur, score, nature, meilleur coup)
        self.table: Dict[int, Tuple[int, int, int, Optional[chess.Move]]] = {}
        self.killers: Dict[int, List[chess.Move]] = {}
        self.historique: Dict[Tuple[bool, int, int], int] = {}
        self.sondes = 0          # positions cherchees dans la table
        self.trouvees = 0        # ... et qui y etaient
        self.coupures_table = 0  # ... et dont le score a suffi

    # ------------------------------------------------------------------ public
    def choose_move(self, board: chess.Board, report=None) -> chess.Move:
        self.sondes = self.trouvees = self.coupures_table = 0
        self.killers = {}
        # L'historique vieillit : ce qui coupait il y a trois coups compte moins.
        self.historique = {k: v // 2 for k, v in self.historique.items() if v > 1}
        if len(self.table) > TAILLE_MAX:
            self.table.clear()
        self._plateau = board
        try:
            return super().choose_move(board, report)
        finally:
            self._plateau = None

    def vider(self) -> None:
        """Oublie tout : utile pour mesurer une recherche « a froid »."""
        self.table.clear()
        self.historique.clear()
        self.killers.clear()

    # --------------------------------------------------------------- recherche
    def _search(self, board, depth, alpha, beta, ply):
        if self.nodes >= self._seuil:
            self._verifier()
        if not self.table_active:
            # IteratifEngine._search refait la verification du budget : on
            # saute directement a la recherche de l'etape 5.
            return self._alphabeta(board, depth, alpha, beta, ply, None)

        self.nodes += 1
        if self.nodes >= self._next_report:
            self._next_report += 4000
            self._publish()
        if self.repetition and board.halfmove_clock >= 4 and board.is_repetition(2):
            return 0, []
        if depth <= 0:
            return self._feuille(board, alpha, beta, ply)

        cle = hash(board._transposition_key())
        self.sondes += 1
        entree = self.table.get(cle)
        coup_table = None
        if entree is not None:
            self.trouvees += 1
            profondeur, score, nature, coup_table = entree
            if coup_table is not None and not board.is_legal(coup_table):
                # deux positions differentes, meme empreinte : on ignore
                entree, coup_table = None, None
            elif profondeur >= depth:
                score = self._lire_mat(score, ply)
                if nature == EXACT or (nature == BASSE and score >= beta) \
                        or (nature == HAUTE and score <= alpha):
                    self.coupures_table += 1
                    return score, ([coup_table] if coup_table is not None else [])

        alpha_initial = alpha
        score, ligne = self._alphabeta(board, depth, alpha, beta, ply, coup_table, compte=False)
        if score <= alpha_initial:
            nature = HAUTE
        elif score >= beta:
            nature = BASSE
        else:
            nature = EXACT
        meilleur = ligne[0] if ligne else coup_table
        ancienne = self.table.get(cle)
        if ancienne is None or depth >= ancienne[0] or nature == EXACT:
            self.table[cle] = (depth, self._ranger_mat(score, ply), nature, meilleur)
        return score, ligne

    def _alphabeta(self, board, depth, alpha, beta, ply, coup_table, compte=True):
        """La boucle de l'etape 5, avec le coup de la table essaye en premier
        et la mise a jour des killers et de l'historique a chaque coupure."""
        if compte:
            self.nodes += 1
            if self.nodes >= self._next_report:
                self._next_report += 4000
                self._publish()
            if self.repetition and board.halfmove_clock >= 4 and board.is_repetition(2):
                return 0, []
            if depth <= 0:
                return self._feuille(board, alpha, beta, ply)

        moves = self._ordonner(board, ply)
        if not moves:
            return (-(MATE - ply) if board.is_check() else 0), []
        if board.is_insufficient_material():
            return 0, []
        if coup_table is not None and moves[0] != coup_table:
            moves.remove(coup_table)
            moves.insert(0, coup_table)

        best_score, best_line = -10 * MATE, []
        for move in moves:
            board.push(move)
            score, line = self._search(board, depth - 1, -beta, -alpha, ply + 1)
            board.pop()
            score = -score
            if score > best_score:
                best_score, best_line = score, [move] + line
            if best_score > alpha:
                alpha = best_score
            if alpha >= beta:
                self.cuts += 1
                if not board.is_capture(move) and not move.promotion:
                    self._retenir(board, move, depth, ply)
                break
        return best_score, best_line

    # ------------------------------------------------------------ tri des coups
    def _ordonner(self, board: chess.Board, ply: int) -> List[chess.Move]:
        if not (self.killers_actifs or self.historique_actif):
            return super()._ordonner(board, ply)
        coups = list(board.legal_moves)
        if len(coups) < 2:
            return coups
        tueurs = self.killers.get(ply, ()) if self.killers_actifs else ()
        historique = self.historique if self.historique_actif else {}
        camp = board.turn

        def rang(coup):
            score = self._move_score(board, coup)
            if score:                       # prises et promotions : MVV-LVA
                return -100_000 - score
            if coup in tueurs:              # puis les killers, le plus recent d'abord
                return -60_000 + tueurs.index(coup)
            return -min(historique.get((camp, coup.from_square, coup.to_square), 0), 50_000)

        coups.sort(key=rang)
        pv = self._pv_precedente
        if ply < len(pv) and list(board.move_stack[-ply:]) == pv[:ply]:
            suivant = pv[ply]
            if suivant in coups:
                coups.remove(suivant)
                coups.insert(0, suivant)
        return coups

    def _retenir(self, board: chess.Board, coup: chess.Move, depth: int, ply: int) -> None:
        if self.killers_actifs:
            tueurs = self.killers.setdefault(ply, [])
            if coup not in tueurs:
                tueurs.insert(0, coup)
                del tueurs[2:]
        if self.historique_actif:
            cle = (board.turn, coup.from_square, coup.to_square)
            self.historique[cle] = self.historique.get(cle, 0) + depth * depth

    # --------------------------------------------------------------- utilitaires
    @staticmethod
    def _ranger_mat(score: int, ply: int) -> int:
        if score > SEUIL_MAT:
            return score + ply
        if score < -SEUIL_MAT:
            return score - ply
        return score

    @staticmethod
    def _lire_mat(score: int, ply: int) -> int:
        if score > SEUIL_MAT:
            return score - ply
        if score < -SEUIL_MAT:
            return score + ply
        return score

    def _completer(self, board: chess.Board, ligne: List[chess.Move]) -> List[chess.Move]:
        """Une coupure par la table renvoie une variante tronquee : on la
        prolonge en suivant les meilleurs coups notes dans la table."""
        if not self.table_active or not ligne:
            return ligne
        joues = 0
        ligne = list(ligne)
        try:
            for coup in ligne:
                if not board.is_legal(coup):
                    return ligne[:joues]
                board.push(coup)
                joues += 1
            while len(ligne) < max(2, self.profondeur_atteinte) and not board.is_repetition(2):
                entree = self.table.get(hash(board._transposition_key()))
                if entree is None or entree[3] is None or not board.is_legal(entree[3]):
                    break
                ligne.append(entree[3])
                board.push(entree[3])
                joues += 1
        finally:
            for _ in range(joues):
                board.pop()
        return ligne

    def _publish(self, final: bool = False) -> None:
        if final and getattr(self, "_plateau", None) is not None:
            self._best_line = self._completer(self._plateau, self._best_line)
        if self._report is None:
            return
        from .base import SearchInfo
        import time
        suffixe = "" if final else "…"
        reussite = "" if not self.sondes else ", %d %% retrouvées" % round(
            100 * self.trouvees / self.sondes)
        self._report(SearchInfo(
            depth=self._iteration,
            nodes=self.nodes,
            score=None if self._best_score is None else self._best_score / 100,
            pv=list(self._best_line),
            elapsed=time.perf_counter() - self._debut,
            label="%s, profondeur %d, budget %s%s%s" % (
                self.etiquette, self._iteration, self.description_budget(), reussite, suffixe),
        ))


class Transposition10k(TranspositionEngine):
    name = "Transposition v6 · 10k positions"
    budget_noeuds = 10_000


class Transposition50k(TranspositionEngine):
    name = "Transposition v6 · 50k positions"
    budget_noeuds = 50_000


class Transposition1s(TranspositionEngine):
    name = "Transposition v6 · 1 s"
    budget_temps = 1.0


class Transposition3s(TranspositionEngine):
    name = "Transposition v6 · 3 s"
    budget_temps = 3.0
