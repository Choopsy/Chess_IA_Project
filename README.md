# Chess_IA_Project

Construire, étape par étape, une IA capable de réfléchir et de jouer aux échecs —
et filmer chaque étape pour une série YouTube.

Chaque étape = un moteur qui bat le précédent, et une vidéo qui explique pourquoi.

| # | Étape | Moteur | État |
|---|-------|--------|------|
| 1 | Le socle : plateau, boucle de jeu, moteur aléatoire | `Random v0` | ✅ |
| 2 | L'interface : fenêtre, panneau de réflexion, chronomètre, navigation | — | ✅ |
| 3 | Évaluation matérielle + choix glouton (profondeur 1) | `Glouton v1` | ✅ |
| 4 | Minimax / négamax : elle anticipe l'adversaire | `Minimax v2 · P2` et `· P3` | ✅ |
| 5 | Élagage alpha-bêta + tri des coups (MVV-LVA) | `Alphabêta v3 · P3/P4/P5` | ✅ |
| 6 | Évaluation positionnelle : piece-square tables, pions, roi, mobilité | `Positionnel v4 · P3/P4` | ✅ |
| 7 | Recherche quiescente + approfondissement itératif, budget en positions ou en secondes | `Quiescence v5 · P3`, `Itératif v5 · 10k/50k/1 s/3 s` | ✅ |
| 8 | Table de transposition (Zobrist), killer moves, history heuristic | `Transposition v6 · 10k/50k/1 s/3 s` | ✅ |
| 9 | Mesure de la force : tournois, Elo, matchs contre Stockfish | `Stockfish · 1400/1700/2000` (étalons) | ✅ |
| 10 | Protocole UCI : brancher le moteur sur un vrai GUI, sur Lichess | `Transposition v6 · pendule`, `uci.py`, bot Lichess | 🔧 UCI prêt, bot à brancher |
| 11 | Deep learning : réseau d'évaluation, MCTS façon AlphaZero | | à venir |

## Installation

```bash
pip install -r requirements.txt
python tools/smoke_test.py      # doit finir par « Tout est vert. »
```

