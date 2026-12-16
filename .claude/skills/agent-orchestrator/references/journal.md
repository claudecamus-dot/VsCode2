# Journaliser — détail du § 5

<!-- Référence de la skill agent-orchestrator (divulgation progressive, lot 3,
     2026-10-02). Texte déplacé tel quel depuis SKILL.md : la règle courte reste
     dans SKILL.md, le détail, les mesures et l'historique vivent ici. -->

### 5. Journaliser

Seulement si le livrable est une correction ou un bug traité (§ 1, arbitrage du 2026-09-07), preuve à l'appui (commit, test), une ligne dans `.claude/orchestration/runs.jsonl` ; sinon aucune. **Exception du 2026-10-30 (story 9.3)** : un lot orchestré clos se journalise aussi, même JSON (`topologie` comprise), avec `--lot --candidats-json '<liste>' --choix NOM`, **uniquement tant que le mode GMAH est vérifié actif** (`etat_verifie()` vrai) ; la ligne porte `lot: true`, `candidats`, `choix`, `trace_decision` et alimente la précondition 1. Mode éteint ou non vérifiable : `log_run` n'écrit rien et sort en 0 ; `--lot` sans candidats+choix : refus. **Story 19.58** : mode vérifié actif, `--lot` refuse aussi un candidat sans `modele` (absent, vide, ou hors vocabulaire de `gravite.filtre_dur` : `modele_invalide`, `modele_non_ascii`) ou sans `perimetre` (absent, vide ou blanc : `perimetre_absent`), en nommant le candidat et ses raisons (même règle que `cloture_lot.py`) ; `cloture_lot.py` relaie les candidats donnés (`--candidats-json`, jamais construits ni complétés par défaut) et refuse ceux sans `modele` ou `perimetre` ; `livrer_lot.py` ne porte aucun candidat. Chaque candidat porte le modèle et le périmètre RÉELS du bras qu'il représente, lus de la configuration du lot par l'orchestrateur. Pour qu'un lot soit COMPARABLE (compteur de `comparer_runs`), il faut en plus `requiert_arbitrage: false` sur au moins deux candidats et `--contexte-json '{"bras_actifs": N}'` (sans eux : `requiert_arbitrage_absent`, `plafond_bras`). Les 58 lignes de lot écrites avant (candidats `{"nom": ...}`) ne sont jamais réécrites (journal append-only) : `comparer_runs` les compte `modele_absent`, exclues du compte « comparables ». Exécutions directes, questions, états des lieux, allers-retours sur un livrable non validé : toujours exclus ; `succes` jamais sur un livrable à valider (R5). Exemple :

```bash
py .claude/orchestration/log_run.py '{"demande": "bug corrigé", "qualification": "orchestre", "playbook": "dev-verifie", "gabarit": "executor-lot", "topologie": "cascade", "plan": [{"etape": "revue design", "agent": "Explore", "mode": "parallele", "modele": "sonnet", "etat": "ok"}], "resultat": "succes", "reprises": 0, "tokens": 41000, "notes": "pytest 12 passed ; revue-increment jouee en fin de run", "livrable_utilisateur": false, "livrable_utilisateur_motif": "chantier interne, aucun artefact ouvert par un humain"}'
```

Un `resultat: succes` dont les `notes` ne portent aucun marqueur de vérification (commande rejouée avec son résultat, sha de commit, `--check`) est **refusé** ; pour un run réellement non vérifiable, ajouter `"verification": "non-verifiee"` (le run reste journalisé et se déclare non vérifié).

