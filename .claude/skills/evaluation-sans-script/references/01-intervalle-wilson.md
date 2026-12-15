# Fiche 01 - intervalle de Wilson (`scripts/evaluation_agentic.py`, fonction `intervalle_wilson`)

## But
Donner, pour une proportion k/n (k échecs sur n exécutions), la fourchette à 95 % dans laquelle se trouve probablement la vraie proportion. Elle est affichée à côté d'une note de ratio ; elle ne sert pas à calculer la note (voir limites du README).

## Entrées
- `k` : entier, nombre d'observations « positives » (échecs pour `blocages_traces`), `0 <= k <= n`.
- `n` : entier strictement positif (la fonction n'est jamais appelée avec n < 10 : fiche 03).
- `z` : 1,96 (quantile normal bilatéral à 95 %).

## Sorties
Un couple `(bas, haut)` arrondi à 3 décimales, bornes dans [0, 1].

## Règles
1. p = k / n
2. d = 1 + z² / n
3. centre = (p + z² / (2n)) / d
4. demi-largeur = z × racine( p(1-p)/n + z² / (4n²) ) / d
5. bas = max(0, centre - demi-largeur) ; haut = min(1, centre + demi-largeur) ; chaque borne arrondie à 3 décimales (arrondi de Python : la moitié va au pair, sur la valeur flottante).
Pas de calculatrice : un LLM doit dérouler les étapes 1 à 5 chiffre par chiffre, avec z² = 3,8416, et vérifier au moins un des exemples ci-dessous avant de se fier à son calcul. Une erreur d'une unité sur la troisième décimale est tolérable pour l'affichage, jamais pour un test.

## Cas limites
- k = 0 : bas = 0,0 exactement (la borne basse est coupée à 0).
- k = n : haut = 1,0 exactement.
- n = 0 : division par zéro ; ne se produit pas, car le minimum de 10 observations est contrôlé avant (fiche 03).
- La méthode est un choix de l'outil, non sourcé ; elle suppose des exécutions indépendantes, ce qui est faux pour des exécutions d'une même session : l'intervalle réel est plus large.

## Exemples
Commande : `py -c "import sys; sys.path.insert(0,'scripts'); import evaluation_agentic as ea; print(ea.intervalle_wilson(1, 10))"`

```exemples
EXEMPLE wilson(0, 10) => (0.0, 0.278)
EXEMPLE wilson(1, 10) => (0.018, 0.404)
EXEMPLE wilson(5, 10) => (0.237, 0.763)
EXEMPLE wilson(10, 10) => (0.722, 1.0)
EXEMPLE wilson(3, 225) => (0.005, 0.038)
EXEMPLE wilson(9, 225) => (0.021, 0.074)
```