**Facultatif, pour l'étape 9 : Stockfish.** Télécharge la version Windows sur
[stockfishchess.org](https://stockfishchess.org/download/) et pose l'exécutable
dans un dossier `stockfish/` à la racine du projet (n'importe où dedans : le
projet cherche un fichier dont le nom commence par `stockfish`). Tu peux aussi
indiquer son chemin dans la variable d'environnement `STOCKFISH_PATH`. Le
dossier est dans le `.gitignore` : on ne versionne pas un binaire.

Sous **WSL**, le `.exe` Windows fonctionne tel quel : WSL sait lancer les
exécutables Windows. Si une version Linux de Stockfish est aussi dans le
dossier, elle passe en premier.

Pour vérifier en deux secondes que Stockfish répond :

```bash
python -c "import chess, engine; print(engine.Stockfish1400().choose_move(chess.Board()))"
```

Sans lui, tout le reste fonctionne : les trois étalons Stockfish restent dans la
liste des moteurs mais refusent de jouer en expliquant où le mettre.

---

## Tourner la vidéo

**Avant d'enregistrer**, régénère tout depuis le code actuel — comme ça aucune
image ni aucun chiffre n'est périmé :

```bash
python tools/smoke_test.py      # les vérifications passent
python tools/term_shots.py      # captures terminal 1920x1080 -> shots/
python tools/screenshots.py     # captures de l'interface     -> shots/
```

### Épisode 1 — le socle

```bash
python examples/00_bases.py                                     # python-chess fait déjà tout
python examples/01_partie_aleatoire.py                          # une partie complète en 8 lignes
python chess_project.py --delay 0 --seed 3                      # la partie devient jouable
python chess_project.py --white random --black random --delay 0 --seed 42
```

La dernière finit par un mat au coup 51, avec le résumé chronométré : c'est ta
transition vers « maintenant, il faut qu'elle réfléchisse ».

### Épisode 2 — l'interface

```bash
python play_gui.py                                              # toi contre Random v0
python play_gui.py --white random --black random --think 0.4    # démo automatique
```

À montrer à l'écran, dans cet ordre : jouer un coup à la souris, cliquer sur un
nom de joueur pour changer d'adversaire en pleine partie, reculer avec `←` puis
cliquer un coup dans la liste, et enfin ouvrir `logs/parties.csv`.

### Épisode 3 — la valeur des pièces

```bash
python play_gui.py --black greedy --fen "rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1"
python play_gui.py --black greedy --fen "rnbqkbnr/pppp1ppp/8/4p3/5PP1/8/PPPPP2P/RNBQKBNR b KQkq - 0 2"
python play_gui.py --black greedy --fen "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"
python tools/arena.py greedy random -n 100
```

Dans l'ordre : il ramasse la dame, il trouve le mat en un, il tombe dans le
piège — puis le chiffre de fin d'épisode. Le détail de chaque position est plus
bas, dans « Positions de démonstration ».

### Épisode 10 — elle sort de chez elle

```bash
printf 'uci\nposition startpos\ngo wtime 60000 btime 60000\nquit\n' | python uci.py
python3 lichess-bot.py                         # dans le dossier lichess-bot, une fois le compte BOT prêt
```

La première commande montre le protocole à nu : on parle au moteur comme un
logiciel d'échecs le ferait. La seconde le met en ligne. À filmer : la
première partie contre un inconnu, et le classement Lichess qui bouge.

### Épisode 8 — elle se souvient

```bash
python tools/transposition.py zobrist           # l'empreinte, vérifiée contre la référence
python tools/transposition.py table             # la même réflexion pour moitié moins de positions
python tools/transposition.py partie            # en partie, à budget égal
python play_gui.py --black tt3s                 # trois secondes par coup, avec mémoire
```

La démonstration à l'écran : le panneau de réflexion affiche maintenant la part
des positions **retrouvées** dans la table pendant que le moteur cherche.

### Épisode 7 — elle ne s'arrête plus au milieu d'un échange

```bash
python tools/horizon.py                         # l'effet d'horizon, chiffré
python play_gui.py --white pos3 --black human --seed 1 --fen "r1bqkb1r/pp1p1ppp/2n2n2/4p3/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6"
python play_gui.py --white qs3 --black human --seed 1 --fen "r1bqkb1r/pp1p1ppp/2n2n2/4p3/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6"
python tools/iteratif.py                        # recommencer ne coûte presque rien
python tools/tactics.py --parties               # 16 tactiques tirées de nos parties
python play_gui.py --black it3s                 # trois secondes par coup, contre toi
```

Les deux `play_gui.py` sont la démonstration de l'épisode : la même sicilienne.
Regarde la variante dans le panneau. `Positionnel v4` annonce `Nxc6 bxc6 Qxd7+`
et croit gagner une dame ; `Quiescence v5` annonce `Nxc6 dxc6 Bc4`, et son
évaluation est calme.

### Épisode 6 — elle regarde où sont les pièces

```bash
python tools/tables_shot.py                     # la carte des tables
python tools/terms.py                           # le coût de chaque terme
python play_gui.py --white pos3 --black ab3 --fen "8/8/8/4k3/8/8/8/K5Q1 w - - 0 1"
python tools/arena.py pos3 ab3 -n 100           # le gain, en 25 minutes
```

La troisième commande est la démonstration de l'épisode : la même finale, dame
contre roi nu. `Alphabêta v3` n'arrive pas à mater, `Positionnel v4` le fait en
dix-neuf coups.

### Épisode 5 — elle arrête de perdre son temps

```bash
python tools/pruning.py                         # les trois variantes comparées
python tools/tree_shot.py                       # les deux arbres, avec et sans élagage
python tools/tactics.py                         # le tableau des tactiques
python play_gui.py --black ab4                  # la profondeur 4 devient jouable
python tools/arena.py ab3 minimax3 -n 2         # même force, sept fois plus vite
```

### Épisode 4 — elle anticipe

```bash
python play_gui.py --black minimax2 --fen "rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1"
python play_gui.py --black minimax3             # la recherche devient visible
python tools/bench.py                           # le coût d'un coup, moteur par moteur
python tools/arena.py minimax2 greedy -n 100    # le chiffre de fin d'épisode
python tools/tree_shot.py                       # le schéma de l'arbre
```

La première commande rejoue la position du piège de l'épisode 3 : Minimax joue
`Qb6` là où Glouton jouait `Qxc2`. Le schéma de l'arbre explique pourquoi.

---

## Jouer

### Interface graphique

```bash
python play_gui.py --black tt3s                 # tu joues les blancs contre Transposition v6, 3 s par coup
python play_gui.py --black it3s                 # ... ou contre Itératif v5, 3 s par coup
python play_gui.py --black qs3                  # ... ou contre Quiescence v5 · P3
python play_gui.py --black pos4                 # ... ou contre Positionnel v4 · P4
python play_gui.py --black ab4                  # ... ou contre Alphabêta v3 · P4
python play_gui.py --black minimax2             # ... ou contre Minimax v2 · P2
python play_gui.py --black minimax3             # ... ou contre la profondeur 3, plus lente
python play_gui.py --black greedy               # ... ou contre Glouton v1
python play_gui.py                              # ... ou contre Random v0
python play_gui.py --black human --white random # tu joues les noirs
python play_gui.py --white random --black random --think 0.4   # démo automatique
python play_gui.py --replay parties.pgn         # revoir une partie enregistrée
python play_gui.py --fullscreen                 # vrai plein écran
python play_gui.py --list-engines               # les moteurs disponibles
```

À la souris : clique une pièce puis sa destination, ou fais-la glisser.
**Clique sur un nom de joueur** pour changer de moteur, même en pleine partie.
**Clique un coup de la liste** pour revenir à cette position.
Tu peux aussi **déposer un fichier `.pgn` sur la fenêtre** pour le rejouer.

Au clavier : `N` nouvelle partie, `U` annuler, `F` retourner le plateau,
`P` la page des parties, `S` les statistiques, `T` les tournois, `E` le mode évaluation, flèches gauche/droite pour
naviguer coup par coup, `Début` / `Fin` pour les extrémités, `Échap`
désélectionner ou revenir en arrière.

**Les pages sont en haut à droite** : Parties, Stats et Tournoi, chacune avec
sa touche. Le panneau ne garde que les actions sur la partie en cours.

**La fenêtre s'ouvre presque pleine écran** et se redimensionne librement : le
plateau, les pièces et le panneau se recalculent à chaque changement de taille.
`--fullscreen` ouvre en vrai plein écran.

### La page des parties

L'onglet **Parties**, en haut à droite (ou la touche `P`), ouvre la liste de tout ce qui a été
joué. Clique une ligne pour recharger la partie et la dérouler coup par coup,
clique l'étoile pour la garder de côté. Deux filtres : les favoris, et le moteur
impliqué.

Elle se construit à partir de `logs/` : l'index donne la liste, le journal
détaillé de chaque partie donne les coups. **Toutes tes parties passées y
apparaissent donc rétroactivement**, y compris celles jouées en terminal.

Une partie dont le journal a disparu est marquée `journal manquant` et ne peut
pas être rejouée. La croix en bout de ligne la retire (un clic arme, un second
confirme), et le bouton **Nettoyer** retire d'un coup toutes les parties
illisibles. Rien n'est détruit : les journaux partent dans `logs/corbeille/`.

### La page des statistiques

L'onglet **Stats** (ou la touche `S`) ouvre quatre vues, une par question.
Les flèches passent de l'une à l'autre, `R` relit les journaux sans quitter.

**Classement** — l'Elo de chaque moteur, ajusté sur **tous** les duels à la
fois. Clique un en-tête pour trier. Survole une ligne pour son bilan, et pour
savoir d'où vient son chiffre.

![Le classement](shots/34_statistiques.png)

**Duels** — qui a joué contre qui. Bleu : la ligne domine. Rouge : elle subit.
Les cases `jamais` sont là pour être vues : deux moteurs qui ne se sont jamais
rencontrés ne se comparent pas directement.

![La matrice des duels](shots/35_duels.png)

**Coût / force** — chaque moteur placé selon son Elo et son temps par coup.
L'axe horizontal est **logarithmique**, et il le faut : les moteurs vont de
0,1 ms à 3 s par coup, quatre ordres de grandeur. En échelle linéaire, six
moteurs sur sept seraient collés contre l'axe.

![La carte coût/force](shots/36_cout_force.png)

**Mes parties** — ton bilan contre chaque moteur : victoires, nulles,
défaites, ton temps de réflexion face au sien.

La page ne calcule rien elle-même : tout est dans `stats.py`, qui se teste sans
ouvrir de fenêtre.

Le plateau s'oriente toujours du côté de l'humain ; avec deux moteurs, du côté
des blancs.

En fin de partie, un panneau annonce le résultat et le bilan des deux camps —
coups joués, temps par coup, positions examinées — avec trois boutons :
**Nouvelle partie**, **Revoir** (qui rembobine au premier coup) et **Fermer**.
`Échap` ou un clic à côté l'écartent.

### La page Tournoi

L'onglet **Tournoi** (ou la touche `T`) permet de lancer et de suivre un
tournoi sans ouvrir de terminal.

**Préparer.** Coche les moteurs (ou un groupe d'un clic : les rapides, les
nôtres, les étalons Stockfish), règle le nombre de parties par duel ou le
budget de temps, le nombre de **parties simultanées**, la limite de coups et la
durée maximale. Le **programme** se calcule en direct : duels, parties déjà au
dossier, parties à jouer et durée estimée, d'après le dernier calibrage et sans
rien mesurer.

![Préparer un tournoi](shots/37_tournoi_preparer.png)

**Suivre.** La progression d'ensemble et le temps restant, chaque duel avec son
score qui monte, et un **mini-plateau** qui montre une partie en train de se
jouer (les flèches `<` `>` passent d'une partie à l'autre). Le mini-plateau
s'allume et s'éteint à tout moment. **Pause** (ou `Espace`) n'engage plus de
nouvelle partie ; **Arrêter** (deux clics) laisse finir celles en cours puis
s'arrête proprement.

![Suivre un tournoi](shots/38_tournoi_suivre.png)

**Le tournoi tourne dans son propre processus.** La fenêtre reste fluide, tu
peux jouer une partie pendant qu'il tourne, et même **fermer l'application** :
il continue, et la page le retrouve à la réouverture. Il écrit son état dans
`logs/tournoi_en_cours.json`, que la page relit deux fois par seconde.

**Bilan.** À la fin, ou après un arrêt : les résultats duel par duel, un bouton
vers les statistiques, et **Reprendre la suite** qui relance là où on s'était
arrêté, sans rejouer une seule partie.

**La file d'attente.** Pendant un tournoi, **Préparer le suivant** ouvre
l'écran de préparation : le bouton devient **Ajouter à la file**. Le tournoi
suivant démarre tout seul quand le premier est **terminé**. Un seul tournoi à
la fois sur le processeur, mais on peut enchaîner une soirée sans rester
devant. **Arrêter arrête tout** : la file reste en attente, et le bouton
**Lancer la file** la redémarre quand tu veux. Un tournoi en file n'est pas figé
au moment de l'ajout : son programme est recalculé au démarrage, d'après ce qui
a déjà été joué entre-temps.

Chaque tournoi en attente est un petit fichier dans `logs/file_tournois/`, et
non une liste partagée dans un seul fichier. L'application qui ajoute et le
tournoi qui retire ne peuvent donc jamais s'écraser l'un l'autre.

**La charge.** En haut de l'écran de suivi, **Parties simultanées** se règle
pendant le tournoi. Baisser soulage la machine dès que les parties en cours se
terminent ; on peut remonter jusqu'au réglage choisi au lancement. Par défaut,
c'est la **moitié des cœurs** : chacun de nos moteurs occupe un cœur à 100 %.

![Le bilan](shots/39_tournoi_bilan.png)

### Version terminal

Pratique pour débugger, scripter, et filmer le code plutôt que l'interface.

```bash
python chess_project.py --pgn parties.pgn
python chess_project.py --white random --black random --delay 0 --seed 42
```

Coups en notation SAN (`e4`, `Nf3`, `O-O`) ou UCI (`e2e4`), plus les commandes
`moves`, `board`, `fen`, `undo`, `help`, `quit`.

### Options communes

| Option | Effet |
|--------|-------|
| `--white` / `--black` | `human` ou la clé d'un moteur (`random`, `greedy`) |
| `--fen "..."` | partir d'une position précise |
| `--seed 7` | partie reproductible à l'identique devant la caméra |
| `--no-log` | ne rien archiver dans `logs/` (la partie n'apparaît pas dans l'historique) |
| `--list-engines` | lister les moteurs et quitter |
| `--think 0.4` | *(interface)* durée minimale d'un coup du moteur |
| `--replay f.pgn` | *(interface)* charger une partie à revoir |
| `--delay 0` | *(terminal)* pause avant le coup du moteur |
| `--pgn f.pgn` | *(terminal)* ajouter la partie à un fichier PGN |

---

## Positions de démonstration

Toutes vérifiées automatiquement par `tools/smoke_test.py` : si un jour le
moteur change d'avis, les tests le disent avant la caméra.

| Ce qu'on montre | Coup attendu | FEN |
|-----------------|--------------|-----|
| Il ramasse la dame gratuite | `exd4` | `rnbqkbnr/pppp1ppp/8/4p3/3Q4/8/PPP1PPPP/RNB1KBNR b KQkq - 0 1` |
| Il trouve le mat en un | `Qh4#` | `rnbqkbnr/pppp1ppp/8/4p3/5PP1/8/PPPPP2P/RNBQKBNR b KQkq - 0 2` |
| Il préfère mater que prendre la dame | `Re1#` | `r5k1/4r3/8/8/Q7/8/5PPP/6K1 b - - 0 1` |
| **Sa limite** : il gagne un pion et perd sa dame | `Qxc2` | `rnb1kbnr/pppp1ppp/8/8/8/1q6/PPPPPPPP/RNBQKBNR b KQkq - 0 1` |

```bash
python play_gui.py --black greedy --fen "<la FEN>"
```

Pour l'étape 7, la démonstration est dans le panneau plutôt que dans le coup
joué : sur la sicilienne `r1bqkb1r/pp1p1ppp/2n2n2/4p3/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6`,
avec la graine 1, `Positionnel v4 · P3` annonce `Nxc6 bxc6 Qxd7+` et
`Quiescence v5 · P3` annonce `Nxc6 dxc6 …`. Vérifié aussi par le test.

---

## Chronométrage et journaux

Chaque partie laisse deux traces dans `logs/`.

**Le détail, un fichier par partie** — une ligne par coup :

```
blancs;noirs;ply;coup;camp;joueur;san;uci;secondes;noeuds;profondeur;evaluation;noeuds_par_seconde
Humain;Glouton v1;2;1;noirs;Glouton v1;e5;e7e5;0.0012;20;1;0.00;16667
```

Les noms des deux camps sont répétés sur chaque ligne : on peut concaténer
autant de fichiers qu'on veut sans perdre l'affiche. Si tu changes de moteur en
pleine partie, les coups déjà joués gardent le nom de l'ancien.

**L'index, `logs/parties.csv`** — une ligne par partie terminée, c'est le
tableau qui dit qui a gagné :

```
horodatage;blancs;noirs;resultat;vainqueur;raison;coups;temps_moyen_blancs;temps_moyen_noirs;noeuds_blancs;noeuds_noirs;journal
2026-09-16 15:54;Glouton v1;Random v0;1-0;Glouton v1;echec et mat;90;0.0011;0.0000;2992;733;...csv
```

Une partie abandonnée y figure aussi, avec `partie interrompue` comme vainqueur :
que tu fermes la fenêtre, que tu tapes `quit` ou que tu relances une partie,
rien ne se perd. La colonne `fen_initiale` permet de rejouer une partie même si
elle est partie d'une position personnalisée.

Les parties mises en favori sont listées dans `logs/favoris.txt`, un simple
fichier texte : l'index reste en écriture seule, jamais réécrit pendant que tu
joues.

La fenêtre affiche en direct le temps du dernier coup et la moyenne du moteur,
et un résumé tombe en fin de partie :

```
Glouton v1 : 90 coups, 1.12 ms en moyenne (max 1.87 ms au coup 81), 2 992 noeuds soit 29 683/s
```

C'est la donnée qui permettra, à la fin de la série, de tracer la courbe
« temps de réflexion et force du moteur, épisode après épisode ».

---

## Mesurer un moteur

### Le tournoi en parallèle, en terminal

```bash
python tools/tournoi.py --moteurs ab3,ab4,pos3,sf1400 -j 3   # 3 parties à la fois
python tools/tournoi.py --moteurs ab3,sf1400 --liste          # le programme, sans jouer
python tools/tournoi.py --suivre                              # suit un tournoi déjà lancé
python tools/tournoi.py --pause | --reprendre | --arreter     # le pilote
python tools/tournoi.py --charge 1                            # moins de parties à la fois
python tools/tournoi.py --moteurs ab3,sf1400 --ajouter        # met un tournoi en file
python tools/tournoi.py --voir-file                           # la file d'attente
python tools/tournoi.py --file                                # joue toute la file
```

C'est **le même moteur de tournoi que la page Tournoi**, et le même fichier
d'état : un tournoi lancé depuis l'application se suit ici avec `--suivre`, et
inversement. `-j` vaut par défaut la moitié des cœurs.

Ctrl+C une fois : plus aucune partie n'est engagée et celles en cours se
terminent. Deux fois : on coupe net.

Trois garanties, vérifiées par le smoke test :

- **le parallèle ne change rien aux résultats.** Deux parties à la fois
  rejouent exactement les mêmes parties qu'`arena.py`, une à la fois : chaque
  partie a sa graine, quel que soit le processus qui la joue ;
- **une reprise ne rejoue rien.** Elle continue avec la graine suivante ;
- **rien n'est jamais écrasé.** Deux tournois lancés dans la même minute
  avaient le même nom de fichier, et le second effaçait le premier. Les fichiers
  sont désormais créés en mode exclusif, avec `-2`, `-3`… au besoin.

### Tous contre tous : la ligue

```bash
python tools/ligue.py --liste            # le programme et les estimations, sans rien jouer
python tools/ligue.py --palier 1         # random, greedy, minimax2 : quelques minutes
python tools/ligue.py --palier 2         # + ab3, pos3, ab4, minimax3 : environ trois heures
python tools/ligue.py --max-minutes 120  # tout, du moins cher au plus cher, arrêt à deux heures
```

Elle **chronomètre chaque moteur sur ta machine** avant de commencer, en déduit
le coût de chaque duel, et joue du moins cher au plus cher. Le calibrage est
conservé dans `logs/vitesses.csv` : c'est la seule mesure de vitesse disponible
pour **tous** les moteurs, y compris ceux qu'on n'a jamais joués à la main.

Le nombre de parties s'adapte au temps alloué (`--budget`, 10 minutes par duel
par défaut) : entre 20 et 300. Deux moteurs rapides en jouent 300 en une minute,
deux moteurs de profondeur 5 en jouent 20 en une demi-heure. La marge d'erreur
d'un Elo varie en 1/√n : quadrupler les parties la divise par deux.

