# Vision — elle voit le vrai plateau

Une webcam fixée au-dessus d'un vrai échiquier, branchée sur l'ordinateur : le
programme suit la partie, et le moteur du projet propose les coups.

Ce dossier **s'ajoute** au projet sans rien y changer : il importe les moteurs
(`engine`), le journal des parties (`gamelog`) et les sprites de l'interface
(`ui/pieces.py`), mais ne les modifie pas.

**Le principe.** On ne reconnaît pas les pièces une par une : c'est difficile
et peu fiable. On part de la position de départ, qui est connue, et on regarde
seulement **quelles cases ont changé** entre deux images. Parmi les coups
légaux (python-chess), on garde celui qui correspond le mieux à ces changements.

## Installation

En plus des dépendances du projet :

```powershell
conda activate chess
pip install -r vision/requirements.txt
python -m vision.test_vision        # doit finir par « Tout est vert. »
```

Toutes les commandes se lancent **depuis la racine du projet**, avec `-m`.

## Étape 1 — la calibration

Où est l'échiquier dans l'image, et dans quel sens ?

1. Pose le plateau en **position de départ** sous la webcam.
2. Lance `python -m vision.calibrer` (webcam 0), ou `--source 1` pour une
   autre webcam, ou `--source photo.jpg` pour une photo.
3. Clique les **4 coins de la zone de jeu** (pas ceux du cadre en bois), dans
   n'importe quel ordre. Une loupe aide à viser ; on peut ensuite attraper un
   coin pour l'ajuster.
4. La **vue de dessus** s'ouvre : le plateau redressé, le nom des 64 cases,
   **a1 en rouge**. Le sens est détecté tout seul (voir plus bas). S'il est
   faux, `R` tourne d'un quart de tour et `M` retourne en miroir.
5. `Entrée` sauvegarde dans `vision/donnees/calibration.json`.

Ensuite, `python -m vision.calibrer --verifier` affiche la grille sur l'image
du moment : si la webcam a bougé, ça se voit tout de suite.

| Touche | Effet |
|--------|-------|
| clic gauche | pose un coin, ou attrape un coin posé pour le déplacer |
| clic droit, `Retour arrière` | retire le dernier coin |
| `R` | tourne le plateau d'un quart de tour |
| `M` | miroir : a1 et h1 échangent leur place |
| `A` | relance la détection automatique du sens |
| `Entrée` | sauvegarde |
| `Échap`, `Q` | quitte sans sauvegarder |

### Le redressement

Quatre coins suffisent pour calculer une **homographie** : une matrice 3×3 qui
envoie n'importe quel point de l'image de la webcam vers une vue « vue d'en
haut », un carré de 800 pixels où chaque case fait exactement 100 × 100. Peu
importe l'angle de la webcam : après redressement, la case e4 est toujours au
même endroit.

### De quel côté sont les Blancs ?

Le programme le devine sur la position de départ, avec trois indices :

1. **les rangées pleines** : seules les deux rangées de chaque bord sont
   occupées, et une case vide est unie alors qu'une pièce ne l'est pas ;
2. **les pièces claires** : dans chaque case occupée, on compare le centre (la
   pièce) au pourtour (le fond de la case). Les pièces blanches ressortent en
   clair. On ne compare pas la luminosité brute : une lampe posée d'un côté
   suffirait à la renverser ;
3. **a1 est une case foncée** : le milieu vide montre le damier. Des deux coins
   du côté des Blancs, a1 est celui qui tombe sur une case foncée. C'est ce
   qui détecte une webcam qui retourne l'image.

Chaque indice donne une confiance entre 0 et 1 ; on garde la plus faible.
**Sous 0,6, le programme ne devine pas** : il te demande de placer a1 toi-même
avec `R` et `M`, et redemande confirmation avant de sauvegarder.

### Le fichier de calibration

```json
{
  "version": 1,
  "cree_le": "2026-12-01T15:42:00",
  "source": "webcam:0",
  "taille_image": [1280, 720],
  "coins_image": [[412.0, 88.0], [905.0, 95.0], [1010.0, 640.0], [300.0, 632.0]],
  "taille_vue_dessus": 800,
  "orientation": {"a1": "bas-gauche", "h1": "bas-droite", "blancs": "bas"},
  "detection_orientation": {"methode": "auto", "confiance": 0.91},
  "homographie": [[...], [...], [...]]
}
```

- `coins_image` : haut-gauche, haut-droite, bas-droite, bas-gauche, en pixels
  de l'image de la webcam ;
- `orientation` : le coin de la vue de dessus où se trouve a1, et celui où se
  trouve h1. Ces deux coins couvrent les quatre rotations et le miroir ;
  `blancs` est là pour être lu, il s'en déduit ;
