# Fiche 05 - agrégation en axes et note globale (`scripts/evaluation_agentic.py`, fonctions `_axe`, `_globale`, `evaluer_projet`)

## But
Combiner les notes des 24 critères en deux notes d'axe (A « pratiques de développement », B « pratiques agentic »), puis en une note globale du dépôt.

## Entrées
- Pour un axe : la liste des critères avec leur note et leur poids (toujours 1), la date de mesure, l'instant courant.
- Pour la globale : les notes des axes et l'état du verrou sécurité (`ouvert` ou `ferme`).
- Facultatif : le fichier `.evaluation.json` à la racine du dépôt, qui peut déclarer `{"livre_un_produit": false}`.

## Sorties
Note d'axe : nombre à une décimale, ou « non mesuré ». Note globale : nombre à une décimale, « non mesuré » ou « bloquant ».

## Règles
1. Axe : si la date de mesure est périmée (fiche 04, seuil de `7` jours), l'axe vaut « non mesuré ».
2. Sinon, ne garder que les critères dont la note est un nombre : « non mesuré » et « non applicable » n'entrent jamais dans la moyenne. S'il n'en reste aucun, l'axe vaut « non mesuré ».
3. Sinon, note d'axe = somme(note x poids) / somme(poids), arrondie à une décimale par l'arrondi de Python (la moitié va au pair sur la valeur flottante : 6,85 donne 6,8).
4. Globale : si le verrou sécurité est ouvert, « bloquant », quelles que soient les notes. Sinon, moyenne simple des notes d'axe numériques et non informatives, arrondie à une décimale ; aucune note numérique : « non mesuré ».
5. Déclaration « sans produit » : seuls `epics_us_bien_formees` et `criteres_acceptance` passent « non applicable » ; mais si le détecteur a mesuré un vrai backlog (signaux non vides), la note mesurée est conservée et le critère porte une mention de contradiction.
6. Dans la route sans script, le verrou sécurité est supposé `ferme` sauf si le dépôt porte un constat de sécurité ouvert, accepté et non appliqué : c'est une lecture humaine, voir le README.

## Cas limites
- Un seul critère numérique suffit à noter un axe : noter aussi le nombre de critères mesurés à côté de la note.
- Les 4 axes « dispositif » du hub sont informatifs et hors moyenne ; ils n'existent pas hors du hub.
- Date de mesure absente : axe « non mesuré ».

## Exemples
Commande : `py -c "import sys; sys.path.insert(0,'scripts'); import evaluation_agentic as ea; print(ea._globale({'a':{'note':6.0,'informatif':False},'b':{'note':8.0,'informatif':False}}, {'etat':'ferme'}))"`

```exemples
EXEMPLE axe([10, 2, NM]) => 6.0
EXEMPLE axe([10, 8, 6, 3]) => 6.8
EXEMPLE axe([NM, NM]) => 'non mesuré'
EXEMPLE axe([]) => 'non mesuré'
EXEMPLE axe([10, 2], "2026-11-01T00:00:00+00:00") => 'non mesuré'
EXEMPLE axe([10, 2], None) => 'non mesuré'
EXEMPLE globale([6.0, 8.0]) => 7.0
EXEMPLE globale([6.0, NM]) => 6.0
EXEMPLE globale([NM, NM]) => 'non mesuré'
EXEMPLE globale([6.0, 8.0], True) => 'bloquant'
EXEMPLE globale([7.5, 6.2]) => 6.8
```