**Elle est reprenable, et sans doublon.** Chaque duel compte les parties déjà
au dossier et ne joue que ce qui manque — avec une **graine neuve**. `arena.py`
dérive ses graines du numéro de partie : relancer un duel avec la graine par
défaut rejouerait les mêmes parties, à l'identique. Elles gonfleraient le jeu de
données sans rien y ajouter, et la précision affichée serait fausse.

Chaque duel passe par `arena.py` et produit un `logs/tournoi_*.csv` ordinaire.
La page **Statistiques** les lit directement.

### Un duel à la fois

```bash
python tools/arena.py greedy random --games 100     # le score d'un moteur contre un autre
python tools/arena.py ab4 minimax3 -n 100           # plusieurs heures : suivi en direct
python tools/arena.py greedy random --no-csv        # sans écrire de détail
```

Les couleurs sont alternées et chaque partie a sa propre graine : le tournoi est
reproductible à l'identique.

Pendant qu'il tourne, une barre de progression donne la partie en cours, le
score courant, le temps écoulé et le temps restant estimé :

```
  Alphabêta v3 · P4  35 - 1  Minimax v2 · P3  (2 nulles)  [##########......]   38/100   ~39 min restant
```

Les deux moteurs sont rappelés dans la ligne, avec le score entre eux : même en
revenant deux heures plus tard, tu vois tout de suite qui s'affronte et où en
est le match. La barre s'adapte à la largeur de la fenêtre et disparaît plutôt
que de faire déborder la ligne.

**Le détail est écrit au fil de l'eau** dans `logs/tournoi_<date>_<a>_vs_<b>.csv` :
le fichier existe dès la première partie et se remplit ligne par ligne, donc on
peut l'ouvrir pendant le tournoi. Un `Ctrl+C` affiche le résumé des parties déjà
jouées et ne fait rien perdre. La version complète — Elo avec marge d'erreur,
matchs contre Stockfish — arrivera à l'étape 9.

L'autre moitié de la mesure, c'est le coût :

```bash
python tools/bench.py                    # tous les moteurs
python tools/bench.py minimax2 minimax3  # seulement ceux-là
```

Un coup demandé sur quatre positions types, et pour chacun : positions
examinées, temps, vitesse. À relancer à chaque épisode. `--resume` n'affiche que
les moyennes.

```bash
python tools/pruning.py        # ce que coûtent l'élagage et le tri des coups
python tools/tactics.py        # ce que chaque version sait trouver
python tools/terms.py          # ce que coûte chaque terme d'évaluation
```

`pruning.py` vérifie aussi que les trois variantes rendent **le même score** :
c'est la preuve que l'élagage ne change pas le jeu.

```
Random v0                  29 positions      0.14 ms   216 386 positions/s
Glouton v1                 29 positions      1.20 ms    24 693 positions/s
Minimax v2 · P2           622 positions        15 ms    41 259 positions/s
Minimax v2 · P3        20 100 positions       449 ms    44 717 positions/s
```

---

## Les captures dans `shots/`

| Fichier | Ce qu'il montre |
|---------|-----------------|
| `10_bases.png` | python-chess connaît déjà les règles et la notation |
| `11_partie_aleatoire.png` | une partie complète au hasard, en huit lignes |
| `12_terminal_jouable.png` | tu tapes `e4`, le moteur répond en 0,06 ms |
| `13_chronometre.png` | fin de partie : mat au coup 51 et résumé chronométré |
| `14_tournoi.png` | Glouton v1 contre Random v0, 100 parties |
| `15_minimax_terminal.png` | profondeur 3 en terminal : 35 000 positions par coup |
| `16_banc_essai.png` | le tableau du banc d'essai, tous moteurs confondus |
| `20_arbre_minimax.png` | l'arbre de recherche : pourquoi `Qxc2` est rejeté |
| `25_arbre_elague.png` | le même arbre, avec les branches coupées — superposable au précédent |
| `17_elagage.png` | minimax, élagage, élagage+tri sur les mêmes positions |
| `18_tactiques.png` | le tableau des tactiques trouvées, version par version |
| `30_tables_position.png` | les sept tables de position, en carte de chaleur |
| `33_cout_des_termes.png` | le coût de chaque terme d'évaluation, mesuré un par un |
| `34_statistiques.png` | le classement Elo, ajusté sur 2 001 parties de tournoi |
| `35_duels.png` | la matrice des duels — et les cases que personne n'a jouées |
| `36_cout_force.png` | la carte coût/force : toute la série en une image |
| `40_horizon.png` | l'effet d'horizon : cinq variantes sur six s'arrêtent en plein échange, zéro avec la quiescence |
| `42_tactiques_parties.png` | seize tactiques tirées de nos parties : de 0/16 pour le hasard à 16/16 pour la quiescence |
| `41_iteratif.png` | l'approfondissement itératif : ce que coûte de recommencer, ce que donne chaque budget |
| `43_zobrist.png` | l'empreinte de Zobrist, vérifiée contre Polyglot, et ce que coûte chaque façon de l'obtenir |
| `44_transposition.png` | table, killers, historique : positions examinées morceau par morceau, et profondeur à budget égal |
| `37_tournoi_preparer.png` | préparer un tournoi : moteurs, réglages, programme estimé |
| `38_tournoi_suivre.png` | un tournoi en cours, avec le mini-plateau |
| `39_tournoi_bilan.png` | le bilan d'un tournoi terminé |
| `31_mode_evaluation.png` | le mode évaluation en ouverture : la table du cavalier |
| `32_evaluation_finale.png` | le même mode en finale : la table du roi a basculé |
| `01_depart.png` … `09_...png` | l'interface : sélection, panneau de réflexion, mat, promotion, menu des moteurs, revue, limite du glouton, panneau de fin |
| `21_` et `22_...png` | le panneau pendant la recherche, puis la variante complète |
| `23_parties.png` | la page des parties jouées, avec ses filtres |
| `24_grande_fenetre.png` | la même interface agrandie : tout se recalcule |

`term_shots.py` exécute réellement chaque script et dessine sa vraie sortie :
rien n'est écrit à la main, donc rien ne peut mentir.

---

## Structure

```
play_gui.py           # point d'entrée de l'interface graphique
chess_project.py      # point d'entrée de la version terminal
uci.py                # étape 10 : le moteur parle UCI (Cute Chess, Arena, lichess-bot…)
gamelog.py            # chronométrage, CSV détaillé, index des parties, résumés
stats.py              # classement Elo, duels, coûts, bilan humain : la page Stats sans pygame
tournoi.py            # le moteur de tournoi parallèle, partagé par le terminal et l'appli
engine/
├── base.py           # classe Engine + SearchInfo : le contrat de tous les moteurs
├── evaluation.py     # étape 3 : combien vaut une position (en centipions)
├── random_engine.py  # étape 1 : coup légal au hasard
├── greedy_engine.py  # étape 3 : le meilleur coup à profondeur 1
├── minimax_engine.py # étape 4 : négamax, il anticipe la réponse adverse
├── alphabeta_engine.py # étape 5 : le même jeu, en élaguant les branches inutiles
├── positional_engine.py # étape 6 : il regarde enfin *où* sont les pièces
├── quiescence_engine.py # étape 7 : il ne s'arrête plus au milieu d'un échange
├── iteratif_engine.py   # étape 7 : profondeur 1, 2, 3… jusqu'à épuisement du budget
├── zobrist.py           # étape 8 : une empreinte par position, mise à jour en deux XOR
├── transposition_engine.py # étape 8 : la table de transposition, les killer moves
├── pendule_engine.py    # étape 10 : il répartit lui-même son temps selon la pendule
└── stockfish_engine.py  # étape 9 : Stockfish bridé, l'étalon de force connue
ui/
├── theme.py          # couleurs, géométrie, polices
├── pieces.py         # sprites, rasterisés depuis les SVG de python-chess
├── worker.py         # la recherche tourne dans un thread : la fenêtre ne gèle jamais
├── library.py        # la page des parties jouées, avec favoris et filtres
├── stats_page.py     # la page des statistiques : classement, duels, coût/force
├── tournoi_page.py   # la page Tournoi : préparer, lancer, suivre, bilan
└── app.py            # plateau, panneau latéral, navigation, choix du moteur
examples/
├── 00_bases.py       # étape 0 : ce que python-chess sait déjà faire
└── 01_partie_aleatoire.py   # une partie complète en huit lignes
lichess/
├── moteur_uci.sh     # le lanceur du moteur UCI, avec le bon Python
├── installer_lichess_bot.sh # installe les dépendances de lichess-bot (une fois, dans WSL)
├── lancer_bot.sh     # lance le bot (-u : passage du compte en BOT, définitif)
└── config_extrait.yml   # les réglages appliqués au config.yml de lichess-bot (sans jeton)
tools/
├── arena.py          # tournoi entre deux moteurs : score, temps, écart Elo
├── ligue.py          # tous contre tous, du moins cher au plus cher, reprenable
├── tournoi.py        # la même chose en parallèle, pilotable, suivable
├── bench.py          # temps et positions examinées par coup, moteur par moteur
├── pruning.py        # minimax contre élagage contre élagage+tri, sur les mêmes positions
├── tactics.py        # ce que chaque version sait trouver comme tactiques (--parties : tirées de nos parties)
├── horizon.py        # l'effet d'horizon : où s'arrête la variante principale ?
├── iteratif.py       # le coût de l'approfondissement itératif, et ce que donne chaque budget
├── transposition.py  # étape 8 : empreintes, table, killers, budgets, en partie
├── match_uci.py      # étape 10 : un match entre deux programmes UCI, avec de vraies pendules
├── bilan_lichess.py  # étape 10 : le bilan des parties Lichess (score, temps, prédictions)
├── terms.py          # ce que coûte chaque terme d'évaluation
├── tables_shot.py    # la carte des tables de position, lue depuis le code
├── tree_shot.py      # le schéma de l'arbre de recherche, calculé par le vrai moteur
├── screenshots.py    # captures de l'interface, sans ouvrir de fenêtre
├── term_shots.py     # captures terminal en 1920x1080 depuis la vraie sortie
└── smoke_test.py     # vérifications : moteurs, évaluation, navigation, promotion, PGN
```

