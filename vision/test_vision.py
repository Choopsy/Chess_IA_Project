"""Verifications de la partie vision, sans webcam et sans fenetre.

    python -m vision.test_vision

Les photos sont fabriquees par `fausse_photo` : on connait leurs vrais coins
et le vrai sens du plateau, donc on peut verifier que la calibration les
retrouve. Termine par « Tout est vert. » si tout passe.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import chess
import cv2
import numpy as np

from . import calibration as cal
from . import detection as det
from .changements import scores_cases
from .evaluer import evaluer, lire_partie, photos_du_dossier
from .calibrer import main as calibrer_main
from .calibration import COINS, COTES, Calibration, ordonner_coins, orientation_pour
from .dessin import dessiner_grille_image, dessiner_grille_vue
from .fausse_photo import coins_en_texte, fabriquer
from .orientation import detecter_orientation
from .source import ecrire_image, lire_image, ouvrir_source

ECHECS = []


def check(condition, message):
    if condition:
        print("  ok   " + message)
    else:
        print("  ECHEC " + message)
        ECHECS.append(message)


def toutes_orientations():
    for cote in COTES:
        for en_miroir in (False, True):
            yield cote, en_miroir, orientation_pour(cote, en_miroir)


def test_geometrie():
    print("Geometrie du plateau")
    coins = [(10, 10), (810, 10), (810, 810), (10, 810)]
    melanges = [coins[2], coins[0], coins[3], coins[1]]
    check(ordonner_coins(melanges) == [tuple(map(float, c)) for c in coins],
          "4 coins cliques dans le desordre : remis dans l'ordre HG, HD, BD, BG")

    c = Calibration(coins, (1000, 900))
    check(c.cellule(chess.A1) == (0, 7) and c.cellule(chess.H8) == (7, 0),
          "vue classique : a1 en bas a gauche, h8 en haut a droite")
    check(c.cellule(chess.E4) == (4, 4), "vue classique : e4 en colonne 4, ligne 4")

    toutes = set()
    for cote, en_miroir, (a1, h1) in toutes_orientations():
        cellules = {cal.cellule_de(sq, a1, h1) for sq in chess.SQUARES}
        toutes.add(tuple(cal.cellule_de(sq, a1, h1) for sq in chess.SQUARES))
        if len(cellules) != 64 or cal.cote_blancs(a1, h1) != cote:
            check(False, "orientation %s%s" % (cote, " miroir" if en_miroir else ""))
            return
    check(len(toutes) == 8, "4 cotes x miroir : 8 orientations differentes, 64 cases chacune")

    a1, h1 = "bas-gauche", "bas-droite"
    for _ in range(4):
        a1, h1 = cal.tourner(a1, h1)
    check((a1, h1) == ("bas-gauche", "bas-droite"), "4 quarts de tour : retour au depart")

    c.orienter("haut-droite", "bas-droite")
    check(all(c.case_en(*c.cellule(sq)) == sq for sq in chess.SQUARES),
          "case_en est bien l'inverse de cellule")

    # Un point de l'image va dans la vue de dessus, et revient.
    points = [(100.0, 200.0), (500.0, 500.0)]
    retour = c.vers_image(c.vers_vue(points))
    check(np.allclose(retour, points, atol=1e-3), "image -> vue -> image : on retombe sur ses pieds")

    try:
        Calibration(coins, (1000, 900), a1="bas-gauche", h1="haut-droite")
        check(False, "a1 et h1 en diagonale : refuse")
    except ValueError:
        check(True, "a1 et h1 en diagonale : refuse")


def test_json(dossier):
    print("Fichier JSON")
    c = Calibration([(412, 88), (905, 95), (1010, 640), (300, 632)], (1280, 720),
                    a1="haut-droite", h1="haut-gauche", source="webcam:0",
                    methode_orientation="auto", confiance_orientation=0.91)
    chemin = os.path.join(dossier, "sous-dossier", "calibration.json")
    c.sauver(chemin)
    relue = Calibration.charger(chemin)
    check(relue.coins_image == c.coins_image and (relue.a1, relue.h1) == (c.a1, c.h1)
          and relue.taille_image == c.taille_image and relue.confiance_orientation == 0.91,
          "sauver puis charger : la meme calibration (dossier cree au passage)")
    check(np.allclose(relue.homographie, c.homographie), "la meme homographie")
    d = c.vers_dict()
    check(d["orientation"]["blancs"] == "haut", "le JSON dit en clair ou sont les Blancs")

    petite = c.pour_taille(640, 360)
    check(np.allclose(petite.coins_image[0], (206, 44)), "changement de resolution : les coins suivent")


def test_photos():
    print("Fausses photos : redressement et sens du plateau")
    alea = np.random.default_rng(42)
    bons, total, pire_correlation, pire_confiance, pire_decalage = 0, 0, 1.0, 1.0, 0.0
    for cote, en_miroir, (a1, h1) in toutes_orientations():
        for graine in range(3):
            photo, coins, vue_parfaite = fabriquer(a1=a1, h1=h1, graine=graine)
            taille = (photo.shape[1], photo.shape[0])
            # Avec les vrais coins, la vue redressee doit etre le plateau vu de dessus.
            vue_exacte = Calibration(coins, taille).redresser(photo)
            correlation = np.corrcoef(vue_exacte.mean(axis=2).ravel(),
                                      vue_parfaite.mean(axis=2).ravel())[0, 1]
            pire_correlation = min(pire_correlation, correlation)
            # Un clic n'est jamais parfait : 3 pixels d'erreur par coin.
            cliques = [(x + alea.uniform(-3, 3), y + alea.uniform(-3, 3)) for x, y in coins]
            alea.shuffle(cliques)
            calib = Calibration(cliques, taille)
            # Ou tombent les vrais coins dans la vue faite avec les clics ?
            n = calib.taille_vue
            ecart = np.linalg.norm(calib.vers_vue(coins) - [(0, 0), (n, 0), (n, n), (0, n)], axis=1)
            pire_decalage = max(pire_decalage, float(ecart.max()) / calib.taille_case)
            o = detecter_orientation(calib.redresser(photo))
            pire_confiance = min(pire_confiance, o.confiance)
            bons += (o.a1, o.h1) == (a1, h1) and o.sure
            total += 1
    check(pire_correlation > 0.9,
          "vrais coins : la vue redressee est le plateau vu de dessus (correlation >= %.3f)"
          % pire_correlation)
    check(pire_decalage < 0.15,
          "clics a 3 pixels pres : la grille se decale d'au plus %.0f %% d'une case"
          % (100 * pire_decalage))
    check(bons == total, "sens retrouve : %d/%d (4 cotes, miroir ou non, 3 eclairages)" % (bons, total))
    check(pire_confiance >= 0.6, "confiance la plus basse : %.2f" % pire_confiance)

    photo, coins, _ = fabriquer(board=chess.Board(None), graine=1)
    o = detecter_orientation(Calibration(coins, (1280, 720)).redresser(photo))
    check(not o.sure, "plateau vide : on ne devine pas (confiance %.2f)" % o.confiance)

    milieu = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    photo, coins, _ = fabriquer(board=milieu, graine=1)
    o = detecter_orientation(Calibration(coins, (1280, 720)).redresser(photo))
    check(o.a1 == "bas-gauche", "apres quelques coups, le sens est encore retrouve")

    # Les dessins ne plantent pas, et gardent la taille de l'image.
    c = Calibration(coins, (1280, 720))
    check(dessiner_grille_image(photo, c).shape == photo.shape
          and dessiner_grille_vue(c.redresser(photo), c).shape == (800, 800, 3),
          "grille dessinee sur la photo et sur la vue de dessus")


def test_sources(dossier):
    print("Sources d'images")
    photo, _, _ = fabriquer(graine=3)
    chemin = os.path.join(dossier, "photos", "été.png")          # un accent dans le nom
    ecrire_image(chemin, photo)
    check(np.array_equal(lire_image(chemin), photo), "photo ecrite puis relue, accents compris")
    with ouvrir_source(chemin) as s:
        check(s.lire() is not None and s.lire() is not None, "une photo se relit autant qu'on veut")
    ecrire_image(os.path.join(dossier, "photos", "z.png"), photo)
    with ouvrir_source(os.path.join(dossier, "photos")) as s:
        lues = [s.lire(), s.lire(), s.lire()]
    check(lues[0] is not None and lues[1] is not None and lues[2] is None,
          "un dossier : ses images dans l'ordre, puis None")
    try:
        ouvrir_source(os.path.join(dossier, "absent.jpg"))
        check(False, "source absente : message clair")
    except ValueError:
        check(True, "source absente : message clair")


def test_script(dossier):
    print("Le script de calibration, sans fenetre")
    a1, h1 = orientation_pour("gauche", True)
    photo, coins, _ = fabriquer(a1=a1, h1=h1, graine=5)
    chemin_photo = os.path.join(dossier, "plateau.jpg")
    ecrire_image(chemin_photo, photo)
    chemin_json = os.path.join(dossier, "calib.json")
    apercu = os.path.join(dossier, "apercu.png")
    code = calibrer_main(["--source", chemin_photo, "--coins", coins_en_texte(coins),
                          "--sans-fenetre", "--calibration", chemin_json, "--apercu", apercu])
    relue = Calibration.charger(chemin_json)
    check(code == 0 and (relue.a1, relue.h1) == (a1, h1) and relue.methode_orientation == "auto",
          "calibrer --sans-fenetre : sens detecte et sauve")
    check(os.path.exists(apercu), "apercu ecrit")

    vide, coins_vide, _ = fabriquer(board=chess.Board(None), graine=5)
    ecrire_image(chemin_photo, vide)
    code = calibrer_main(["--source", chemin_photo, "--coins", coins_en_texte(coins_vide),
                          "--sans-fenetre", "--calibration", os.path.join(dossier, "x.json")])
    check(code == 3 and not os.path.exists(os.path.join(dossier, "x.json")),
          "sens incertain : rien n'est sauve, on demande --blancs")
    code = calibrer_main(["--source", chemin_photo, "--coins", coins_en_texte(coins_vide),
                          "--sans-fenetre", "--blancs", "haut",
                          "--calibration", os.path.join(dossier, "x.json")])
    check(code == 0 and Calibration.charger(os.path.join(dossier, "x.json")).cote_blancs == "haut",
          "--blancs haut : le sens impose est sauve")


# ---------------------------------------------------------------------------
# Etape 2 : la detection du coup

#: Une partie qui passe par tous les cas particuliers : captures, prise en
#: passant, petit roque des deux cotes.
PARTIE = "e2e4 d7d5 e4d5 c7c5 d5c6 b8c6 g1f3 e7e5 f1b5 f8d6 e1g1 g8e7 d2d4 e8g8".split()
#: Promotion (avec echec), capture de la dame promue, grand roque.
PROMOTION_FEN = "r3k3/1P6/8/8/8/8/8/R3K2R w KQq - 0 1"
PROMOTION = "b7b8q a8b8 e1c1 e8e7".split()


def _filmer(board: chess.Board, ucis, graine: int):
    """Les photos d'une partie : la meme camera, un bruit different a chaque photo."""
    photos = []
    photo, coins, _ = fabriquer(board=board, graine=graine, bruit=0)
    photos.append(photo)
    b = board.copy()
    for i, u in enumerate(ucis):
        b.push_uci(u)
        photos.append(fabriquer(board=b, graine=graine, bruit=i + 1)[0])
    return photos, Calibration(coins, (photos[0].shape[1], photos[0].shape[0]))


