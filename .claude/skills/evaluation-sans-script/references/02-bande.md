# Fiche 02 - bande de note (`scripts/evaluation_agentic.py`, fonction `bande`)

## But
Transformer un nombre (un ratio, une part) en note parmi 2, 4, 6, 8, 10 selon quatre seuils.

## Entrées
- `valeur` : nombre.
- `seuils` : quatre nombres rangés par ordre croissant. Valeurs en vigueur : échecs `blocages_traces` (0,05 ; 0,1 ; 0,2 ; 0,35) ; part `structure_mandats_agents` (0,25 ; 0,45 ; 0,65 ; 0,95).
- `croissant` : vrai si une valeur plus haute est meilleure (parts), faux si plus haute est pire (taux d'échec).

## Sorties
Une note entière dans {2, 4, 6, 8, 10}.

## Règles
1. rang = nombre de seuils pour lesquels `valeur >= seuil` (de 0 à 4). La borne basse d'une bande est incluse : bandes semi-ouvertes `[a, b[`.
2. Si croissant : note = NIVEAUX[rang] avec NIVEAUX = (2, 4, 6, 8, 10). Sinon : note = NIVEAUX[4 - rang].

## Cas limites
- Valeur exactement égale à un seuil : elle passe dans la bande supérieure du rang (0,05 pour les échecs : rang 1, note 8).
- Valeur au-dessus du dernier seuil : rang 4 (note 2 en décroissant, 10 en croissant).
- La note est placée sur la valeur ponctuelle, pas sur l'intervalle de Wilson (limite connue).

## Exemples
Commande : `py -c "import sys; sys.path.insert(0,'scripts'); import evaluation_agentic as ea; print(ea.bande(0.1,(0.05,0.1,0.2,0.35),False))"`

```exemples
EXEMPLE bande(0.1, (0.05,0.1,0.2,0.35), False) => 6
EXEMPLE bande(0.018, (0.05,0.1,0.2,0.35), False) => 10
EXEMPLE bande(0.05, (0.05,0.1,0.2,0.35), False) => 8
EXEMPLE bande(0.404, (0.05,0.1,0.2,0.35), False) => 2
EXEMPLE bande(0.45, (0.25,0.45,0.65,0.95), True) => 6
EXEMPLE bande(0.449, (0.25,0.45,0.65,0.95), True) => 4
```
