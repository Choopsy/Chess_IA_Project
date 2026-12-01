"""Le bilan du bot Lichess, a partir de ses parties enregistrees.

    python tools/bilan_lichess.py
    python tools/bilan_lichess.py --dossier logs/lichess --nom Cheun

lichess-bot enregistre chaque partie dans logs/lichess/ (une partie par
fichier PGN, avec les pendules et la variante principale de notre moteur a
chaque coup). On en tire :

- le score, et le classement au fil des parties ;
- le score selon le classement des adversaires ;
- l'usage du temps : secondes par coup, pendule restante en fin de partie ;
- la **prediction** : a chaque coup, notre variante principale annonce la
  reponse attendue de l'adversaire. A-t-il joue ce coup-la ? C'est le pari que
  fait la reflexion sur le temps adverse, et son taux de reussite dit combien
  elle peut rapporter.

Si la reflexion sur le temps adverse est active, le moteur tient aussi son
propre compte, partie par partie, dans logs/lichess/predictions.csv.
"""

import argparse
import csv
import glob
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess.pgn

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lire(chemin, nom):
    with open(chemin, encoding="utf-8") as fichier:
        partie = chess.pgn.read_game(fichier)
    if partie is None:
        return None
    h = partie.headers
    if nom not in (h.get("White"), h.get("Black")) or h.get("Result", "*") == "*":
        return None
    nous = chess.WHITE if h["White"] == nom else chess.BLACK
    cote, adverse = ("White", "Black") if nous == chess.WHITE else ("Black", "White")
    try:
        increment = int(h.get("TimeControl", "0+0").split("+")[1])
    except (IndexError, ValueError):
        increment = 0
    pendules, temps, predits, reussis = [], [], 0, 0
    noeud = partie
    while noeud.variations:
        principal = noeud.variation(0)
        if noeud.board().turn == nous:
            # la variante secondaire porte notre ligne : notre coup, puis la
            # reponse attendue
            if len(noeud.variations) > 1 and noeud.variations[1].move == principal.move:
                suite = list(noeud.variations[1].mainline_moves())
                if suite and principal.variations:
                    predits += 1
                    reussis += principal.variation(0).move == suite[0]
            if principal.clock() is not None:
                if pendules:
                    temps.append(pendules[-1] + increment - principal.clock())
                pendules.append(principal.clock())
        noeud = principal
    resultat = h["Result"]
    score = 0.5 if resultat == "1/2-1/2" else float((resultat == "1-0") == (nous == chess.WHITE))
    return {
        "date": h.get("UTCDate", "") + " " + h.get("UTCTime", ""),
        "adversaire": h.get(adverse, "?"), "elo_adverse": int(h.get(adverse + "Elo", 0) or 0),
        "elo": int(h.get(cote + "Elo", 0) or 0), "score": score,
        "fin": h.get("Termination", ""), "cadence": h.get("TimeControl", ""),
        "temps": temps, "reste": pendules[-1] if pendules else None,
        "predits": predits, "reussis": reussis,
    }


def performance(parties):
    s = sum(p["score"] for p in parties)
    taux = (s + 0.5) / (len(parties) + 1)
    return statistics.mean(p["elo_adverse"] for p in parties) + 400 * math.log10(taux / (1 - taux))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Bilan des parties du bot Lichess.")
    parser.add_argument("--dossier", default=os.path.join(RACINE, "logs", "lichess"))
    parser.add_argument("--nom", default="Cheun", help="le nom du compte du bot")
    args = parser.parse_args(argv)

    parties = [p for p in (lire(f, args.nom) for f in glob.glob(os.path.join(args.dossier, "*.pgn"))) if p]
    if not parties:
        print("Aucune partie enregistree dans %s." % args.dossier)
        return 0
    parties.sort(key=lambda p: p["date"])
    v = sum(p["score"] == 1 for p in parties)
    n = sum(p["score"] == 0.5 for p in parties)
    d = len(parties) - v - n

    print("Bilan Lichess de %s : %d parties, du %s au %s\n" % (
        args.nom, len(parties), parties[0]["date"][:10], parties[-1]["date"][:10]))
    print("  %d victoires, %d nulles, %d defaites   score %.0f %%   performance ~ %.0f" % (
        v, n, d, 100 * sum(p["score"] for p in parties) / len(parties), performance(parties)))
    print("  classement : %d au depart, %d avant la derniere partie" % (parties[0]["elo"], parties[-1]["elo"]))
    au_temps = sum(1 for p in parties if p["fin"] == "Time forfeit" and p["score"] == 0)
    print("  pertes au temps : %d\n" % au_temps)

    print("  %-22s %8s %8s" % ("adversaires classes", "parties", "score"))
    for bas, haut in ((0, 1400), (1400, 1600), (1600, 1800), (1800, 2000), (2000, 2200), (2200, 9999)):
        lot = [p for p in parties if bas <= p["elo_adverse"] < haut]
        if lot:
            libelle = "%d et plus" % bas if haut == 9999 else ("moins de %d" % haut if bas == 0
                                                               else "%d - %d" % (bas, haut - 1))
            print("  %-22s %8d %7.0f %%" % (libelle, len(lot), 100 * sum(p["score"] for p in lot) / len(lot)))

    temps = [t for p in parties for t in p["temps"]]
    restes = [p["reste"] for p in parties if p["reste"] is not None]
    if temps:
        print("\n  temps par coup : %.1f s en moyenne ; pendule restante en fin de partie : %.0f s (mediane)" % (
            statistics.mean(temps), statistics.median(restes)))

    predits = sum(p["predits"] for p in parties)
    reussis = sum(p["reussis"] for p in parties)
    if predits:
        print("\n  prediction du coup adverse : %d sur %d (%.0f %%)" % (reussis, predits, 100 * reussis / predits))
        derniers = parties[-10:]
        p10 = sum(p["predits"] for p in derniers)
        if p10:
            print("  sur les 10 dernieres parties : %.0f %%" % (100 * sum(p["reussis"] for p in derniers) / p10))

    fichier = os.path.join(args.dossier, "predictions.csv")
    if os.path.exists(fichier):
        with open(fichier, encoding="utf-8") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        if lignes:
            pp = sum(int(l["predits"]) for l in lignes)
            rr = sum(int(l["reussis"]) for l in lignes)
            print("  compte du moteur (reflexion sur le temps adverse) : %d sur %d (%.0f %%), %d parties" % (
                rr, pp, 100 * rr / pp if pp else 0, len(lignes)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