def test_cases_touchees():
    print("Les cases que touche chaque coup")
    b = chess.Board("r3k2r/8/8/3pP3/8/8/8/R3K2R w KQkq d6 0 1")
    nom = lambda cases: sorted(chess.square_name(sq) for sq in cases)
    check(nom(det.cases_touchees(b, chess.Move.from_uci("e1g1"))) == ["e1", "f1", "g1", "h1"],
          "petit roque : 4 cases (e1, f1, g1, h1)")
    check(nom(det.cases_touchees(b, chess.Move.from_uci("e1c1"))) == ["a1", "c1", "d1", "e1"],
          "grand roque : 4 cases (a1, c1, d1, e1)")
    check(nom(det.cases_touchees(b, chess.Move.from_uci("e5d6"))) == ["d5", "d6", "e5"],
          "prise en passant : 3 cases, dont celle du pion pris")
    b = chess.Board(PROMOTION_FEN)
    # Le pion b7 peut aller en b8, ou prendre la tour a8 : deux groupes de 4.
    promotions = [c for c in det.regrouper(b) if c.promotion]
    groupes = [c for c in promotions if c.coups[0].to_square == chess.B8]
    check(len(promotions) == 2 and len(groupes) == 1 and len(groupes[0].coups) == 4
          and groupes[0].coup() == chess.Move.from_uci("b7b8q")
          and groupes[0].coup(chess.KNIGHT) == chess.Move.from_uci("b7b8n"),
          "les 4 promotions forment un seul candidat, dame par defaut")