- `homographie` : redondante (elle se recalcule depuis les coins), mais
  utilisable telle quelle par un autre programme.

Le dossier `vision/donnees/` est hors dépôt : la calibration dépend de ta
webcam, pas du code.

### Tester sans webcam

`fausse_photo` fabrique une photo de webcam dont on connaît la vérité : le
plateau dessiné avec les sprites de l'interface, posé de travers en
perspective, avec une lampe d'un côté et du bruit de capteur.

```powershell
python -m vision.fausse_photo --sortie vision/donnees/fausse.jpg
python -m vision.fausse_photo --blancs gauche --miroir --graine 7 --sortie vision/donnees/fausse2.jpg
python -m vision.calibrer --source vision/donnees/fausse.jpg
```

Le script affiche aussi les vrais coins, pour calibrer sans un clic :

```powershell
python -m vision.calibrer --source vision/donnees/fausse.jpg --coins "x,y;x,y;x,y;x,y" `
    --sans-fenetre --apercu vision/donnees/apercu.png
```

`python -m vision.test_vision` vérifie tout ça automatiquement : les 8
orientations (4 côtés, miroir ou non) sous 3 éclairages, avec des clics
imprécis de 3 pixels, le plateau vide (aucune devinette), le fichier JSON,
les sources d'images.

## Étape 2 — la détection du coup

```powershell
python -m vision.suivre --source 1                                   # détection automatique
python -m vision.suivre --source 1 --declencheur clavier             # Espace après chaque coup
python -m vision.suivre --source 1 --enregistrer vision/donnees/parties/essai1
python -m vision.evaluer --dossier vision/donnees/parties/essai1     # taux de coups reconnus
```

**Si le plateau ou le téléphone a bougé, recalibre d'abord** (`calibrer`
recharge les anciens coins : il suffit de les faire glisser).

### Quelles cases ont changé ?

On compare l'image d'avant le coup à celle d'après, case par case : la
distance de couleur moyenne (dans l'espace Lab) à l'intérieur de chaque case,
sans ses bords. Sur le vrai plateau, à caméra immobile, une case qui n'a pas
bougé change de 2 (3,5 au pire) : c'est le bruit du capteur. Une case
« change » au-delà de 8.

Avant de comparer :

- on **compense l'exposition** : le téléphone éclaircit ou assombrit tout seul
  l'image, mais presque toutes les cases sont inchangées, donc le décalage
  médian, c'est l'exposition ;
- on **recale** les deux images : un coup de coude dans la table fait glisser
  la vue de quelques pixels, et toutes les cases auraient l'air d'avoir changé.
  La corrélation de phase retrouve ce glissement (jusqu'à 20 pixels de la vue
  de dessus, soit un cinquième de case).

### Quel coup légal ?

Chaque coup légal touche des cases précises : 2 pour un coup simple ou une
capture, 4 pour un roque, 3 pour une prise en passant (le pion pris n'est pas
sur la case d'arrivée). Les quatre promotions d'un pion touchent les mêmes
cases : elles forment un seul candidat, joué en **dame par défaut**
(`--promotion demander` pour choisir, ou `D T F C` quand on te le demande).

Pour chaque candidat, deux questions :

- ses cases ont-elles **toutes** changé ? C'est la plus faible qui compte ;
- une **autre** case a-t-elle changé ? C'est la plus forte qui compte. Une case
  voisine compte à moitié : une pièce haute penche sur l'image et déborde
  chez sa voisine.

Le coup est joué tout seul seulement si toutes ses cases ont changé, si rien
d'autre n'a changé, et s'il devance nettement le deuxième candidat. Sinon,
**on ne devine pas** : les candidats s'affichent, numérotés, avec des flèches
sur l'image, et tu choisis avec `1` à `5`, ou tu corriges le plateau et tu
appuies sur `Espace`.

### Quand prendre la photo ?

- `auto` : quand quelque chose a bougé au-dessus du plateau (ta main), puis que
  l'image est restée immobile une seconde ;
- `clavier` : quand tu appuies sur `Espace`.

À l'étape 4, la pendule Arduino donnera ce signal : appuyer sur la pendule,
c'est dire « mon coup est fini, ma main est partie ».

| Touche | Effet |
|--------|-------|
| `Espace` | analyser maintenant |
| `1` … `5` | choisir un candidat, quand la détection te le demande |
| `D` `T` `F` `C` | pièce de promotion |
| `U` | annuler le dernier coup |
| `R` | l'image actuelle devient la référence, sans coup (pièce effleurée, lumière changée) |
| `V` | vérifier que le plateau colle à la position connue |
| `E` | corriger la position à la main (voir plus bas) |
| `Échap`, `Q` | terminer : la partie s'affiche en PGN |

### Vérifier la position, et la corriger

Le suivi ne reconnaît pas les pièces : il part d'une position connue. Si le
vrai plateau est mal rangé au départ, tout ce qui suit est faux. C'est ce qui
est arrivé dans `essai1` : le roi et la dame noirs étaient échangés, donc le
programme prenait la dame pour le roi.

**L'écran de départ.** Avant de commencer, `suivre` compare le plateau à la
position de départ, case par case : vide, pièce blanche ou pièce noire. Les
cases qui ne collent pas sont encadrées en rouge, sur la caméra et sur le
plateau attendu, et la vérification se refait toute seule pendant que tu
ranges. `Entrée` commence la partie. S'il reste des cases rouges, il faut
appuyer deux fois sur `Entrée` pour commencer quand même.

**Ce que la caméra ne voit pas.** Deux pièces de même couleur échangées
(roi et dame, fou et cavalier) passent inaperçues : vues de dessus, elles
ont la même couleur et occupent les mêmes cases. L'écran rappelle donc où
doivent être les rois et les dames (« la dame sur sa couleur »), à vérifier
à l'œil.

**Comment.** Pour chaque case, on mesure la couleur du centre, son contraste
avec le pourtour de la case et sa texture (contours, reflets d'une pièce
vernie). On n'impose aucune couleur : le programme apprend sur l'image même
à quoi ressemblent, sur *ce* plateau et sous *cette* lumière, une case claire
vide, une pièce bleue sur case bleue, etc. Il prend la médiane de chaque
groupe, ce qui fait qu'une ou deux pièces mal placées ne la faussent pas. Une
case est signalée quand elle ressemble *nettement* plus à un autre contenu.
Sur la vraie photo d'`essai1`, une position juste ne donne aucune alerte, et
une pièce déplacée, ajoutée ou retirée est trouvée, même un pion bleu absent
d'une case bleue.

**Pendant la partie.** Le modèle appris au départ sert après chaque coup. Si
le plateau ne colle plus (un coup mal compris, par exemple), le bandeau
devient rouge : `U` annule le coup, `E` corrige la position.

**Corriger la position (`E`).** Le plateau de droite devient modifiable :

| Action | Effet |
|--------|-------|
| clic sur une case, puis sur une autre | la pièce y va ; échange si la seconde est occupée |
| clic droit, `Retour arrière` | vide la case |
| `P` `C` `F` `T` `D` `R` | pose une pièce blanche sur la case choisie ; la même lettre une 2e fois : noire |
| `J` | change le trait |
| `Entrée` | valide (une position impossible est refusée, avec la raison) |
| `Échap` | annule la correction |

Au départ, la correction change la position attendue. En cours de partie, la
partie jouée jusque-là est gardée telle quelle. La suite repart de la
position corrigée, comme une nouvelle partie : un PGN ne sait pas dire « ici,
on a déplacé des pièces à la main ». Avec `--enregistrer`, elle va dans un
sous-dossier `suite1`, puis `suite2`…, chacun lisible par `evaluer`.

`--sans-verification` saute l'écran de départ.

### Mesurer : le mode hors ligne

`--enregistrer` garde une photo par position (`000_depart.jpg`,
`001_e2e4.jpg`…), la calibration et `partie.pgn`. `evaluer` rejoue ce dossier
et range chaque coup dans une des quatre cases :

| | |
|---|---|
| juste et sûr | reconnu tout seul |
| juste, demandé | on t'aurait demandé, et le bon coup était proposé |
| faux, demandé | on t'aurait demandé, sans proposer le bon coup |
| **FAUX ET SÛR** | un mauvais coup joué sans rien demander : ce qu'il ne faut jamais voir |

On peut aussi remplir un dossier à la main (photos au téléphone, dans l'ordre
des noms) et donner la partie avec `--pgn`.

Sur les fausses photos (`test_vision`), les 18 coups d'essai — captures, prise
en passant, les deux roques, promotion — sont reconnus tout seuls, y compris
avec la caméra décalée de 6 pixels.

## Jouer contre un robot

Dans l'accueil, choisis qui joue les **Blancs** et les **Noirs** : toi, ou un
robot (le bouton `<->` inverse les couleurs). En ligne de commande :

```powershell
python -m vision.suivre --source 1 --noirs tt1s                # toi aux Blancs
python -m vision.suivre --source 1 --blancs pos4 --noirs qs3   # robot contre robot
```

Quand c'est son tour, le robot réfléchit (le bandeau devient violet), puis une
**flèche violette** montre son coup, sur la caméra et sur le plateau, avec la
phrase à suivre : « le cavalier de g1 en f3 ». C'est toi qui le joues pour lui.
Contre un robot, la photo se prend **avec Espace**, une fois ta main retirée
(en automatique, une main posée une seconde sur le plateau passait pour un
coup). La caméra vérifie : toutes les cases de son coup doivent avoir changé,
et un autre coup net est refusé. Si elle ne le voit pas alors qu'il est joué :
`Entrée`. La croix de la fenêtre termine la partie, et la partie est
enregistrée à chaque coup.

**L'écran de jeu.** Sous les plateaux, une barre de couleur dit ce qu'il
faut faire maintenant : vert, à toi ; violet, au robot ; orange, un coup à
choisir ou un échec ; rouge, le plateau ne colle pas, ou la partie est finie
(mat, pat… aussi écrit en grand sur le plateau). À droite, le dernier coup
est surligné en jaune et le roi en échec en rouge. Quand la détection hésite,
chaque coup possible a sa couleur et une pastille numérotée : tape le numéro.

**Une fausse alerte** (une tour bleue au sommet clair, vue comme une pièce
blanche) : `I` l'ignore, tant que la pièce reste sur sa case. Le coup, lui,
était bien compris : pas besoin de corriger la position.

**Reprendre une partie** : dans l'accueil, choisis-la dans la liste, puis
`Reprendre la partie` et le demi-coup d'où repartir (la fin par défaut).
L'écran de vérification montre la position attendue : range le plateau
comme elle, ou ajuste-la avec `E`. Les joueurs sont ceux choisis dans
« Nouvelle partie » ; si c'est au robot, il joue en premier. Pas de pendule pour l'instant : chaque robot prend son temps.

Le registre `engine.ENGINES` compte 21 moteurs, utiles pour mesurer, trop
pour choisir. `robots.py` en garde une **échelle**, un par étape de la série,
sans les doublons de budget ni les moteurs à pendule :

| Robot | |
|---|---|
| `random` Random v0 | joue au hasard |
| `greedy` Glouton v1 | prend tout ce qui traîne |
| `minimax3` Minimax v2 · P3 | anticipe 3 demi-coups (lent) |
| `ab4` Alphabêta v3 · P4 | anticipe 4 demi-coups |
| `pos4` Positionnel v4 · P4 | regarde aussi où sont les pièces |
| `qs3` Quiescence v5 · P3 | ne s'arrête plus au milieu d'un échange |
| `tt1s`, `tt3s` Transposition v6 | le meilleur de la série, 1 ou 3 s par coup |
| `sf1400`, `sf1700`, `sf2000` | Stockfish bridé, s'il est installé |

## Les fichiers

```
vision/
├── source.py         # d'où viennent les images : webcam, photo, vidéo, dossier
├── calibration.py    # coins, homographie, cases, sens du plateau, JSON (sans fenêtre)
├── orientation.py    # de quel côté sont les Blancs ? (sur la position de départ)
├── dessin.py         # grille, nom des cases, bandeaux, loupe
├── changements.py     # étape 2 : quelles cases ont changé (exposition, recalage)
├── detection.py      # étape 2 : quel coup légal l'explique (aucune image ici)
├── verification.py   # étape 2 : le plateau colle-t-il à la position ? et sa correction
├── calibrer.py       # étape 1 : le script de calibration
├── suivre.py         # étape 2 : suivre une partie, enregistrer les photos, jouer contre un robot
├── robots.py         # les robots qu'on peut affronter : une échelle tirée de ENGINES
├── evaluer.py        # étape 2 : le taux de coups reconnus sur une partie enregistrée
├── fausse_photo.py   # de fausses photos de webcam, dont on connaît la vérité
└── test_vision.py    # les vérifications, sans webcam ni fenêtre
```

Les sept premiers n'ouvrent aucune fenêtre : la boucle de jeu (étape 3),
puis le futur échiquier automatique (chariot XY sous le plateau), s'en
serviront tels quels. `detection.py` ne regarde même pas d'image : il prend
64 scores de changement, d'où qu'ils viennent.

## La suite

- **Étape 3** — jouer contre `ttpendule2` sur le vrai plateau.
- **Étape 4** — la pendule Arduino, qui dira quand prendre la photo.
- **Plus tard** — reconnaître les pièces elles-mêmes (un petit réseau de
  neurones). Chaque partie enregistrée avec `--enregistrer` fournit des
  images de cases déjà étiquetées, puisque la position est connue à chaque
  coup : une dizaine de parties suffiraient pour un premier jeu de données.
