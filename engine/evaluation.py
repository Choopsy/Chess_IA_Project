"""Etape 3 : combien vaut une position ?

Premiere reponse, la plus simple qui soit : on compte le materiel. Un pion
vaut 1, un cavalier et un fou 3, une tour 5, une dame 9 -- les valeurs que
tout le monde apprend en club. Le roi n'a pas de valeur : il est toujours la,
et sa perte est geree a part par le mat.

Tout est compte en *centipions* (un pion = 100) : ce sont des entiers, donc
pas d'erreurs d'arrondi, et c'est l'unite standard des moteurs d'echecs. On
divise par 100 au moment d'afficher.

Convention : le score est toujours donne du point de vue des BLANCS.
Positif = les blancs sont mieux. `evaluate_for` renvoie le meme score du point
de vue d'un camp donne.
"""

from typing import Optional

import chess

#: Les valeurs classiques. Beaucoup de moteurs nuancent (fou a 325, cavalier
#: a 320, et la dame un peu moins de 9 fois le pion) ; on garde les valeurs de
#: club pour l'instant, on affinera a l'etape de l'evaluation positionnelle.
PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 300,
    chess.BISHOP: 300,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}

#: Score attribue a un mat. Volontairement enorme devant n'importe quel
#: avantage materiel : aucune quantite de bois ne vaut la partie.
MATE = 100_000


def material(board: chess.Board) -> int:
    """Difference de materiel, en centipions, du point de vue des blancs."""
    score = 0
    for piece_type, value in PIECE_VALUES.items():
        score += value * len(board.pieces(piece_type, chess.WHITE))
        score -= value * len(board.pieces(piece_type, chess.BLACK))
    return score


def evaluate(board: chess.Board) -> int:
    """Evalue la position, du point de vue des blancs.

    Les positions terminales passent avant le materiel : etre mat avec une
    dame de plus reste perdu, et un pat avec une tour de plus ne vaut que zero.
    """
    outcome = board.outcome()
    if outcome is not None:
        if outcome.winner is None:
            return 0
        return MATE if outcome.winner == chess.WHITE else -MATE
    return material(board)


def evaluate_for(board: chess.Board, color: chess.Color) -> int:
    """Le meme score, vu par `color` : positif = ce camp est mieux."""
    score = evaluate(board)
    return score if color == chess.WHITE else -score


def is_mate_score(score: int) -> bool:
    return abs(score) >= MATE - 1000


def describe(score: int) -> str:
    """Score lisible : '+1.50', '-3.00', ou 'mat'."""
    if is_mate_score(score):
        return "mat" if score > 0 else "mat subi"
    return "%+.2f" % (score / 100)


# ---------------------------------------------------------------------------
# Etape 6 : l'evaluation positionnelle
# ---------------------------------------------------------------------------
#
# Jusqu'ici le moteur ne comptait que le bois. Consequence mesuree a l'etape 5 :
# dans une finale dame contre roi nu, 19 des 26 coups legaux ont exactement le
# meme score. Le moteur erre au hasard jusqu'a la repetition, avec vingt et un
# pions d'avance. Les tables de position donnent une preference la ou il n'y en
# avait aucune.
#
# Les tables ci-dessous sont celles de la « simplified evaluation function » de
# Tomasz Michniewski, un jeu de valeurs classique et eprouve dans la communaute
# des moteurs d'echecs. Elles sont ecrites **du point de vue des blancs et dans
# l'ordre de lecture** : la premiere ligne est la rangee 8, la derniere la
# rangee 1. C'est le sens dans lequel on les lit sur un diagramme.

from dataclasses import dataclass

def _table(valeurs):
    assert len(valeurs) == 64, "une table fait 64 cases"
    return tuple(valeurs)


PION = _table([
     0,  0,  0,  0,  0,  0,  0,  0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
     5,  5, 10, 25, 25, 10,  5,  5,
     0,  0,  0, 20, 20,  0,  0,  0,
     5, -5,-10,  0,  0,-10, -5,  5,
     5, 10, 10,-20,-20, 10, 10,  5,
     0,  0,  0,  0,  0,  0,  0,  0,
])

