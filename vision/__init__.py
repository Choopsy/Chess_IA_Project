"""Elle voit le vrai plateau : une webcam au-dessus d'un vrai echiquier.

On ne reconnait pas les pieces une par une. On part de la position de depart,
qui est connue, et on regarde seulement quelles cases ont change entre deux
images ; python-chess dit ensuite quel coup legal correspond.

Deux sortes de fichiers dans ce dossier :

  - la *bibliotheque*, sans aucune fenetre : `source`, `calibration`,
    `orientation`, `dessin`. C'est elle que reutiliseront la boucle de jeu,
    puis le futur echiquier automatique (chariot XY) ;
  - les *scripts*, qui ouvrent des fenetres et attendent des clics :
    `calibrer`, `fausse_photo`, `test_vision`.

Rien ici ne modifie le reste du projet : on importe les moteurs, le journal
des parties et les sprites de l'interface, on ne les change pas.
"""
