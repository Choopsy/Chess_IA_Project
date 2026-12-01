"""Lancer, suivre ou piloter un tournoi depuis le terminal.

    python tools/tournoi.py --moteurs ab3,ab4,pos3,sf1400 -j 3   # lance, 3 parties a la fois
    python tools/tournoi.py --moteurs ab3,sf1400 --liste          # le programme, sans jouer
    python tools/tournoi.py --suivre                              # suit un tournoi deja lance
    python tools/tournoi.py --pause | --reprendre | --arreter     # le pilote
    python tools/tournoi.py --charge 1                            # moins de parties a la fois
    python tools/tournoi.py --moteurs ab3,sf1400 --ajouter        # met un tournoi en file
    python tools/tournoi.py --voir-file                           # la file d'attente
    python tools/tournoi.py --file                                # joue toute la file

C'est la meme mecanique que la page Tournoi de l'application, et le meme
fichier d'etat (`logs/tournoi_en_cours.json`) : un tournoi lance depuis
l'application se suit ici, et inversement.

Ctrl+C une fois : on n'engage plus de partie et on laisse finir celles en
cours. Deux fois : on coupe net. Dans les deux cas, relancer la meme commande
reprend la suite sans rejouer ce qui est deja au dossier.
"""

import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine import ENGINES, disponibles
from gamelog import format_duration
import stats
import tournoi


def barre(fraction: float, largeur: int = 30) -> str:
    plein = max(0, min(largeur, int(round(fraction * largeur))))
    return "[" + "#" * plein + "." * (largeur - plein) + "]"


def ecart(duel: dict) -> str:
    jouees = duel["victoires_a"] + duel["nulles"] + duel["victoires_b"]
    if not jouees:
        return ""
    score = stats.score_corrige(duel["victoires_a"], duel["nulles"], jouees)
    return "%5.1f %%  %+5.0f Elo" % (100 * (duel["victoires_a"] + 0.5 * duel["nulles"]) / jouees,
                                     stats.ecart_elo(score))


def rendu(etat: dict, largeur: int = 100, file=None) -> list:
    """Le tableau de bord, en lignes de texte. La page de l'application montre
    les memes informations, lues dans le meme fichier."""
    lignes = []
    config = etat.get("config", {})
    total = max(1, etat.get("parties_total", 0))
    jouees = etat.get("parties_jouees", 0)
    duels = etat.get("duels", [])
    finis = sum(1 for d in duels if d["jouees"] >= d["a_jouer"])
    restant = etat.get("restant_estime")
    limite = etat.get("limite") or config.get("paralleles", 1)
    lignes.append("Tournoi · %s · %d partie%s a la fois (max %d)" % (
        etat.get("statut", "?"), limite, "s" if limite > 1 else "", config.get("paralleles", 1)))
    lignes.append("%s  %d / %d parties   %d / %d duels   ecoule %s%s" % (
        barre(jouees / total, 28), jouees, etat.get("parties_total", 0), finis, len(duels),
        format_duration(etat.get("secondes_ecoulees", 0)),
        "   reste ~%s" % format_duration(restant) if restant else ""))
    if etat.get("message"):
        lignes.append(etat["message"])
    if etat.get("erreur"):
        lignes.append("ERREUR : %s" % etat["erreur"])

    actifs = [d for d in duels if d["en_cours"] or (0 < d["jouees"] < d["a_jouer"])]
    if actifs:
        lignes.append("")
        lignes.append("En cours")
        for d in actifs:
            lignes.append("  %-20s %3d - %3d - %3d   %3d/%-3d %s %s%s" % (
                "%s vs %s" % (d["a"], d["b"]), d["victoires_a"], d["nulles"], d["victoires_b"],
                d["jouees"], d["a_jouer"], barre(d["jouees"] / max(1, d["a_jouer"]), 12),
                ecart(d), "  (%d en jeu)" % d["en_cours"] if d["en_cours"] else ""))
    termines = [d for d in duels if d["a_jouer"] and d["jouees"] >= d["a_jouer"]]
    if termines:
        lignes.append("")
        lignes.append("Termines")
        for d in termines[-12:]:
            lignes.append("  %-20s %3d - %3d - %3d   %s" % (
                "%s vs %s" % (d["a"], d["b"]), d["victoires_a"], d["nulles"], d["victoires_b"],
                ecart(d)))
    a_venir = [d for d in duels if d["jouees"] == 0 and not d["en_cours"] and d["a_jouer"]]
    if a_venir:
        lignes.append("")
        lignes.append("A venir : %d duel%s, %d parties" % (
            len(a_venir), "s" if len(a_venir) > 1 else "", sum(d["a_jouer"] for d in a_venir)))
    if file is not None and file:
        lignes.append("")
        lignes.append("File d'attente : %d tournoi%s apres celui-ci" % (len(file), "s" if len(file) > 1 else ""))
    return [ligne[:largeur] for ligne in lignes]