def test_detection():
    print("Detection du coup sur de fausses photos")
    resultats = []
    for fen, ucis, graine in ((None, PARTIE, 3), (PROMOTION_FEN, PROMOTION, 4)):
        board = chess.Board(fen) if fen else chess.Board()
        photos, calib = _filmer(board, ucis, graine)
        vues = [calib.redresser(p) for p in photos]
        for i, u in enumerate(ucis):
            scores, _ = scores_cases(vues[i], vues[i + 1], calib)
            d = det.analyser(board, scores)
            resultats.append((board.san(chess.Move.from_uci(u)), d.sure and d.coup == chess.Move.from_uci(u)))
            board.push_uci(u)
    rates = [san for san, ok in resultats if not ok]
    check(not rates, "%d coups sur %d reconnus tout seuls (roques, en passant, promotion compris)%s"
          % (len(resultats) - len(rates), len(resultats), " ; rates : " + ", ".join(rates) if rates else ""))

    board = chess.Board()
    photos, calib = _filmer(board, [], 7)
    autre = calib.redresser(fabriquer(board=board, graine=7, bruit=99)[0])
    d = det.analyser(board, scores_cases(calib.redresser(photos[0]), autre, calib)[0])
    check(d.rien and d.coup is None, "deux photos de la meme position : rien n'a change")

    # Une main au-dessus du plateau : un gros rectangle couleur peau.
    vue = calib.redresser(photos[0])
    main = vue.copy()
    cv2.rectangle(main, (150, 250), (600, 650), (140, 170, 220), -1)
    d = det.analyser(board, scores_cases(vue, main, calib)[0])
    check(not d.sure and d.coup is None, "une main dans l'image : on ne joue rien (%s)" % d.raison)

    # Un coup illegal (le pion e2 recule... en e1, occupe) : rien ne l'explique.
    b2 = chess.Board()
    b2.remove_piece_at(chess.E2)
    b2.set_piece_at(chess.E3, chess.Piece(chess.PAWN, chess.WHITE))
    b2.remove_piece_at(chess.D7)
    apres = calib.redresser(fabriquer(board=b2, graine=7, bruit=5)[0])
    d = det.analyser(board, scores_cases(vue, apres, calib)[0])
    check(not d.sure, "deux pieces bougees d'un coup (e3 et ...d7 disparu) : on demande (%s)" % d.raison)

    # Le pion e4, puis la camera glisse de 6 pixels : le recalage rattrape.
    b3 = chess.Board()
    b3.push_uci("e2e4")
    apres = calib.redresser(fabriquer(board=b3, graine=7, bruit=6)[0])
    glisse = cv2.warpAffine(apres, np.float32([[1, 0, 6], [0, 1, -4]]), (800, 800),
                            borderMode=cv2.BORDER_REPLICATE)
    sans = det.analyser(board, scores_cases(vue, glisse, calib, recalage=False)[0])
    avec = det.analyser(board, scores_cases(vue, glisse, calib)[0])
    check(avec.sure and avec.coup == chess.Move.from_uci("e2e4"),
          "camera decalee de 6 pixels : e4 reconnu grace au recalage (sans : %s)"
          % ("reconnu" if sans.sure else "incertain"))


