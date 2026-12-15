# Fiche 11 - page de résultats (`scripts/evaluation_page.py`)

## But
Rendre l'évaluation en une page HTML autonome, lisible par une équipe qui ne connaît pas l'outil.

## Entrées
- Le résultat de l'évaluation (fiches 03 et 05) : par projet, deux axes, 24 critères avec note, valeur, signaux, date de mesure, indicateur de péremption.
- Options de la commande : `--racine` (dépôt évalué, défaut : le dépôt qui contient le script) et `--sortie` (défaut `docs/evaluation-agentic.html`).

## Sorties
Un seul fichier HTML : CSS et JavaScript en ligne, aucune ressource externe (ni `http://`, ni `https://`, ni `<script src`, ni `<link`), trois onglets. Message : « page écrite : <chemin> (<n> projet(s)) ».

## Règles
1. Codes publics : critères de l'axe A numérotés A1 à A13, de l'axe B B1 à B11, dans l'ordre de la fiche 06 (A1 = `epics_us_bien_formees`, A13 = `integration_continue`, B1 = `cadre_agentic_versionne`, B11 = `structure_mandats_agents`). Identifiant d'ancre : `ref-<code>`.
2. Onglet « Résultats » : par projet, note globale, puis les deux référentiels côte à côte ; chaque critère montre son code, sa question et son état. Un critère binaire à 10 s'affiche « présent · 10/10 », à 2 « absent · 2/10 ».
3. Onglet « Écarts » : pour chaque référentiel, chaque critère sous le maximum, ce qui a été trouvé et une action proposée (jamais le texte brut des ancres).
4. Onglet « Référentiel » : chaque critère sous cinq rubriques (définition, ce qu'on regarde, pourquoi et source, ce que la note permet de conclure, ce qu'elle ne permet pas), plus sa question, ses niveaux et sa fonction de détection.
5. Affichage d'une note : un nombre s'écrit « <n>/10 » (`6.5/10`, `10/10`) ; toute autre valeur est l'un des états connus (« non mesuré », « bloquant », « non applicable », « périmé », « jamais mesuré ») ; une valeur inconnue s'affiche « non mesuré ». Un état n'est jamais un nombre.
6. Couleur d'une note (classe) : bloquant, non applicable, périmé, jamais mesuré, non mesuré ont chacun la leur ; un nombre >= 8 est « haut », de 5 inclus à 8 exclu « moyen », sous 5 « bas ».
7. Axe jamais mesuré (aucune date) : « jamais mesuré ». Axe périmé : « périmé — mesuré le AAAA-MM-JJ » (10 premiers caractères de la date). Dans les deux cas ses critères ne s'affichent jamais comme des nombres.
8. Toute chaîne insérée dans la page est échappée ; les noms de fichiers et chemins repérés dans la prose sont mis en `<code>`. Sans JavaScript, un lien profond rouvre le bon onglet.
9. Le bloc « dispositif » du hub n'apparaît que s'il a été mesuré.
9 bis. Sous un critère de ratio dont la valeur est étiquetée « incertain » (fiche 03), la ligne d'incertitude ajoute « · note incertaine : l'intervalle couvre les notes <bas> à <haut> ».
10. Sans script : l'agent rédige un document (Markdown ou HTML) avec les trois mêmes parties et applique les règles 1, 5, 6 et 7 à la lettre.

## Cas limites
- Dépôt sans donnée : la page s'écrit quand même, tous critères « non mesuré » ou « absent ».
- Note 7,9 : « moyen » ; note 8 : « haut » (borne incluse).
- Note textuelle inconnue : « non mesuré », jamais affichée telle quelle.

## Exemples
Commande de rejeu : `py scripts/evaluation_page.py --racine <dépôt> --sortie page.html`, ou pour une fonction : `py -c "import sys; sys.path.insert(0,'scripts'); import evaluation_page as p; print(p._classe(7.9), p._note_txt(6.5), p.CODES['integration_continue'])"`.

```exemples
EXEMPLE ("Résultats" in page_html(), "Écarts" in page_html(), "Référentiel" in page_html()) => (True, True, True)
EXEMPLE ("http://" in page_html(), "https://" in page_html(), "<script src" in page_html(), "<link" in page_html()) => (False, False, False, False)
EXEMPLE (code("epics_us_bien_formees"), code("integration_continue"), code("cadre_agentic_versionne"), code("structure_mandats_agents")) => ('A1', 'A13', 'B1', 'B11')
EXEMPLE (note_txt(6.5), note_txt(10), note_txt("non mesuré"), note_txt("autre chose")) => ('6.5/10', '10/10', 'non mesuré', 'non mesuré')
EXEMPLE (classe(8), classe(7.9), classe(5), classe(4.9), classe("bloquant"), classe("non mesuré")) => ('haut', 'moyen', 'moyen', 'bas', 'bloquant', 'nm')
EXEMPLE etat_axe({"mesure_le": None}) => ('jamais', 'jamais mesuré')
EXEMPLE etat_axe({"mesure_le": "2026-12-01T10:00:00+00:00", "perime": True}) => ('perime', 'périmé — mesuré le 2026-12-01')
EXEMPLE etat_axe({"mesure_le": "2026-12-08T10:00:00+00:00", "perime": False}) => None
```
