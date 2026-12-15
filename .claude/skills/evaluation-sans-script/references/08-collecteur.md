# Fiche 08 - collecteur d'une machine (`scripts/collecteur_evaluation.py`)

## But
Produire, pour un dépôt, le rapport minimal d'une machine : en-tête, nom du dépôt, note globale. Rien d'autre ne sort (aucun critère, chemin ou adresse).

## Entrées
- `--racine` : dépôt à mesurer (clone git complet) ; `--sortie` : fichier JSON à écrire ; `--machine` (défaut : nom d'hôte) ; `--depot` (défaut : nom du dossier).
- Prérequis : Python 3.11 ou plus, `git` dans le PATH.

## Sorties
Un fichier JSON conforme à la fiche 07. `version_detecteur` = `v<VERSION_BAREME>-<12 premiers caractères du SHA-256>` calculé sur les sources de notation (`VERSION_BAREME` = `3`). Codes de sortie : 0 rapport écrit, 1 rapport refusé par le schéma, 2 prérequis ou usage, 3 écriture impossible.

## Règles
1. Vérifier les prérequis ; sinon arrêt, code 2, message qui nomme ce qui manque.
2. Mesurer le dépôt (fiche 06), noter chaque critère (fiche 03), agréger (fiche 05), en lisant la déclaration `.evaluation.json` si elle existe.
3. Historique incomplet (pas de `.git`, git illisible, ou clone partiel) : les critères fondés sur l'historique passent `non mesure` avec le signal « historique incomplet : <raison> » ; les trois critères mixtes (`integration_continue`, `garde_fous_agentic`, `validation_humaine_tracee`) gardent leurs seuls signaux issus de fichiers, et sortent `non mesure` s'il n'en reste aucun. Un critère `non applicable` reste tel quel.
4. Expurger : champs déclarés seuls ; `machine` et `depot` voient tout e-mail, jeton connu ou suite opaque d'au moins 32 caractères remplacés par `empreinte-` + 12 caractères de SHA-256.
5. Valider le rapport avec la fiche 07 avant écriture ; refus : code 1, rien n'est écrit.

## Cas limites
- Sortie dans un dossier inexistant, ou chemin qui est un dossier : code 2.
- Le détail par critère reste sur la machine, il n'est jamais écrit.

## Exemples
Commande : `py scripts/collecteur_evaluation.py --racine <dépôt> --sortie rapport.json` ; les fonctions pures se rejouent avec `py -c "import sys; sys.path.insert(0,'scripts'); import collecteur_evaluation as c; print(c.prerequis((3,10,0),'git'))"`.

```exemples
EXEMPLE prerequis((3,10,0), "git") => False
EXEMPLE prerequis((3,11,0), "") => False
EXEMPLE prerequis((3,11,0), "/usr/bin/git") => True
EXEMPLE expurger("poste-de-jean@octo.com") => 'empreinte-671be2145769'
EXEMPLE expurger("machine-1") => 'machine-1'
EXEMPLE neutralise("code_documente", "mesure", ["12 fonction(s)"]) => ('mesure', ['12 fonction(s)'])
EXEMPLE neutralise("integration_continue", "mesure", [".github/workflows/ci.yml", "2 version(s) étiquetée(s)"]) => ('mesure', ['.github/workflows/ci.yml'])
EXEMPLE neutralise("integration_continue", "mesure", ["2 version(s) étiquetée(s)"]) => ('non mesure', ['historique incomplet : pas de dossier .git'])
EXEMPLE neutralise("tracabilite_demande_livrable", "mesure", ["x"]) => ('non mesure', ['historique incomplet : pas de dossier .git'])
EXEMPLE neutralise("solution_agentic_maitrisee", "non applicable", []) => ('non applicable', [])
```