def test_evaluer(dossier):
    print("Le mode hors ligne : un dossier de photos et la partie en PGN")
    import chess.pgn
    board = chess.Board()
    photos, calib = _filmer(board, PARTIE, 11)
    cible = os.path.join(dossier, "partie_test")
    for i, photo in enumerate(photos):
        ecrire_image(os.path.join(cible, "%03d.jpg" % i), photo)
    calib.sauver(os.path.join(cible, "calibration.json"))
    partie = chess.pgn.Game()
    noeud = partie
    for u in PARTIE:
        noeud = noeud.add_variation(chess.Move.from_uci(u))
    with open(os.path.join(cible, "partie.pgn"), "w", encoding="utf-8") as f:
        f.write(str(partie))
    compte = evaluer(photos_du_dossier(cible), lire_partie(os.path.join(cible, "partie.pgn")), calib)
    check(compte["juste et sur"] == len(PARTIE) and compte["FAUX ET SUR"] == 0,
          "evaluer : %d/%d juste et sur, aucun faux (photos en JPEG)" % (compte["juste et sur"], len(PARTIE)))


# ---------------------------------------------------------------------------
# La verification de la position, et sa correction a la main

def test_verification():
    from .verification import Edition, verifier
    print("Verification de la position (vide, blanche, noire)")
    photo, coins, _ = fabriquer(graine=2, bruit=0)
    calib = Calibration(coins, (photo.shape[1], photo.shape[0]))
    anomalies, modele = verifier(calib.redresser(photo), calib, chess.Board())
    check(not anomalies, "position de depart juste : aucune alerte")

    # Le plateau mal range : un pion blanc trop loin, un pion noir aussi, un cavalier oublie.
    mal = chess.Board()
    mal.remove_piece_at(chess.C2)
    mal.set_piece_at(chess.C4, chess.Piece(chess.PAWN, chess.WHITE))
    mal.remove_piece_at(chess.F7)
    mal.set_piece_at(chess.F6, chess.Piece(chess.PAWN, chess.BLACK))
    mal.remove_piece_at(chess.B8)
    vue = calib.redresser(fabriquer(board=mal, graine=2, bruit=1)[0])
    trouvees = {chess.square_name(a.case) for a in verifier(vue, calib, chess.Board())[0]}
    check(trouvees == {"c2", "c4", "f7", "f6", "b8"},
          "plateau mal range : les 5 cases fausses trouvees (%s)" % ", ".join(sorted(trouvees)))

    # En cours de partie, avec le modele du depart : un coup mal compris se voit.
    photos, calib = _filmer(chess.Board(), PARTIE, 11)
    _, modele = verifier(calib.redresser(photos[0]), calib, chess.Board())
    b = chess.Board()
    alertes = []
    for i, u in enumerate(PARTIE):
        b.push_uci(u)
        alertes += verifier(calib.redresser(photos[i + 1]), calib, b, modele)[0]
    check(not alertes, "une partie entiere : aucune fausse alerte apres les %d coups" % len(PARTIE))
    croit = chess.Board()
    croit.push_uci("e2e3")      # la camera a vu e2-e4
    trouvees = {chess.square_name(a.case) for a in verifier(calib.redresser(photos[1]), calib, croit, modele)[0]}
    check(trouvees == {"e3", "e4"}, "coup mal compris (e3 au lieu de e4) : e3 et e4 signalees")

    print("Correction de la position a la main")
    e = Edition(chess.Board())
    e.cliquer(chess.D1)
    e.cliquer(chess.E1)
    check(e.board.piece_at(chess.E1) == chess.Piece(chess.QUEEN, chess.WHITE)
          and e.board.piece_at(chess.D1) == chess.Piece(chess.KING, chess.WHITE)
          and not e.board.has_castling_rights(chess.WHITE) and e.board.has_castling_rights(chess.BLACK),
          "deux clics : roi et dame echanges, les Blancs perdent le roque")
    e.cliquer(chess.E2)
    e.cliquer(chess.E4)
    check(e.board.piece_at(chess.E2) is None and e.board.piece_at(chess.E4).piece_type == chess.PAWN,
          "clic sur une piece puis sur une case vide : la piece y va")
    e.cliquer(chess.A3)
    e.poser("c")
    blanc = e.board.piece_at(chess.A3)
    e.poser("C")
    check(blanc == chess.Piece(chess.KNIGHT, chess.WHITE)
          and e.board.piece_at(chess.A3) == chess.Piece(chess.KNIGHT, chess.BLACK),
          "lettre C : cavalier blanc, une 2e fois : noir")
    e.vider(chess.A3)
    e.vider(chess.E8)
    ok, message = e.valider()
    check(not ok and "roi noir" in message, "position sans roi noir refusee (%s)" % message)
    e.cliquer(chess.D8)
    e.poser("r")
    e.poser("r")
    e.changer_trait()
    ok, _ = e.valider()
    check(ok and e.board.turn == chess.BLACK, "roi noir remis, trait aux Noirs : position acceptee")


