# Fiche 07 - validation d'un rapport (`scripts/valider_rapport_evaluation.py`)

## But
Refuser tout rapport de machine qui ne respecte pas le schéma versionné, avant qu'il quitte la machine ou entre au hub : le rapport ne doit contenir que le score.

## Entrées
Un fichier JSON (UTF-8, un éventuel BOM est toléré). Schéma version 1 :
`{"version_schema": 1, "entete": {"version_detecteur": texte, "mesure_le": date ISO 8601, "machine": texte}, "depot": texte, "globale": nombre de 2 à 10 | "non mesuré" | "bloquant"}`

## Sorties
Code de sortie : 0 valide (affiche « rapport valide »), 1 invalide (une ligne par erreur), 2 usage ou fichier illisible. Une adresse e-mail détectée n'est jamais recopiée dans les messages.

## Règles
1. Le rapport est un objet JSON.
2. Aucune chaîne (clé ou valeur, à toute profondeur) ne contient une adresse e-mail.
3. Racine : exactement les 4 champs ; ni manquant ni supplémentaire. `entete` : exactement les 3 champs.
4. `version_schema` : l'entier 1 (un booléen ou 1.0 est refusé).
5. `version_detecteur`, `machine`, `depot` : textes non vides (espaces seuls refusés). `mesure_le` : date ISO 8601 lisible.
6. `globale` : l'un des deux textes autorisés, ou un nombre fini de 2 à 10 inclus ; un booléen est refusé, 1,9 est refusé.
7. Une clé JSON présente deux fois : refus (exit 1), car le chargement normal garderait la dernière et laisserait l'autre dans le fichier copié.
8. Fichier absent, non JSON, ou récursion excessive : exit 2.

## Cas limites
- La note de 2 à 10 est la seule échelle admise : « 0 » ou « 11 » sont refusés.
- Les bornes 2 et 10 sont acceptées.

## Exemples
Commande : `py scripts/valider_rapport_evaluation.py rapport.json` (puis lire le code de sortie : `echo $?`)

```exemples
EXEMPLE valider(rapport()) => 0
EXEMPLE valider(rapport(globale="non mesuré")) => 0
EXEMPLE valider(rapport(globale=10)) => 0
EXEMPLE valider(rapport(globale=1.9)) => 1
EXEMPLE valider(rapport(globale=True)) => 1
EXEMPLE valider(rapport(extra=1)) => 1
EXEMPLE valider(rapport(depot="a@b.fr")) => 1
EXEMPLE valider('{"depot": "a", "depot": "b"}') => 1
EXEMPLE valider(rapport(version_schema=2)) => 1
EXEMPLE valider('pas du json') => 2
```