Tous les moteurs partagent la même interface `Engine.choose_move(board, report)`.
C'est ce qui permet de les échanger à chaud dans l'interface, de les faire
s'affronter, et de tracer la courbe de progression d'un épisode à l'autre. Le
paramètre `report` est optionnel : un moteur peut publier sa profondeur, ses
nœuds explorés, son évaluation et sa variante principale, et l'interface les
affiche en direct.

**Aucune version n'est jamais écrasée.** Chaque épisode ajoute un fichier dans
`engine/` et une entrée dans `ENGINES` ; toutes les versions restent jouables et
comparables, y compris celle qui joue au hasard.

C'est aussi cette règle qui permet à la page Statistiques de **cumuler** les
tournois d'une même paire. Quatre tournois `greedy vs random` lancés à trois
semaines d'écart s'additionnent en un seul duel de 300 parties : le Glouton v1
de septembre est, octet pour octet, celui d'aujourd'hui. Sans elle, il faudrait
jeter tout tournoi plus vieux que la dernière modification.

---

## Étape 1 — le socle

Le moteur joue un coup légal au hasard. C'est volontairement stupide : ça donne
un point de comparaison absolu pour toutes les étapes suivantes.

Deux chiffres à montrer : avec `--seed 7` la partie dure 279 coups et finit par
triple répétition ; avec `--seed 42` elle finit par un mat au coup 51, en 0,06 ms
de réflexion par coup. Le hasard ne mate presque jamais, et quand il y arrive,
c'est par accident.

## Étape 2 — l'interface

Plateau jouable à la souris, coups légaux surlignés, dernier coup en
surbrillance, roi en échec en rouge, fenêtre de promotion, liste des coups en
SAN, pièces capturées et bilan matériel, chronomètre, sélecteur de moteur,
navigation dans la partie et panneau de fin.

Trois choix qui préparent la suite :

- **le moteur réfléchit dans un thread séparé** (`ui/worker.py`). À l'étape 1 il
  répond instantanément, mais dès le minimax il prendra plusieurs secondes :
  sans ce thread, la fenêtre se figerait à chaque coup.
- **le panneau « Réflexion du moteur »** est branché depuis le premier jour. Il
  était presque vide, il se remplit dès qu'un moteur a quelque chose à raconter.
- **le curseur de lecture** sépare « annuler un coup » (qui efface) de
  « naviguer » (qui regarde). On peut revenir dix coups en arrière, montrer la
  position à la caméra, puis repartir — et si on joue depuis cette position, la
  suite est simplement remplacée.

Les pièces viennent des SVG intégrés à python-chess (jeu de Colin M.L. Burnett),
rasterisés à la volée par pygame : aucune image à télécharger.

## Étape 3 — la valeur des pièces

Le moteur essaie chaque coup légal, regarde la position obtenue, et garde celui
qui lui laisse le plus de matériel. Une profondeur de recherche de 1.

L'évaluation (`engine/evaluation.py`) compte en **centipions** — un pion vaut
100 — avec les valeurs de club : 1, 3, 3, 5, 9. Le roi n'a pas de valeur, le mat
est traité à part et vaut 100 000 : aucune quantité de bois ne vaut la partie.
C'est ce qui fait que Glouton v1 trouve les mats en un sans qu'on ait écrit une
seule ligne pour ça, et qu'il préfère mater plutôt que prendre une dame.

À valeur égale, il tire au sort. En début de partie, aucun coup ne rapporte quoi
que ce soit : **il rejoue donc au hasard jusqu'à la première capture**. C'est la
démonstration la plus claire de ce que l'évaluation matérielle apporte, et de ce
qu'elle n'apporte pas.

Le chiffre de l'épisode, sur 100 parties à couleurs alternées :

```
Glouton v1   97 victoires
Random v0     1 victoire
nulles        2

score de Glouton v1 : 98.0 %   (ecart estime : +676 Elo)
temps par coup : Glouton v1 1.25 ms  |  Random v0 0.04 ms
```

Le hasard gagne quand même une partie sur cent — il faut bien mesurer pour le
savoir.

**Sa limite**, en une image : sur la dernière position du tableau plus haut, il
joue `Qxc2`, annonce fièrement une évaluation de `+0.00`... et perd sa dame au
coup suivant. Il ne regarde pas la réponse de l'adversaire. C'est exactement le
problème que le minimax va résoudre à l'étape 4.

## Étape 4 — elle anticipe la réponse

Glouton v1 se demandait « quel coup me rapporte le plus ». Minimax se demande
« quel coup me rapporte le plus **sachant que l'autre va répondre du mieux qu'il
peut** ». Il essaie chacun de ses coups, puis toutes les réponses à chacun, et
garde celui dont la pire suite reste la meilleure.

On l'écrit en **négamax** : les échecs sont un jeu à somme nulle, donc ce qui est
bon pour un camp est exactement l'opposé de ce qui est bon pour l'autre. Une
seule fonction récursive suffit, avec un signe qui s'inverse à chaque demi-coup,
au lieu de deux fonctions symétriques.

Deux moteurs, même version, deux profondeurs : `Minimax v2 · P2` et
`Minimax v2 · P3`. Ils renvoient la **variante principale** complète, pas
seulement le meilleur coup — l'interface affiche `1...Qe6 2. Nf3 Qxe2+`, c'est-à-
dire littéralement « je joue ça, tu réponds ça, je joue ça ».

Les chiffres de l'épisode :

```
Minimax v2 · P2 contre Glouton v1 :  95 victoires, 0 défaite, 5 nulles  (97,5 %, +636 Elo)
Minimax v2 · P2 contre Random v0  :  98 victoires, 0 défaite, 2 nulles  (99,0 %, +798 Elo)
```

**Glouton v1 ne gagne pas une seule partie sur cent.** Le piège du pion
empoisonné a disparu sans qu'on ait écrit la moindre règle sur les pièces
défendues : il suffisait de regarder un demi-coup plus loin.

Et le prix, mesuré par le banc d'essai : 622 positions et 15 ms par coup en
profondeur 2, **20 100 positions et 449 ms en profondeur 3**. Un niveau de plus,
c'est trente fois plus de travail. À profondeur 4 on parlerait de dizaines de
secondes par coup — un tournoi en profondeur 3 est déjà trop lent pour être
mesuré sérieusement en Python pur.

C'est exactement le problème que l'élagage alpha-bêta va résoudre à l'étape 5 :
le même jeu, le même résultat, mais dix à cent fois moins de positions examinées.

Le schéma `shots/20_arbre_minimax.png`, généré par `tools/tree_shot.py`, montre
l'arbre réel sur la position du piège : quatre coups noirs, les meilleures
réponses blanches sous chacun, et les scores qui remontent.

## Étape 5 — le même jeu, en élaguant

L'élagage alpha-bêta ne change rien à ce que le moteur joue. Il remarque
simplement qu'une seule réponse adverse suffit parfois à condamner un coup : si
tu envisages un coup et que ma première réponse te prend ta dame, inutile de
regarder mes trente autres réponses.

Deux bornes suivent la recherche. **Alpha**, le mieux que le camp au trait s'est
déjà garanti ailleurs. **Bêta**, ce que l'adversaire lui concède au maximum. Dès
qu'une branche dépasse bêta, on s'arrête : l'adversaire ne la laissera jamais
arriver.

### Ce que ça coûte, et ce que le tri ajoute

À profondeur 3, sur six positions (`python tools/pruning.py`) :

```
position          minimax    élagage   élagage+tri     gain
départ               9 322      1 298        1 298     7.2x
italienne           31 505      3 437        1 769    17.8x
piège du glouton    35 194      8 176        1 894    18.6x
fourchette           1 673        165          154    10.9x
finale               4 379        699          683     6.4x
milieu chargé       59 161      3 240        3 223    18.4x
TOTAL              141 234     17 015        9 021    15.7x
```

**L'élagage seul divise le travail par 8, le tri le divise encore par 2.** Et un
détail qui dit tout : sur la position de départ, le tri n'apporte rien — 1 298
positions dans les deux cas, parce qu'il n'y a aucune capture à trier. Le tri ne
paie que là où il y a du matériel en jeu.

Attention à ne pas confondre les deux gains : en **positions examinées** le
rapport est de 14 pour 1, mais en **secondes** il n'est que de 6 pour 1. Trier
les coups à chaque nœud coûte du temps. C'est un bon rappel qu'un compteur de
nœuds n'est pas un chronomètre.

### Ce que ça débloque

```
Alphabêta v3 · P3 : 0,07 s par coup
Alphabêta v3 · P4 : 0,3 à 1,6 s
Alphabêta v3 · P5 : 1,3 à 9,3 s
```

Minimax en profondeur 3 coûtait 449 ms par coup. L'alpha-bêta en profondeur 4
coûte à peu près pareil : **pour le même budget, un niveau de profondeur en
plus**. Et comme la profondeur 4 est paire, la recherche se termine après la
réponse adverse, donc elle juge les échanges bien plus sobrement qu'une
profondeur impaire.

En conditions réelles de partie, `Alphabêta v3 · P3` joue à **68 ms par coup**
contre **498 ms** pour `Minimax v2 · P3` — pour exactement le même jeu.

### La preuve que rien n'a changé

`tools/smoke_test.py` vérifie à chaque exécution que l'alpha-bêta rend le même
score que le minimax à profondeur égale, sur cinq positions. Si l'élagage se
met un jour à couper une branche qu'il ne devrait pas, le test tombe.

Un tournoi `ab3` contre `minimax3` donne 50 % : à profondeur égale ils jouent
pareil. **Le gain de force ne vient pas de l'élagage, il vient de la profondeur
que l'élagage permet de s'offrir.**

### Le banc de tactiques

`python tools/tactics.py` — huit positions où il existe un coup tactique net :

```
position                   prof  random  greedy  minimax2  minimax3  ab3  ab4  ab5
prendre la dame gratuite      1   Bd6      OK       OK        OK      OK   OK   OK
mat en un                     1   Bd6      OK       OK        OK      OK   OK   OK
mater plutot que prendre      1   Re4      OK       OK        OK      OK   OK   OK
refuser le pion empoisonne    2   OK      Qxc2      OK        OK      OK   OK   OK
parer le mat du couloir       2   Ra5     Rxa7      OK        OK      OK   OK   OK
fourchette de cavalier        3   Nd6+    Nd6+      Nd4       OK      OK   OK   OK
enfilade au fou               3   Bf4     Bf4       Be3       OK      OK   OK   OK
mat en deux                   3   Qh8+    Qh8+      Qh8+      OK      OK   OK   OK
TROUVEES                          1/8     3/8       5/8       8/8     8/8  8/8  8/8
```

