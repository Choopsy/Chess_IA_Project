"""Rend des images de l'interface graphique sans ouvrir de fenetre.

    python tools/screenshots.py [dossier_de_sortie]

Sert a verifier le rendu apres une modification, et a fabriquer des captures
propres pour la video.
"""

import os
import sys
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess
import pygame

from engine import GreedyEngine, MinimaxDepth3, PositionalDepth3, RandomEngine
from ui import theme
from ui.app import ChessApp

OUT = sys.argv[1] if len(sys.argv) > 1 else "shots"
OUVERTURE = ["e4", "d5", "exd5", "Qxd5", "Nc3", "Qa5", "d4", "Nf6", "Bd2", "c6", "Nf3", "Bg4"]

#: Une dame blanche en prise gratuite sur d4 : le glouton, aux noirs, la prend.
#: Les moteurs jouent toujours les noirs dans les captures : c'est la
#: configuration par defaut du projet, et l'interface oriente le plateau du
#: cote de l'humain. Une capture montee a l'envers se verrait tout de suite.
DAME_EN_PRISE = "rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1"
#: La dame noire peut gagner un pion... defendu. Le glouton ne voit pas la reprise.
PION_EMPOISONNE = "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"
#: Etape 6 : dame contre roi nu. C'est la position ou le materiel seul ne dit
#: rien et ou la table du roi, en finale, dit tout.
DAME_CONTRE_ROI = "8/8/8/4k3/8/8/6Q1/4K3 w - - 0 1"


def app_for(players, **kwargs):
    kwargs.setdefault("log", False)
    kwargs.setdefault("min_think", 0.0)
    kwargs.setdefault("size", theme.DEFAULT_SIZE)
    return ChessApp(players, **kwargs)


def pump(app, frames=120):
    for _ in range(frames):
        app.tick_engine()
        time.sleep(0.001)


def save(app, name):
    app.draw()
    pygame.image.save(app.screen, os.path.join(OUT, name))
    print("->", name)


