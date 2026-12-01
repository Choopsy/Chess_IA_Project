"""Fait jouer tous les moteurs les uns contre les autres, les plus rapides d'abord.

    python tools/ligue.py --liste            # le programme et les estimations, sans rien jouer
    python tools/ligue.py --palier 1         # seulement les moteurs rapides
    python tools/ligue.py --max-minutes 120  # tourne deux heures, puis s'arrete proprement
    python tools/ligue.py                    # tout, dans l'ordre du moins cher au plus cher

Pourquoi ce script existe : les tournois lances un par un ont laisse un graphe
**troue**. `minimax2` et `minimax3` ne se sont jamais rencontres, donc aucun
classement commun n'est deductible. Une ligue complete bouche les trous.

Trois principes :

* **Le moins cher d'abord.** Le temps d'un duel est estime en chronometrant
  chaque moteur sur la machine qui tourne, pas sur des constantes ecrites a la
  main. Les premiers resultats tombent en quelques secondes.
* **Un budget par duel, pas un nombre de parties fixe.** Cent parties entre deux
  moteurs de profondeur 5 prendraient une nuit, pendant que deux moteurs rapides
  en joueraient mille en une minute. Le nombre de parties s'ajuste au temps
  alloue : un plancher pour que le score garde un sens, un plafond pour ne pas
  mesurer pendant des heures un duel deja tranche. La precision d'un Elo va en
  1/racine(n), donc quadrupler les parties divise la marge d'erreur par deux.
* **Reprenable, et sans doublon.** Un duel compte les parties deja au dossier et
  ne joue que ce qui manque. Surtout, il le fait avec une **graine neuve** :
  `arena.py` derive ses graines du numero de partie, donc relancer un duel avec
  la graine par defaut rejouerait les memes parties, a l'identique. Elles
  gonfleraient le jeu de donnees sans rien y ajouter, et la precision affichee
  serait un mensonge. La graine repart donc du nombre de parties deja jouees.

Rien de nouveau n'est ecrit sur disque : chaque duel passe par `tools/arena.py`
et produit un `logs/tournoi_*.csv` ordinaire, que la page de statistiques lit
sans conversion.
"""

import argparse
import csv
import glob
import itertools
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess

from engine import ENGINES, disponibles
from gamelog import format_duration

import arena

# Le calibrage, le programme et le decompte des parties deja jouees vivent dans
# `tournoi.py` : la ligue, la commande `tools/tournoi.py` et la page Tournoi de
# l'application s'en servent tous les trois, et doivent dire la meme chose.
from tournoi import (CALIBRAGE, COUPS_PAR_CAMP, PALIERS, a_faire, calibrer,  # noqa: E402
                     deja_joue, enregistrer_vitesses, palier_de, programme)

VITESSES = os.path.join("logs", "vitesses.csv")


