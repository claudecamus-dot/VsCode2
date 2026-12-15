---
name: evaluation-sans-script
description: "Évaluer les pratiques d'un dépôt (24 critères, notes de 2 à 10, intervalle de Wilson, rapport de machine) en suivant des fiches de spécification, sans exécuter aucun script : à charger quand l'organisation interdit les scripts Python ou quand le kit evaluation/ ne peut pas être installé."
---

# Évaluation sans script

Tu refais, par lecture et par raisonnement, ce que font les scripts du kit `evaluation/` (détecteurs, notes, agrégation, rapport). Chaque étape a une fiche dans `references/` : elle donne les entrées, les sorties, les formules exactes et des exemples chiffrés. Lis la fiche AVANT de faire l'étape, jamais de mémoire. Lis aussi `README.md` (ce qui se perd sans les scripts).

## Principe
- Tu ne devines jamais : quand tu ne peux pas conclure, la réponse est « non mesuré », avec la raison.
- Tu ne calcules pas de tête une formule non triviale sans te vérifier sur un exemple de la fiche.
- Tu écris chaque constat avec sa preuve : le chemin lu, la phrase trouvée, la commande git lue.

## Procédure
1. Cadrer : le dépôt à évaluer, sa racine, la date du jour, la présence de `.git` (liste du dossier) et de `.evaluation.json` (fiche 05, règle 5).
2. Détecter, critère par critère (fiche 06, 24 critères, référentiels A puis B). Pour chacun : lire les fichiers visés par les « Signaux exacts », puis écrire un enregistrement `{état, signaux, ratio ou niveau si le critère en porte, preuve}`. Ignorer les dossiers listés dans la fiche. Sans historique git lisible, mettre `non mesure` sur les critères qui en dépendent.
3. Noter (fiche 03) : pour chaque critère, appliquer les règles dans l'ordre. Pour un ratio : lire n, refuser sous 10 observations, appliquer la fiche 02. Pour l'intervalle (fiche 01), dérouler la formule chiffre par chiffre et vérifier la méthode sur l'un des exemples de la fiche.
4. Agréger (fiche 05) : note de chaque axe, puis note globale ; vérifier la péremption (fiche 04) de chaque date de mesure.
5. Rapport : tableau des 24 critères (état, signaux, note), notes d'axe, globale, intervalles. Si la page est demandée, la rédiger avec les trois parties de la fiche 11. Si un rapport de machine est demandé, le construire selon la fiche 08 et le contrôler champ par champ avec la fiche 07 avant de le remettre.
6. Jeu de référence des constats du superviseur, si l'organisation en tient un : fiches 09 et 10 ; agrégat d'agents : fiche 12.

## Contrôles que le script faisait et que tu fais à sa place
- Relire chaque note 10 binaire : le fichier qui porte le signal contient-il autre chose que son nom ? Une note 10 sur un fichier vide est une déclaration, pas une preuve : le dire.
- Compter : nombre de critères mesurés, non mesurés, non applicables ; la somme fait 24.
- Rejouer deux exemples de la fiche 01 et un de la fiche 05 avant de livrer, et comparer à tes chiffres.
- Fiche 07 : relire le rapport de machine à la recherche d'une adresse e-mail, d'une clé en double, d'un champ en trop ; ne le livrer qu'après ce passage.
- Demander à un second relecteur (humain ou autre agent) de refaire 3 critères au hasard ; noter l'accord.

## Interdits
- Ne pas inventer un nombre ni arrondir à la place de la fiche.
- Ne pas modifier le dépôt évalué.
- Ne pas livrer de note globale si le verrou sécurité est ouvert : écrire « bloquant ».