**Aucun moteur ne connaît le mot « fourchette ».** Ce qu'il trouve, il le trouve
par le calcul, et uniquement si le gain tient dans son horizon — d'où la colonne
`prof`, qui donne le nombre de demi-coups nécessaires.

Le banc sature à partir de la profondeur 3 : il faudra des positions plus
profondes à l'étape 7, quand la recherche quiescente donnera un vrai bond
tactique à mesurer.

### Un tournoi sérieux

À ces profondeurs une partie prend une minute. Pour un chiffre solide, lance-le
sur ta machine et laisse tourner :

```bash
python tools/arena.py ab4 minimax3 -n 100
```

Compte plusieurs heures. Le fichier de résultats se remplit au fil de l'eau dans
`logs/`, et la barre de progression te donne le temps restant estimé — tu peux
suivre l'avancement ou couper en route sans rien perdre.

## Étape 6 — il regarde enfin *où* sont les pièces

Jusqu'ici deux positions avec le même matériel avaient le même score. Le moteur
n'avait aucune raison de développer, d'occuper le centre, de roquer — ni même de
faire quoi que ce soit d'utile dans une finale gagnée.

### Le problème, chiffré

Dans une finale dame contre roi nu, **19 des 26 coups légaux ont exactement le
même score**. Le moteur tire au sort et erre jusqu'à la nulle. Ce n'est pas
théorique : sur le tournoi de 100 parties `ab4` contre `minimax3`, **5 parties se
sont terminées par triple répétition et 1 par la règle des 50 coups**.

### Les tables de position

Une table par pièce, un bonus ou un malus en centipions par case. Ce sont les
tables de la *simplified evaluation function* de Tomasz Michniewski, un jeu de
valeurs classique dans la communauté des moteurs d'échecs. `tools/tables_shot.py`
en fait une carte de chaleur lue directement depuis le code.

Un cavalier en a1 vaut **70 centipions de moins** que le même cavalier en d5.
Le moteur n'a aucune notion de « développement » : il a ces nombres.

Le roi a deux tables opposées — caché derrière ses pions en milieu de partie,
au centre en finale — et on passe progressivement de l'une à l'autre selon le
matériel restant. C'est ce basculement qui fait mater : le score étant une
différence, pousser le roi adverse loin du centre rapporte.

### Le résultat

```bash
python play_gui.py --white pos3 --black ab3 --fen "8/8/8/4k3/8/8/8/K5Q1 w - - 0 1"
```

```
dame contre roi nu
   Alphabêta v3 · P3      nulle : règle des 50 coups
   Positionnel v4 · P3    MAT au coup 19

tour contre roi nu
   Alphabêta v3 · P3      nulle : règle des 50 coups
   Positionnel v4 · P3    MAT au coup 26
```

L'ancien moteur est **incapable de mater avec une dame contre un roi nu**.

### Le prix

L'évaluation est appelée à chaque feuille. Chaque terme la ralentit, donc réduit
la profondeur atteignable à temps égal (`python tools/terms.py`, profondeur 3) :

```
configuration              µs / éval   positions/coup   temps/coup   ralenti
matériel seul                   7.90            1 743        48 ms      1.0x
+ tables de position           50.06            1 745       132 ms      2.7x
+ structure de pions           91.97            1 733       192 ms      4.0x
+ sécurité du roi             118.60            1 690       210 ms      4.4x
+ mobilité                    218.37            1 768       424 ms      8.8x
```

La configuration par défaut est **tables + pions + roi**, soit quatre fois plus
lente que le matériel seul. **La mobilité est livrée mais désactivée** : elle
double encore le temps à elle seule, et c'est à l'arène de dire si elle le
mérite.

Le nombre de positions examinées, lui, ne bouge pratiquement pas : une meilleure
évaluation n'améliore pas l'élagage, contrairement à ce qu'une mesure trop
partielle laissait croire.

### Voir ce que le moteur voit — la touche `E`

Tous ces nombres restaient dans le code. La touche `E` les met sur le plateau.

![Le mode évaluation en ouverture](shots/31_mode_evaluation.png)

- **Le plateau devient la table de la pièce observée** — celle qu'on survole, ou
  celle qu'on a cliquée. Bleu : cette pièce marquerait des points ici. Rouge :
  elle en perdrait. Gris : la table ne dit rien. Chaque case vide porte la
  valeur exacte.
- **Chaque pièce porte une pastille** : ce que sa case lui rapporte, du point de
  vue de *son* camp. Un cavalier noir dans un coin affiche `-50`, comme un
  cavalier blanc dans un coin. La somme de toutes les pastilles vaut exactement
  le terme « Tables » du panneau — c'est vérifié par les tests.
- **Le panneau remplace la réflexion par le score décomposé** : matériel,
  position, puis les quatre termes un par un. Si un moteur positionnel est en
  jeu, c'est *sa* configuration qui est affichée ; la mobilité apparaît donc
  « inactif » par défaut.
- **La jauge de phase** montre où en est la partie, et dans quelle proportion la
  table du roi est encore celle du milieu de partie.
- **La ligne du bas** détaille la pièce observée, terme par terme. On la mesure
  en la retirant du plateau et en regardant ce que le score perd. Attention :
  ces apports **ne s'additionnent pas** au total, et c'est instructif — deux
  pions doublés se pénalisent mutuellement, donc chacun porte toute la pénalité.
  Un terme d'évaluation parle de la position entière, pas d'une pièce isolée.

![Le mode évaluation en finale](shots/32_evaluation_finale.png)

La deuxième image est la même fonctionnalité en finale, et c'est elle qui rend
l'étape visible : la table du roi s'est retournée. En ouverture le roi blanc
voulait g1 ; ici c'est le centre qui est bleu et les bords qui sont rouges. Le
roi blanc sur e1 affiche `-25` : le moteur *sait* qu'il doit monter.

Le mode ne touche à rien — ni au jeu, ni à la recherche, ni aux journaux. Il
lit la position et l'affiche. Les tests vérifient d'ailleurs que dessiner le
mode évaluation laisse le plateau strictement inchangé.

### Le verdict de l'arène

Le coût se mesure au banc ; le gain se mesure en parties. Cent parties,
`Positionnel v4 · P3` contre `Alphabêta v3 · P3`, couleurs alternées :

```bash
python tools/arena.py pos3 ab3 -n 100
```

```
Positionnel v4 · P3   52 gagnées   27 perdues   21 nulles
score 62,5 %   soit environ +89 Elo
79 parties par mat, 21 par triple répétition
20 minutes pour les cent parties, 96 coups en moyenne
```

**Quatre fois plus lent, et il gagne quand même.** À profondeur égale, savoir
*où* sont les pièces vaut plus que le temps que ça coûte. C'est le chiffre de
fin d'épisode.

Détail honnête : en blancs il fait 29 victoires sur 50, en noirs 23 sur 50. Le
trait reste un avantage, l'évaluation positionnelle ne le supprime pas. Et il
reste **21 nulles par répétition** — l'étape 6 supprime la répétition dans les
finales élémentaires, pas partout.

### Ce que ça n'apporte pas

Sur le banc de tactiques, `pos3` et `pos4` font 8/8 — exactement comme `ab3`.
L'évaluation positionnelle ne rend pas le moteur plus tactique : juger une
position et calculer une combinaison sont deux choses différentes.

---

## Étape 7 — il ne s'arrête plus au milieu d'un échange

Jusqu'ici la recherche s'arrêtait net à la profondeur demandée et notait la
position telle quelle. Si le dernier coup examiné était une prise, la reprise —
pourtant évidente — n'était jamais vue. C'est l'**effet d'horizon**.

### Le problème, chiffré

`python tools/horizon.py` demande un coup sur six positions, prend la dernière
position de la variante principale — celle que le moteur a réellement notée —
et la laisse « se calmer » en jouant toutes les prises jusqu'au bout :

```
position         moteur    coup   variante              ecart
pion empoisonne  pos3      Qd5    Qd5 Nc3 Qxg2           -913
sicilienne       pos3      Nxc6   Nxc6 bxc6 Qxd7+        -914
milieu tendu     pos3      Bxc4   Bxc4 e5 Bxf6           -314
finale           pos3      Rd7    Rd7 Kf6 Rxf7+          -499
italienne        pos3      Nc3    Nc3 d5 Nxe5            -210
```

**Cinq variantes sur six s'arrêtent sur une prise.** Dans la sicilienne,
`Positionnel v4` croit gagner une dame avec `Qxd7+`… et ne voit pas `Bxd7`. Il
se trompe de neuf pions sur la valeur de sa propre variante.

### La quiescence

Arrivé à l'horizon, on ne note plus tout de suite. On continue, mais seulement
avec les coups qui changent brutalement le score, jusqu'à une position calme :

- **les prises et les promotions**, triées MVV-LVA comme avant ;
- **les échecs**, mais seulement au premier coup de la quiescence — sinon deux
  rois pourraient se donner l'échec à l'infini ;
- **toutes les parades** quand on est soi-même en échec : on ne peut pas « ne
  rien faire » en échec, et c'est là qu'on voit les mats.

Et surtout le **stand-pat** : le camp au trait n'est jamais obligé de prendre.
On note d'abord la position telle quelle ; si c'est déjà assez bon, on s'arrête.
Sans ça, le moteur croirait devoir reprendre une pièce protégée.

Le moteur `qs3` (`Quiescence v5 · P3`) est l'étape 6 avec cette feuille-là, et
rien d'autre. Résultat sur les mêmes six positions :

```
moteur              en plein echange    positions      temps
pos3                      5/6              9 686      1,17 s
qs3 prises seules         0/6             17 007      2,36 s
qs3                       0/6             18 388      2,87 s
```

**Zéro variante en plein échange.** La variante affichée dans le panneau montre
maintenant l'échange résolu jusqu'au bout (`Nc3 Bb4 Nd5 Nxd5 Bxd5`), et le
moteur change d'avis là où il se trompait : il ne prend plus le pion empoisonné,
il ne lâche plus sa dame en sicilienne.