CAVALIER = _table([
   -50,-40,-30,-30,-30,-30,-40,-50,
   -40,-20,  0,  0,  0,  0,-20,-40,
   -30,  0, 10, 15, 15, 10,  0,-30,
   -30,  5, 15, 20, 20, 15,  5,-30,
   -30,  0, 15, 20, 20, 15,  0,-30,
   -30,  5, 10, 15, 15, 10,  5,-30,
   -40,-20,  0,  5,  5,  0,-20,-40,
   -50,-40,-30,-30,-30,-30,-40,-50,
])

FOU = _table([
   -20,-10,-10,-10,-10,-10,-10,-20,
   -10,  0,  0,  0,  0,  0,  0,-10,
   -10,  0,  5, 10, 10,  5,  0,-10,
   -10,  5,  5, 10, 10,  5,  5,-10,
   -10,  0, 10, 10, 10, 10,  0,-10,
   -10, 10, 10, 10, 10, 10, 10,-10,
   -10,  5,  0,  0,  0,  0,  5,-10,
   -20,-10,-10,-10,-10,-10,-10,-20,
])

TOUR = _table([
     0,  0,  0,  0,  0,  0,  0,  0,
     5, 10, 10, 10, 10, 10, 10,  5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
     0,  0,  0,  5,  5,  0,  0,  0,
])

DAME = _table([
   -20,-10,-10, -5, -5,-10,-10,-20,
   -10,  0,  0,  0,  0,  0,  0,-10,
   -10,  0,  5,  5,  5,  5,  0,-10,
    -5,  0,  5,  5,  5,  5,  0, -5,
     0,  0,  5,  5,  5,  5,  0, -5,
   -10,  5,  5,  5,  5,  5,  0,-10,
   -10,  0,  5,  0,  0,  0,  0,-10,
   -20,-10,-10, -5, -5,-10,-10,-20,
])

#: Le roi a deux tables opposees. En milieu de partie il se cache derriere ses
#: pions ; en finale il monte au centre et participe. C'est ce basculement qui
#: fera enfin mater : comme le score est une difference, pousser le roi adverse
#: loin du centre rapporte au camp qui attaque.
ROI_MILIEU = _table([
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -20,-30,-30,-40,-40,-30,-30,-20,
   -10,-20,-20,-20,-20,-20,-20,-10,
    20, 20,  0,  0,  0,  0, 20, 20,
    20, 30, 10,  0,  0, 10, 30, 20,
])

ROI_FINALE = _table([
   -50,-40,-30,-20,-20,-30,-40,-50,
   -30,-20,-10,  0,  0,-10,-20,-30,
   -30,-10, 20, 30, 30, 20,-10,-30,
   -30,-10, 30, 40, 40, 30,-10,-30,
   -30,-10, 30, 40, 40, 30,-10,-30,
   -30,-10, 20, 30, 30, 20,-10,-30,
   -30,-30,  0,  0,  0,  0,-30,-30,
   -50,-30,-30,-30,-30,-30,-30,-50,
])

TABLES = {
    chess.PAWN: PION,
    chess.KNIGHT: CAVALIER,
    chess.BISHOP: FOU,
    chess.ROOK: TOUR,
    chess.QUEEN: DAME,
}

#: Poids de phase : combien chaque piece « pese » en milieu de partie.
POIDS_PHASE = {chess.KNIGHT: 1, chess.BISHOP: 1, chess.ROOK: 2, chess.QUEEN: 4}
PHASE_MAX = 24          # 4 cavaliers + 4 fous + 4 tours + 2 dames

PION_DOUBLE = -12
PION_ISOLE = -15
PION_PASSE = (0, 5, 10, 20, 35, 60, 100, 0)   # par rangee parcourue
ABRI_ROI = 9
MOBILITE = 2


@dataclass(frozen=True)
class EvalConfig:
    """Quels termes on active. Chacun se mesure separement : c'est tout
    l'interet de l'etape 6."""
    tables: bool = True
    pions: bool = True
    roi: bool = True
    mobilite: bool = False


DEFAUT = EvalConfig()


def phase(board: chess.Board) -> float:
    """1.0 en ouverture, 0.0 en finale. Sert a basculer la table du roi."""
    total = 0
    for piece_type, poids in POIDS_PHASE.items():
        total += poids * (len(board.pieces(piece_type, chess.WHITE))
                          + len(board.pieces(piece_type, chess.BLACK)))
    return min(total, PHASE_MAX) / PHASE_MAX


