# Fiche 03 - note d'un critère (`scripts/evaluation_agentic.py`, fonctions `noter` et `_noter_ratio`)

## But
Convertir le résultat du détecteur d'un critère (fiche 06) en une note : un entier de 2 à 10, ou « non mesuré », ou « non applicable ».

## Entrées
- La définition du critère : son nom et son mode, parmi `binaire` (21 critères sur 24, dont `conformite_resultats`), `echelle` (`niveau_orchestration`), `ratio_inv` (`blocages_traces`), `part` (`structure_mandats_agents`). `conformite_resultats` est `binaire` mais soumis aussi à la règle de taille d'échantillon.
- Le résultat du détecteur : `etat`, `signaux` (liste de textes), et selon le critère `ratio`, `n`, `niveau`.

## Sorties
Un couple (valeur, note). La note est l'un de : 2, 4, 6, 8, 10, « non mesuré », « non applicable ».

## Règles (dans cet ordre)
1. Résultat absent ou illisible : « non mesuré ».
2. `etat = non applicable` : « non applicable ».
3. `etat` différent de `mesure` : « non mesuré ».
4. Critère de ratio (`blocages_traces`, `conformite_resultats`) :
   - `ratio` doit être un nombre fini entre 0 et 1, sinon « non mesuré ».
   - n = la clé `n` du détecteur si c'est un entier >= 0 ; sinon lu dans un signal : pour `blocages_traces`, le texte finissant par « : A exécution(s), B en échec » donne n = A ; pour `conformite_resultats`, le texte commençant par « A/B exécutions closes » donne n = B. Aucun n lisible : « non mesuré ».
   - n < `10` (minimum d'observations, décision utilisateur 2026-11-20) : « non mesuré ».
   - sinon `blocages_traces` : note = `bande(ratio, (0,05 ; 0,1 ; 0,2 ; 0,35), décroissant)` (fiche 02) ; `conformite_resultats` : 10 si au moins un signal, sinon 2.
   - `blocages_traces` seulement : si les bandes des deux bornes de l'intervalle de Wilson (fiche 01) diffèrent, la note reste la note ponctuelle mais la valeur est étiquetée « incertain », avec la plage (plus petite note, plus grande note) des deux bandes. Bornes dans la même bande : pas d'étiquette.
5. Mode `echelle` : niveau entier 0 à 5, avec 0 ou 1 -> 2, 2 -> 4, 3 -> 6, 4 -> 8, 5 -> 10 ; autre valeur : « non mesuré ».
6. Mode `part` : ratio nombre requis (sinon « non mesuré »), note = `bande(ratio, (0,25 ; 0,45 ; 0,65 ; 0,95), croissant)`.
7. Mode `binaire` : 10 si au moins un signal est trouvé, sinon 2. C'est une déclaration de présence, pas une preuve de fonctionnement.

## Cas limites
- Un signal vide ou une liste de signaux vide : 2, jamais « non mesuré » (le détecteur a mesuré et n'a rien trouvé).
- Une note 10 binaire peut venir d'un fichier vide qui porte le bon nom.
- Un ratio parfait (0 échec) avec n < 10 reste « non mesuré » : trop peu d'observations pour conclure.
- À n = 10 avec 1 échec, la note est 6 alors que l'intervalle de Wilson (0,018 ; 0,404) couvre les notes 2 à 10 : note peu discriminante, désormais étiquetée « incertain » (plage 2 à 10).

## Exemples
Commande : `py -c "import sys; sys.path.insert(0,'scripts'); import evaluation_agentic as ea; print(ea.noter(ea._crit('blocages_traces'), {'etat':'mesure','signaux':['x'],'ratio':0.1,'n':10}))"`

```exemples
EXEMPLE note('blocages_traces', etat='mesure', signaux=['x'], ratio=0.1, n=10) => 6
EXEMPLE note('blocages_traces', etat='mesure', signaux=['x'], ratio=0.1, n=9) => 'non mesuré'
EXEMPLE plage('blocages_traces', 0.1, 10) => (2, 10)
EXEMPLE plage('blocages_traces', 0.5, 40) => (2, 2)
EXEMPLE plage('blocages_traces', 0.1, 225) => (6, 8)
EXEMPLE note('blocages_traces', etat='mesure', signaux=['x'], ratio=0.0, n=40) => 10
EXEMPLE note('blocages_traces', etat='mesure', signaux=['x'], ratio=0.5, n=40) => 2
EXEMPLE note('blocages_traces', etat='mesure', signaux=['x'], ratio=0.1) => 'non mesuré'
EXEMPLE note('blocages_traces', etat='mesure', signaux=['journal: 20 exécution(s), 2 en échec'], ratio=0.1) => 6
EXEMPLE note('conformite_resultats', etat='mesure', signaux=['12/12 exécutions closes'], ratio=1.0, n=12) => 10
EXEMPLE note('conformite_resultats', etat='mesure', signaux=[], ratio=0.2, n=12) => 2
EXEMPLE note('conformite_resultats', etat='mesure', signaux=['x'], ratio=1.0, n=5) => 'non mesuré'
EXEMPLE note('niveau_orchestration', etat='mesure', signaux=['x'], niveau=3) => 6
EXEMPLE note('niveau_orchestration', etat='mesure', signaux=['x'], niveau=0) => 2
EXEMPLE note('niveau_orchestration', etat='mesure', signaux=['x'], niveau=7) => 'non mesuré'
EXEMPLE note('linter_configure', etat='mesure', signaux=['ruff.toml']) => 10
EXEMPLE note('linter_configure', etat='mesure', signaux=[]) => 2
EXEMPLE note('linter_configure', etat='non mesure', signaux=['x']) => 'non mesuré'
EXEMPLE note('solution_agentic_maitrisee', etat='non applicable', signaux=[]) => 'non applicable'
EXEMPLE note('structure_mandats_agents', etat='mesure', signaux=['x'], ratio=0.5) => 6
EXEMPLE note('structure_mandats_agents', etat='mesure', signaux=['x'], ratio=0.97) => 10
EXEMPLE note('structure_mandats_agents', etat='mesure', signaux=['x']) => 'non mesuré'
```
