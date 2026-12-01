"""Fabrique des captures terminal en 1920x1080 a partir de la vraie sortie des scripts.

    python tools/term_shots.py [dossier_de_sortie] [prefixe ...]
    python tools/term_shots.py shots 40_ 41_     # seulement ces captures

Chaque scene lance reellement la commande, recupere sa sortie et la dessine
dans une fenetre de terminal. Rien n'est ecrit a la main : si le code change,
on relance et toutes les images sont a jour.
"""

import os
import subprocess
import sys
import textwrap

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "shots")

CANVAS = (1920, 1080)
BACKDROP = (14, 16, 20)
WINDOW_BG = (13, 17, 23)
TITLE_BG = (22, 27, 34)
BORDER = (48, 54, 65)
TEXT = (214, 219, 226)
DIM = (125, 133, 147)
PROMPT = (121, 192, 255)
COMMAND = (255, 255, 255)
DOTS = ((255, 95, 86), (255, 189, 46), (39, 201, 63))

SHELL_PROMPT = "PS C:\\Users\\cheun\\Projets\\Chess_IA_Project>"
MONO = "consolas,dejavusansmono,liberationmono,couriernew,monospace"

SCENES = [
    {
        "name": "10_bases.png",
        "title": "python-chess fait deja tout : les regles, les coups legaux, la notation",
        "cmd": ["examples/00_bases.py"],
    },
    {
        "name": "11_partie_aleatoire.png",
        "title": "Huit lignes suffisent pour une partie complete... epouvantable",
        "cmd": ["examples/01_partie_aleatoire.py"],
    },
    {
        "name": "12_terminal_jouable.png",
        "title": "chess_project.py : la partie devient jouable, et on affronte le moteur",
        "cmd": ["chess_project.py", "--delay", "0", "--seed", "3", "--no-log"],
        "inputs": ["e4", "Nf3", "Bc4", "quit"],
        "prompt": "Ton coup > ",
        "drop": 8,
        "limit": 30,
    },
    {
        "name": "13_chronometre.png",
        "title": "Le chronometre : chaque coup mesure, chaque partie archivee en CSV",
        "cmd": ["chess_project.py", "--white", "random", "--black", "random",
                "--delay", "0", "--seed", "42"],
        "tail": 18,
    },
    {
        "name": "16_banc_essai.png",
        "title": "Le banc d'essai : ce que coute un coup, moteur par moteur",
        "cmd": ["tools/bench.py", "--resume"],
        "tail": 30,
    },
    {
        "name": "17_elagage.png",
        "title": "Meme score, beaucoup moins de travail : l'effet de l'elagage et du tri",
        "cmd": ["tools/pruning.py"],
        "tail": 20,
    },
    {
        "name": "18_tactiques.png",
        "title": "Ce que chaque version sait trouver, sans connaitre aucun motif",
        "cmd": ["tools/tactics.py"],
        "largeur": 122,
        "tail": 22,
    },
    {
        "name": "15_minimax_terminal.png",
        "title": "Profondeur 3 : 35 000 positions par coup, et ca se sent",
        "cmd": ["chess_project.py", "--white", "minimax3", "--black", "greedy",
                "--delay", "0", "--seed", "3", "--no-log"],
        "drop": 8,
        "limit": 30,
    },
    {
        "name": "33_cout_des_termes.png",
        "title": "Ce que coute chaque terme d'evaluation, mesure un par un",
        "cmd": ["tools/terms.py"],
        "largeur": 100,
        "tail": 22,
    },
    {
        "name": "40_horizon.png",
        "title": "L'effet d'horizon : la derniere position evaluee est-elle calme ?",
        "cmd": ["tools/horizon.py"],
        "largeur": 118,
        "tail": 36,
    },
    {
        "name": "41_iteratif.png",
        "title": "Recommencer a chaque profondeur ne coute presque rien",
        "cmd": ["tools/iteratif.py"],
        "largeur": 96,
        "tail": 26,
    },
    {
        "name": "42_tactiques_parties.png",
        "title": "Seize positions tirees de nos parties : la quiescence les trouve toutes",
        "cmd": ["tools/tactics.py", "--parties", "random", "greedy", "minimax2", "ab3",
                "ab4", "pos3", "pos4", "qs3", "it10k"],
        "largeur": 128,
        "tail": 28,
    },
    {
        "name": "43_zobrist.png",
        "title": "Une empreinte par position : le hachage de Zobrist, verifie",
        "cmd": ["tools/transposition.py", "zobrist"],
        "largeur": 96,
        "tail": 20,
    },
    {
        "name": "44_transposition.png",
        "title": "La meme reflexion, pour moitie moins de positions",
        "cmd": ["tools/transposition.py", "table", "budgets"],
        "largeur": 100,
        "tail": 34,
    },
    {
        "name": "14_tournoi.png",
        "title": "Glouton v1 contre Random v0 : le chiffre de fin d'episode",
        "cmd": ["tools/arena.py", "greedy", "random", "-n", "100"],
        "tail": 18,
    },
]


