# Évaluation des pratiques sans aucun script

Décision utilisateur du 2026-12-08 : les scripts sont interdits dans l'organisation cible. Ce dossier permet de recréer le système d'évaluation avec des agents, des skills et des instructions seulement. Aucun code n'est fourni ; seuls des exemples chiffrés (valeurs attendues) accompagnent les règles.

## Contenu
- `SKILL.md` : la procédure à suivre (à charger comme skill, ou à coller comme instruction d'agent).
- `references/` : une fiche par script. Chaque fiche donne but, entrées, sorties, règles exactes, cas limites et au moins trois exemples calculés par le vrai script.

| Fiche | Script spécifié |
| --- | --- |
| `01-intervalle-wilson.md` | `scripts/evaluation_agentic.py` (intervalle_wilson) |
| `02-bande.md` | `scripts/evaluation_agentic.py` (bande) |
| `03-noter.md` | `scripts/evaluation_agentic.py` (noter) |
| `04-est-perime.md` | `scripts/evaluation_agentic.py` (est_perime) |
| `05-agregation.md` | `scripts/evaluation_agentic.py` (_axe, _globale, evaluer_projet) |
| `06-detecteurs.md` | `scripts/detection_generique.py` (24 détecteurs) |
| `07-valider-rapport.md` | `scripts/valider_rapport_evaluation.py` |
| `08-collecteur.md` | `scripts/collecteur_evaluation.py` |
| `09-evaluer-constats.md` | `.claude/supervision/evaluation/evaluer_constats.py` |
| `10-ajouter-cas.md` | `.claude/supervision/evaluation/ajouter_cas.py` |
| `11-page.md` | `scripts/evaluation_page.py` |
| `12-apprentissage-agrege.md` | `scripts/apprentissage_agrege.py` |

## Comment s'en servir
Charger la skill, donner la racine du dépôt à évaluer, laisser l'agent suivre la procédure. Les fiches se lisent aussi à la main : un évaluateur humain peut refaire chaque étape.

## Ce que l'on perd par rapport aux scripts (limites honnêtes)
1. Le déterminisme : le script rend toujours les mêmes notes (cinq exécutions, mêmes empreintes). Un agent peut lire un fichier de travers ou oublier un signal. Contre-mesure : preuve écrite par critère et relecture croisée sur 3 critères tirés au hasard ; l'écart attendu n'est pas mesuré.
2. L'exhaustivité : le script parcourt jusqu'à 20 000 fichiers et 500 commits. Un agent lit un échantillon dans un contexte limité ; les critères fondés sur un grand volume (traçabilité des commits, part de fonctions documentées) sont approximatifs. La note doit alors le dire.
3. L'arithmétique : Wilson, moyennes et arrondis se calculent mal de tête. Les exemples des fiches servent de vérification, ils ne l'éliminent pas.
4. L'identité d'un cas (SHA-1) et l'empreinte d'expurgation (SHA-256) ne se calculent pas sans machine : non remplaçables par une clé lisible (vérifié : les 239 identifiants du jeu sont des SHA-1 et le dédoublonnage les compare tels quels, fiche 10). La version sans script détecte les doublons par la clé lisible dans les champs, et laisse l'identifiant des nouveaux cas « à calculer ».
5. La version du détecteur (empreinte des sources) n'existe plus : la version du dossier la remplace, et deux évaluations ne sont comparables que si elles utilisent la même.
6. L'écriture atomique, la protection contre une clé JSON en double, et le refus d'écrire en cas d'erreur de schéma deviennent des relectures à faire, pas des garanties.
7. Les limites de fond restent les mêmes qu'avec les scripts : 21 critères sur 24 notent une présence (10 ou 2), pas un fonctionnement ; la note de ratio est placée sur la valeur ponctuelle, pas sur l'intervalle de Wilson (elle est seulement étiquetée « incertaine » quand l'intervalle couvre plusieurs bandes, fiche 03) ; le jeu de référence ne mesure les faux négatifs que parmi ceux déjà découverts (un plancher, pas un rappel) et n'a qu'un annotateur.

## Garde contre la dérive
Le test `tests/test_evaluation_sans_script.py` vérifie que chaque script listé a sa fiche, que chaque exemple chiffré est encore égal à la sortie du vrai script, et que les 24 docstrings de détecteurs sont recopiées à l'identique. Après toute modification d'un script, le test dit quelle fiche mettre à jour.