class _FausseFenetre:
    """Remplace les fenetres d'OpenCV : des touches et des clics joues d'avance."""

    def __init__(self, actions):
        self.actions = list(actions)
        self.rappel = None
        self.calib = None

    def __enter__(self):
        self.anciens = (cv2.imshow, cv2.waitKey, cv2.setMouseCallback, cv2.destroyAllWindows,
                        cv2.getWindowProperty)
        cv2.imshow = lambda *a: None
        cv2.getWindowProperty = lambda *a: 1.0
        cv2.destroyAllWindows = lambda *a: None
        cv2.setMouseCallback = lambda _f, rappel, *a: setattr(self, "rappel", rappel)
        cv2.waitKey = self.touche
        return self

    def __exit__(self, *exc):
        (cv2.imshow, cv2.waitKey, cv2.setMouseCallback, cv2.destroyAllWindows,
         cv2.getWindowProperty) = self.anciens

    def touche(self, _delai=0):
        if not self.actions:
            return 27
        action = self.actions.pop(0)
        if isinstance(action, str):
            return ord(action)
        if isinstance(action, tuple):           # ("clic", case)
            from .suivre import COTE_PANNEAU
            col, lig = self.calib.cellule(action[1])
            c = COTE_PANNEAU / 8
            self.rappel(cv2.EVENT_LBUTTONDOWN, int(COTE_PANNEAU + (col + 0.5) * c), int((lig + 0.5) * c), 0, None)
            return 255
        if isinstance(action, float):           # une pause : le robot reflechit dans son fil
            time.sleep(action)
            return 255
        return action


