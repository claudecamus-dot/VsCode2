# Fiche 12 - agrégat d'apprentissage expurgé (`scripts/apprentissage_agrege.py`)

## But
Transformer le journal local des événements d'agents en un agrégat qui ne contient que des compteurs et des médianes par type d'agent : rien de ce qui a été demandé aux agents ni de ce qu'ils ont produit ne sort de la machine.

## Entrées
- Un journal d'événements, une ligne JSON par événement : `tool`, `event`, `subagent_type`, `statut`, `duree_ms` ou `duration_ms`. Fichiers lus, dans l'ordre : `<projet>/.claude/orchestration/gravite/collecte.1.jsonl` puis `collecte.jsonl`. Une ligne illisible est ignorée.
- Arguments de la commande : le dossier du projet (défaut : le dossier courant) et `--sortie` (défaut `.../gravite/apprentissage_agrege.json`).
- Le module d'expurgation de la fiche 08, qui doit se trouver à côté du script ; sinon le script s'arrête sur une erreur.

## Sorties
- Toujours : `{version_schema: 1, evenements, evenements_agent, statut}`.
- Si `statut` = « ok », en plus `par_type` : pour chaque type d'agent (clés triées), `appels`, `statuts` (nombre par statut, clés triées) et `duree_mediane_ms`.
- Message : « agregat ecrit (<statut>, <n> evenement(s) agent) ». Code de sortie 0.

## Règles
1. Un événement d'agent est un événement dont `tool` vaut `Agent` ou `Task` et dont `event` (valeur par défaut `PostToolUse`) vaut `PostToolUse`. `evenements` compte tous les événements lus, `evenements_agent` ceux-là seulement.
2. Moins de `10` événements d'agent : `statut` = « donnees insuffisantes », et rien d'autre dans la sortie (pas de `par_type`).
3. Type d'agent (défaut « inconnu ») et statut (défaut « inconnu ») : passés par l'expurgation de la fiche 08 (règle 4), puis conservés seulement s'ils correspondent à `[A-Za-z0-9_.:-]{1,64}` ; sinon remplacés par « autre ». Une adresse e-mail devient donc `empreinte-<12 caractères>`, un libellé avec espace devient « autre ».
4. Durée : le premier des champs `duree_ms`, `duration_ms` dont la valeur est un nombre (un booléen n'en est pas un). Médiane classique : valeur centrale, ou moyenne des deux valeurs centrales si le nombre de durées est pair. Aucune durée : médiane absente (None).
5. Aucun autre champ n'est lu (description, prompt, chemin, identifiant de session, contenu client).

## Cas limites
- Exactement 10 événements d'agent : l'agrégat est produit.
- 9 événements d'agent noyés parmi 50 autres : « donnees insuffisantes » (seuls les événements d'agent comptent pour le seuil).
- `Agent` et `Task` d'un même type se cumulent dans la même ligne de `par_type`.
- Une empreinte d'adresse ne peut pas être calculée sans machine (SHA-256) : la voie sans script remplace la valeur par la mention « adresse masquée » et le dit dans le rapport ; l'agrégat n'est alors pas comparable octet pour octet.

## Exemples
Commande de rejeu : `py scripts/apprentissage_agrege.py <projet> --sortie agregat.json`, ou pour une fonction : `py -c "import sys; sys.path.insert(0,'scripts'); import apprentissage_agrege as a; print(a.agreger([{'tool':'Agent','subagent_type':'a','statut':'ok','duree_ms':100}]*10))"`. Lecture de `agr` : groupes (outil, type, statut, durée, nombre) et résultat (événements, événements d'agent, statut, par type : appels, statuts, médiane).

```exemples
EXEMPLE agregat(9) => ('donnees insuffisantes', None)
EXEMPLE agregat(10) => ('ok', 550.0)
EXEMPLE agregat(11) => ('ok', 600)
EXEMPLE agr(("Agent","a","ok",100,6),("Agent","b","err",None,4),("Bash","x","ok",1,3)) => (13, 10, 'ok', {'a': (6, {'ok': 6}, 100.0), 'b': (4, {'err': 4}, None)})
EXEMPLE agr(("Agent","a","ok",100,5),("Task","a","ok",300,5)) => (10, 10, 'ok', {'a': (10, {'ok': 10}, 200.0)})
EXEMPLE agr(("Agent","mon agent","ok",100,10)) => (10, 10, 'ok', {'autre': (10, {'ok': 10}, 100.0)})
EXEMPLE agr(("Agent","a","ok",100,9),("Bash","x","ok",1,50)) => (59, 9, 'donnees insuffisantes', {})
```