Le prix : deux fois plus de positions. Dans les positions tendues, plus de la
moitié du travail se fait dans la quiescence (59 % sur l'italienne). Essayer
aussi les échecs coûte 8 % de positions en plus que les prises seules.

### L'approfondissement itératif

Une profondeur fixe coûte n'importe quoi : 900 positions au départ,
57 000 sur l'italienne à P4. Un humain fait l'inverse : il a une pendule, et il
regarde aussi loin que son temps le permet.

On cherche à profondeur 1, puis 2, puis 3… et on s'arrête quand le **budget** est
épuisé. On joue le meilleur coup de la dernière profondeur terminée. Deux sortes
de budget :

- **en positions examinées** : le même budget donne exactement la même partie
  sur toutes les machines. C'est celui qu'on utilise pour mesurer ;
- **en secondes** : celui d'une vraie partie. Plus la machine est rapide, plus il
  voit loin.

Recommencer à chaque profondeur a l'air de gaspiller. `python tools/iteratif.py` :

```
position           prof 1      1+2    1+2+3   1+..+4    direct P3  direct P4
italienne             142      899    6 422   45 871        7 455     57 494
sicilienne            128      539    3 155   25 280        2 616     22 088
jusqu'a P4 : 135 626 positions en iteratif, 138 109 en direct (-2 %)
```

**Faire 1, 2, 3 puis 4 coûte autant que faire 4 directement.** Chaque profondeur
coûte plusieurs fois la précédente, donc les premières ne pèsent presque rien.
Et elles servent : le meilleur coup de l'itération d'avant est essayé **en
premier**, tout le long de sa variante — le meilleur tri possible pour
l'alpha-bêta.

Quand le budget tombe en pleine itération, on remonte d'un coup jusqu'à la
racine. Tout n'est pas perdu : le premier coup examiné est l'ancien meilleur ;
si un autre coup l'a déjà battu à la nouvelle profondeur, c'est une vraie
découverte, et on le garde.

Les quatre moteurs au registre :

```
moteur                         profondeurs    positions    temps    abandonne
Itératif v5 · 10k positions    4 3 3 3 3 3       10 000    1,8 s      63 %
Itératif v5 · 50k positions    4 4 4 4 4 4       50 000    8,6 s      55 %
Itératif v5 · 1 s              4 2 3 3 3 3        4 670    0,7 s      40 %
Itératif v5 · 3 s              4 3 4 3 3 4       14 763    2,7 s      52 %
```

(temps mesurés dans la machine de test ; sous WSL sur ton PC, compte environ
1,6 fois plus vite.)

La dernière colonne est la limite de l'étape : **plus de la moitié du budget
part dans une itération qu'on abandonne.** La profondeur 4 coûte six à dix fois
la 3, et on la commence souvent sans pouvoir la finir. C'est exactement ce que
l'étape 8 attaque : une table de transposition rend chaque itération beaucoup
moins chère que la précédente.

Le budget en secondes ne commence pas une itération s'il a déjà consommé 40 %
de son temps : la suivante coûterait plusieurs fois tout ce qui a été fait, on
la lancerait pour l'abandonner à coup sûr.

### Des tactiques tirées de nos propres parties

Le premier banc sature dès la profondeur 3, et ses huit positions ont été
construites à la main. Le second est tiré de **vraies parties** entre nos
moteurs. Stockfish a analysé chaque position, et on a gardé celles où un coup
unique donne au moins +2,5 pions et vaut au moins 2 pions de plus que le
deuxième meilleur. 52 positions ont passé les filtres ; seize ont été **tirées
au sort** parmi elles. `python tools/tactics.py --parties` :

```
                random  greedy  minimax2  ab3    ab4    pos3   pos4   qs3    it10k
TROUVEES        0/16    5/16    7/16      13/16  14/16  13/16  14/16  16/16  16/16
```

**La quiescence les trouve toutes**, là où `pos3` en rate trois. Et ce sont les
erreurs qui comptent en partie : rater une prise qui rapporte quatre pions, une
fois par partie, suffit à perdre.

Ce banc sature à son tour, et c'est une information : les tactiques qui se
présentent vraiment dans les parties de moteurs de ce niveau sont courtes. Pour
mesurer la suite, il faudra des positions graduées par difficulté — la base de
problèmes de Lichess, libre de droits et notée en Elo, est le candidat naturel.

Un premier essai de ce banc était faux, et c'est instructif. J'avais gardé les
positions où `pos3` avait **raté** le coup gagnant. Résultat : `pos3` faisait
0/12 par construction… et le Glouton le battait, 4/12, sur son propre banc.
Choisir les questions d'après les erreurs d'un élève, c'est le noter contre
lui-même. Le tirage au sort, sans regarder ce que jouent nos moteurs, règle ça.

### Le premier verdict

`qs3` contre `pos3`, 50 parties, couleurs alternées : **49 victoires, 1 nulle,
0 défaite.** À profondeur égale, la quiescence seule écrase la version
d'avant — plus que tout ce qu'avaient apporté l'élagage ou l'évaluation
positionnelle.

Contre les étalons, 30 parties chacun :

```
qs3 contre Stockfish 1400    20 victoires   5 nulles    5 défaites    75 %
qs3 contre Stockfish 1700    12 victoires   5 nulles   13 défaites    48 %
```

`pos3` faisait 22,5 % contre Stockfish 1400. **La page Stats place `qs3` vers
1 655 CCRL, contre 1 208 pour `pos3`** : un bond de plus de 400 points, le plus
grand de la série. À lire avec les précautions de l'étape 9 (±100 points, et
des étalons tassés entre eux).

Les moteurs à budget en secondes (`it1s`, `it3s`) sont faits pour jouer contre
toi. En tournoi, leur force dépend de la machine et de sa charge : un PC qui
chauffe et ralentit, ou plus de parties simultanées que de cœurs, et ils voient
moins loin. Leurs résultats ne se rejouent pas à l'identique.

### Un détail qui compte, et un piège

**L'arrêt laisse des coups sur l'échiquier.** L'arrêt sur budget remonte par
une exception, en pleine recherche : les coups explorés sont encore joués, et
les `board.pop()` qui devaient les retirer ne s'exécutent jamais. Le moteur
remet donc la position en état avant de répondre — le test vérifie la position
et la pile de coups après un arrêt.

**Le test du coup unique était un pat.** Pour vérifier qu'un moteur joue sans
réfléchir quand il n'a qu'un seul coup, j'avais construit une position… sans
aucun coup légal. Le moteur plantait, à raison. Il refuse maintenant
explicitement une partie terminée, et le test utilise une vraie position à coup
unique (`Kh7`, seule parade à l'échec).

---

## Étape 8 — il reconnaît les positions qu'il a déjà vues

Les mêmes positions reviennent sans arrêt dans l'arbre : `Nf3 Nc6 e4` et
`e4 Nc6 Nf3` arrivent au même endroit. Et l'approfondissement itératif de
l'étape 7 refaisait, à chaque profondeur, tout ce que la précédente avait déjà
fait. Il manquait une **mémoire**.

### Une empreinte par position

Pour retrouver une position dans un dictionnaire, il faut la résumer en un
nombre. L'idée d'Albert Zobrist (1970) :

1. on tire au hasard, une fois pour toutes, un nombre de 64 bits par « fait »
   possible — *un cavalier blanc en f3*, *une tour noire en a8* (768
   combinaisons), plus les droits de roque, la prise en passant et le trait ;
2. l'empreinte d'une position est le **XOR** de tous les nombres des faits
   qui y sont vrais.

Le XOR ne dépend pas de l'ordre : les deux chemins ci-dessus donnent la même
empreinte. Et il s'annule lui-même : jouer un coup se fait en deux XOR (retirer
le cavalier de g1, le poser en f3), sans tout recalculer.

`engine/zobrist.py` l'implémente avec les nombres du format Polyglot, le
standard des livres d'ouverture, ce qui permet de vérifier notre calcul contre
la référence. `python tools/transposition.py zobrist` :

```
15 455 coups joues au hasard : l'empreinte maison, mise a jour coup par coup,
est identique a chaque fois a la reference Polyglot.

facon d'obtenir l'empreinte              par position
maison, calculee de zero                      42.5 us
maison, mise a jour coup par coup              8.8 us
Polyglot (python-chess), de zero              27.5 us
cle interne de python-chess                    1.9 us
```

Le moteur utilise la dernière ligne : la clé interne de python-chess, passée à
la fonction de hachage de Python, donne elle aussi un nombre de 64 bits, et
coûte bien moins cher en Python. Notre version sert à comprendre et à
vérifier ; en C, c'est elle qu'on prendrait.

### Ce que la table retient

Pour chaque position examinée : jusqu'à quelle profondeur on l'a cherchée, le
score, et le meilleur coup trouvé. Le score n'est pas toujours exact : quand
l'alpha-bêta coupe une branche, on sait seulement « au moins tant » ou « au
plus tant ». La table range donc aussi la **nature** du score.

Quand la position revient :

- si elle a été cherchée au moins aussi profond et que le score suffit à
  conclure, on le reprend tel quel ;
- sinon on cherche, mais en essayant **d'abord** le coup que la table donne.
  C'est ce second usage qui compte le plus : tout l'arbre de l'itération
  précédente sert de tri à la suivante.

Deux aides au tri des coups calmes, qu'aucune règle MVV-LVA ne sait classer :
les **killer moves** (un coup calme qui a fait couper une branche fera sans
doute couper la voisine) et l'**historique** (on compte quels coups calmes
coupent souvent).

### Le résultat, morceau par morceau

`python tools/transposition.py table` — positions examinées pour terminer les
profondeurs 1 à 4, sur les six positions des étapes précédentes :

```
                 etape 7 (rien)    + table    + killers   + historique
total                   135 626     80 708       62 859         63 562
par rapport a 7            +0 %      -40 %        -54 %          -53 %
```

**Le même score dans chaque colonne** : la table ne change pas l'avis du
moteur, seulement ce qu'il lui en coûte. Jusqu'à la profondeur 5, l'écart se
creuse : 893 798 positions sans rien, 467 565 avec la table (−48 %), 316 029
avec les killers (−65 %).

**L'historique n'apporte rien à nos profondeurs** : 1 % de positions en moins
à P5, pour un coût par position plus élevé de plus de 10 %. Il reste dans le
code, désactivé par défaut. Une idée qui marche dans Stockfish ne marche pas
forcément à profondeur 4 en Python, et seule la mesure le dit.

### Les moteurs, budget pour budget

Les quatre moteurs `Transposition v6` (table + killers) reprennent exactement
les budgets de l'étape 7 : `tt10k`, `tt50k`, `tt1s`, `tt3s`. Sur un coup isolé,
table vide, `tt50k` atteint les profondeurs `5 4 5 4 4 6` là où `it50k`
plafonnait à `4 4 4 4 4 4`.

En partie, la table garde ce qu'elle a appris aux coups précédents.
`python tools/transposition.py partie` fait jouer `tt10k` contre lui-même,
puis redonne **les mêmes positions** à `it10k` :

```
Iteratif v5 · 10k        moyenne 3.04
Transposition v6 · 10k   moyenne 3.38
```

Un tiers de demi-coup en plus en moyenne, à budget égal. C'est moins
spectaculaire que la colonne « −54 % », et c'est normal : la profondeur coûte
exponentiellement, et diviser le coût par deux ne paie qu'une fraction de
demi-coup. Le vrai verdict viendra des tournois.

### Le piège de la comparaison injuste

Ma première mesure « en partie » donnait 2,27 contre 3,40 : un demi-coup
entier d'écart. Mais chaque moteur jouait **sa** partie, et `it10k` s'était
retrouvé dans des positions plus compliquées que `tt10k`. Comparer deux moteurs
sur des positions différentes, c'est mesurer les positions autant que les
moteurs. La version publiée leur donne exactement les mêmes.