**`livrable_utilisateur` est OBLIGATOIRE** (booléen) depuis le 2026-09-19 — absent, le run
est **refusé** (rien n'est écrit). Il déclare, dès la composition du plan, si ce run produit
un artefact qu'un humain va ouvrir. Typer cela automatiquement est impossible à 0 token ;
une **déclaration**, elle, se vérifie à coût nul. Deux formes valides :

- `"livrable_utilisateur": false` **+ `"livrable_utilisateur_motif": "<pourquoi>"`** — le
  motif est exigé, sinon `false` devient la case à cocher qui désarme la garde ;
- `"livrable_utilisateur": true` **+ un bloc `validation`** — la *quittance nommée* :

```json
"validation": {"par": "Claude Camus", "artefact_ouvert": "C:/tmp/deck-restitution.pptx", "quand": "2026-09-19T14:00:00+02:00", "rapport": "deck ouvert dans PowerPoint, 14 slides lisibles"}
```

`par` = un sous-agent **réellement présent** comme `agent` dans une étape du plan, ou un nom
d'humain ; `artefact_ouvert` = chemin, URL servie ou capture, **non nullable dès que
`resultat: succes`** (un `par` rempli ne suffit pas) ; `quand` = horodatage. Quatre refus
mécaniques de `succes` : champ absent ; `true` sans `validation` ; `artefact_ouvert` vide ;
et — le plus important — `par: utilisateur-produit` dont le rapport porte un signal d'échec
produit (« PRODUIT NON OPERATIONNEL »…), auquel cas `en-attente-validation` est le mieux
atteignable : `utilisateur-produit` est un utilisateur **simulé**, il répond à « qui a été
simulé en train d'ouvrir la page », pas à « qui a ouvert la page » — sans ce refus, la garde
se signerait elle-même. Ce que la garde **ne ferme pas** : rien ne prouve que l'artefact cité
a été réellement ouvert (une déclaration suffit à passer), et les exécutions directes, hors
`log_run.py`, y échappent structurellement. **Non rétroactif** : au `--solde`, un run qui ne
porte pas le champ (les 194 d'avant le déploiement) n'est pas contrôlé.

(JSON aussi accepté sur stdin. Chaque étape du `plan` accepte un champ optionnel `etat`
(`ok` | `echec` | `non-rendu`) : `log_run.py` refuse un `resultat: succes` si une étape
porte `etat: echec` ou `etat: non-rendu` — un fan-out dont un sous-agent a échoué ou n'a
rien rendu ne peut pas être journalisé comme un succès global (motif OrchestraBench,
arXiv:2608.05263, veille 2026-09-08). Le même contrôle joue au `--solde` (revue de code du
2026-09-09 : il passait par la porte de derrière) ; un `etat` hors vocabulaire n'est refusé
que sur `succes`, un `echec` mal étiqueté reste journalisable (R5). `qualification` : `orchestre` | `direct-signale` ;
`resultat` (issue **discriminante** — pas un `succes` réflexe, un journal où tout est
`succes` ne porte aucun signal) : `succes` = livrable produit ET toutes les exigences
explicites de la demande couvertes ET vérifications obligatoires faites **ET, pour un
livrable consommé par l'utilisateur, validé PAR l'utilisateur sur l'artefact exact** ;
`en-attente-validation` = livrable produit et auto-vérifié mais **pas encore validé par
l'utilisateur** — état par défaut d'un livrable utilisateur tant que le « OK » n'est pas
donné (ne JAMAIS logger `succes` sur une auto-évaluation d'un livrable que l'utilisateur
doit approuver) ; `partiel` = au moins une exigence non livrée, une vérification
obligatoire sautée, OU une escalade non résolue à la remise (commit/PR bloqué renvoyé à
l'utilisateur) — depuis le 2026-11-16, un `partiel` exige `--cause-partiel <valeur>` (liste
fermée : `py .claude/orchestration/log_run.py --help`, section « CAUSE D'UN PARTIEL »), sinon
log_run refuse la ligne ; `echec` = objectif non atteint / run abandonné ; `playbook` : nom du
playbook instancié ou `null` en composition libre. Les exécutions directes ne se
journalisent pas — le journal ne trace que les corrections et bugs traités (§ 1), ni la conversation ni les orchestrations sans correction.)

**Champs optionnels de l'optimiseur** (chantier `optimiser`, 2026-10-03). Tous absents
acceptés (runs antérieurs, `--solde` compris) — sauf `topologie`, **obligatoire sous
`journal_strict`** (hub) à l'append comme au `--lot` (arbitrage du 2026-11-16, D11 levé) ;
présents mais invalides : refus qui liste les valeurs permises (`verifier_gabarit_topologie`). Ils alimentent
`.claude/supervision/optimiseur.py`, qui ne compare que des cellules
(playbook, gabarit, topologie) complètes.

| Champ | Valeurs | Rôle |
| --- | --- | --- |
| `gabarit` | nom de fichier de `prompts/*.md` sans extension, ou `null` | Gabarit de brief utilisé |
| `topologie` | `agent-seul` \| `fan-out` \| `salle` \| `workflow` \| `cascade` | Forme du pilotage |
| `bras` | `temoin` \| `variante` \| `topologie-reduite` | Rôle dans une comparaison appariée ; `topologie-reduite` se compare à `variante` (le bras multi-agent) sur le même `tache_id` |
| `mode_salle` | `classique` \| `comite` \| `comite-augmente` | Mode de la salle (anciennes valeurs `neuronale` et `neuronale-augmentee` toujours acceptées comme alias) ; EXIGÉ à l'append quand `topologie` = `salle` (lignes déjà écrites : absent = classique), autorisé seulement si `topologie` = `salle` (refus sinon). `optimiseur.py --salles` ventile par mode |
| `tache_id` | chaîne non vide | Identifiant commun aux deux bras d'une paire |
| `tokens`, `duree_s`, `budget_tokens` | nombre ≥ 0 ou `null` | Coût, durée, budget égal des deux bras |
| `famille` | chaîne non vide | Famille de tâches : un candidat n'est `gagnant` que s'il gagne sur ≥ 2 familles, sinon `donnees-insuffisantes` (« une seule famille ») |
| `branches_lancees`, `duree_branche_max_s` | entier ≥ 0 | Détection du fan-out dégénéré (topologie `fan-out`/`salle`/`workflow`) : `branches_lancees` ≤ 1 OU `duree_s` ≥ 0,9 × branches × branche la plus longue |
| `plan[].verification_aval` | `ok` \| `ko` \| `non-verifiee` | Issue de la vérification aval de l'étape, pour attribuer un échec à une étape (critère de veille n°7). Optionnel ; toute autre valeur est refusée ; `ko` n'interdit pas `resultat: succes` |
| `tour2` | `true` \| `false` \| `"na"` | EXIGÉ à l'append quand `topologie` = `salle` (refus sinon ; lignes déjà écrites et `--solde` non concernés) : `"na"` = pas de désaccord au tour 1. Sinon : `true` = tour 2 joué, `false` = désaccord sans tour 2. Rempli UNIQUEMENT si le tour 1 a produit un désaccord ; absent = pas de désaccord OU non renseigné (indistinguables), et `--salles` ne compte que les runs où le champ est présent |
| `voix` | liste de `{nom, modele, duree_s ≥ 0 fini, trouvailles_retenues ≥ 0}` | Rendement par voix d'une salle (une entrée par lentille) |
| `faits_infirmes` | entier ≥ 0 (≤ 10000), fourni par l'appelant | Nombre de faits du brief infirmés par le run (ligne `FAITS DU BRIEF INFIRMÉS` du bloc de fin). Clé ABSENTE = « non renseigné » ; `0` = « aucun » ; jamais défaut à 0, jamais déduit de `notes`. Refus : booléen, chaîne (`"0"`, `"aucun"`), négatif, flottant, NaN/inf, null, structure. Ratio infirmés/succès sur 30 j, une commande : `py .claude/orchestration/log_run.py --stats --champ faits_infirmes [--jours N]` (affiche `non renseigne` à part, hors ratio, plus `invalides` (clé présente hors contrat), `illisibles` (lignes illisibles dans la fenêtre) et `couverture` (renseignés/succès) ; `--jours` ne fenêtre que le ratio, la répartition couvre tout le journal ; `--depot` refusé avec ce champ) |
| `run_id` | chaîne 6-64 car. `[A-Za-z0-9_.-]` | Identifiant stable, GÉNÉRÉ à l'écriture (`AAAAMMJJThhmmss-xxxxxx`) ; refus si déjà présent dans le journal. Absent des lignes antérieures au 2026-10-10 : elles se visent par préfixe de `ts` |
| `verdict_aval` | `{valeur, preuve, quand}`, `valeur` ∈ `confirme` \| `infirme` \| `repris` \| `non-evalue` | Verdict en aval, écrit APRÈS COUP uniquement : `py .claude/orchestration/log_run.py --verdict <run_id\|prefixe-ts> <valeur> "<preuve : commande ou commit>"`. `confirme`/`infirme` sans preuve (8 caractères minimum hors espaces) : refus. `--verdict` prend un verrou `.lock` et refuse si le journal change pendant la réécriture. Refusé à l'append. Un verdict antérieur est empilé dans `verdicts_aval` |
| `brief_version` | sha hexadécimal de 7 à 40 car. | Version du gabarit de brief utilisé (refus si non hexadécimal) |
| `correlation_voix` | `{n_voix ≥ 2, reponses_fausses_identiques ≥ 0, paires_fausses ≥ 0, methode non vide}` | Corrélation d'erreurs entre voix d'un comité (taux d'accord quand les deux sont fausses, cf. Kim et al., ICML 2025) ; `reponses_fausses_identiques` ≤ `paires_fausses` |
| `debut` | ISO 8601 | Début du run, À POSER AU LANCEMENT du run (un `debut` tardif rate des agents et sous-compte) : avec `session_id`, permet le remplissage AUTOMATIQUE de `tokens` et `duree_s` depuis les 20 dernières lignes de `usage.jsonl`. `tokens` ADDITIONNE toutes les lignes de la session dans la fenêtre `[debut, maintenant]`, y compris celles d'un autre run de la même session. Rien n'est écrit si un agent de la fenêtre est `async_launched` (sans coût) ou si la fenêtre ne remonte pas au début : « non mesuré » plutôt qu'une valeur fausse |

**Imputation des reprises (`journal_strict`, hub, à l'append ; `--solde`/`--rattrapage` exclus).**
Un run avec `reprises` > 0 doit porter ses reprises sur les étapes reprises : champ `agent` (texte)
+ entier `reprises` >= 0 sur chaque étape, et la SOMME de ces entiers doit égaler `reprises` du run.
Une reprise qui ne revient à aucun agent se déclare au niveau du run : `reprises_non_imputables_declarees`
(entier >= 0), compté dans la somme, sans inventer d'agent. `reprises` (run et étapes) mal typé
(texte, flottant, booléen, négatif, null) ou somme différente : refus en strict, avertissement ailleurs.
Absent ou 0 reste valide. Exemple : `py .claude/orchestration/log_run.py '{"demande": "...", "reprises": 3, "plan": [{"etape": "lot 1", "agent": "general-purpose", "reprises": 2}], "reprises_non_imputables_declarees": 1, ...}'`.
`trou_catalogue.nom` est un nom nu (ni chemin ni nom générique), sinon refus.

Les seuils du lot 2 (0,9 ; 2 familles ; 3 tâches par famille ; 4 runs résolus pour la
tendance ; fenêtre de 10 salles ; 5 séances) sont des estimations non mesurées. La tendance « tokens par run résolu »
(1re moitié contre 2de moitié des runs d'une cellule) s'affiche dans
`optimiseur.py --rapport` et n'entre jamais dans la porte.

## Coût (mesure, déplacé de SKILL.md § 5)

- **Mesure du coût (story 8.25)** : fournir `"session_id"` (identifiant de la session, celui de
  `usage.jsonl`/`prompts.jsonl`) et `"debut"` (ISO avec fuseau, début du travail) dans le JSON du run.
  Sans eux `log_run` tente de les inférer depuis `prompts.jsonl` (une seule session dans les 24 h, sinon
  rien) ; s'ils sont impossibles à établir, le dire dans `notes` (la mesure restera « inconnue »). Avec une
  jointure établie, `log_run` écrit seul `tokens`, `duree_s` et `cout_couverture` (`complet` | `partiel`) ;
  `cout_couverture` ne se donne jamais dans le JSON. `--refus oui|non` pose le booléen `refus`.

## Annexe — §§ 1 et 1 bis, texte intégral avant le lot 3

### 1. Qualifier (silencieux, jamais mentionné à l'utilisateur si exécution directe)

- **Exécution directe** (pas d'orchestration, pas de journal) : une seule étape, un seul
  agent/skill évident, micro-tâche, question, correction en cours de tâche.
- **Orchestrer** : ≥ 2 étapes dépendantes, ≥ 2 agents/skills, vérifications obligatoires
  en jeu (voir table), ou action difficilement réversible au milieu d'un enchaînement.
  Orchestrer décide de la MÉTHODE (plan, modes, sous-agents) — pas du journal.
- **Journaliser (`log_run.py`) — uniquement une correction ou un bug traité.** Arbitrage
  utilisateur du 2026-09-07 : « ne prendre en compte à titre de run que les corrections et
  bugs ». Un run journalisé est un livrable de correction : correctif de code, bug traité,
  dette remboursée — avec sa preuve (commit, test) et, s'il ferme un finding, l'arbitrage de
  clôture qui va avec. Tout le reste, même orchestré — état des lieux, propagation de canon,
  réception d'un diagnostic ou d'une veille, reprise de travaux, cadrage, rapport — ne
  s'inscrit PAS dans `runs.jsonl`. Mesuré au wiki du 2026-09-07 : 16 runs à solder, dont 6
  aller-retours de slides et 6 « réception / reprise / lance les travaux » — du bookkeeping
  qui gonfle un compteur que personne ne solde, et qui noie les seuls runs qui comptent.

**Un aller-retour sur un livrable pas encore validé n'est jamais une nouvelle orchestration**
(mesuré au wiki du 2026-09-07 : 38 runs `en-attente-validation` flotte-wide, l'essentiel du
motif « refais la slide 3 », « toujours pas assez lisible », « ajoute X » sur un deck en
cours — pas de nouvelle demande, la continuation de la même). C'est le cas « correction en
cours de tâche » ci-dessus, donc exécution directe, jamais rejournalisé : le run déjà ouvert
reste `en-attente-validation` jusqu'à validation (`--solde`) ou jusqu'à une demande qui change
réellement de sujet (celle-là, orchestrable si elle qualifie). Journaliser un nouveau run à
chaque aller-retour ne mesure rien : ça dilue le seul signal qui compte (le livrable est-il
enfin validé ?) dans du bruit qu'aucun humain ne va soldé un par un.

### 1 bis. Les signaux de SessionStart se traitent au premier message, pas sur demande

Mesuré sur `runs.jsonl` le 2026-09-12 (157 runs) : 10 demandes portent sur « reprendre /
relancer les travaux » et 20 sur « traiter les findings/écarts » — un motif récurrent que
l'utilisateur a explicitement demandé de réduire. Le hook SessionStart annonce pourtant déjà
tout ce qui justifie ces demandes (reliquat non commité, N commits jamais poussés,
`point_du_jour.py` qui donne la commande exacte à taper). La reformulation répétée ne
comble pas un manque d'information — elle comble l'absence d'un premier geste avant que
l'utilisateur n'ait à la demander.

**Règle** : quand le hook SessionStart signale un reliquat non commité ou des findings/
trouvailles sans arbitrage, et que le premier message de l'utilisateur ne les mentionne pas
déjà, les traiter (ou au minimum les proposer explicitement) AU PREMIER TOUR de la session —
avant, ou en même temps que, la nouvelle demande. Ne pas attendre une formulation du type
« relance les travaux », « traite les findings » : le signal du hook EST la demande. Ça ne
dispense d'aucune des étapes qui suivent (qualifier, composer, valider si le geste est
coûteux ou irréversible) — ça évite seulement d'attendre une redite de ce que le hook a
déjà dit.

## Mesure du coût (story 8.25)

Texte intégral déplacé de SKILL.md § 5 (garde de taille, 2026-11-02) :

- **Mesure du coût (story 8.25)** : fournir `"session_id"` (identifiant de la session, celui de
  `usage.jsonl`/`prompts.jsonl`) et `"debut"` (ISO avec fuseau, début du travail) dans le JSON du run.
  Sans eux `log_run` tente de les inférer depuis `prompts.jsonl` (une seule session dans les 24 h, sinon
  rien) ; s'ils sont impossibles à établir, le dire dans `notes` (la mesure restera « inconnue »). Avec une
  jointure établie, `log_run` écrit seul `tokens`, `duree_s` et `cout_couverture` (`complet` | `partiel`) ;
  `cout_couverture` ne se donne jamais dans le JSON. `--refus oui|non` pose le booléen `refus`.
