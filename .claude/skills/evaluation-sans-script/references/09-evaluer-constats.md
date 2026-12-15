# Fiche 09 - taux d'erreur des constats du superviseur (`.claude/supervision/evaluation/evaluer_constats.py`)

## But
Mesurer, sur un jeu de référence de constats passés portant un verdict humain tracé, la part de constats faux (`non-fonde`), la part de constats périmés (`deja-resolu`) et, depuis le 2026-12-08, la part de défauts réels que le superviseur n'a pas émis (`faux-negatif`), chaque taux avec son intervalle de Wilson (fiche 01).

## Entrées
Un jeu JSONL (une ligne = un cas : `id`, `emetteur`, `projet`, `categorie`, `titre`, `preuve_origine`, `verdict_humain`, `classe`, `source_verite`). Classes admises : `fonde-et-corrige`, `non-fonde`, `deja-resolu`, `refuse-par-choix`, `faux-negatif` (défaut réel non émis : ce n'est pas un constat). Option `--cible <audit.json>` : ne garder que les cas dont le titre figure dans la cible.

## Sorties
`total`, `denominateur`, `taux_non_fonde`, `taux_deja_resolu`, `denominateur_faux_negatifs`, `taux_faux_negatif`, `intervalles` (clés `non_fonde`, `deja_resolu`, `faux_negatif` : [bas, haut] de Wilson, ou « aucun » si zéro observation), `par_classe`, puis les mêmes blocs par projet, par catégorie et par émetteur. Le rendu texte écrit chaque taux sous la forme « 1.3 % IC95 [0.5-3.8] ».

## Règles
1. Compter les cas par classe ; une classe inconnue n'est pas comptée.
2. denominateur = cas hors `refuse-par-choix` et hors `faux-negatif` (un refus assumé de l'humain n'est pas une erreur du superviseur ; un défaut non émis n'est pas un constat dont on mesure la précision).
3. taux_non_fonde = non-fonde / denominateur ; taux_deja_resolu = deja-resolu / denominateur.
4. Dénominateur nul : les taux valent « aucun » (None), jamais 0 % : « aucun cas mesuré » et « aucune erreur » sont deux choses opposées. Même règle pour l'intervalle (aucun, jamais [0 ; 0]).
4 bis. Faux négatifs : denominateur_faux_negatifs = `faux-negatif` + `fonde-et-corrige` + `refuse-par-choix` (les défauts réels connus : attrapés + ratés) ; taux_faux_negatif = `faux-negatif` / ce dénominateur. Intervalle de Wilson de chaque taux : intervalle_wilson(k, dénominateur correspondant), formule de la fiche 01, jamais une seconde copie.
5. Titres comparés sous forme réduite : minuscules, tout caractère hors a-z et 0-9 remplacé par un espace (les lettres accentuées disparaissent), espaces compactés, 120 premiers caractères.
6. Une ligne du jeu qui n'est pas du JSON est une erreur bruyante (code 2), jamais ignorée. `--repeter` est refusé (code 2) : le script ne fait tourner aucun modèle, un success^k y vaudrait 100 % par construction.
7. Cible introuvable : code 1.

## Cas limites
- Le taux porte sur peu de cas : 3 cas `non-fonde` sur 225 donnent « 1 % » mais l'intervalle de Wilson est (0,005 ; 0,038) (fiche 01). Toujours l'afficher à côté.
- Le taux de faux négatifs est un PLANCHER biaisé, jamais un rappel : on ne connaît que les défauts ratés déjà découverts. Ne mesure pas l'utilité d'un constat fondé. Un seul annotateur ; `echantillon_second_juge.py` tire 20 cas à faire relire en aveugle par un second juge (non spécifié ici : il prépare une relecture, il ne mesure rien tout seul).
- Au 2026-12-10, le jeu réel compte 239 cas (213 fonde-et-corrige, 3 non-fonde, 9 deja-resolu, 10 refuse-par-choix, 4 faux-negatif), dénominateur 225, dénominateur faux négatifs 227, faux négatifs 1,8 % IC95 [0,7-4,4] (commande : `py .claude/supervision/evaluation/evaluer_constats.py`) : valeurs mouvantes, donc hors test.

## Exemples
Commande : `py -c "import importlib.util as u; s=u.spec_from_file_location('e','.claude/supervision/evaluation/evaluer_constats.py'); m=u.module_from_spec(s); s.loader.exec_module(m); print(m._taux({'non-fonde':3,'deja-resolu':9,'fonde-et-corrige':213,'refuse-par-choix':10}))"`

```exemples
EXEMPLE taux(**{"fonde-et-corrige": 213, "non-fonde": 3, "deja-resolu": 9, "refuse-par-choix": 10}) => (225, 0.013, 0.04)
EXEMPLE taux(**{"fonde-et-corrige": 213, "non-fonde": 3, "deja-resolu": 9, "refuse-par-choix": 10, "faux-negatif": 4}) => (225, 0.013, 0.04)
EXEMPLE faux_negatifs(**{"fonde-et-corrige": 213, "refuse-par-choix": 10, "faux-negatif": 4}) => (227, 0.018, [0.007, 0.044])
EXEMPLE faux_negatifs(**{"non-fonde": 2}) => (0, None, None)
EXEMPLE taux(**{"refuse-par-choix": 4}) => (0, None, None)
EXEMPLE taux(**{"non-fonde": 1, "fonde-et-corrige": 3}) => (4, 0.25, 0.0)
EXEMPLE taux() => (0, None, None)
EXEMPLE normalise("Le Fichier  À-b.py est ABSENT !") => 'le fichier b py est absent'
EXEMPLE normalise(None) => ''
```