def _tables(board: chess.Board, ph: float) -> int:
    score = 0
    for square, piece in board.piece_map().items():
        # Les tables sont ecrites du point de vue des blancs : pour un noir on
        # lit la case symetrique.
        index = chess.square_mirror(square) if piece.color == chess.WHITE else square
        if piece.piece_type == chess.KING:
            valeur = int(ph * ROI_MILIEU[index] + (1 - ph) * ROI_FINALE[index])
        else:
            valeur = TABLES[piece.piece_type][index]
        score += valeur if piece.color == chess.WHITE else -valeur
    return score


def _passe(square: int, color: chess.Color, adverses) -> bool:
    fichier, rangee = chess.square_file(square), chess.square_rank(square)
    for autre in adverses:
        if abs(chess.square_file(autre) - fichier) > 1:
            continue
        devant = chess.square_rank(autre) > rangee if color == chess.WHITE \
            else chess.square_rank(autre) < rangee
        if devant:
            return False
    return True


def _structure_pions(board: chess.Board) -> int:
    score = 0
    for color in (chess.WHITE, chess.BLACK):
        signe = 1 if color == chess.WHITE else -1
        pions = board.pieces(chess.PAWN, color)
        adverses = board.pieces(chess.PAWN, not color)
        par_fichier = [0] * 8
        for square in pions:
            par_fichier[chess.square_file(square)] += 1
        for fichier, nombre in enumerate(par_fichier):
            if not nombre:
                continue
            if nombre > 1:
                score += signe * PION_DOUBLE * (nombre - 1)
            gauche = par_fichier[fichier - 1] if fichier > 0 else 0
            droite = par_fichier[fichier + 1] if fichier < 7 else 0
            if not gauche and not droite:
                score += signe * PION_ISOLE * nombre
        for square in pions:
            if _passe(square, color, adverses):
                rangee = chess.square_rank(square) if color == chess.WHITE \
                    else 7 - chess.square_rank(square)
                score += signe * PION_PASSE[rangee]
    return score


def _securite_roi(board: chess.Board, ph: float) -> int:
    """Compte les pions qui abritent le roi. Ne compte qu'en milieu de partie :
    en finale le roi doit sortir, pas se cacher."""
    score = 0
    for color in (chess.WHITE, chess.BLACK):
        roi = board.king(color)
        if roi is None:
            continue
        fichier, rangee = chess.square_file(roi), chess.square_rank(roi)
        avant = 1 if color == chess.WHITE else -1
        abri = 0
        for decalage in (-1, 0, 1):
            f = fichier + decalage
            if not 0 <= f <= 7:
                continue
            for pas in (1, 2):
                r = rangee + avant * pas
                if 0 <= r <= 7 and board.piece_at(chess.square(f, r)) == \
                        chess.Piece(chess.PAWN, color):
                    abri += 1
        valeur = int(ABRI_ROI * abri * ph)
        score += valeur if color == chess.WHITE else -valeur
    return score


def _mobilite(board: chess.Board) -> int:
    """Difference de coups legaux. Le terme le plus cher : il faut generer les
    coups des deux camps a chaque feuille."""
    trait = board.turn
    actif = board.legal_moves.count()
    board.turn = not trait
    passif = board.legal_moves.count()
    board.turn = trait
    ecart = actif - passif
    return MOBILITE * (ecart if trait == chess.WHITE else -ecart)


def positional(board: chess.Board, config: EvalConfig = DEFAUT) -> int:
    """Le bonus positionnel seul, du point de vue des blancs."""
    ph = phase(board)
    score = 0
    if config.tables:
        score += _tables(board, ph)
    if config.pions:
        score += _structure_pions(board)
    if config.roi:
        score += _securite_roi(board, ph)
    if config.mobilite:
        score += _mobilite(board)
    return score


def evaluate_positional(board: chess.Board, config: EvalConfig = DEFAUT) -> int:
    """Materiel + position, du point de vue des blancs.

    Les positions terminales passent avant tout le reste, comme dans
    `evaluate` : aucun bonus positionnel ne compense un mat.
    """
    outcome = board.outcome()
    if outcome is not None:
        if outcome.winner is None:
            return 0
        return MATE if outcome.winner == chess.WHITE else -MATE
    return material(board) + positional(board, config)


