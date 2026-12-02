"""L'accueil de la vision : une fenetre pour tout lancer sans retenir d'options.

    python -m vision.accueil

Trois blocs :
  - **Camera et calibration** : choisir la webcam (avec un apercu), voir si la
    calibration est a jour, calibrer ou verifier la grille ;
  - **Nouvelle partie** : qui joue les Blancs et les Noirs (toi ou un robot,
    voir robots.py), le dossier d'enregistrement est choisi tout seul
    (essai3, essai4...), les options sont des cases a cocher, et `Jouer`
    ouvre la fenetre de suivi ;
  - **Parties enregistrees** : `Reprendre` relance une partie a partir de
    la position apres le coup de ton choix (la fin, par defaut) ; chaque
    partie avec son taux de reconnaissance
    (evalue tout seul en fin de partie), et ce qu'elles representent pour un
    futur apprentissage.

Les scripts (calibrer, suivre) tournent dans un processus a part : la fenetre
d'accueil reste utilisable, et leur sortie s'affiche dans le journal en bas.
Une seule fenetre d'accueil a la fois : une seconde se ferme toute seule.

Les choix (webcam, options) sont gardes dans vision/donnees/accueil.json.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import chess
import chess.pgn

DOSSIER_VISION = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(DOSSIER_VISION)
DONNEES = os.path.join(DOSSIER_VISION, "donnees")
PARTIES = os.path.join(DONNEES, "parties")
REGLAGES = os.path.join(DONNEES, "accueil.json")
BILAN = "bilan.json"

#: Un port local sert de verrou : une seule fenetre d'accueil a la fois.
PORT_VERROU = 47613

NOMS_PIECES = {chess.KING: "rois", chess.QUEEN: "dames", chess.ROOK: "tours",
               chess.BISHOP: "fous", chess.KNIGHT: "cavaliers", chess.PAWN: "pions"}


# ---------------------------------------------------------------------------
# Sans fenetre : ce que l'accueil sait calculer (et que les tests verifient)

def _cle_naturelle(nom: str):
    """essai2 avant essai10."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", nom)]


def prochain_dossier(parent: str = PARTIES, prefixe: str = "essai") -> str:
    """Le premier nom libre apres le plus grand essaiN existant."""
    plus_grand = 0
    if os.path.isdir(parent):
        for nom in os.listdir(parent):
            m = re.fullmatch(re.escape(prefixe) + r"(\d+)", nom)
            if m:
                plus_grand = max(plus_grand, int(m.group(1)))
    return "%s%d" % (prefixe, plus_grand + 1)


@dataclass
class InfoPartie:
    chemin: str
    nom: str                    #: "essai2", ou "essai2/suite1"
    date: str
    coups: int
    resultat: str
    photos: int
    bilan: Optional[dict] = None
    positions: List[chess.Board] = field(default_factory=list, repr=False)

    @property
    def taux(self) -> Optional[float]:
        if not self.bilan or not self.bilan.get("total"):
            return None
        return 100.0 * self.bilan["juste et sur"] / self.bilan["total"]


def _photos(dossier: str) -> List[str]:
    from .source import EXTENSIONS_IMAGE
    return [os.path.join(dossier, n) for n in sorted(os.listdir(dossier))
            if n.lower().endswith(EXTENSIONS_IMAGE)]


def lire_info(dossier: str, nom: str) -> Optional[InfoPartie]:
    pgn = os.path.join(dossier, "partie.pgn")
    if not os.path.exists(pgn):
        return None
    with open(pgn, encoding="utf-8") as f:
        partie = chess.pgn.read_game(f)
    if partie is None:
        return None
    board = partie.board()
    positions = [board.copy(stack=False)]
    for coup in partie.mainline_moves():
        board.push(coup)
        positions.append(board.copy(stack=False))
    date = partie.headers.get("Date", "?").replace(".", "-")
    photos = _photos(dossier)
    if photos:
        date = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(photos[0])))
    return InfoPartie(chemin=dossier, nom=nom, date=date, coups=len(positions) - 1,
                      resultat=partie.headers.get("Result", "*"), photos=len(photos),
                      bilan=lire_bilan(dossier), positions=positions)