### Les limites assumées

- **La répétition dépend du chemin.** Une position notée « nulle par
  répétition » ne l'est que par le chemin qui y menait ; la table peut
  ressortir ce score par un autre chemin. Tous les moteurs vivent avec, on le
  signale.
- **La table a une taille maximale** (300 000 positions) : au-delà, elle est
  vidée avant le coup suivant. Avec plusieurs parties en parallèle, chacune a
  sa propre table.
- **Deux positions, une empreinte.** Avec 64 bits, c'est rarissime ; quand ça
  arrive, le coup rangé est en général illégal dans la nouvelle position, et
  l'entrée est ignorée. Le test fabrique exprès une telle collision.

### Le verdict des tournois

230 parties, budget pour budget :

```
tt10k contre it10k           30 victoires   6 nulles    4 défaites    82,5 %   ~ +270 Elo
tt1s  contre it1s            27 victoires   5 nulles    8 défaites    74 %     ~ +180 Elo
tt10k contre qs3             17 victoires   6 nulles    7 défaites    67 %     ~ +120 Elo
tt10k contre Stockfish 1400  23 victoires   0 nulle     7 défaites    77 %
tt10k contre Stockfish 1700  15 victoires   4 nulles   11 défaites    57 %
```

**La mémoire rapporte bien plus en partie que ne le laissait prévoir la
mesure sur un coup isolé.** Un tiers de demi-coup en moyenne, mais concentré
dans les positions tendues, là où une partie se décide. Avec un budget en
secondes l'écart est un peu plus faible : chaque position coûte un peu plus
cher avec la table, il en examine donc un peu moins par seconde.

La page Stats place **`tt10k` vers 1 719 CCRL** : au-dessus de Stockfish 1700
en partie directe, pour la première fois de la série.

Deux précautions, en plus de celles de l'étape 9 :

- ces 230 parties ont été jouées sur une machine distante, avec **Stockfish
  16** ; les étalons des étapes précédentes venaient de l'exécutable Windows.
  Le réglage d'Elo vise la même échelle, mais ce n'est pas le même programme ;
- `tt1s` et `it1s` n'ont joué qu'entre eux : la page Stats les met dans un
  groupe à part, sans cote CCRL. Ils sont faits pour jouer contre toi.

---

## Étape 9 — quel Elo, en vrai ?

Nos Elo n'ont pas d'unité. `+1723` veut dire « 1723 points de plus que
Random v0 », et ce zéro est arbitraire. Un Elo n'a de sens qu'à l'intérieur
d'une population de joueurs qui se sont affrontés : chess.com, Lichess, la FIDE
et les classements de moteurs sont des populations différentes. Pour traduire,
il faut un **étalon** — un adversaire dont on connaît la cote.

### Stockfish bridé

Stockfish sait jouer volontairement moins bien, à une force réglée en Elo.
Trois étalons sont au registre : `sf1400`, `sf1700` et `sf2000`.

```bash
python tools/ligue.py --moteurs ab3,ab4,pos3,sf1400,sf1700,sf2000 --liste
python tools/ligue.py --moteurs ab3,ab4,pos3,sf1400,sf1700,sf2000
```

Grâce au contrat `Engine.choose_move` posé au premier épisode, Stockfish n'est
qu'un moteur de plus : la ligue, l'arène, l'interface et la page Stats le
prennent sans une ligne de code en plus. Il publie même sa réflexion dans le
panneau, comme les nôtres.

Ce que vaut l'étalon, honnêtement :

- son Elo est calibré sur **CCRL**, un classement **de moteurs entre eux**,
  pas sur des humains. Un 1400 CCRL n'est pas un 1400 chess.com ;
- il est calibré à 2 minutes + 1 seconde, et on le fait jouer à 0,1 seconde par
  coup pour que les tournois restent rapides ;
- bridé, il tire ses coups au hasard parmi les bons : ses parties ne sont pas
  reproductibles à l'identique.

### Ce que la page Stats en fait

Une colonne **CCRL ~** traduit chaque Elo interne : on ajoute le décalage qui
amène les étalons à leur cote nominale. Un seul étalon suffit à le calculer ;
plusieurs permettent de **vérifier l'échelle**. Si `sf1700` finit 300 points
au-dessus de `sf1400` dans notre classement, l'échelle a la bonne pente
(étirement 1,00). S'il finit 450 points au-dessus, nos écarts sont gonflés de
moitié (étirement 1,50), et le pied de tableau le dit.

Le calcul est vérifié sur une vérité connue : des duels générés exactement selon
la formule de l'Elo, à partir de cotes choisies d'avance. L'ancrage les retrouve
à 3 points près, et repère une échelle gonflée de 50 % (étirement mesuré 1,49).

Un étalon qui gagne quasiment toutes ses parties ne donne qu'une **borne** : on
sait que nos moteurs sont en dessous, pas de combien. La colonne affiche alors
`< 1400` au lieu de `~ 1400`.

### Le résultat

`python tools/ligue.py --moteurs ab3,ab4,pos3,sf1400,sf1700,sf2000` : 12 duels,
264 parties contre les étalons.

```
Alphabêta v3 · P4      ~ 1308 CCRL     22,5 % contre Stockfish 1400
Positionnel v4 · P3    ~ 1277 CCRL     22,5 % contre Stockfish 1400
Alphabêta v3 · P3      ~ 1154 CCRL     13,0 % contre Stockfish 1400
```

À lire avec trois précautions, que la page affiche aussi :

- **±100 points environ.** Vingt parties à 22,5 % situent l'écart à une
  centaine de points près. C'est un ordre de grandeur solide, pas une cote.
- **L'étirement vaut 0,55.** Entre eux, les étalons ne sont pas espacés comme
  annoncé : `sf1700` ne fait que 37,5 % contre `sf2000`, l'équivalent de
  90 points au lieu de 300. Ils sont calibrés à 2 min + 1 s, et à 0,1 s par
  coup leurs niveaux se tassent. D'où la pondération : chaque étalon compte
  selon l'**information** de ses duels contre nous (parties × p × (1 − p)).
  `sf1400`, accroché, pèse 59 % ; `sf2000`, qui gagne presque tout, 21 %.
- **En dessous, on extrapole.** Minimax, Glouton et Random sont à plus de
  300 points sous le plus faible étalon : leur cote CCRL prolonge une chaîne de
  duels entre nos moteurs, et toute erreur de pente s'y accumule. La page les
  grise.

### Mise à jour après l'étape 8

Avec 2 595 parties de tournoi, l'ancrage a bougé : `sf1400` a joué 217
parties et pèse maintenant 61 % du calage. Les anciennes versions descendent
d'une cinquantaine de points (`ab4` ~ 1 254, `pos3` ~ 1 208), ce qui reste dans
la marge de ±100 annoncée. L'étirement des étalons vaut 0,50 : entre eux, à
0,1 s par coup, ils restent deux fois plus serrés qu'annoncé.

```
Transposition v6 · 10k   ~ 1 719 CCRL
Quiescence v5 · P3       ~ 1 655
Itératif v5 · 10k        ~ 1 459
Positionnel v4 · P4      ~ 1 447
Alphabêta v3 · P4        ~ 1 254
Positionnel v4 · P3      ~ 1 208
```

Le modèle prédit les 37 duels à 2,1 points près.

### La campagne de précision

Pour resserrer le classement, une campagne en deux moitiés :

- **sur ton PC**, tout ce qui joue contre Stockfish (l'exécutable Windows,
  Stockfish 19) et les moteurs à budget en secondes, dont la force dépend du
  processeur : `it1s`, `it3s`, `it10k`, `it50k` contre `sf1700` ;
- **sur une machine distante**, uniquement des duels entre nos moteurs à
  budget en positions ou à profondeur fixe, qui jouent exactement pareil
  partout, en choisissant des paires de force proche (un duel à 50 % renseigne
  bien plus qu'un duel à 95 %).

Les résultats qui ont le plus corrigé l'échelle :

```
it10k contre pos4        39 victoires   1 nulle    0 défaite   (Elo « égaux » avant le duel)
pos4  contre ab4         28 victoires   2 nulles   0 défaite
tt50k contre tt10k       22 victoires   8 nulles   0 défaite
it50k contre tt10k       16 victoires   5 nulles   9 défaites
it10k contre Stockfish 1700   46 victoires  14 nulles  40 défaites
```

Avec 3 180 parties et 49 duels :

```
Transposition v6 · 50k   ~ 2 117 CCRL   (30 parties, un seul adversaire : fragile)
Itératif v5 · 50k        ~ 1 888
Transposition v6 · 10k   ~ 1 809
Itératif v5 · 10k        ~ 1 711
Quiescence v5 · P3       ~ 1 682
Positionnel v4 · P4      ~ 1 453
Alphabêta v3 · P5        ~ 1 447
Alphabêta v3 · P4        ~ 1 189
Positionnel v4 · P3      ~ 1 152
```

**Un duel rejoué à l'identique.** Le fichier du duel `it50k` contre `tt10k` a
été perdu une première fois, avant d'avoir été copié. Rejoué un mois plus tard,
sur une autre machine : **16 victoires, 5 nulles, 9 défaites — exactement le
même résultat**. Avec un budget en positions et les mêmes graines, chaque
partie se rejoue coup pour coup. C'est la reproductibilité promise à l'étape 7,
vérifiée en vrai.

L'étirement reste à 0,50 et l'erreur du modèle à 3 points : les étalons,
joués à 0,1 s par coup, sont toujours deux fois plus serrés qu'annoncé. Les
cotes CCRL restent des ordres de grandeur ; le classement Lichess de l'étape 10
sera la vraie mesure. `random` contre Stockfish 1400 (50 défaites sur 50) ne
renseigne pas : un 0 % dit seulement « en dessous ».

### Pourquoi pas directement chess.com

Le règlement de fair-play de chess.com interdit les moteurs et les bots, y
compris en parties non classées et sur un compte dédié, sauf accord préalable
accordé à un créateur de contenu. La vraie mesure face à des humains viendra à
l'étape 10, avec un compte BOT sur Lichess, qui l'autorise.

### Deux pièges rencontrés

Le calibrage chronométrait aussi le **démarrage** de Stockfish (lancement du
processus, chargement de son réseau de neurones) dans son premier coup : il
apparaissait à 370 ms par coup pour 100 réellement joués. Un coup
d'échauffement non chronométré règle ça.

Le premier test ne se terminait jamais. Le fil de fond qui dialogue avec
Stockfish n'est pas un fil « démon » : à la sortie, Python attend sa fin
**avant** d'exécuter les fonctions de nettoyage. Or c'était justement le
nettoyage qui arrêtait Stockfish, donc ce fil. Chacun attendait l'autre. On
ferme maintenant Stockfish au moment où Python commence à attendre les fils.

---

## Étape 10 — il parle la langue des logiciels d'échecs

Jusqu'ici, nos moteurs ne jouaient que chez nous : dans notre interface, dans
nos tournois. Pour affronter de vrais joueurs, il faut parler **UCI**
(*Universal Chess Interface*), le protocole texte que comprennent tous les
logiciels d'échecs : Cute Chess, Arena, En Croissant… et lichess-bot.

### Le protocole

`python uci.py`, puis on lui écrit ligne par ligne :

```
uci                                   -> id name Chess_IA_Project (ttpendule) … uciok
isready                               -> readyok
position startpos moves e2e4
go wtime 180000 btime 175000 winc 2000 binc 2000
                                      -> info depth 5 nodes 7510 score cp 31 pv g1f3 g8f6 …
                                      -> bestmove b8c6
quit
```

Le logiciel donne la position, la pendule des deux camps, et attend un coup.
Pendant la recherche, le moteur publie des lignes `info` : c'est exactement ce
que notre panneau de réflexion affiche depuis l'étape 2, traduit dans le format
standard. Les scores de mat sont annoncés en coups (`score mate 2`).

Grâce au contrat `Engine.choose_move` posé au premier épisode, **n'importe quel
moteur du registre** parle UCI : l'option `Moteur` les propose tous. On peut
faire jouer `Random v0` dans Cute Chess, si on veut.

`stop` est géré : le moteur cherche dans un fil à part, et un `stop` met son
budget à zéro. Il remonte alors avec le meilleur coup de la dernière itération
terminée — l'étape 7 servait déjà à ça.

### Une vraie pendule

Une partie en ligne ne donne pas « 10 000 positions par coup » : elle donne
une pendule. Le moteur `ttpendule` (`Transposition v6 · pendule`) répartit son
temps lui-même :

- il suppose qu'il reste une trentaine de coups à jouer (moins quand la partie
  avance, jamais moins de 20) ;
