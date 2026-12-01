"""Ce que les journaux disent de l'efficacite des moteurs.

Trois sources, trois grains differents :

* `logs/tournoi_*.csv` -- un duel par fichier, une partie par ligne. C'est la
  **force** : la seule source avec du poids statistique.
* `logs/parties.csv` -- une ligne par partie jouee dans l'application. C'est le
  **cout** : temps par coup, noeuds examines.
* Les deux ensemble donnent la carte cout/force, qui resume toute la serie.

Aucun pygame ici : ce module se teste sans ouvrir de fenetre.

Une precaution de lecture. Les tournois ont **trois formats** selon leur age :
le plus ancien (septembre) ne contient meme pas le nom des moteurs, seul le nom
du fichier le dit. On lit donc **le nom du fichier comme contrat et la colonne
`issue` comme mesure** -- les deux seuls champs presents dans les trois
generations. Le reste (coups, secondes) est un bonus, utilise quand il existe.
Aucune partie deja jouee n'est jetee.
"""

from __future__ import annotations

import csv
import glob
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine import ENGINES, etalons as lire_etalons

DOSSIER = "logs"
INDEX = "parties.csv"
VITESSES = "vitesses.csv"

#: Le nom affiche dans les journaux est exactement `cls.name`.
PAR_NOM = {cls.name: cle for cle, cls in ENGINES.items()}

#: `tournoi_<horodatage>_<a>_vs_<b>.csv`. Les cles de moteur n'ont pas de
#: souligne, c'est ce qui rend la lecture du nom de fichier sans ambiguite.
MOTIF = re.compile(r"^tournoi_.+_([a-z0-9]+)_vs_([a-z0-9]+)\.csv$")

#: L'issue est toujours donnee du point de vue du challenger, c'est-a-dire du
#: premier moteur nomme dans le fichier.
ISSUES = {"gagnee": "a", "nulle": "n", "perdue": "b"}

#: A quelle etape de la serie chaque moteur appartient. Sert a colorer la carte
#: cout/force : on veut voir d'un coup d'oeil que chaque etape monte et coute.
ETAPES = {"random": 1, "greedy": 3, "minimax2": 4, "minimax3": 4,
          "ab3": 5, "ab4": 5, "ab5": 5, "pos3": 6, "pos4": 6,
          "qs3": 7, "it10k": 7, "it50k": 7, "it1s": 7, "it3s": 7,
          "tt10k": 8, "tt50k": 8, "tt1s": 8, "tt3s": 8,
          "ttpendule": 10, "ttpendule2": 10,
          "sf1400": 9, "sf1700": 9, "sf2000": 9}

#: Les moteurs de force connue (Stockfish bride). Ils ne font pas partie de la
#: serie : ils servent a donner une unite a notre echelle.
ETALONS = lire_etalons()

#: Sous ce nombre de parties, un chiffre est affiche mais signale comme fragile.
SEUIL_FIABLE = 30


def attente(ecart: float) -> float:
    """Le score attendu quand on a `ecart` points d'Elo de plus que l'adversaire."""
    return 1.0 / (1.0 + 10 ** (-ecart / 400.0))


def score_corrige(victoires: int, nulles: int, parties: int) -> float:
    """Le score, avec une demi-partie virtuelle ajoutee de chaque cote.

    Sans elle, un sans-faute vaut un Elo infini : 100 victoires sur 100 donnent
    une division par zero, pas un moteur parfait. La correction de continuite
    ramene ce cas a un ecart grand mais fini, et ne change presque rien des que
    l'echantillon est fourni.
    """
    if parties <= 0:
        return 0.5
    return (victoires + 0.5 * nulles + 0.5) / (parties + 1)


def ecart_elo(score: float) -> float:
    """L'ecart d'Elo correspondant a un score, entre deux moteurs seulement."""
    score = min(max(score, 1e-9), 1 - 1e-9)
    return -400 * math.log10(1 / score - 1)