def run(scene):
    """Lance la commande et renvoie la sortie, avec la saisie reinjectee."""
    inputs = scene.get("inputs") or []
    process = subprocess.run(
        [sys.executable] + scene["cmd"],
        cwd=ROOT,
        input="\n".join(inputs) + ("\n" if inputs else ""),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    output = process.stdout
    prompt = scene.get("prompt")
    if prompt and inputs:
        # input() n'affiche pas ce qui vient d'un tube : on remet la frappe
        # apres chaque invite pour que la capture ressemble a une vraie session.
        parts = output.split(prompt)
        woven = parts[0]
        for index, part in enumerate(parts[1:]):
            typed = inputs[index] if index < len(inputs) else ""
            woven += prompt + typed + "\n" + part
        output = woven
    return output.replace("\r\n", "\n").rstrip("\n")


def lines_of(scene):
    command = "python " + " ".join(scene["cmd"])
    largeur = scene.get("largeur", 96)
    body = []
    for raw in run(scene).split("\n"):
        # une ligne tres longue (la liste des coups en PGN) ferait retrecir
        # toute la police : on la replie plutot. Les tableaux larges ont droit
        # a une limite plus haute, sinon ils sont coupes en deux.
        if len(raw) <= largeur:
            body.append(raw)
        else:
            body.extend(textwrap.wrap(raw, largeur, subsequent_indent="   ") or [""])
    truncated = False
    drop = scene.get("drop")
    if drop:
        body = body[drop:]
        truncated = True
    tail = scene.get("tail")
    if tail and len(body) > tail:
        body = body[-tail:]
        # on repart sur une ligne vide pour ne pas couper un plateau en deux
        for index, text in enumerate(body):
            if not text.strip():
                body = body[index + 1:]
                break
        truncated = True
    limit = scene.get("limit")
    if limit and len(body) > limit:
        body = body[:limit]
        truncated = True
    return command, (["   [...]"] + body if truncated else body)


def pick_font(command, body):
    """Choisit la plus grande taille qui rentre dans 1920x1080."""
    columns = max([len(command) + len(SHELL_PROMPT) + 1] + [len(l) for l in body]) + 2
    rows = len(body) + 2
    path = pygame.font.match_font(MONO) or pygame.font.match_font("dejavusans")
    for size in range(26, 10, -1):
        font = pygame.font.Font(path, size)
        char = font.size("M")[0]
        line = font.get_linesize()
        if char * columns + 56 <= 1760 and line * rows + 56 + 44 <= 940:
            return font, char, line, columns, rows
    font = pygame.font.Font(path, 11)
    return font, font.size("M")[0], font.get_linesize(), columns, rows


def render(scene, path):
    command, body = lines_of(scene)
    font, char, line, columns, rows = pick_font(command, body)

    width = min(1760, max(900, char * columns + 56))
    height = line * rows + 56 + 44
    surface = pygame.Surface(CANVAS)
    surface.fill(BACKDROP)

    window = pygame.Rect(0, 0, width, height)
    window.center = (CANVAS[0] // 2, CANVAS[1] // 2 + 10)

    shadow = pygame.Surface((window.width + 60, window.height + 60), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (0, 0, 0, 110), shadow.get_rect(), border_radius=24)
    surface.blit(shadow, (window.x - 30, window.y - 22))

    pygame.draw.rect(surface, WINDOW_BG, window, border_radius=12)
    bar = pygame.Rect(window.x, window.y, window.width, 44)
    pygame.draw.rect(surface, TITLE_BG, bar, border_top_left_radius=12, border_top_right_radius=12)
    pygame.draw.rect(surface, BORDER, window, width=1, border_radius=12)
    for index, color in enumerate(DOTS):
        pygame.draw.circle(surface, color, (bar.x + 26 + index * 22, bar.centery), 7)

    title_font = pygame.font.Font(pygame.font.match_font("segoeui,dejavusans") or None, 19)
    label = title_font.render(scene["title"], True, DIM)
    surface.blit(label, label.get_rect(center=(bar.centerx + 40, bar.centery)))

    x, y = window.x + 28, window.y + 44 + 14
    prompt = font.render(SHELL_PROMPT, True, PROMPT)
    surface.blit(prompt, (x, y))
    surface.blit(font.render(" " + command, True, COMMAND), (x + prompt.get_width(), y))
    y += line

    for text in body:
        surface.blit(font.render(text, True, DIM if text.strip() == "[...]" else TEXT), (x, y))
        y += line

    pygame.image.save(surface, path)
    print("->", os.path.basename(path), "(%d lignes, police %d)" % (len(body), font.get_height()))


def main():
    pygame.init()
    pygame.display.set_mode((10, 10))
    os.makedirs(OUT, exist_ok=True)
    # python tools/term_shots.py shots 40_ 41_ : seulement les scenes dont le
    # nom commence ainsi (tout relancer prend plusieurs minutes).
    filtres = sys.argv[2:]
    for scene in SCENES:
        if filtres and not any(scene["name"].startswith(f) for f in filtres):
            continue
        render(scene, os.path.join(OUT, scene["name"]))


if __name__ == "__main__":
    main()