- il s'accorde sa part du temps restant, plus les trois quarts de l'incrément ;
- jamais plus du quart du temps restant sur un seul coup, et 0,15 s de marge
  pour la transmission.

En 3 min + 2 s, il s'accorde environ 6,6 s au premier coup. Le test simule 120
coups en 1 minute sans incrément, avec 5 % de dépassement à chaque coup : il ne
tombe pas au temps.

Dans nos tournois et dans l'interface, personne ne lui donne de pendule : il
joue alors comme dans une partie en 3 min + 2 s, avec une pendule virtuelle
qu'il tient lui-même.

### Le bot Lichess

Lichess autorise les bots, sur un compte dédié. Le pont entre Lichess et un
moteur UCI est un projet officiel : **lichess-bot**. Tout ce qui touche au
compte et au jeton d'accès, c'est toi qui le fais : le jeton ne doit jamais se
retrouver dans ce projet ni dans une conversation.

1. **Crée un nouveau compte Lichess** pour le bot. Il ne doit avoir joué
   **aucune partie** : un compte qui a déjà joué ne peut pas devenir un bot.
2. Connecté avec ce compte, crée un **jeton d'accès** sur
   <https://lichess.org/account/oauth/token/create> avec la permission
   **`bot:play`** (« Play games with the bot API »). Garde-le pour toi.
3. **lichess-bot est déjà téléchargé** à côté du projet, dans
   `Projets/lichess-bot` (version du 22 novembre 2026), et son `config.yml` est
   déjà réglé pour notre moteur. Vérifié : lichess-bot charge ce fichier, lance
   `moteur_uci.sh` et obtient un coup. Il ne manque que le jeton.
4. Dans WSL, **installe ses dépendances**, une seule fois. lichess-bot demande
   Python 3.11 ou plus ; le script lui crée un environnement conda `lichess`
   (le moteur, lui, continue de tourner avec l'environnement `chess`) :

   ```bash
   bash lichess/installer_lichess_bot.sh
   ```

5. **Colle ton jeton** dans `Projets/lichess-bot/config.yml`, à la place de
   `COLLE_TON_JETON_ICI` (première ligne). Ce fichier est hors du projet : le
   jeton n'arrive jamais dans le dépôt.
6. **Passe le compte en BOT** — c'est définitif :

   ```bash
   bash lichess/lancer_bot.sh -u
   ```

7. Ensuite, pour lancer le bot : `bash lichess/lancer_bot.sh` ; `Ctrl+C` pour
   l'arrêter. Il accepte les défis selon les réglages, une partie à la fois.

Le lanceur `lichess/moteur_uci.sh` choisit le bon Python tout seul : celui de
la variable `CHESS_PYTHON` si tu la définis, sinon celui de ton environnement
conda `chess`, sinon `python3`. `lichess/config_extrait.yml` garde la trace
des réglages modifiés par rapport au fichier par défaut de lichess-bot (pas de
bullet, une partie à la fois, pas de livres d'ouverture en ligne : chaque coup
vient de notre moteur).

Les réglages proposés refusent le bullet sans incrément : en Python, chaque
dixième de seconde compte, et le réseau en consomme déjà.

### Le premier verdict de Lichess

33 parties classées en blitz (3 ou 5 minutes + 2 ou 3 secondes), le 25 novembre,
presque toutes contre d'autres bots : **7 victoires, 4 nulles, 22 défaites**,
et un classement qui se stabilise autour de **1 670**.

Sur les 27 parties enregistrées (l'enregistrement a été activé en route) :

```
adversaires classés    parties   score
1400 – 1699               9        61 %
1700 – 1899               8        19 %
1900 et plus             10         0 %
```

- **Le classement de départ trompe.** Un compte BOT neuf démarre à 3000
  (provisoire). Il ne descend qu'en perdant, et il ne perd que contre plus fort :
  il faut lui donner des adversaires proches de son classement. Battre un bot
  classé 1 000 points plus bas rapporte exactement 0 point.
- **Une seule perte au temps, et ce n'est pas le moteur.** Le journal montre
  qu'il avait répondu en 5,3 secondes ; c'est l'envoi du coup à Lichess qui est
  resté bloqué dix-sept minutes (PC en veille ou connexion coupée). Pendant que
  le bot tourne, le PC ne doit pas se mettre en veille.
- **Il réfléchit environ 6 secondes par coup** et atteint le plus souvent la
  profondeur 4 ou 5. Mais il termine ses parties avec près de deux minutes
  inutilisées : la règle de l'étape 7 (ne pas commencer une itération après 40 %
  du temps prévu) le rend trop prudent.
- **Ce classement n'est pas celui d'un humain.** Le bot joue surtout contre
  d'autres bots, souvent écrits en C et des centaines de fois plus rapides. On
  le compare à notre estimation CCRL (~1 800 pour `tt10k`) avec prudence :
  ce ne sont pas les mêmes adversaires.

### Réfléchir pendant que l'adversaire réfléchit

Avec son coup, le moteur connaît déjà la réponse qu'il attend : c'est le
deuxième coup de sa variante principale. Les parties de Lichess permettent de
vérifier ce pari après coup (`python tools/bilan_lichess.py`) :

```
prediction du coup adverse : 603 sur 1333 (45 %)
```

**Près d'une fois sur deux, il devine juste.** D'où la réflexion sur le temps
adverse (*pondering*) : pendant que l'adversaire réfléchit, le moteur cherche
déjà la position d'après le coup attendu.

- si l'adversaire le joue (`ponderhit` en UCI), la recherche continue : le
  temps passé était gratuit, et le moteur y ajoute son temps normal ;
- sinon (`stop`), on abandonne ce calcul… mais pas tout à fait : la table de
  transposition de l'étape 8 garde ce qu'elle a appris, et les positions déjà
  vues servent à trier la vraie recherche.

`uci.py` gère les trois messages (`bestmove … ponder …`, `go ponder`,
`ponderhit`). Le prix : un cœur du processeur travaille aussi pendant le temps
de l'adversaire.

**Le taux de réussite est suivi en direct** : après chaque coup adverse, une
ligne `info string prediction 12/25 (48 %)`, et à la fin de chaque partie une
ligne dans `logs/lichess/predictions.csv`. `tools/bilan_lichess.py` en fait la
synthèse, avec le reste du bilan (score, classement, usage du temps).

### La pendule v2 : oser dépenser son temps

La v1 finissait ses parties avec près de deux minutes inutilisées : elle ne
commençait jamais une profondeur après 40 % du temps prévu. `ttpendule2` a deux
limites au lieu d'une :

- un budget **souple** (le temps prévu) : passé ce temps, plus de nouvelle
  profondeur ;
- un budget **dur** (trois fois plus, jamais plus du quart du temps restant) :
  la limite absolue.

Avant chaque profondeur, elle **prédit** son coût d'après les précédentes. Si
elle peut finir avant la limite dure, elle y va. Sinon, s'il reste au moins la
moitié du temps prévu, elle commence quand même et s'arrête au budget souple :
un coup qui bat l'ancien meilleur est gardé, et la table garde le reste.

### Mesurer ce qui dépend du temps réel

Nos tournois donnent un budget par coup ; ils ne peuvent mesurer ni une
pendule, ni la réflexion pendant le temps de l'autre. `tools/match_uci.py`
fait jouer deux programmes UCI l'un contre l'autre, chacun avec sa vraie
pendule :

```bash
python tools/match_uci.py ttpendule2 ttpendule -n 30 --cadence 60+1
python tools/match_uci.py ttpendule2 ttpendule2 --ponder-a -n 30 --cadence 60+1
```

Les deux matchs, 30 parties chacun en 1 min + 1 s par coup :

```
ttpendule2 contre ttpendule              12 victoires  7 nulles  11 défaites   52 %
ttpendule2 + réflexion adverse
           contre ttpendule2             17 victoires  9 nulles   4 défaites   72 %   ~ +160 Elo
```

- **La pendule v2 ne change rien de mesurable.** Elle dépense bien plus son
  temps (7 s restantes en fin de partie, contre 18 pour la v1), mais 52 % sur
  30 parties, c'est l'égalité. Mieux répartir le temps ne suffit pas quand la
  profondeur suivante coûte six à dix fois la précédente : le temps gagné ne
  paie presque jamais un demi-coup de plus.
- **La réflexion sur le temps adverse, elle, paie franchement** : 72 %, environ
  +160 Elo. C'est du temps en plus, pas du temps mieux réparti.
- **Une précaution.** Ici, le moteur jouait contre lui-même : il devine 67 % des
  réponses de son adversaire, puisque c'est le même programme. Sur Lichess, face
  à des moteurs qui pensent autrement, il n'en devine que 45 %. Le gain y sera
  plus faible — le suivi des prédictions dira de combien.

### Ce qu'on attend de Lichess

Notre échelle CCRL est un ordre de grandeur : les étalons Stockfish, joués à
0,1 s par coup, sont deux fois plus serrés entre eux qu'annoncé. Lichess
donne enfin un **classement face à de vrais adversaires**, humains et bots,
dans les cadences où le moteur joue vraiment. C'est le chiffre qui comptera
pour la vidéo — avec une précaution : un classement Lichess se stabilise
après une cinquantaine de parties, pas avant.