@dataclass
class Duel:
    """Toutes les parties jouees entre deux moteurs, tous tournois confondus."""

    a: str
    b: str
    victoires_a: int = 0
    nulles: int = 0
    victoires_b: int = 0
    coups: int = 0
    secondes: float = 0.0
    avec_duree: int = 0
    raisons: Counter = field(default_factory=Counter)
    fichiers: List[str] = field(default_factory=list)

    @property
    def parties(self) -> int:
        return self.victoires_a + self.nulles + self.victoires_b

    @property
    def score_a(self) -> float:
        """Le score brut de `a`, tel qu'observe. C'est ce qu'on affiche."""
        return ((self.victoires_a + 0.5 * self.nulles) / self.parties
                if self.parties else 0.5)

    @property
    def ecart(self) -> float:
        """L'ecart d'Elo entre `a` et `b`, de ce duel seul."""
        return ecart_elo(score_corrige(self.victoires_a, self.nulles, self.parties))

    @property
    def coups_moyens(self) -> Optional[float]:
        return self.coups / self.avec_duree if self.avec_duree else None

    @property
    def secondes_moyennes(self) -> Optional[float]:
        return self.secondes / self.avec_duree if self.avec_duree else None

    def ajouter(self, issue: str, coups: str = "", secondes: str = "", raison: str = "") -> bool:
        cible = ISSUES.get((issue or "").strip())
        if cible is None:
            return False
        if cible == "a":
            self.victoires_a += 1
        elif cible == "b":
            self.victoires_b += 1
        else:
            self.nulles += 1
        if raison:
            self.raisons[raison] += 1
        try:
            self.coups += int(coups)
            self.secondes += float(secondes)
            self.avec_duree += 1
        except (TypeError, ValueError):
            pass
        return True


def fichiers_tournois(dossier: str = DOSSIER) -> List[Tuple[str, str, str]]:
    """Les tournois lisibles : (chemin, moteur a, moteur b)."""
    trouves = []
    for chemin in sorted(glob.glob(os.path.join(dossier, "tournoi_*.csv"))):
        trouve = MOTIF.match(os.path.basename(chemin))
        if not trouve:
            continue
        a, b = trouve.group(1), trouve.group(2)
        # Un moteur retire du registre, ou un duel d'un moteur contre lui-meme :
        # dans les deux cas il n'y a rien a en tirer pour un classement.
        if a not in ENGINES or b not in ENGINES or a == b:
            continue
        trouves.append((chemin, a, b))
    return trouves


def lire_duels(dossier: str = DOSSIER) -> Dict[Tuple[str, str], Duel]:
    """Fusionne tous les tournois d'une meme paire.

    La fusion n'est legitime que parce qu'aucune version de moteur n'est jamais
    ecrasee dans ce projet : le Glouton v1 de septembre est, octet pour octet,
    celui d'aujourd'hui. C'est la regle qu'on s'est donnee au depart qui rend ce
    cumul possible.
    """
    duels: Dict[Tuple[str, str], Duel] = {}
    for chemin, a, b in fichiers_tournois(dossier):
        cle = (a, b) if a <= b else (b, a)
        duel = duels.get(cle)
        if duel is None:
            duel = duels[cle] = Duel(a=cle[0], b=cle[1])
        # Le fichier nomme `a` comme challenger ; le duel peut l'avoir range
        # dans l'autre sens, auquel cas on retourne chaque issue.
        retourne = cle[0] != a
        lues = 0
        try:
            with open(chemin, newline="", encoding="utf-8") as handle:
                for ligne in csv.DictReader(handle, delimiter=";"):
                    issue = (ligne.get("issue") or "").strip()
                    if retourne:
                        issue = {"gagnee": "perdue", "perdue": "gagnee"}.get(issue, issue)
                    lues += duel.ajouter(issue, ligne.get("coups", ""),
                                         ligne.get("secondes", ""),
                                         (ligne.get("raison") or "").strip())
        except OSError:
            continue
        if lues:
            duel.fichiers.append(os.path.basename(chemin))
    return {cle: duel for cle, duel in duels.items() if duel.parties}


