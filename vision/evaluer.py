"""Mesurer la detection sur une partie dont on connait les coups.

    python -m vision.evaluer --dossier vision/donnees/parties/essai1
    python -m vision.evaluer --dossier mes_photos --pgn ma_partie.pgn --details

Le dossier contient une photo par position, dans l'ordre des noms : la
position de depart, puis une photo apres chaque demi-coup. C'est ce que
produit `python -m vision.suivre --enregistrer`, avec `partie.pgn` et
`calibration.json` a cote. On peut aussi le remplir a la main (photos prises
au telephone) et donner la partie avec --pgn.

Pour chaque coup, la detection est rangee dans une des quatre cases :

    juste et sur         le coup est reconnu tout seul
    juste, demande       on t'aurait demande, et le bon coup etait propose
    faux, demande        on t'aurait demande, sans proposer le bon coup
    FAUX ET SUR          le pire : un mauvais coup joue sans rien demander

Le but : beaucoup de "juste et sur", et jamais de "FAUX ET SUR".
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

import chess
import chess.pgn

from .calibration import CHEMIN_DEFAUT, Calibration
from .changements import scores_cases
from .detection import NB_CANDIDATS_DEMANDE, analyser
from .source import EXTENSIONS_IMAGE, lire_image

CATEGORIES = ["juste et sur", "juste, demande", "faux, demande", "FAUX ET SUR"]


def lire_partie(chemin: str) -> chess.pgn.Game:
    with open(chemin, encoding="utf-8") as f:
        partie = chess.pgn.read_game(f)
    if partie is None:
        raise ValueError("Aucune partie dans %s" % chemin)
    return partie


def evaluer(photos: List[str], partie: chess.pgn.Game, calib: Calibration,
            details: bool = False) -> dict:
    """Rejoue la partie photo par photo ; renvoie le compte de chaque categorie."""
    coups = list(partie.mainline_moves())
    board = partie.board()
    if len(photos) != len(coups) + 1:
        print("Attention : %d photos pour %d coups (il en faut une de plus que de coups)."
              % (len(photos), len(coups)))
    n = min(len(coups), len(photos) - 1)

    premiere = lire_image(photos[0])
    calib = calib.pour_taille(premiere.shape[1], premiere.shape[0])
    avant = calib.redresser(premiere)
    compte = {c: 0 for c in CATEGORIES}
    erreurs = []
    for i in range(n):
        vrai = coups[i]
        apres = calib.redresser(lire_image(photos[i + 1]))
        scores, _ = scores_cases(avant, apres, calib)
        d = analyser(board, scores)
        propose = any(vrai in c.coups for c in d.candidats[:NB_CANDIDATS_DEMANDE])
        if d.sure:
            categorie = "juste et sur" if vrai in d.meilleur.coups else "FAUX ET SUR"
        else:
            categorie = "juste, demande" if propose else "faux, demande"
        compte[categorie] += 1

        san = board.san(vrai)
        numero = "%d%s" % (board.fullmove_number, "." if board.turn == chess.WHITE else "...")
        if categorie != "juste et sur" or details:
            proposes = ", ".join("%s (%.2f)" % (board.san(c.coup()), c.note)
                                 for c in d.candidats[:3])
            ligne = "  %-6s %-8s %-15s %s | candidats : %s" % (
                numero, san, categorie, "" if d.sure else d.raison, proposes)
            if categorie != "juste et sur":
                erreurs.append(ligne)
            if details:
                print(ligne)
        board.push(vrai)
        avant = apres

    if erreurs and not details:
        print("Coups non reconnus tout seuls :")
        for ligne in erreurs:
            print(ligne)
    compte["total"] = n
    return compte


def afficher_bilan(compte: dict) -> None:
    total = compte["total"] or 1
    print()
    print("Bilan sur %d coups :" % compte["total"])
    for c in CATEGORIES:
        print("  %-16s %4d   %5.1f %%" % (c, compte[c], 100.0 * compte[c] / total))
    if compte["FAUX ET SUR"]:
        print("\n  /!\\ %d coup(s) faux joue(s) sans rien demander." % compte["FAUX ET SUR"])


def photos_du_dossier(dossier: str) -> List[str]:
    return [os.path.join(dossier, n) for n in sorted(os.listdir(dossier))
            if n.lower().endswith(EXTENSIONS_IMAGE)]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Mesure le taux de coups bien reconnus.")
    p.add_argument("--dossier", required=True, help="photos, une par position, dans l'ordre")
    p.add_argument("--pgn", help="la partie (defaut : partie.pgn dans le dossier)")
    p.add_argument("--calibration", help="defaut : calibration.json du dossier, sinon la calibration courante")
    p.add_argument("--details", action="store_true", help="affiche chaque coup, pas seulement les ratés")
    args = p.parse_args(argv)

    chemin_pgn = args.pgn or os.path.join(args.dossier, "partie.pgn")
    chemin_calib: Optional[str] = args.calibration
    if not chemin_calib:
        dans_dossier = os.path.join(args.dossier, "calibration.json")
        chemin_calib = dans_dossier if os.path.exists(dans_dossier) else CHEMIN_DEFAUT
    for chemin in (chemin_pgn, chemin_calib):
        if not os.path.exists(chemin):
            print("Fichier introuvable : %s" % chemin)
            return 1
    photos = photos_du_dossier(args.dossier)
    if len(photos) < 2:
        print("Il faut au moins deux photos dans %s" % args.dossier)
        return 1

    print("Partie : %s   calibration : %s   photos : %d" % (chemin_pgn, chemin_calib, len(photos)))
    compte = evaluer(photos, lire_partie(chemin_pgn), Calibration.charger(chemin_calib), args.details)
    afficher_bilan(compte)
    return 0


if __name__ == "__main__":
    sys.exit(main())