def lister_parties(parent: str = PARTIES) -> List[InfoPartie]:
    """Les parties enregistrees, avec leurs suites (corrections en cours de partie)."""
    parties = []
    if not os.path.isdir(parent):
        return parties
    for nom in sorted(os.listdir(parent), key=_cle_naturelle):
        dossier = os.path.join(parent, nom)
        if not os.path.isdir(dossier):
            continue
        info = lire_info(dossier, nom)
        if info:
            parties.append(info)
        for sous in sorted(os.listdir(dossier), key=_cle_naturelle):
            if re.fullmatch(r"suite\d+", sous) and os.path.isdir(os.path.join(dossier, sous)):
                info = lire_info(os.path.join(dossier, sous), "%s/%s" % (nom, sous))
                if info:
                    parties.append(info)
    return parties


def lire_bilan(dossier: str) -> Optional[dict]:
    chemin = os.path.join(dossier, BILAN)
    if not os.path.exists(chemin):
        return None
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def evaluer_dossier(dossier: str) -> dict:
    """Lance `evaluer` sur une partie enregistree et garde le bilan (bilan.json)."""
    from .calibration import CHEMIN_DEFAUT, Calibration
    from .evaluer import evaluer, lire_partie, photos_du_dossier
    calib = os.path.join(dossier, "calibration.json")
    calib = calib if os.path.exists(calib) else CHEMIN_DEFAUT
    texte = io.StringIO()
    with contextlib.redirect_stdout(texte):
        compte = evaluer(photos_du_dossier(dossier), lire_partie(os.path.join(dossier, "partie.pgn")),
                         Calibration.charger(calib))
    bilan = dict(compte)
    bilan["details"] = texte.getvalue()
    bilan["evalue_le"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(dossier, BILAN), "w", encoding="utf-8") as f:
        json.dump(bilan, f, ensure_ascii=False, indent=2)
    return bilan


def stats_apprentissage(parties: List[InfoPartie]) -> dict:
    """Ce que les parties enregistrees donneraient comme images de cases etiquetees.

    Une photo par position : chaque photo donne 64 cases dont on connait le
    contenu. On compte les pieces vues, par sorte : les rois et les dames sont
    les plus rares, ce sont eux qui diront quand il y en a assez.
    """
    photos = 0
    pieces = {t: 0 for t in NOMS_PIECES}
    vides = 0
    for p in parties:
        n = min(p.photos, len(p.positions))
        photos += n
        for board in p.positions[:n]:
            for piece in board.piece_map().values():
                pieces[piece.piece_type] += 1
            vides += 64 - len(board.piece_map())
    return {"parties": len(parties), "photos": photos, "cases": photos * 64,
            "vides": vides, "pieces": pieces}


def etat_calibration(chemin: str, webcam: Optional[int]) -> Tuple[str, str]:
    """("ok" | "attention" | "absente", texte a afficher)."""
    if not os.path.exists(chemin):
        return "absente", "Pas encore de calibration : clique sur Calibrer, plateau en position de depart."
    from .calibration import Calibration
    try:
        c = Calibration.charger(chemin)
    except Exception as erreur:          # fichier abime : on le dit, on ne plante pas
        return "absente", "Calibration illisible (%s) : recalibre." % erreur
    with open(chemin, encoding="utf-8") as f:
        brut = json.load(f)
    cree = brut.get("cree_le", "?").replace("T", " ")[:16]
    source = brut.get("source", "?")
    texte = "Calibree le %s avec %s, %dx%d, Blancs en %s." % (
        cree, source, c.taille_image[0], c.taille_image[1], c.cote_blancs)
    if webcam is not None and source.startswith("webcam:") and source != "webcam:%d" % webcam:
        return "attention", texte + "  Ce n'est pas la webcam choisie : recalibre."
    return "ok", texte


def detecter_webcams(maximum: int = 5) -> List[Tuple[int, object]]:
    """Les webcams qui repondent, avec une image de chacune (petite)."""
    import cv2
    from .source import _pilotes
    trouvees = []
    for numero in range(maximum):
        for pilote in _pilotes():
            capture = cv2.VideoCapture(numero, pilote)
            ok, image = capture.read() if capture.isOpened() else (False, None)
            # Les premieres images sont noires : l'exposition automatique
            # n'a pas encore converge. On en laisse passer une quinzaine.
            for _ in range(15 if ok else 0):
                ok2, suivante = capture.read()
                if ok2:
                    image = suivante
            capture.release()
            if ok and image is not None:
                hauteur = 90
                largeur = int(image.shape[1] * hauteur / image.shape[0])
                trouvees.append((numero, cv2.resize(image, (largeur, hauteur))))
                break
    return trouvees