def composantes(duels: Dict[Tuple[str, str], Duel]) -> List[List[str]]:
    """Les groupes de moteurs relies entre eux par au moins un duel.

    Deux moteurs de groupes differents ne sont pas comparables : aucune chaine
    de resultats ne les relie. La page doit le dire au lieu de le masquer.
    """
    parent: Dict[str, str] = {}

    def racine(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for duel in duels.values():
        ra, rb = racine(duel.a), racine(duel.b)
        if ra != rb:
            parent[rb] = ra

    groupes: Dict[str, List[str]] = {}
    for moteur in sorted(parent):
        groupes.setdefault(racine(moteur), []).append(moteur)
    # le plus gros groupe d'abord, puis par taille decroissante
    return sorted(groupes.values(), key=lambda g: (-len(g), g[0]))


def classement(duels: Dict[Tuple[str, str], Duel], pas: float = 200.0,
               iterations: int = 2000) -> Dict[str, float]:
    """Les Elo qui predisent le mieux **l'ensemble** des resultats observes.

    On ne chaine pas les ecarts de proche en proche : avec dix-sept duels entre
    sept moteurs, le graphe a des boucles, et le resultat dependrait du chemin
    choisi. On cherche a la place le jeu d'Elo qui, passe dans la formule du
    score attendu, reproduit au mieux tous les duels a la fois. C'est la methode
    des vrais classements Elo, et elle tient en quinze lignes.

    Chaque groupe est recale separement : le zero est Random v0 quand il est
    dans le groupe, sinon le moteur qui a le plus joue. Deux groupes n'ont donc
    pas la meme origine, et leurs Elo ne se comparent pas.
    """
    adversaires: Dict[str, List[Tuple[str, int, float]]] = {}
    for duel in duels.values():
        score = score_corrige(duel.victoires_a, duel.nulles, duel.parties)
        adversaires.setdefault(duel.a, []).append((duel.b, duel.parties, score))
        adversaires.setdefault(duel.b, []).append((duel.a, duel.parties, 1 - score))

    elo = {moteur: 0.0 for moteur in adversaires}
    for _ in range(iterations):
        for moteur, contre in adversaires.items():
            attendu = reel = total = 0.0
            for autre, parties, score in contre:
                attendu += parties * attente(elo[moteur] - elo[autre])
                reel += parties * score
                total += parties
            if total:
                elo[moteur] += pas * (reel - attendu) / total

    for groupe in composantes(duels):
        ancre = "random" if "random" in groupe else max(
            groupe, key=lambda m: sum(p for _, p, _ in adversaires[m]))
        decalage = elo[ancre]
        for moteur in groupe:
            elo[moteur] -= decalage
    return elo


def erreur_du_modele(duels, elo) -> Optional[float]:
    """L'ecart moyen entre le score predit par les Elo et le score observe.

    Un classement qui ne colle pas aux resultats n'est pas un classement. On
    affiche ce chiffre pour qu'on puisse en juger.
    """
    total = ecart = 0
    for duel in duels.values():
        if duel.a not in elo or duel.b not in elo:
            continue
        predit = attente(elo[duel.a] - elo[duel.b])
        ecart += duel.parties * abs(predit - duel.score_a)
        total += duel.parties
    return ecart / total if total else None


# ---------------------------------------------------------------------------
# L'ancrage : donner une unite a notre echelle
# ---------------------------------------------------------------------------

@dataclass
class Ancrage:
    """Comment notre Elo se traduit en Elo CCRL, grace aux etalons Stockfish.

    `decalage` est ce qu'il faut ajouter a notre Elo interne. Un seul etalon
    suffit a le calculer ; plusieurs permettent de **verifier** l'echelle :
    `etirement` compare l'ecart mesure entre deux etalons a leur ecart
    nominal. 1,0 veut dire que notre echelle a la bonne pente ; 1,5 qu'elle
    gonfle les ecarts de moitie.
    """

    decalage: float
    etalons: List[str]
    groupe: List[str]
    etirement: Optional[float] = None
    bornes: List[str] = field(default_factory=list)
    poids: Dict[str, float] = field(default_factory=dict)

    @property
    def plancher(self) -> int:
        """La cote du plus faible etalon utilise. Loin en dessous, on extrapole."""
        return min(ETALONS[c] for c in self.etalons)

    def extrapole(self, elo_externe: Optional[float]) -> bool:
        """Une cote a plus de 300 points sous le plus faible etalon n'est plus
        une mesure : c'est le prolongement d'une chaine de duels entre nos
        moteurs, et toute erreur de pente s'y accumule."""
        return elo_externe is not None and elo_externe < self.plancher - 300

    @property
    def fiable(self) -> bool:
        """Un etalon dont tous les duels sont quasi unilateraux ne donne qu'une
        borne : on sait que nos moteurs sont en dessous, pas de combien."""
        return len(self.bornes) < len(self.etalons)


def ancrage(duels: Dict[Tuple[str, str], Duel], elo: Dict[str, float]) -> Optional[Ancrage]:
    """Le decalage qui amene nos Elo sur l'echelle des etalons."""
    presents = [cle for cle in ETALONS if cle in elo]
    if not presents:
        return None
    groupe = next((g for g in composantes(duels) if presents[0] in g), [])
    presents = [cle for cle in presents if cle in groupe]
    # On ne peut ancrer que ce qui est relie a au moins un de nos moteurs.
    contre_nous = {cle: [d for d in duels.values()
                         if cle in (d.a, d.b) and (d.b if d.a == cle else d.a) not in ETALONS]
                   for cle in presents}
    utiles = [cle for cle in presents if contre_nous[cle]]
    if not utiles:
        return None

    # Chaque etalon pese selon l'information que portent ses duels contre nous :
    # parties x p(1-p). Un duel serre (20 % ou 50 %) situe precisement l'ecart ;
    # un duel a sens unique (0 sur 20) dit seulement « tres au-dessus ». Peser
    # au nombre de parties donnait autant de voix a Stockfish 2000, qui gagne
    # presque tout contre nous, qu'a Stockfish 1400, qui nous laisse des points.
    poids = {}
    for cle in utiles:
        information = 0.0
        for duel in contre_nous[cle]:
            p = score_corrige(duel.victoires_a, duel.nulles, duel.parties)
            information += duel.parties * p * (1 - p)
        poids[cle] = information
    total = sum(poids.values())
    decalage = sum(poids[c] * (ETALONS[c] - elo[c]) for c in utiles) / total
    poids = {c: v / total for c, v in poids.items()}

    bornes = [c for c in utiles
              if all(min(d.score_a, 1 - d.score_a) < 0.03 for d in contre_nous[c])]

    etirement = None
    if len(utiles) >= 2:
        bas = min(utiles, key=lambda c: ETALONS[c])
        haut = max(utiles, key=lambda c: ETALONS[c])
        if ETALONS[haut] != ETALONS[bas]:
            etirement = (elo[haut] - elo[bas]) / (ETALONS[haut] - ETALONS[bas])
    return Ancrage(decalage=decalage, etalons=utiles, groupe=groupe,
                   etirement=etirement, bornes=bornes, poids=poids)


# ---------------------------------------------------------------------------
# Le cout : ce que chaque moteur consomme, mesure sur les parties de l'appli
# ---------------------------------------------------------------------------

@dataclass
class Cout:
    """Ce qu'un moteur consomme, vu de deux facons.

    `banc` vient du calibrage de `tools/ligue.py` : deux positions fixes,
    chronometrees pour **tous** les moteurs sur la meme machine au meme moment.
    C'est une mesure uniforme et comparable, mais elle ne porte que sur deux
    positions.

    Le reste vient des parties reellement jouees dans l'application : bien plus
    de positions, mais seulement pour les moteurs qu'on a joues, et melangees a
    des conditions variables.

    La page affiche le banc quand il existe, parce que c'est le seul chiffre
    disponible pour les neuf moteurs, et dit laquelle des deux sources elle a
    utilisee.
    """

    cle: str
    parties: int = 0
    coups: int = 0
    secondes: float = 0.0
    noeuds: int = 0
    banc: Optional[float] = None

    @property
    def ms_en_partie(self) -> Optional[float]:
        return 1000 * self.secondes / self.coups if self.coups else None

    @property
    def ms_par_coup(self) -> Optional[float]:
        if self.banc is not None:
            return 1000 * self.banc
        return self.ms_en_partie

    @property
    def source(self) -> Optional[str]:
        if self.banc is not None:
            return "banc"
        return "parties" if self.coups else None

    @property
    def noeuds_par_coup(self) -> Optional[float]:
        return self.noeuds / self.coups if self.coups and self.noeuds else None

    @property
    def noeuds_par_seconde(self) -> Optional[float]:
        return self.noeuds / self.secondes if self.secondes and self.noeuds else None

    @property
    def fiable(self) -> bool:
        return self.parties >= 5


def lire_vitesses(dossier: str = DOSSIER) -> Dict[str, float]:
    """Le calibrage conserve par `tools/ligue.py`, s'il existe."""
    mesures: Dict[str, float] = {}
    try:
        with open(os.path.join(dossier, VITESSES), newline="", encoding="utf-8") as handle:
            for ligne in csv.DictReader(handle, delimiter=";"):
                cle = (ligne.get("moteur") or "").strip()
                if cle in ENGINES:
                    valeur = _reel(ligne.get("secondes_par_coup"))
                    if valeur > 0:
                        mesures[cle] = valeur
    except OSError:
        pass
    return mesures


def date_des_vitesses(dossier: str = DOSSIER) -> Optional[str]:
    """Quand le calibrage a ete fait. Une vitesse se perime : elle depend de la
    machine, et meme de ce qui tournait a cote."""
    try:
        with open(os.path.join(dossier, VITESSES), newline="", encoding="utf-8") as handle:
            dates = [(l.get("mesure") or "").strip() for l in csv.DictReader(handle, delimiter=";")]
        dates = [d for d in dates if d]
        return max(dates) if dates else None
    except OSError:
        return None


def lire_index(dossier: str = DOSSIER) -> List[dict]:
    chemin = os.path.join(dossier, INDEX)
    try:
        with open(chemin, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle, delimiter=";"))
    except OSError:
        return []