def _jouer_suivre(dossier, nom, positions, actions, graine=12, options=()):
    """Lance suivre sur des photos de `positions`, avec des actions jouees d'avance."""
    import contextlib
    import io
    from .suivre import main as suivre_main
    photos_dir = os.path.join(dossier, nom, "photos")
    os.makedirs(photos_dir)
    coins = None
    for i, b in enumerate(positions):
        photo, coins, _ = fabriquer(board=b, graine=graine, bruit=i)
        ecrire_image(os.path.join(photos_dir, "%03d.jpg" % i), photo)
    calib = Calibration(coins, (photo.shape[1], photo.shape[0]))
    calib.sauver(os.path.join(dossier, nom, "calibration.json"))
    sortie = io.StringIO()
    with _FausseFenetre(actions) as fenetre, contextlib.redirect_stdout(sortie):
        fenetre.calib = calib
        code = suivre_main(["--source", photos_dir, "--calibration", os.path.join(dossier, nom, "calibration.json"),
                            "--enregistrer", os.path.join(dossier, nom, "partie")] + list(options))
    return code, sortie.getvalue(), os.path.join(dossier, nom, "partie")


def test_suivre(dossier):
    print("Le suivi, sans fenetre (touches et clics simules)")
    ENTREE = 13

    def apres(*ucis, depart=None):
        b = depart.copy() if depart else chess.Board()
        for u in ucis:
            b.push_uci(u)
        return b

    # 1. Plateau mal range au depart : refus, puis on range et c'est bon.
    mal = chess.Board()
    mal.remove_piece_at(chess.C2)
    mal.set_piece_at(chess.C4, chess.Piece(chess.PAWN, chess.WHITE))
    code, texte, partie = _jouer_suivre(dossier, "mal_range", [mal, chess.Board(), apres("e2e4")],
                                        [ENTREE, " ", ENTREE, " "])
    pgn = open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
    check(code == 0 and "1. e4" in pgn and "000_depart.jpg" in os.listdir(partie),
          "plateau mal range : Entree ne suffit pas, on range (photo suivante), la partie commence")

    # 2. Le cas de la partie essai1 : roi et dame noirs echanges sur le vrai plateau.
    #    Sans correction, ...De7 serait compris comme ...Re7. Corrige avant de commencer :
    PREMIERS = ["e2e4", "e7e5", "g1f3", "e8e7"]
    echange = chess.Board()
    echange.set_piece_at(chess.D8, chess.Piece(chess.KING, chess.BLACK))
    echange.set_piece_at(chess.E8, chess.Piece(chess.QUEEN, chess.BLACK))
    echange.castling_rights = echange.clean_castling_rights()
    code, texte, partie = _jouer_suivre(
        dossier, "roi_dame", [echange] + [apres(*PREMIERS[:i], depart=echange) for i in range(1, 5)],
        ["e", ("clic", chess.D8), ("clic", chess.E8), ENTREE,
         ENTREE, ENTREE,     # (le roi noir des sprites a une grande croix blanche : confirmation)
         " ", " ", " ", " "])
    pgn = open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
    check(code == 0 and "2. Nf3 Qe7" in pgn and "depart.fen" in os.listdir(partie),
          "roi et dame echanges, corriges au depart (E, deux clics) : ...De7 bien compris")

    # 3. Correction en cours de partie : la suite repart de la position corrigee.
    code, texte, partie = _jouer_suivre(
        dossier, "en_cours", [chess.Board(), apres("e2e4"), apres("e2e4", "e7e5")],
        [ENTREE, " ", "e", ("clic", chess.D1), ("clic", chess.E1), ENTREE, " "])
    suite = os.path.join(partie, "suite1")
    check(code == 0 and os.path.exists(os.path.join(suite, "partie.pgn"))
          and "1. e4 *" in open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
          and "1... e5" in open(os.path.join(suite, "partie.pgn"), encoding="utf-8").read()
          and texte.count("[Event") == 2,
          "correction en cours de partie : 1. e4 garde, la suite (1... e5) dans suite1")