# ---------------------------------------------------------------------------
# Etape 6 bis : expliquer l'evaluation
# ---------------------------------------------------------------------------
#
# Les fonctions ci-dessous ne servent pas a jouer : elles servent a *montrer*.
# L'interface s'en sert pour peindre les tables sur le plateau et detailler le
# score terme par terme. Aucun moteur ne les appelle, donc on peut s'y
# permettre d'etre lisible plutot que rapide.

#: Les termes positionnels : cle, nom court (pour une colonne etroite), nom
#: complet. Dans l'ordre d'affichage.
TERMES = (
    ("tables", "Tables", "Tables de position"),
    ("pions", "Pions", "Structure de pions"),
    ("roi", "Roi", "Sécurité du roi"),
    ("mobilite", "Mobilité", "Mobilité des pièces"),
)


def table_de(piece: chess.Piece, ph: float) -> tuple:
    """La table d'une piece, **indexee par numero de case** (a1 = 0).

    Les tables sont stockees en ordre de lecture et du point de vue des blancs.
    Ici on rend le tableau tel que l'interface le veut : `table[case]` donne
    directement ce que cette piece-la marquerait sur cette case-la.
    """
    if piece.piece_type == chess.KING:
        lue = [int(ph * ROI_MILIEU[i] + (1 - ph) * ROI_FINALE[i]) for i in range(64)]
    else:
        lue = TABLES[piece.piece_type]
    return tuple(
        lue[chess.square_mirror(square) if piece.color == chess.WHITE else square]
        for square in chess.SQUARES
    )


def valeur_table(board: chess.Board, square: int, ph: Optional[float] = None) -> int:
    """Ce que la piece posee sur `square` gagne (ou perd) par sa seule position.

    Le signe est donne du point de vue de *son camp* : un cavalier noir dans un
    coin affiche -50, comme un cavalier blanc dans un coin.
    """
    piece = board.piece_at(square)
    if piece is None:
        return 0
    if ph is None:
        ph = phase(board)
    return table_de(piece, ph)[square]


def _termes(board: chess.Board, config: EvalConfig, ph: float) -> dict:
    return {
        "tables": _tables(board, ph) if config.tables else 0,
        "pions": _structure_pions(board) if config.pions else 0,
        "roi": _securite_roi(board, ph) if config.roi else 0,
        "mobilite": _mobilite(board) if config.mobilite else 0,
    }


def detail(board: chess.Board, config: EvalConfig = DEFAUT) -> dict:
    """Le score decompose, du point de vue des blancs.

    Renvoie les quatre termes positionnels, le materiel, leur somme, et la
    phase de la partie. C'est exactement ce que le moteur additionne : la
    somme des cles positionnelles vaut `positional(board, config)`.
    """
    ph = phase(board)
    parts = _termes(board, config, ph)
    parts["position"] = sum(parts[cle] for cle, _, _ in TERMES)
    parts["materiel"] = material(board)
    parts["total"] = parts["materiel"] + parts["position"]
    parts["phase"] = ph
    return parts


def apport(board: chess.Board, square: int, config: EvalConfig = DEFAUT,
           ph: Optional[float] = None) -> dict:
    """Ce que la piece de `square` rapporte a son camp, terme par terme.

    On le mesure de la facon la plus honnete qui soit : on retire la piece du
    plateau et on regarde ce que le score perd. La phase reste celle du vrai
    plateau, sinon retirer une dame changerait la table du roi et fausserait
    la comparaison.

    Attention : ces apports **ne s'additionnent pas** exactement au total. Deux
    pions doubles se penalisent mutuellement, donc chacun porte toute la
    penalite. C'est normal, et c'est justement ce qu'il faut voir : un terme
    d'evaluation parle de la position entiere, pas d'une piece isolee.
    """
    piece = board.piece_at(square)
    if piece is None:
        return {}
    if ph is None:
        ph = phase(board)
    avant = _termes(board, config, ph)
    board.remove_piece_at(square)
    try:
        apres = _termes(board, config, ph)
    finally:
        board.set_piece_at(square, piece)
    signe = 1 if piece.color == chess.WHITE else -1
    return {cle: signe * (avant[cle] - apres[cle]) for cle in avant}


def nom_phase(ph: float) -> str:
    """Ouverture, milieu de partie ou finale, pour l'affichage."""
    if ph >= 0.75:
        return "ouverture"
    if ph >= 0.25:
        return "milieu de partie"
    return "finale"