def _entier(valeur) -> int:
    try:
        return int(float(valeur))
    except (TypeError, ValueError):
        return 0


def _reel(valeur) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return 0.0


def couts(lignes: List[dict]) -> Dict[str, Cout]:
    """Temps et noeuds par coup, moteur par moteur.

    Attention a ce que ce chiffre est : il vient des parties jouees dans
    l'application, pas d'un banc d'essai. Une partie ou l'adversaire humain a
    reflechi trois minutes compte autant qu'une partie moteur contre moteur. On
    pondere par le nombre de coups joues, et la page signale les moteurs vus
    dans moins de cinq parties.
    """
    resultats: Dict[str, Cout] = {}
    for ligne in lignes:
        total_coups = _entier(ligne.get("coups"))
        if not total_coups:
            continue
        # Les blancs jouent le demi-coup impair : ils en ont un de plus quand le
        # total est impair.
        parts = {"blancs": (total_coups + 1) // 2, "noirs": total_coups // 2}
        for camp, coups_du_camp in parts.items():
            cle = PAR_NOM.get((ligne.get(camp) or "").strip())
            if cle is None or not coups_du_camp:
                continue
            cout = resultats.setdefault(cle, Cout(cle=cle))
            cout.parties += 1
            cout.coups += coups_du_camp
            cout.secondes += _reel(ligne.get("temps_moyen_" + camp)) * coups_du_camp
            cout.noeuds += _entier(ligne.get("noeuds_" + camp))
    return resultats


# ---------------------------------------------------------------------------
# Le bilan humain
# ---------------------------------------------------------------------------

@dataclass
class LigneHumain:
    cle: str
    parties: int = 0
    victoires: int = 0
    nulles: int = 0
    defaites: int = 0
    secondes_humain: float = 0.0
    coups_humain: int = 0
    secondes_moteur: float = 0.0
    coups_moteur: int = 0

    @property
    def score(self) -> float:
        return ((self.victoires + 0.5 * self.nulles) / self.parties
                if self.parties else 0.0)

    @property
    def ms_humain(self) -> Optional[float]:
        return 1000 * self.secondes_humain / self.coups_humain if self.coups_humain else None

    @property
    def ms_moteur(self) -> Optional[float]:
        return 1000 * self.secondes_moteur / self.coups_moteur if self.coups_moteur else None


def bilan_humain(lignes: List[dict]) -> List[LigneHumain]:
    """Tes parties contre chaque moteur. Les parties humain contre humain sont
    ecartees : elles ne disent rien d'un moteur."""
    bilans: Dict[str, LigneHumain] = {}
    for ligne in lignes:
        blancs = (ligne.get("blancs") or "").strip()
        noirs = (ligne.get("noirs") or "").strip()
        cotes = {"blancs": blancs, "noirs": noirs}
        humains = [camp for camp, nom in cotes.items() if nom == "Humain"]
        if len(humains) != 1:
            continue
        camp_humain = humains[0]
        camp_moteur = "noirs" if camp_humain == "blancs" else "blancs"
        cle = PAR_NOM.get(cotes[camp_moteur])
        if cle is None:
            continue
        bilan = bilans.setdefault(cle, LigneHumain(cle=cle))
        bilan.parties += 1
        resultat = (ligne.get("resultat") or "").strip()
        if resultat == "1/2-1/2":
            bilan.nulles += 1
        elif (resultat == "1-0") == (camp_humain == "blancs"):
            bilan.victoires += 1
        else:
            bilan.defaites += 1
        total_coups = _entier(ligne.get("coups"))
        parts = {"blancs": (total_coups + 1) // 2, "noirs": total_coups // 2}
        bilan.coups_humain += parts[camp_humain]
        bilan.secondes_humain += _reel(ligne.get("temps_moyen_" + camp_humain)) * parts[camp_humain]
        bilan.coups_moteur += parts[camp_moteur]
        bilan.secondes_moteur += _reel(ligne.get("temps_moyen_" + camp_moteur)) * parts[camp_moteur]
    return sorted(bilans.values(), key=lambda b: -b.parties)


# ---------------------------------------------------------------------------
# Le resume, tel que la page l'affiche
# ---------------------------------------------------------------------------

@dataclass
class LigneMoteur:
    cle: str
    nom: str
    etape: int
    groupe: int
    parties: int
    victoires: int
    nulles: int
    defaites: int
    adversaires: int
    elo: Optional[float]
    cout: Cout
    elo_externe: Optional[float] = None

    @property
    def etalon(self) -> bool:
        return self.cle in ETALONS

    @property
    def score(self) -> float:
        """Son score toutes parties confondues.

        A lire avec precaution : il depend entierement de qui on a affronte.
        Minimax v2 . P3 n'a joue que contre Alphabeta v3 . P4, le plus fort du
        lot, donc son score est ecrasant de defaites alors que son Elo le place
        quatrieme. C'est exactement pour ca que le classement se fait sur l'Elo
        ajuste et pas sur le score brut.
        """
        return ((self.victoires + 0.5 * self.nulles) / self.parties
                if self.parties else 0.0)

    @property
    def fiable(self) -> bool:
        """Assez de parties, et assez d'adversaires differents.

        Un Elo appuye sur un seul duel ne tient qu'a ce duel : il herite de
        toute son erreur et ne beneficie d'aucun recoupement.
        """
        return self.parties >= SEUIL_FIABLE and self.adversaires >= 2


@dataclass
class Resume:
    moteurs: List[LigneMoteur]
    duels: Dict[Tuple[str, str], Duel]
    groupes: List[List[str]]
    humain: List[LigneHumain]
    parties_tournois: int
    tournois: int
    parties_appli: int
    erreur: Optional[float]
    calibrage: Optional[str]
    ancrage: Optional[Ancrage] = None

    @property
    def mesures(self) -> List[str]:
        """Les moteurs qui ont au moins un duel, dans l'ordre du classement."""
        return [m.cle for m in self.moteurs if m.parties]

    def duel(self, a: str, b: str) -> Optional[Duel]:
        return self.duels.get((a, b) if a <= b else (b, a))

    def score_de(self, a: str, b: str) -> Optional[float]:
        """Le score de `a` contre `b`, dans le sens demande."""
        duel = self.duel(a, b)
        if duel is None:
            return None
        return duel.score_a if duel.a == a else 1 - duel.score_a


def resume(dossier: str = DOSSIER) -> Resume:
    """Tout ce que la page affiche, calcule d'un coup."""
    duels = lire_duels(dossier)
    groupes = composantes(duels)
    elo = classement(duels) if duels else {}
    ancre = ancrage(duels, elo) if elo else None
    lignes = lire_index(dossier)
    tarifs = couts(lignes)
    for cle, secondes in lire_vitesses(dossier).items():
        tarifs.setdefault(cle, Cout(cle=cle)).banc = secondes

    rang = {moteur: index for index, groupe in enumerate(groupes) for moteur in groupe}
    moteurs = []
    for cle, cls in ENGINES.items():
        victoires = nulles = defaites = adversaires = 0
        for duel in duels.values():
            if cle == duel.a:
                victoires += duel.victoires_a
                defaites += duel.victoires_b
            elif cle == duel.b:
                victoires += duel.victoires_b
                defaites += duel.victoires_a
            else:
                continue
            nulles += duel.nulles
            adversaires += 1
        moteurs.append(LigneMoteur(
            cle=cle, nom=cls.name, etape=ETAPES.get(cle, 0),
            groupe=rang.get(cle, len(groupes)),
            parties=victoires + nulles + defaites,
            victoires=victoires, nulles=nulles, defaites=defaites,
            adversaires=adversaires, elo=elo.get(cle),
            cout=tarifs.get(cle, Cout(cle=cle)),
            elo_externe=(elo[cle] + ancre.decalage
                         if ancre and cle in elo and cle in ancre.groupe else None),
        ))
    # groupe, puis Elo decroissant ; les moteurs jamais mesures ferment la marche
    moteurs.sort(key=lambda m: (m.groupe, -(m.elo if m.elo is not None else -9e9), m.nom))

    return Resume(
        moteurs=moteurs, duels=duels, groupes=groupes,
        humain=bilan_humain(lignes),
        parties_tournois=sum(d.parties for d in duels.values()),
        tournois=len(fichiers_tournois(dossier)),
        parties_appli=len(lignes),
        erreur=erreur_du_modele(duels, elo),
        calibrage=date_des_vitesses(dossier),
        ancrage=ancre,
    )