def test_robots(dossier):
    from engine.base import Engine
    from . import robots as rb
    from .suivre import decrire
    print("Les robots, sur le vrai plateau")

    cles = [cle for cle, _, _ in rb.robots()]
    check(cles[:8] == ["random", "greedy", "minimax3", "ab4", "pos4", "qs3", "tt1s", "tt3s"]
          and not any("pendule" in c or c.endswith("k") for c in cles),
          "une echelle de niveaux, sans doublons de budget ni pendule (%d robots)" % len(cles))

    b = chess.Board("r3k2r/1P6/8/3pP3/8/8/8/R3K2R w KQkq d6 0 1")
    check(decrire(b, chess.Move.from_uci("e1g1")).startswith("petit roque : le roi de e1 en g1, la tour de h1 en f1")
          and "retire le pion de d5" in decrire(b, chess.Move.from_uci("e5d6"))
          and decrire(b, chess.Move.from_uci("b7a8q")) == "le pion de b7 en a8, en prenant la tour, promu en dame",
          "le coup du robot en clair : roque, prise en passant, promotion")

    from .suivre import statut_partie, _replier
    mat = chess.Board()
    for u in ("f2f3", "e7e5", "g2g4", "d8h4"):
        mat.push_uci(u)
    phrase, _ = statut_partie(mat)
    echec = chess.Board("6k1/8/8/8/8/8/8/3K2q1 w - - 0 1")
    check(phrase.startswith("ECHEC ET MAT : LES NOIRS GAGNENT") and "ECHEC au roi blanc" in statut_partie(echec)[0],
          "barre d'etat : le mat et l'echec sont annonces en clair")
    longue = _replier(["mot " * 120], 600)
    check(len(longue) > 1 and all(cv2.getTextSize(l, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)[0][0] <= 600 for l in longue),
          "une ligne trop longue est repliee, rien ne sort de la fenetre")

    class Robot(Engine):
        name = "Robot test"

        def __init__(self, coups):
            self.coups = list(coups)

        def choose_move(self, board, report=None):
            return chess.Move.from_uci(self.coups.pop(0))

    def apres(*ucis):
        b = chess.Board()
        for u in ucis:
            b.push_uci(u)
        return b

    ENTREE = 13
    creer = rb.creer
    try:
        # 1. Toi aux Blancs, le robot aux Noirs. Il demande ...e5 ; on joue
        #    d'abord ...d5 : refuse. Puis ...e5 : accepte.
        rb.creer = lambda cle, seed=None: None if cle == rb.HUMAIN else Robot(["e7e5"])
        code, texte, partie = _jouer_suivre(
            dossier, "robot_noir", [chess.Board(), apres("e2e4"), apres("e2e4", "d7d5"), apres("e2e4", "e7e5")],
            [ENTREE, " ", 0.3, 255, " ", " "], options=["--noirs", "random"])
        pgn = open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
        check(code == 0 and "1. e4 e5" in pgn and '[Black "Robot test"]' in pgn and '[White "Humain"]' in pgn,
              "contre un robot : son coup e5 joue pour lui, les joueurs dans le PGN")
        check("mais Robot test a demande e5" in texte, "un autre coup que celui du robot est refuse")

        # 2. Robot contre robot : on deplace les pieces pour les deux.
        scripts = [Robot(["e2e4", "g1f3"]), Robot(["e7e5"])]
        rb.creer = lambda cle, seed=None: scripts.pop(0)
        code, texte, partie = _jouer_suivre(
            dossier, "robots", [chess.Board(), apres("e2e4"), apres("e2e4", "e7e5"), apres("e2e4", "e7e5", "g1f3")],
            [ENTREE, 0.3, 255, " ", 0.3, 255, " ", 0.3, 255, " "], options=["--blancs", "random", "--noirs", "random"])
        pgn = open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
        check(code == 0 and "1. e4 e5 2. Nf3" in pgn, "robot contre robot : 1. e4 e5 2. Nf3")

        # 3. Entree : la camera ne voit rien, mais le coup est joue.
        rb.creer = lambda cle, seed=None: None if cle == rb.HUMAIN else Robot(["e2e4"])
        code, texte, partie = _jouer_suivre(
            dossier, "robot_entree", [chess.Board()], [ENTREE, 0.3, 255, ENTREE],
            options=["--blancs", "random"])
        pgn = open(os.path.join(partie, "partie.pgn"), encoding="utf-8").read()
        check(code == 0 and "1. e4" in pgn and "(Entree)" in texte, "Entree : le coup du robot est pris tel quel")
    finally:
        rb.creer = creer