def charger_reglages() -> dict:
    try:
        with open(REGLAGES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def sauver_reglages(reglages: dict) -> None:
    os.makedirs(DONNEES, exist_ok=True)
    with open(REGLAGES, "w", encoding="utf-8") as f:
        json.dump(reglages, f, ensure_ascii=False, indent=2)


def python_console() -> str:
    """L'interpreteur pour les scripts : python.exe, meme si l'accueil tourne sous pythonw.exe."""
    dossier, nom = os.path.split(sys.executable)
    if nom.lower() == "pythonw.exe" and os.path.exists(os.path.join(dossier, "python.exe")):
        return os.path.join(dossier, "python.exe")
    return sys.executable


def commande_suivre(webcam: int, dossier: Optional[str], declencheur: str, promotion: str,
                    verification: bool, resolution: str = "", blancs: str = "humain",
                    noirs: str = "humain", fen: Optional[str] = None) -> List[str]:
    cmd = [python_console(), "-m", "vision.suivre", "--source", str(webcam),
           "--declencheur", declencheur, "--promotion", promotion]
    if blancs != "humain":
        cmd += ["--blancs", blancs]
    if noirs != "humain":
        cmd += ["--noirs", noirs]
    if fen:
        cmd += ["--fen", fen]
    if dossier:
        cmd += ["--enregistrer", dossier]
    if not verification:
        cmd.append("--sans-verification")
    if resolution.strip():
        cmd += ["--resolution", resolution.strip()]
    return cmd


def prendre_verrou() -> Optional[socket.socket]:
    """Le verrou d'instance unique, ou None si une autre fenetre d'accueil est ouverte."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PORT_VERROU))
        s.listen(1)
    except OSError:
        s.close()
        return None
    return s


# ---------------------------------------------------------------------------
# La fenetre

def _vignette(image) -> "object":
    """Image OpenCV -> PhotoImage tkinter (via PNG, que Tk 8.6 sait lire)."""
    import cv2
    import tkinter as tk
    ok, png = cv2.imencode(".png", image)
    return tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"))


class Accueil:
    def __init__(self, racine):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.racine = racine
        self.reglages = charger_reglages()
        self.file: "queue.Queue[tuple]" = queue.Queue()   # messages des fils -> fenetre
        self.processus: Optional[subprocess.Popen] = None
        self.dossier_en_cours: Optional[str] = None
        self.vignettes = {}
        self.parties: List[InfoPartie] = []

        racine.title("Vision - echiquier filme")
        racine.minsize(820, 640)
        style = ttk.Style()
        style.configure("Gros.TButton", font=("Segoe UI", 12, "bold"), padding=8)
        style.configure("Titre.TLabelframe.Label", font=("Segoe UI", 10, "bold"))

        cadre = ttk.Frame(racine, padding=10)
        cadre.pack(fill="both", expand=True)
        self._bloc_camera(cadre)
        self._bloc_partie(cadre)
        self._bloc_parties(cadre)
        self._bloc_journal(cadre)

        self.rafraichir_calibration()
        self.rafraichir_parties()
        racine.protocol("WM_DELETE_WINDOW", self.fermer)
        racine.after(100, self._ecouter)
        # Les webcams : on les cherche tout de suite, en arriere-plan (quelques secondes).
        racine.after(300, self.chercher_webcams)
        # Les parties jamais evaluees (enregistrees avant l'accueil) : en arriere-plan aussi.
        a_evaluer = [p.chemin for p in self.parties if p.bilan is None and p.coups > 0]
        if a_evaluer:
            racine.after(500, lambda: self._evaluer_en_fond(a_evaluer))

    # -- Les blocs ---------------------------------------------------------

    def _bloc_camera(self, parent):
        tk, ttk = self.tk, self.ttk
        bloc = ttk.LabelFrame(parent, text=" 1. Camera et calibration ", style="Titre.TLabelframe", padding=8)
        bloc.pack(fill="x")
        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x")
        ttk.Label(ligne, text="Webcam :").pack(side="left")
        self.webcam = tk.StringVar(value=str(self.reglages.get("webcam", self._webcam_calibree())))
        self.choix_webcam = ttk.Combobox(ligne, textvariable=self.webcam, width=6, state="readonly",
                                         values=[self.webcam.get()])
        self.choix_webcam.pack(side="left", padx=4)
        self.choix_webcam.bind("<<ComboboxSelected>>", lambda e: self._webcam_changee())
        self.bouton_detecter = ttk.Button(ligne, text="Detecter", command=self.chercher_webcams)
        self.bouton_detecter.pack(side="left", padx=4)
        ttk.Label(ligne, text="   Resolution :").pack(side="left")
        self.resolution = tk.StringVar(value=self.reglages.get("resolution", ""))
        ttk.Entry(ligne, textvariable=self.resolution, width=11).pack(side="left", padx=4)
        ttk.Label(ligne, text="(vide = 1920x1080)", foreground="gray").pack(side="left")
        self.apercus = ttk.Frame(bloc)
        self.apercus.pack(fill="x", pady=(6, 2))
        self.texte_apercus = ttk.Label(self.apercus, text="Recherche des webcams...", foreground="gray")
        self.texte_apercus.pack(side="left")

        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        self.voyant = tk.Canvas(ligne, width=16, height=16, highlightthickness=0)
        self.voyant.pack(side="left", padx=(0, 6))
        self.texte_calibration = ttk.Label(ligne, text="", wraplength=700)
        self.texte_calibration.pack(side="left", fill="x", expand=True)
        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        self.boutons = []
        for texte, args in (("Calibrer", []), ("Verifier la grille", ["--verifier"]),
                            ("Recalibrer de zero", ["--nouveau"])):
            b = ttk.Button(ligne, text=texte, command=lambda a=args: self.calibrer(a))
            b.pack(side="left", padx=(0, 6))
            self.boutons.append(b)
        ttk.Label(ligne, text="Plateau en position de depart pour calibrer.", foreground="gray").pack(side="left")

    def _bloc_partie(self, parent):
        tk, ttk = self.tk, self.ttk
        bloc = ttk.LabelFrame(parent, text=" 2. Nouvelle partie ", style="Titre.TLabelframe", padding=8)
        bloc.pack(fill="x", pady=(8, 0))
        r = self.reglages

        # Les joueurs : toi, ou un robot de l'echelle (Stockfish s'il est installe).
        from . import robots as rb
        self.rb = rb
        self.liste_robots = [(rb.HUMAIN, rb.NOM_HUMAIN, "c'est toi qui joues")] + rb.robots()
        libelles = [n for _, n, _ in self.liste_robots]
        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x")
        self.joueurs = {}
        self.descriptions = {}
        for couleur, defaut in (("blancs", rb.HUMAIN), ("noirs", "tt1s")):
            ttk.Label(ligne, text="Blancs :" if couleur == "blancs" else "   Noirs :").pack(side="left")
            choix = tk.StringVar(value=self._libelle(r.get(couleur, defaut)))
            boite = ttk.Combobox(ligne, textvariable=choix, values=libelles, state="readonly", width=30)
            boite.pack(side="left", padx=4)
            boite.bind("<<ComboboxSelected>>", lambda _e: self._maj_joueurs())
            self.joueurs[couleur] = choix
            if couleur == "blancs":
                ttk.Button(ligne, text="<->", width=4, command=self._inverser).pack(side="left", padx=(4, 0))
        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x")
        self.texte_joueurs = ttk.Label(ligne, foreground="gray")
        self.texte_joueurs.pack(side="left")
        self._maj_joueurs()

        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        self.enregistrer = tk.BooleanVar(value=r.get("enregistrer", True))
        ttk.Checkbutton(ligne, text="Enregistrer dans vision/donnees/parties/", variable=self.enregistrer,
                        command=self._maj_dossier).pack(side="left")
        self.dossier = tk.StringVar(value=prochain_dossier())
        self.champ_dossier = ttk.Entry(ligne, textvariable=self.dossier, width=14)
        self.champ_dossier.pack(side="left", padx=4)
        ttk.Label(ligne, text="(une photo par coup, pour mesurer et pour l'apprentissage)",
                  foreground="gray").pack(side="left")

        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        ttk.Label(ligne, text="Photo prise :").pack(side="left")
        self.declencheur = tk.StringVar(value=r.get("declencheur", "auto"))
        ttk.Radiobutton(ligne, text="toute seule (main partie, image calme)", value="auto",
                        variable=self.declencheur).pack(side="left", padx=4)
        ttk.Radiobutton(ligne, text="avec Espace", value="clavier",
                        variable=self.declencheur).pack(side="left", padx=4)
        ttk.Label(ligne, text="    Promotion :").pack(side="left")
        self.promotion = tk.StringVar(value=r.get("promotion", "dame"))
        ttk.Radiobutton(ligne, text="dame", value="dame", variable=self.promotion).pack(side="left", padx=4)
        ttk.Radiobutton(ligne, text="demander", value="demander", variable=self.promotion).pack(side="left")

        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        self.verification = tk.BooleanVar(value=r.get("verification", True))
        ttk.Checkbutton(ligne, text="Verifier la position de depart", variable=self.verification).pack(side="left")
        self.bouton_jouer = ttk.Button(ligne, text="Jouer", style="Gros.TButton", command=self.jouer)
        self.bouton_jouer.pack(side="right")
        self.boutons.append(self.bouton_jouer)

    def _bloc_parties(self, parent):
        ttk = self.ttk
        bloc = ttk.LabelFrame(parent, text=" 3. Parties enregistrees ", style="Titre.TLabelframe", padding=8)
        bloc.pack(fill="both", expand=True, pady=(8, 0))
        colonnes = ("date", "coups", "resultat", "seul", "demande", "faux")
        self.tableau = ttk.Treeview(bloc, columns=colonnes, height=6, selectmode="browse")
        self.tableau.heading("#0", text="Partie")
        self.tableau.column("#0", width=130)
        for col, titre, largeur in (("date", "Date", 130), ("coups", "Coups", 60),
                                    ("resultat", "Resultat", 70), ("seul", "Reconnus seuls", 110),
                                    ("demande", "Demandes", 80), ("faux", "Faux et surs", 90)):
            self.tableau.heading(col, text=titre)
            self.tableau.column(col, width=largeur, anchor="center")
        self.tableau.pack(fill="both", expand=True)
        self.tableau.bind("<Double-1>", lambda e: self.details())
        ligne = ttk.Frame(bloc)
        ligne.pack(fill="x", pady=(6, 0))
        for texte, action in (("Ouvrir le dossier", self.ouvrir), ("Details", self.details),
                              ("Evaluer a nouveau", self.reevaluer), ("Rejouer les photos", self.rejouer),
                              ("Reprendre la partie", self.reprendre),
                              ("Rafraichir", self.rafraichir_parties)):
            b = ttk.Button(ligne, text=texte, command=action)
            b.pack(side="left", padx=(0, 6))
            if action in (self.rejouer, self.reprendre):
                self.boutons.append(b)
        self.texte_stats = ttk.Label(bloc, text="", wraplength=780, justify="left")
        self.texte_stats.pack(fill="x", pady=(6, 0))

    def _bloc_journal(self, parent):
        tk, ttk = self.tk, self.ttk
        bloc = ttk.LabelFrame(parent, text=" Journal ", padding=4)
        bloc.pack(fill="both", pady=(8, 0))
        self.journal = tk.Text(bloc, height=8, wrap="word", state="disabled", font=("Consolas", 9))
        barre = ttk.Scrollbar(bloc, command=self.journal.yview)
        self.journal.configure(yscrollcommand=barre.set)
        barre.pack(side="right", fill="y")
        self.journal.pack(fill="both", expand=True)
        self.etat = ttk.Label(parent, text="Pret.", foreground="gray")
        self.etat.pack(fill="x", pady=(4, 0))

    # -- Camera et calibration ---------------------------------------------

    @staticmethod
    def _webcam_calibree() -> int:
        from .calibration import CHEMIN_DEFAUT
        try:
            with open(CHEMIN_DEFAUT, encoding="utf-8") as f:
                source = json.load(f).get("source", "")
            if source.startswith("webcam:"):
                return int(source.split(":")[1])
        except (OSError, ValueError):
            pass
        return 0

    def _webcam_changee(self):
        self._sauver()
        self.rafraichir_calibration()
        for numero, cadre in self.vignettes.items():
            cadre[0].configure(relief="solid" if str(numero) == self.webcam.get() else "flat")

    def rafraichir_calibration(self):
        from .calibration import CHEMIN_DEFAUT
        niveau, texte = etat_calibration(CHEMIN_DEFAUT, int(self.webcam.get() or 0))
        couleur = {"ok": "#2e9d3a", "attention": "#e08a00", "absente": "#c62828"}[niveau]
        self.voyant.delete("all")
        self.voyant.create_oval(2, 2, 14, 14, fill=couleur, outline=couleur)
        self.texte_calibration.configure(text=texte)

    def chercher_webcams(self):
        if self.processus is not None:
            self._ecrire("Ferme d'abord la fenetre ouverte : elle utilise la webcam.\n")
            return
        self.bouton_detecter.configure(state="disabled")
        self.texte_apercus.configure(text="Recherche des webcams...")
        threading.Thread(target=lambda: self.file.put(("webcams", detecter_webcams())), daemon=True).start()

    def _afficher_webcams(self, trouvees):
        tk, ttk = self.tk, self.ttk
        self.bouton_detecter.configure(state="normal")
        for enfant in list(self.apercus.winfo_children()):
            if enfant is not self.texte_apercus:
                enfant.destroy()
        self.vignettes = {}
        if not trouvees:
            self.texte_apercus.configure(text="Aucune webcam trouvee. Branche-la, puis Detecter.")
            return
        self.texte_apercus.configure(text="Clique sur la bonne :")
        numeros = [str(n) for n, _ in trouvees]
        self.choix_webcam.configure(values=numeros)
        if self.webcam.get() not in numeros:
            self.webcam.set(numeros[-1])
        for numero, image in trouvees:
            photo = _vignette(image)
            cadre = tk.Label(self.apercus, image=photo, text="webcam %d" % numero, compound="top",
                             borderwidth=2, cursor="hand2",
                             relief="solid" if str(numero) == self.webcam.get() else "flat")
            cadre.image = photo
            cadre.pack(side="left", padx=4)
            cadre.bind("<Button-1>", lambda e, n=numero: (self.webcam.set(str(n)), self._webcam_changee()))
            self.vignettes[numero] = (cadre, photo)
        self.rafraichir_calibration()

    def calibrer(self, options):
        cmd = [python_console(), "-m", "vision.calibrer", "--source", self.webcam.get()] + options
        if self.resolution.get().strip():
            cmd += ["--resolution", self.resolution.get().strip()]
        self._lancer(cmd, "Calibration")

    # -- Partie ------------------------------------------------------------

    def _libelle(self, cle: str) -> str:
        """Le nom affiche pour une cle ; un robot absent (Stockfish) redevient Humain."""
        return next((n for k, n, _ in self.liste_robots if k == cle), self.rb.NOM_HUMAIN)

    def _cle(self, couleur: str) -> str:
        nom = self.joueurs[couleur].get()
        return next((k for k, n, _ in self.liste_robots if n == nom), self.rb.HUMAIN)

    def _maj_joueurs(self):
        textes = []
        for couleur in ("blancs", "noirs"):
            cle = self._cle(couleur)
            desc = next(d for k, _, d in self.liste_robots if k == cle)
            textes.append("%s : %s" % (couleur.capitalize(), desc))
        if self._cle("blancs") != self.rb.HUMAIN and self._cle("noirs") != self.rb.HUMAIN:
            textes.append("robot contre robot : tu deplaces les pieces pour les deux ; photo avec Espace")
        elif self._cle("blancs") != self.rb.HUMAIN or self._cle("noirs") != self.rb.HUMAIN:
            textes.append("tu joues ses coups pour lui (fleche violette) ; photo avec Espace")
        self.texte_joueurs.configure(text="   ".join(textes) if len(textes) < 3 else
                                     "%s   %s\n%s" % tuple(textes))

    def _inverser(self):
        blancs, noirs = self.joueurs["blancs"].get(), self.joueurs["noirs"].get()
        self.joueurs["blancs"].set(noirs)
        self.joueurs["noirs"].set(blancs)
        self._maj_joueurs()

    def _maj_dossier(self):
        self.champ_dossier.configure(state="normal" if self.enregistrer.get() else "disabled")

    def reprendre(self):
        """Une nouvelle partie qui part d'une position d'une partie enregistree."""
        p = self._selection()
        if not p:
            return
        from tkinter import simpledialog
        coup = simpledialog.askinteger(
            "Reprendre %s" % p.nom,
            "Reprendre apres quel demi-coup ? (0 = depart, %d = la fin)\n\n"
            "Les joueurs sont ceux choisis dans Nouvelle partie. L'ecran de\n"
            "verification montre la position attendue ; E pour l'ajuster." % p.coups,
            initialvalue=p.coups, minvalue=0, maxvalue=p.coups, parent=self.racine)
        if coup is None:
            return
        board = p.positions[coup]
        self._ecrire("Reprise de %s apres %d demi-coup(s) : %s au trait.\n"
                     % (p.nom, coup, "Blancs" if board.turn else "Noirs"))
        self.jouer(fen=board.fen())

    def jouer(self, fen: Optional[str] = None):
        dossier = None
        if self.enregistrer.get():
            nom = self.dossier.get().strip() or prochain_dossier()
            dossier = os.path.join(PARTIES, nom)
            if os.path.isdir(dossier) and os.listdir(dossier):
                self._ecrire("Le dossier %s existe deja : je prends %s.\n" % (nom, prochain_dossier()))
                nom = prochain_dossier()
                self.dossier.set(nom)
                dossier = os.path.join(PARTIES, nom)
        self._sauver()
        cmd = commande_suivre(int(self.webcam.get()), dossier, self.declencheur.get(),
                              self.promotion.get(), self.verification.get() or fen is not None,
                              self.resolution.get(), self._cle("blancs"), self._cle("noirs"), fen)
        self.dossier_en_cours = dossier
        self._lancer(cmd, "Partie")

    def _fin_partie(self):
        dossier, self.dossier_en_cours = self.dossier_en_cours, None
        self.dossier.set(prochain_dossier())
        if not dossier or not os.path.exists(os.path.join(dossier, "partie.pgn")):
            self.rafraichir_parties()
            return
        a_evaluer = [dossier] + [os.path.join(dossier, s) for s in sorted(os.listdir(dossier))
                                 if re.fullmatch(r"suite\d+", s)]
        self._evaluer_en_fond(a_evaluer)

    def _evaluer_en_fond(self, dossiers):
        self.etat.configure(text="Evaluation de %s..." % ", ".join(os.path.basename(d) for d in dossiers))

        def travail():
            for d in dossiers:
                info = lire_info(d, os.path.basename(d))
                if info is None or info.coups == 0 or info.photos < 2:
                    continue
                try:
                    bilan = evaluer_dossier(d)
                    self.file.put(("journal", "Evaluation de %s : %d/%d reconnus seuls, %d demandes, %d faux et surs.\n"
                                   % (os.path.relpath(d, PARTIES), bilan["juste et sur"], bilan["total"],
                                      bilan["juste, demande"] + bilan["faux, demande"], bilan["FAUX ET SUR"])))
                except Exception as erreur:
                    self.file.put(("journal", "Evaluation impossible (%s) : %s\n" % (d, erreur)))
            self.file.put(("evalue", None))
        threading.Thread(target=travail, daemon=True).start()

    # -- Parties enregistrees ----------------------------------------------

    def rafraichir_parties(self):
        self.parties = lister_parties()
        self.tableau.delete(*self.tableau.get_children())
        for i, p in enumerate(self.parties):
            b = p.bilan
            if b and b.get("total"):
                seul = "%d/%d (%.0f %%)" % (b["juste et sur"], b["total"], p.taux)
                demande = str(b["juste, demande"] + b["faux, demande"])
                faux = str(b["FAUX ET SUR"])
            else:
                seul = demande = faux = "-"
            self.tableau.insert("", "end", iid=str(i), text=p.nom,
                                values=(p.date, p.coups, p.resultat, seul, demande, faux))
        s = stats_apprentissage(self.parties)
        if s["photos"]:
            pieces = ", ".join("%d %s" % (s["pieces"][t], NOMS_PIECES[t]) for t in NOMS_PIECES)
            self.texte_stats.configure(text=(
                "Pour l'apprentissage : %d photos, soit %d images de cases etiquetees "
                "(%d cases vides ; pieces vues : %s)." % (s["photos"], s["cases"], s["vides"], pieces)))
        else:
            self.texte_stats.configure(text="Aucune partie enregistree pour l'instant.")

    def _selection(self) -> Optional[InfoPartie]:
        choix = self.tableau.selection()
        if not choix:
            self._ecrire("Choisis d'abord une partie dans la liste.\n")
            return None
        return self.parties[int(choix[0])]

    def ouvrir(self):
        p = self._selection()
        if p:
            if os.name == "nt":
                os.startfile(p.chemin)
            else:
                subprocess.Popen(["xdg-open", p.chemin])

    def details(self):
        p = self._selection()
        if not p:
            return
        if not p.bilan:
            self._ecrire("%s n'est pas encore evaluee : Evaluer a nouveau.\n" % p.nom)
            return
        self._ecrire("--- %s (evaluee le %s) ---\n%s\n" % (
            p.nom, p.bilan.get("evalue_le", "?").replace("T", " "), p.bilan.get("details", "").strip()
            or "Tous les coups reconnus tout seuls."))

    def reevaluer(self):
        p = self._selection()
        if p:
            self._evaluer_en_fond([p.chemin])

    def rejouer(self):
        p = self._selection()
        if not p:
            return
        calib = os.path.join(p.chemin, "calibration.json")
        cmd = [python_console(), "-m", "vision.suivre", "--source", p.chemin, "--sans-verification"]
        if os.path.exists(calib):
            cmd += ["--calibration", calib]
        fen = os.path.join(p.chemin, "depart.fen")
        if os.path.exists(fen):
            with open(fen, encoding="utf-8") as f:
                cmd += ["--fen", f.read().strip()]
        self._lancer(cmd, "Rejeu de %s (Espace : photo suivante)" % p.nom)

    # -- Les processus -----------------------------------------------------

    def _lancer(self, cmd, nom):
        if self.processus is not None:
            self._ecrire("Une fenetre est deja ouverte : ferme-la d'abord.\n")
            return
        self._ecrire("\n>>> %s : %s\n" % (nom, " ".join(cmd[1:])))
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYGAME_HIDE_SUPPORT_PROMPT="1",
                   PYTHONIOENCODING="utf-8")
        options = {}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            self.processus = subprocess.Popen(cmd, cwd=RACINE, env=env, stdout=subprocess.PIPE,
                                              stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                              errors="replace", **options)
        except OSError as erreur:
            self._ecrire("Lancement impossible : %s\n" % erreur)
            return
        self.nom_processus = nom
        for b in self.boutons:
            b.configure(state="disabled")
        self.etat.configure(text="%s en cours : la fenetre OpenCV est ouverte." % nom)

        def lire(processus):
            for ligne in processus.stdout:
                self.file.put(("journal", ligne))
            self.file.put(("fin", processus.wait()))
        threading.Thread(target=lire, args=(self.processus,), daemon=True).start()

    def _ecouter(self):
        try:
            while True:
                genre, contenu = self.file.get_nowait()
                if genre == "journal":
                    self._ecrire(contenu)
                elif genre == "webcams":
                    self._afficher_webcams(contenu)
                elif genre == "evalue":
                    self.etat.configure(text="Pret.")
                    self.rafraichir_parties()
                elif genre == "fin":
                    nom = self.nom_processus
                    self.processus = None
                    for b in self.boutons:
                        b.configure(state="normal")
                    self.etat.configure(text="%s terminee%s." % (nom, "" if contenu == 0 else " (code %s)" % contenu))
                    self.rafraichir_calibration()
                    if nom == "Partie":
                        self._fin_partie()
        except queue.Empty:
            pass
        self.racine.after(100, self._ecouter)

    def _ecrire(self, texte):
        self.journal.configure(state="normal")
        self.journal.insert("end", texte)
        self.journal.see("end")
        self.journal.configure(state="disabled")

    def _sauver(self):
        self.reglages.update(webcam=int(self.webcam.get() or 0), resolution=self.resolution.get().strip(),
                             enregistrer=self.enregistrer.get(), declencheur=self.declencheur.get(),
                             promotion=self.promotion.get(), verification=self.verification.get(),
                             blancs=self._cle("blancs"), noirs=self._cle("noirs"))
        sauver_reglages(self.reglages)

    def fermer(self):
        if self.processus is not None:
            from tkinter import messagebox
            reponse = messagebox.askyesnocancel(
                "Fermer", "Une fenetre de la vision est encore ouverte.\n\n"
                          "Oui : la fermer aussi (la partie est deja enregistree coup par coup).\n"
                          "Non : fermer seulement l'accueil.")
            if reponse is None:
                return
            if reponse:
                self.processus.terminate()
        self._sauver()
        self.racine.destroy()


def main(argv=None) -> int:
    verrou = prendre_verrou()
    if verrou is None:
        print("L'accueil de la vision est deja ouvert.")
        return 0
    import tkinter as tk
    racine = tk.Tk()
    Accueil(racine)
    racine.mainloop()
    verrou.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