def main():
    os.makedirs(OUT, exist_ok=True)

    app = app_for({chess.WHITE: None, chess.BLACK: RandomEngine(seed=3)})
    save(app, "01_depart.png")

    for san in OUVERTURE:
        app.play(app.board.parse_san(san))
    app.select(chess.F3)
    app.mouse = (500, 700)
    save(app, "02_selection.png")

    app.menu = chess.BLACK
    app.mouse = app._menu_rects(chess.BLACK)[1][2][0].center
    save(app, "06_choix_du_moteur.png")

    app.menu = None
    app.goto(6)
    app.mouse = (0, 0)
    save(app, "07_revue.png")

    # Le panneau de reflexion avec de vraies donnees : le glouton voit la dame.
    prise = app_for({chess.WHITE: None, chess.BLACK: GreedyEngine(seed=1)},
                    start_fen=DAME_EN_PRISE)
    pump(prise)
    save(prise, "03_panneau.png")

    # Sa limite, en une image : il gagne un pion et perd sa dame au coup suivant.
    piege = app_for({chess.WHITE: None, chess.BLACK: GreedyEngine(seed=1)},
                    start_fen=PION_EMPOISONNE)
    pump(piege)
    save(piege, "08_limite_du_glouton.png")

    # Etape 4 : le panneau pendant la recherche, puis la variante complete.
    cherche = app_for({chess.WHITE: None, chess.BLACK: MinimaxDepth3(seed=1)},
                      start_fen=PION_EMPOISONNE)
    cherche.tick_engine()      # demarre la recherche dans le thread
    time.sleep(0.35)           # on photographie pendant qu'il cherche
    save(cherche, "21_reflexion_minimax.png")
    pump(cherche, 300)         # on le laisse finir
    save(cherche, "22_variante_minimax.png")

    # La page des parties, alimentee par le vrai dossier logs/.
    biblio = app_for({chess.WHITE: None, chess.BLACK: RandomEngine(seed=1)})
    biblio.show_library()
    biblio.mouse = (0, 0)
    save(biblio, "23_parties.png")

    # La meme fenetre, agrandie : tout se recalcule.
    grande = app_for({chess.WHITE: None, chess.BLACK: RandomEngine(seed=3)})
    for san in OUVERTURE:
        grande.play(grande.board.parse_san(san))
    grande._resize((1600, 1000))
    grande.mouse = (0, 0)
    save(grande, "24_grande_fenetre.png")

    mate = app_for({chess.WHITE: None, chess.BLACK: None})
    for san in ["f3", "e5", "g4", "Qh4#"]:
        mate.play(mate.board.parse_san(san))
    mate.dismiss_result()  # sans le panneau de fin, pour voir la position
    save(mate, "04_mat.png")

    # Le panneau de fin, sur une vraie partie pour avoir de vraies statistiques.
    fin = app_for({chess.WHITE: GreedyEngine(seed=11), chess.BLACK: RandomEngine(seed=11)})
    pump(fin, 2500)
    print("   partie terminee :", fin.game_over, "|", len(fin.moves), "demi-coups")
    save(fin, "09_fin_de_partie.png")

    # Etape 6 : le mode evaluation. Deux images, parce que la lecon tient dans
    # la difference entre les deux : la meme table du roi, en ouverture puis en
    # finale, ne veut pas dire la meme chose.
    evalu = app_for({chess.WHITE: None, chess.BLACK: PositionalDepth3(seed=1)})
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4"]:
        evalu.play(evalu.board.parse_san(san))
    evalu.eval_mode = True
    evalu.eval_pick = chess.F3
    evalu.mouse = (0, 0)
    save(evalu, "31_mode_evaluation.png")

    finale = app_for({chess.WHITE: None, chess.BLACK: None}, start_fen=DAME_CONTRE_ROI)
    finale.eval_mode = True
    finale.eval_pick = chess.E1
    finale.mouse = (0, 0)
    save(finale, "32_evaluation_finale.png")

    # La page des statistiques, sur les vrais tournois de logs/. Trois images :
    # le classement, la matrice qui montre ou les mesures manquent, et la carte
    # cout/force qui resume la serie.
    stats = app_for({chess.WHITE: None, chess.BLACK: None})
    stats.show_stats()
    stats.mouse = (0, 0)
    for vue, nom in [("classement", "34_statistiques.png"), ("duels", "35_duels.png"),
                     ("carte", "36_cout_force.png")]:
        stats.stats.vue = vue
        save(stats, nom)

    # La page Tournoi. Le suivi et le bilan sont rendus a partir d'etats
    # fabriques : generer les captures ne doit jamais lancer de tournoi ni
    # ecrire dans logs/.
    page_app = app_for({chess.WHITE: None, chess.BLACK: None})
    page_app.show_tournoi()
    page = page_app.tournoi
    page.selection = {"ab3", "ab4", "pos3", "sf1400", "sf1700", "sf2000"}
    page.config.update({"parties": None, "budget": 10,
                        "paralleles": max(1, min(3, (os.cpu_count() or 2) - 1))})
    page.bilan_vu = True
    page.etat, page._lu = None, time.time() + 3600
    page_app.mouse = (0, 0)
    save(page_app, "37_tournoi_preparer.png")

    def duel(a, b, vic, nul, dei, cible, en_cours=0):
        from engine import ENGINES as R
        jouees = vic + nul + dei
        return {"a": a, "b": b, "nom_a": R[a].name, "nom_b": R[b].name, "a_jouer": cible,
                "jouees": jouees, "victoires_a": vic, "nulles": nul, "victoires_b": dei,
                "en_cours": en_cours, "par_partie": 10.0, "secondes": 10.0 * jouees,
                "acquis": 0, "parties": cible, "palier": 2, "estime": True}

    milieu = "r1bq1rk1/pp2bppp/2n1pn2/3p4/2PP4/2N2N2/PP2BPPP/R2QKB1R w KQ - 2 9"
    vivant = {
        "statut": "en cours", "pid": os.getpid(), "mis_a_jour": time.time(), "debut": time.time() - 2650,
        "secondes_ecoulees": 2650, "restant_estime": 1580, "parties_total": 379, "parties_jouees": 214,
        "message": "",
        "config": {"paralleles": 3, "moteurs": ["ab3", "ab4", "pos3", "sf1400", "sf1700", "sf2000"]},
        "duels": [duel("ab3", "sf1400", 6, 2, 31, 53, 2), duel("pos3", "sf1700", 2, 1, 14, 26, 1),
                  duel("ab4", "sf1400", 3, 1, 16, 20), duel("pos3", "sf2000", 2, 3, 23, 28),
                  duel("pos3", "sf1400", 6, 2, 23, 31), duel("ab3", "sf2000", 0, 0, 45, 45),
                  duel("sf1400", "sf2000", 2, 1, 32, 35), duel("ab3", "sf1700", 0, 0, 0, 40),
                  duel("ab4", "sf1700", 0, 0, 0, 20)],
        "parties_en_cours": [
            {"id": 1, "a": "ab3", "b": "sf1400", "blancs": "ab3", "noirs": "sf1400", "fen": milieu,
             "dernier_coup": "c1g5", "demi_coups": 16},
            {"id": 2, "a": "ab3", "b": "sf1400", "blancs": "sf1400", "noirs": "ab3",
             "fen": chess.STARTING_FEN, "dernier_coup": None, "demi_coups": 0},
            {"id": 3, "a": "pos3", "b": "sf1700", "blancs": "pos3", "noirs": "sf1700",
             "fen": chess.STARTING_FEN, "dernier_coup": None, "demi_coups": 0}],
    }
    # le dernier coup doit etre coherent avec la position affichee
    vivant["parties_en_cours"][0]["fen"] = \
        "r1bq1rk1/pp2bppp/2n1pn2/3p2B1/2PP4/2N2N2/PP2BPPP/R2QK2R b KQ - 3 9"
    page.etat = vivant
    save(page_app, "38_tournoi_suivre.png")

    fini = dict(vivant, statut="termine", parties_jouees=379, restant_estime=0.0,
                parties_en_cours=[], secondes_ecoulees=4210, message="Tournoi terminé")
    fini["duels"] = [dict(d, jouees=d["a_jouer"], en_cours=0,
                          victoires_b=d["a_jouer"] - d["victoires_a"] - d["nulles"])
                     for d in vivant["duels"]]
    page.etat = fini
    page.bilan_vu = False
    save(page_app, "39_tournoi_bilan.png")

    promo = app_for({chess.WHITE: None, chess.BLACK: RandomEngine()},
                    start_fen="4k3/1P6/8/8/8/8/6p1/4K3 w - - 0 1")
    promo.select(chess.B7)
    promo.try_move(chess.B8)
    save(promo, "05_promotion.png")


if __name__ == "__main__":
    main()