def afficher_programme(duels, refaire):
    largeur = max((len(d["a"]) + len(d["b"]) + 4 for d in duels), default=20)
    print("\nProgramme de la ligue")
    print("  %-3s  %-*s  %-6s  %-7s  %-6s  %-9s  %s"
          % ("#", largeur, "duel", "palier", "acquis", "cible", "a jouer", "estimation"))
    print("  " + "-" * (largeur + 48))
    total = 0.0
    for index, duel in enumerate(duels, 1):
        reste = a_faire(duel, refaire)
        total += reste * duel["par_partie"]
        print("  %-3d  %-*s  %-6d  %-7d  %-6d  %-9s  %s" % (
            index, largeur, "%s vs %s" % (duel["a"], duel["b"]), duel["palier"],
            duel["acquis"], duel["parties"],
            str(reste) if reste else "-",
            format_duration(reste * duel["par_partie"]) if reste else "complet"))
    print("  " + "-" * (largeur + 48))
    manquantes = sum(a_faire(d, refaire) for d in duels)
    print("  %d duel%s a completer, %d partie%s a jouer, environ %s au total\n" % (
        sum(1 for d in duels if a_faire(d, refaire)),
        "s" if len(duels) > 1 else "", manquantes,
        "s" if manquantes > 1 else "", format_duration(total)))
    return total


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tous les moteurs les uns contre les autres.")
    parser.add_argument("--moteurs", help="liste separee par des virgules (defaut : tous)")
    parser.add_argument("--palier", type=int, default=3, choices=[1, 2, 3],
                        help="1 rapides, 2 + moyens, 3 tout (defaut)")
    parser.add_argument("--budget", type=float, default=10.0,
                        help="minutes allouees a chaque duel (defaut 10)")
    parser.add_argument("-n", "--games", type=int,
                        help="forcer un nombre de parties par duel")
    parser.add_argument("--max-games", type=int, default=300,
                        help="plafond par duel (defaut 300) : un duel bon marche"
                             " en joue beaucoup, et son Elo est d'autant plus precis")
    parser.add_argument("--min-games", type=int, default=20,
                        help="plancher, pour qu'un score garde un sens (defaut 20)")
    parser.add_argument("--max-minutes", type=float,
                        help="arreter d'engager de nouveaux duels passe ce temps")
    parser.add_argument("--liste", action="store_true", help="afficher le programme et s'arreter")
    parser.add_argument("--refaire", action="store_true", help="rejouer les duels deja mesures")
    parser.add_argument("--max-moves", type=int, default=200, help="limite avant partie nulle")
    args = parser.parse_args(argv)

    # Par defaut : tous les moteurs qui peuvent jouer ici. Un Stockfish absent
    # est saute plutot que de faire echouer le calibrage.
    cles = sorted(disponibles()) if not args.moteurs else [c.strip() for c in args.moteurs.split(",")]
    inconnus = [c for c in cles if c not in ENGINES]
    if inconnus:
        parser.error("moteur inconnu : %s (connus : %s)" % (", ".join(inconnus), ", ".join(sorted(ENGINES))))
    absents = [c for c in cles if not ENGINES[c].disponible()]
    if absents:
        parser.error(ENGINES[absents[0]].pourquoi_indisponible())
    if len(cles) < 2:
        parser.error("il faut au moins deux moteurs")

    print("Ligue : %d moteurs, %d duels possibles" % (len(cles), len(cles) * (len(cles) - 1) // 2))
    print("\nCalibrage sur cette machine")
    vitesses = calibrer(cles)
    enregistrer_vitesses(vitesses)

    parties_max = args.games or args.max_games
    parties_min = args.games or args.min_games
    duels = programme(cles, vitesses, args.budget * 60, parties_max, parties_min, args.palier)
    if not duels:
        print("Aucun duel a ce palier.")
        return 1
    afficher_programme(duels, args.refaire)
    if args.liste:
        return 0

    debut = time.perf_counter()
    joues = sautes = 0
    try:
        for index, duel in enumerate(duels, 1):
            reste = a_faire(duel, args.refaire)
            if not reste:
                sautes += 1
                continue
            ecoule = (time.perf_counter() - debut) / 60
            if args.max_minutes is not None and ecoule >= args.max_minutes:
                print("Budget de %g minutes atteint : on s'arrete avant le duel %d."
                      % (args.max_minutes, index))
                break
            print("=" * 72)
            print("Duel %d/%d  ·  %s contre %s  ·  %d partie%s  ·  estimation %s"
                  % (index, len(duels), duel["a"], duel["b"], reste,
                     "s" if reste > 1 else "",
                     format_duration(reste * duel["par_partie"])))
            if duel["acquis"]:
                print("%d partie%s deja au dossier : on complete, graine %d pour"
                      " ne pas les rejouer a l'identique."
                      % (duel["acquis"], "s" if duel["acquis"] > 1 else "",
                         1 + duel["acquis"]))
            print("=" * 72)
            arena.main([duel["a"], duel["b"], "-n", str(reste),
                        "--seed", str(1 + duel["acquis"]),
                        "--max-moves", str(args.max_moves)])
            joues += 1
    except KeyboardInterrupt:
        print("\n\nLigue interrompue. Les duels deja joues sont dans logs/, "
              "relancer la commande reprend la suite.")

    print("\n%d duel%s joue%s, %d saute%s, %s au total."
          % (joues, "s" if joues > 1 else "", "s" if joues > 1 else "",
             sautes, "s" if sautes > 1 else "", format_duration(time.perf_counter() - debut)))
    print("La page Statistiques de l'application lit ces tournois directement.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
