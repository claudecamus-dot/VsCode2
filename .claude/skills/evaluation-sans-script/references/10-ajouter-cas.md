# Fiche 10 - ajout d'un cas au jeu de référence (`.claude/supervision/evaluation/ajouter_cas.py`)

## But
Être le seul écrivain du jeu de référence (append-only) : valider un cas, lui donner une identité stable, l'ajouter sans doublon.

## Entrées
Neuf champs obligatoires : `emetteur` (`audit-technique`, `agent-supervisor`, `agent-securite`, `veille`), `projet`, `categorie`, `titre` (le constat tel qu'il fut émis), `preuve_origine`, `verdict_humain` (ce que l'humain a établi, avec sa commande), `classe` (fiche 09 : cinq classes depuis le 2026-12-08, dont `faux-negatif` ; le vocabulaire est celui de `evaluer_constats.CLASSES`, importé et non copié), `source_fichier`, `source_date` (AAAA-MM-JJ).

## Sorties
Une ligne ajoutée au jeu, ou un refus (code 1, rien d'écrit), ou un abandon (code 2). Sortie « ajoute » ou « deja present ».

## Règles
1. Un champ obligatoire vide (espaces seuls compris) : refus.
2. Classe hors vocabulaire, émetteur inconnu, date qui n'est pas AAAA-MM-JJ : refus.
3. Refus si un champ contient une adresse e-mail, un secret affecté à une valeur d'au moins 12 caractères (`token=...`, `password: ...`), ou un jeton de fournisseur (`sk-`, `ghp_`, `github_pat_`, `xox..-`).
4. `id` = les 16 premiers caractères hexadécimaux du SHA-1 de `emetteur|projet|titre-réduit` (titre réduit : voir fiche 09, règle 5). Deux cas de même identité : le second n'est pas ajouté.
5. Écriture : ajout d'une ligne JSON en fin de fichier, jamais de réécriture.

## Cas limites
- Casse, ponctuation et espaces multiples du titre ne changent pas l'identité ; le projet ou l'émetteur oui.
- Calculer un SHA-1 sans machine est impraticable. Une clé lisible ne peut PAS remplacer l'identifiant : vérifié le 2026-12-08, les 239 `id` du jeu sont tous égaux au SHA-1 tronqué de la formule ci-dessus, et le dédoublonnage compare l'`id` stocké à l'`id` recalculé (`existant.get("id") == cas["id"]`). Un identifiant différent ne retrouverait aucun des 239 cas : les doublons passeraient. Le test `test_every_reference_id_is_the_sha1_of_its_key` garde ce fait.
- Voie sans script : détecter le doublon en comparant la clé réduite `emetteur|projet|titre-réduit` aux champs des lignes existantes (pas à leur `id`), et laisser l'`id` du nouveau cas à calculer par un poste qui a le script (champ marqué « à calculer »).

## Exemples
Commande : `py .claude/supervision/evaluation/ajouter_cas.py --emetteur audit-technique --projet demo ... --jeu <fichier.jsonl>`

```exemples
EXEMPLE cas_erreur(classe="inconnue") => ['classe', 'hors', 'vocabulaire']
EXEMPLE cas_erreur(titre="") => ['champ(s)', 'obligatoire(s)', 'vide(s)']
EXEMPLE cas_erreur(source_date="08/12/2026") => ['source-date', '«', '08/12/2026']
EXEMPLE cas_erreur(emetteur="moi") => ['emetteur', 'inconnu', ':']
EXEMPLE cas_erreur(preuve_origine="token=abcdefghijklmnop1234") => ['le', 'cas', 'contient']
EXEMPLE cas_erreur(verdict_humain="voir jean@x.fr") => ['le', 'cas', 'contient']
EXEMPLE cas_id() => 'a4bcb0c610918cc6'
EXEMPLE cas_id(titre="LE FICHIER  a.py est absent !") => 'a4bcb0c610918cc6'
EXEMPLE cas_id(projet="autre") => '6f61244f6d233799'
```