class Affichage:
    """Redessine le tableau de bord en place dans un terminal, ou imprime une
    ligne de temps en temps quand la sortie est redirigee vers un fichier."""

    def __init__(self, dossier=None):
        self.dossier = dossier
        self.interactif = sys.stdout.isatty()
        self.dernier = 0.0
        self.jouees = -1

    def __call__(self, etat: dict) -> None:
        maintenant = time.time()
        if self.interactif:
            if maintenant - self.dernier < 0.5 and etat.get("statut") in tournoi.STATUTS_ACTIFS:
                return
            self.dernier = maintenant
            largeur = shutil.get_terminal_size((100, 24)).columns
            file = tournoi.file_attente(self.dossier) if self.dossier else None
            sys.stdout.write("\x1b[H\x1b[J" + "\n".join(rendu(etat, largeur, file)) + "\n")
            sys.stdout.flush()
        elif etat.get("statut") != "calibrage" and etat.get("parties_jouees", 0) != self.jouees and (
                etat.get("parties_jouees", 0) % 10 == 0 or etat.get("statut") not in tournoi.STATUTS_ACTIFS):
            self.jouees = etat.get("parties_jouees", 0)
            print(rendu(etat)[1], flush=True)


def suivre(dossier: str) -> int:
    etat = tournoi.lire_etat(dossier)
    if etat is None:
        print("Aucun tournoi dans %s." % dossier)
        return 1
    affichage = Affichage(dossier)
    try:
        while True:
            etat = tournoi.lire_etat(dossier) or etat
            affichage.dernier = 0
            affichage(etat)
            if not tournoi.en_cours(etat):
                print("\n(le tournoi n'est plus actif : %s)" % etat.get("statut"))
                return 0
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nOn arrete de suivre. Le tournoi, lui, continue.")
        return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Tournoi entre moteurs, en parallele.")
    parser.add_argument("--moteurs", help="cles separees par des virgules (defaut : tous les disponibles)")
    parser.add_argument("-j", "--paralleles", type=int, default=tournoi.CONFIG_DEFAUT["paralleles"],
                        help="parties simultanees (defaut : coeurs - 1 = %d)"
                        % tournoi.CONFIG_DEFAUT["paralleles"])
    parser.add_argument("--budget", type=float, default=10.0, help="minutes par duel (defaut 10)")
    parser.add_argument("-n", "--games", type=int, help="nombre de parties fixe par duel")
    parser.add_argument("--min-games", type=int, default=20)
    parser.add_argument("--max-games", type=int, default=300)
    parser.add_argument("--max-minutes", type=float, help="ne plus engager de partie passe ce temps")
    parser.add_argument("--max-moves", type=int, default=200)
    parser.add_argument("--palier", type=int, default=3, choices=[1, 2, 3])
    parser.add_argument("--refaire", action="store_true")
    parser.add_argument("--liste", action="store_true", help="le programme estime, sans jouer")
    parser.add_argument("--suivre", action="store_true", help="suivre un tournoi deja lance")
    parser.add_argument("--pause", action="store_true")
    parser.add_argument("--reprendre", action="store_true")
    parser.add_argument("--arreter", action="store_true")
    parser.add_argument("--charge", type=int, metavar="N",
                        help="regler en direct les parties simultanees du tournoi en cours")
    parser.add_argument("--ajouter", action="store_true", help="mettre ce tournoi en file d'attente")
    parser.add_argument("--voir-file", action="store_true", help="afficher la file d'attente")
    parser.add_argument("--file", action="store_true", help="jouer la file d'attente")
    parser.add_argument("--enchainer", action="store_true",
                        help="a la fin, continuer avec la file d'attente")
    parser.add_argument("--config", help=argparse.SUPPRESS)
    parser.add_argument("--dossier", default=tournoi.DOSSIER, help=argparse.SUPPRESS)
    parser.add_argument("--silencieux", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    dossier = args.dossier

    for drapeau, commande in ((args.pause, "pause"), (args.reprendre, "reprendre"),
                              (args.arreter, "arreter")):
        if drapeau:
            if not tournoi.en_cours(tournoi.lire_etat(dossier)):
                print("Aucun tournoi en cours.")
                return 1
            tournoi.envoyer_commande(commande, dossier)
            print("Commande envoyee : %s" % commande)
            return 0
    if args.charge is not None:
        if not tournoi.en_cours(tournoi.lire_etat(dossier)):
            print("Aucun tournoi en cours.")
            return 1
        tournoi.envoyer_commande("paralleles", dossier, args.charge)
        print("Parties simultanees demandees : %d" % args.charge)
        return 0
    if args.suivre:
        return suivre(dossier)
    if args.voir_file:
        entrees = tournoi.file_attente(dossier)
        if not entrees:
            print("La file d'attente est vide.")
        for numero, (_, config) in enumerate(entrees, 1):
            print("  %d. %s · %s" % (numero, ", ".join(config.get("moteurs", [])),
                                    "%s parties par duel" % config["parties"] if config.get("parties")
                                    else "budget %g min" % config.get("budget", 10)))
        return 0

    if args.file:
        config = None            # on prendra le premier de la file, au moment de jouer
    elif args.config:
        with open(args.config, encoding="utf-8") as handle:
            config = json.load(handle)
    else:
        cles = (sorted(disponibles()) if not args.moteurs
                else [c.strip() for c in args.moteurs.split(",") if c.strip()])
        inconnus = [c for c in cles if c not in ENGINES]
        if inconnus:
            parser.error("moteur inconnu : %s" % ", ".join(inconnus))
        absents = [c for c in cles if not ENGINES[c].disponible()]
        if absents:
            parser.error(ENGINES[absents[0]].pourquoi_indisponible())
        if len(cles) < 2:
            parser.error("il faut au moins deux moteurs")
        config = {"moteurs": cles, "budget": args.budget, "parties": args.games,
                  "min": args.min_games, "max": args.max_games,
                  "paralleles": max(1, args.paralleles), "max_moves": args.max_moves,
                  "max_minutes": args.max_minutes, "refaire": args.refaire,
                  "palier": args.palier}

    if args.ajouter:
        if config is None:
            parser.error("--ajouter demande des moteurs")
        tournoi.ajouter_a_la_file(config, dossier)
        print("Ajoute a la file d'attente (%d en attente)." % len(tournoi.file_attente(dossier)))
        return 0

    if args.liste and config is not None:
        vitesses = tournoi.lire_vitesses(dossier)
        duels = tournoi.programme(config["moteurs"], vitesses, config["budget"] * 60,
                                  config["parties"] or config["max"],
                                  config["parties"] or config["min"], config["palier"], dossier)
        total = 0.0
        for d in duels:
            reste = tournoi.a_faire(d, config["refaire"])
            total += reste * d["par_partie"]
            print("  %-20s acquis %4d  cible %4d  a jouer %4s  %s%s" % (
                "%s vs %s" % (d["a"], d["b"]), d["acquis"], d["parties"], reste or "-",
                format_duration(reste * d["par_partie"]) if reste else "complet",
                "" if d["estime"] else "  (moteur jamais calibre : estimation grossiere)"))
        print("\n  %d parties, environ %s a %d partie(s) simultanee(s)" % (
            sum(tournoi.a_faire(d, config["refaire"]) for d in duels),
            format_duration(total / config["paralleles"]), config["paralleles"]))
        return 0

    if tournoi.en_cours(tournoi.lire_etat(dossier)):
        print("Un tournoi tourne deja. « python tools/tournoi.py --suivre » pour le voir.")
        return 1

    if config is None:
        config = tournoi.prendre_dans_la_file(dossier)
        if config is None:
            print("La file d'attente est vide.")
            return 0

    rappel = None if args.silencieux else Affichage(dossier)
    while True:
        etat = tournoi.Tournoi(config, dossier, rappel).executer(verbeux=False)
        if not args.silencieux:
            print("\n%s : %d parties jouees en %s." % (etat["message"], etat["parties_jouees"],
                                                      format_duration(etat["secondes_ecoulees"])))
        # On n'enchaine qu'apres un tournoi termine. Un arret demande arrete
        # tout : la file reste en attente, le processeur se repose.
        if not (args.enchainer or args.file) or etat["statut"] != "termine":
            break
        config = tournoi.prendre_dans_la_file(dossier)
        if config is None:
            break
    return 0 if etat["statut"] in ("termine", "arrete") else 1


if __name__ == "__main__":
    sys.exit(main())