def test_accueil(dossier):
    from . import accueil
    print("L'accueil (sans webcam)")
    vide = os.path.join(dossier, "accueil_vide")
    os.makedirs(os.path.join(vide, "essai2"))
    os.makedirs(os.path.join(vide, "essai10"))
    os.makedirs(os.path.join(vide, "autre"))
    check(accueil.prochain_dossier(vide) == "essai11" and accueil.prochain_dossier(dossier) == "essai1",
          "prochain dossier : essai11 apres essai10 (pas essai3), essai1 s'il n'y a rien")

    # La partie corrigee en cours de route, enregistree par test_suivre.
    parent = os.path.join(dossier, "en_cours")
    parties = accueil.lister_parties(parent)
    noms = [p.nom for p in parties]
    check(noms == ["partie", "partie/suite1"] and [p.coups for p in parties] == [1, 1]
          and [p.photos for p in parties] == [2, 2],
          "parties listees avec leur suite : %s" % noms)
    bilan = accueil.evaluer_dossier(parties[0].chemin)
    relu = accueil.lister_parties(parent)[0]
    check(bilan["total"] == 1 and relu.bilan is not None and relu.taux == 100.0,
          "evaluation gardee dans bilan.json et relue (%.0f %%)" % (relu.taux or 0))
    s = accueil.stats_apprentissage(parties)
    check(s["photos"] == 4 and s["cases"] == 256 and s["pieces"][chess.KING] == 8
          and s["pieces"][chess.QUEEN] == 8 and s["vides"] == 4 * 32,
          "apprentissage : 4 photos, 256 cases, 8 rois vus")

    calib = os.path.join(dossier, "accueil_calib.json")
    check(accueil.etat_calibration(calib, 0)[0] == "absente", "pas de calibration : on le dit")
    Calibration([(10, 10), (810, 10), (810, 810), (10, 810)], (1000, 900), source="webcam:1").sauver(calib)
    check(accueil.etat_calibration(calib, 1)[0] == "ok" and accueil.etat_calibration(calib, 0)[0] == "attention",
          "calibration faite avec une autre webcam : voyant orange")

    cmd = accueil.commande_suivre(1, "x/essai3", "clavier", "demander", False, "1280x720")
    check(cmd[1:] == ["-m", "vision.suivre", "--source", "1", "--declencheur", "clavier",
                      "--promotion", "demander", "--enregistrer", "x/essai3", "--sans-verification",
                      "--resolution", "1280x720"],
          "les options cochees deviennent la bonne commande")
    cmd = accueil.commande_suivre(0, None, "auto", "dame", True, "", "humain", "tt1s")
    check(cmd[-2:] == ["--noirs", "tt1s"] and "--blancs" not in cmd, "contre un robot : --noirs tt1s")
    fen = parties[0].positions[1].fen()
    cmd = accueil.commande_suivre(0, None, "auto", "dame", True, "", "tt1s", "humain", fen)
    check(cmd[-4:] == ["--blancs", "tt1s", "--fen", fen], "reprendre : la position choisie part en --fen")

    verrou = accueil.prendre_verrou()
    if verrou is None:
        # Un accueil est deja ouvert (lance avec la session) : il tient le verrou.
        check(accueil.prendre_verrou() is None, "une seule fenetre d'accueil a la fois (une est ouverte)")
    else:
        check(accueil.prendre_verrou() is None, "une seule fenetre d'accueil a la fois")
        verrou.close()

    try:
        import tkinter as tk
        racine = tk.Tk()
    except Exception as erreur:            # pas d'ecran : on n'essaie pas la fenetre
        print("  (fenetre non testee : %s)" % erreur)
        return
    try:
        fenetre = accueil.Accueil(racine)
        racine.update()
        check(bool(fenetre.dossier.get().startswith("essai")) and fenetre.tableau is not None,
              "la fenetre se construit (dossier propose : %s)" % fenetre.dossier.get())
        fenetre.joueurs["blancs"].set("Random v0")
        fenetre.joueurs["noirs"].set("Humain")
        fenetre._inverser()
        check(fenetre._cle("blancs") == "humain" and fenetre._cle("noirs") == "random",
              "choix des joueurs : Humain contre Random v0, puis couleurs inversees")
    finally:
        racine.destroy()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="vision_tests_") as dossier:
        test_geometrie()
        test_json(dossier)
        test_photos()
        test_sources(dossier)
        test_script(dossier)
        test_cases_touchees()
        test_detection()
        test_evaluer(dossier)
        test_verification()
        test_suivre(dossier)
        test_robots(dossier)
        test_accueil(dossier)
    if ECHECS:
        print("\n%d echec(s) :" % len(ECHECS))
        for e in ECHECS:
            print("  - " + e)
        return 1
    print("\nTout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
