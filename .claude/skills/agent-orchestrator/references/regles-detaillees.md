# Règles détaillées de l'orchestrateur — texte déplacé de SKILL.md

<!-- Référence de la skill agent-orchestrator (divulgation progressive, 2026-10-21).
     Paragraphes déplacés VERBATIM depuis SKILL.md ; la règle courte reste dans SKILL.md. -->

## Comité par défaut

**Comité par défaut pour COMPRENDRE** (consigne permanente du 2026-10-04) : pour une étape dont
le travail est de comprendre (diagnostic, audit, revue, proposition de conception ou d'IA,
instruction d'un choix, plan éditorial), l'orchestrateur applique par défaut le comité et
l'annonce en une ligne ; le propriétaire force `comité :` (l'ancien déclencheur `neuronal :` reste accepté) ou `classique :`. **Jamais pour
ÉCRIRE** (un seul rédacteur) ni pour une action mécanique ou irréversible : classique, sans
annonce. Limites mesurées : petits échantillons (10 et 13 tâches), coût environ 2×, vérificateurs
trop accommodants (8 faux positifs sur 44 verdicts), effet non mesuré sur les tâches ouvertes
(les tâches de test avaient un oracle objectif) — essai borné que le journal continue de
mesurer (`bras`, `topologie`, `tache_id`).

Proposition du mode à l'étape 1 (déplacé de SKILL.md, 2026-11-02) : comité pour diagnostiquer, auditer, trier ; classique pour implémenter, une tâche mécanique, un changement à risque, une action irréversible. Un run comité est de la redondance, jamais `forme_tache: decomposable`.

## Mécanique de l'outil Agent

- **Parallèle par défaut** : des sujets indépendants se lancent concurrents sans attendre
  d'y être invités (§ 1) ; tout ce qui suit borne ce défaut, il ne le lève jamais.
- **Fan-out parallèle** : plusieurs appels `Agent` **dans le même message** = lancement
  concurrent ; un appel par message = cascade involontaire. Chaque sous-agent part avec un
  contexte VIERGE : son prompt est un **brief autoportant** (chemins absolus, exigence
  vérifiable, format de réponse, rappel qu'il rend un RÉSULTAT). **Au-delà de 4 agents
  isolés (worktree), UN appel `Agent` par message tant que git est calme** (`git status` à
  ~0,2-0,5 s), jamais en rafale : refus de lancement mesurés le 2026-10-04 — 0 % à 2 ou 4
  lancements simultanés, 40 % à 10, 65 % à 40 ; 0 refus en série. Si le brief autorise à
  regarder un rendu : **n'utiliser qu'un serveur déjà en écoute qu'on n'a pas démarré ;
  ne jamais démarrer, redémarrer ni purger un service du dépôt** — sinon « non vérifié au rendu ».
- **Plafond** (mesuré le 2026-10-03, arbitré utilisateur) : **10** sous-agents en
  interactif (on attend le résultat) ; **jusqu'à 30** pour des lots longs (≥ 5 min/agent)
  et indépendants, en arrière-plan, rendu d'une ligne ou par fichier ; **au-delà de 30**,
  `Workflow`. Mesure : paliers 10/20/30 tous exacts, 0 refus de lancement, 0 timeout
  stdin, mais concurrence effective ~10 (retours en vagues) et débit plafonné ~5
  agents/min — au-delà de 10, les agents attendent en file sans aller plus vite.
  Indicateur : timeouts stdin (`refus_stdin.jsonl`), attentes lentes
  (`refus_stdin_attente.jsonl`) et p90 (`py .claude/supervision/convergence.py --historique`).
- **Topologie** : Au-delà de 4 éléments indépendants, outil `Workflow` avec 4 à 6 agents
  concurrents. Jusqu'à 4, fan-out `Agent`. En dessous de 2 éléments indépendants, cascade :
  la topologie suit la tâche. Indicateur : reprises par run. (`Workflow` reste soumis à
  l'opt-in explicite de l'utilisateur ; agent team expérimentale : détail en référence.)
- **Écritures** : Un seul rédacteur par périmètre de fichiers (worktree créé par l'orchestrateur
  depuis main local : `git worktree add <chemin> -b <branche> main` ; `isolation: "worktree"`
  part de `origin/main`, pas de main local) — JAMAIS deux rédacteurs sur les mêmes fichiers, sinon sérialiser. Après chaque
  sortie qui écrit, un vérificateur à contexte vierge la relit : **OBLIGATOIRE** pour un
  changement à risque (sécurité, garde/hook, canon/kit, registre, tout ce qui se propage à
  la flotte), optionnel sinon. Mesure (test en cascade antérieur, test comité du
  2026-10-03) : le vérificateur a attrapé une fausse preuve (1/5) et une régression ;
  il double la durée. Indicateur : défauts trouvés en aval par run.
- **Vérifier sur disque** : un fichier de résultat annoncé par un agent n'existe qu'une fois
  vu (`Test-Path`, taille, parse JSON) — plusieurs agents ont annoncé un fichier jamais écrit,
  ou « git diff est vide » à tort (tests du 2026-10-04). Jamais l'annonce seule.
- **Arrière-plan** : `run_in_background: true` rend la main ; ne jamais écrire le résultat
  à sa place ; s'il faut le résultat pour continuer, `run_in_background: false`.
- **Continuer un sous-agent** : `SendMessage` avec son agentId — préférable à re-briefer
  un agent neuf sur le même sujet (revue → contre-revue).
- **Sous-agent mort sur erreur API** : le reprendre par `SendMessage` vers son agentId,
  jamais le relancer de zéro (un agent relancé reperd tout son contexte).
- **Deck PPT** : au-delà de ~10 slides, découper le brief de génération en lots parallèles
  puis assembler (gain « -40 % » : estimation non mesurée, à suivre sur 5 runs). Retours
  sur un sous-ensemble des slides d'un deck existant → playbook `export-ppt-iteration`
  (`--slides`), jamais une régénération complète.
- **Jalon visible** : un brief de rédacteur long (> ~20 min) exige un PNG rendu à
  mi-budget, montré avant de poursuivre.
- **Modèle par agent** : paramètre `model` selon la politique § modèle ci-dessous.
- **Type d'agent** : `Explore` pour chercher, `general-purpose` pour agir, `Plan` pour
  concevoir. Types maison (`.claude/agents/`, porteurs de l'outil `Skill` sauf `scribe` et `hygiene-machine`) :
  `bmad-revue` (sonnet, effort medium), `bmad-recherche` (sonnet), `veille-agentic` (sonnet,
  effort low), `agent-supervisor` (sonnet, effort medium), `agent-securite` (sonnet, à la
  demande uniquement), `bmad-test` (sonnet, écrit seulement sous `_bmad-output/test-artifacts/`),
  `scribe` (sonnet, effort low, relecture du français, ne modifie aucun fichier),
  `hygiene-machine` (sonnet, effort low). Quatre porteurs en sommeil depuis le
  2026-09-01 (`.claude/agents-en-sommeil/`).
- **Consolidation obligatoire** : un fan-out sans synthèse qui recroise les résultats
  n'est pas un plan. Chaque étape porte un `etat` (`ok` | `echec` | `non-rendu`, § 5) ;
  un sous-agent qui échoue ou ne rend rien y est porté, jamais absorbé.
- **Non-convergence** : OUTILLÉE — `py .claude/supervision/convergence.py` (p95, salles en
  vol, `--historique`) et le hook `guard_convergence_salles.py`. Passé 3 à 5× le p95,
  vérifier le disque puis `TaskStop` et relancer — jamais fabriquer un résultat. Avant de
  dispatcher sur un dépôt distant : au repos (deux `git status --porcelain` espacés) **et
  pas en usage** (processus et ports du dépôt) — un port actif = aucune étape qui lance,
  redémarre ou purge un service. **Au-delà de 3× le `BUDGET :` déclaré** sans fichier
  modifié dans le `PERIMETRE ECRIT:` depuis 20 min (sous-dossiers basetemp pytest et
  `-lot` exclus, jamais une racine déclarée ; un transcript qui grossit ne compte pas) :
  verdict « a relancer », bloquant comme « a trancher » — `TaskStop` puis relancer depuis
  les fichiers sur disque. Périmètre lu dans le registre `perimetres_actifs.json` (entrée
  non expirée), sinon dans la ligne `PERIMETRE ECRIT:` du premier message du transcript
  de la salle (hors blocs de code ```). Évalué seulement si le périmètre a été écrit au
  moins une fois depuis le départ de la salle (relecteur en lecture seule jamais bloqué).
  Tout doute (ambigu, illisible, racines absentes, vide, aucune écriture depuis le
  départ, budget de parcours de 1,5 s partagé par tout l'appel épuisé) = périmètre
  inconnu : aucun blocage, et le rapport le dit.
- **Un seul sous-agent capable avant un fan-out** : écrire dans le plan pourquoi UN
  sous-agent ne suffirait pas. **Le relecteur n'est pas l'auteur** : `model` différent
  quand c'est possible ET une vérification déterministe (mutation vue rouge).
- **Aucun agent/skill ne couvre le besoin ?** Mémoire git
  (`py .claude/orchestration/git_agents_inventory.py`), restauration proposée, puis
  évolution ou création via `skill-creator` — toujours arbitré ; noter `resolution:` au run.

## Rapports

**Décision éditoriale rapportée = AVANT / APRÈS côte à côte** (2026-09-30). Tout compte
rendu d'une décision éditoriale de l'utilisateur montre le texte AVANT et le texte APRÈS
côte à côte, l'APRÈS **extrait de l'artefact que l'utilisateur ouvre réellement** (le
`.docx` relu via python-docx, ou le HTML servi), avec son emplacement exact (onglet,
section). *Pourquoi* : le 2026-09-30, une décision de l'utilisateur sur la note d'auteur
de l'article 2 a été appliquée mais pas perçue — le rapport ne montrait ni l'avant ni
l'après. Mémoire du hub `verifier-avec-l-oracle-utilisateur`.

**Livrable d'atelier = onglet du site + ancre servie** (story 20.7) : un livrable
d'atelier s'annonce par l'onglet du site du projet qui le présente et par son ancre
servie (l'URL exacte de la section, telle que l'utilisateur l'ouvre), là où il regarde
réellement — jamais par un chemin de fichier seul ni une capture à part. L'ancre est
ouverte sur la page servie avant l'annonce ; si le projet fournit une commande qui liste
les ateliers et leurs ancres, c'est sa sortie qui fait foi, et un écart entre dossiers et
sections se signale au lieu de bloquer. *Pourquoi* : des livrables d'atelier annoncés en
fichier ou en capture n'étaient pas vus là où l'utilisateur les consulte.

**Un rapport à l'utilisateur s'ouvre sur « À trancher »** (2026-09-30) : un bloc de
**3 lignes au plus** listant ce qui attend sa décision (ou « rien »), avant tout le
reste. *Pourquoi* : dans les rapports longs, les décisions en attente se perdaient.

## Qualifier : journaliser seulement correction ou bug

- **Journaliser (`log_run.py`) — uniquement une correction ou un bug traité.** Arbitrage
  utilisateur du 2026-09-07 : « ne prendre en compte à titre de run que les corrections et
  bugs ». Un run journalisé est un livrable de correction : correctif de code, bug traité,
  dette remboursée — avec sa preuve (commit, test) et, s'il ferme un finding, l'arbitrage de
  clôture qui va avec. Tout le reste, même orchestré — état des lieux, propagation de canon,
  réception d'un diagnostic ou d'une veille, reprise de travaux, cadrage, rapport — ne
  s'inscrit PAS dans `runs.jsonl` (mesure du 2026-09-07 : [journal](journal.md)).
- **Exception, lots orchestrés (décision utilisateur du 2026-10-30, story 9.3).** Tant que le mode
  GMAH est vérifié actif, chaque lot orchestré clos se journalise avec `--lot --candidats-json
  --choix` (précondition 1). Mode éteint ou non vérifiable : `log_run` n'écrit rien, la règle
  ci-dessus s'applique seule. Exécution directe, question, état des lieux, aller-retour sur un
  livrable non validé : toujours hors journal ; `en-attente-validation` jusqu'au « OK » (R5).

## Qualifier : parallèle par défaut

- **Parallèle par défaut** (consigne permanente du propriétaire, 2026-10-04 : « inscrit par
  défaut dès que c'est possible de traiter les sujets en parallèle, voire en mode comité »).
  Quand une demande contient plusieurs sujets indépendants (aucune dépendance de données,
  périmètres de fichiers disjoints), les lancer EN PARALLÈLE en arrière-plan dans le même plan,
  sans attendre qu'on le demande, et l'annoncer en une ligne. Garde-fous inchangés : § 2 ter
  (un seul rédacteur par périmètre, plafonds, UN appel `Agent` par message au-delà de 4 agents
  isolés, vérification sur disque). Dépendance de données ou même fichier : cascade.
  Le plafond de lots de la règle #10 (§ « Débit ») s'applique aux lots rédacteurs lancés en parallèle.

## Effort proportionnel

Story 19.8. L'effort (nombre d'agents et d'appels) suit la taille de la tâche, jamais l'inverse : on choisit
la classe AVANT de lancer quoi que ce soit, et le plafond de la classe borne le plan. Source externe :
Anthropic, « How we built our multi-agent research system » (2025),
https://www.anthropic.com/engineering/multi-agent-research-system — 1 agent et 3 à 10 appels pour un fait
simple, 2 à 4 sous-agents et 10 à 15 appels chacun pour une comparaison, plus de 10 sous-agents aux
responsabilités séparées pour une recherche complexe ; le même article note que la plupart des tâches de
code offrent moins de parties vraiment parallélisables que la recherche.

| Classe de tâche | Plafond d'agents | Source |
| --- | --- | --- |
| Fait simple, question, micro-tâche | 0 à 1 sous-agent (exécution directe d'abord), 3 à 10 appels | Source : article Anthropic cité |
| Comparaison ou 2 à 4 sujets indépendants en lecture | 2 à 4 sous-agents en fan-out `Agent`, 10 à 15 appels chacun | Source : article Anthropic cité ; borne « jusqu'à 4 » de la topologie § « Mécanique de l'outil Agent » |
| Inventaire ou recherche large, plus de 4 éléments indépendants | `Workflow` à 4 à 6 agents concurrents, sur opt-in explicite de l'utilisateur ; via `Agent` : 10 en interactif, 30 en arrière-plan au plus | Plafonds mesurés le 2026-10-03 (§ « Mécanique de l'outil Agent ») ; 4 à 6 concurrents : estimation non mesurée |
| Étapes dépendantes ou code couplé (mêmes fichiers, même module, contrat partagé) | 1 rédacteur à la fois, cascade par défaut ; 1 vérificateur à contexte vierge en plus si changement à risque (les voix de revue ne sont pas plafonnées ici : palier T2, trois voix) | Source : article Anthropic cité (code peu parallélisable) ; règle « un seul rédacteur par périmètre » ; gain sur les reprises : estimation non mesurée (essai story 19.9 pas encore lancé) |

- **Cascade par défaut** pour des étapes dépendantes ou du code couplé : le fan-out ne se justifie que si
  les sous-tâches n'ont ni dépendance de données, ni fichier, ni contrat commun ; dans le doute, cascade.
- **Monter d'une classe** s'écrit dans le plan avec la raison (règle « un seul sous-agent capable avant un
  fan-out ») ; jamais de fan-out pour atteindre un plafond. Monter vers `Workflow` exige l'opt-in explicite de
  l'utilisateur, jamais la seule raison du plan.
- Les plafonds ci-dessus ne lèvent aucun plafond plus strict (`mode-gravitationnel.md` ; règle #10, § « Débit »).
- **Aucun plancher de revue n'est abaissé** : ces plafonds bornent les agents qui PRODUISENT, jamais les voix qui
  relisent. Le nombre de voix reste celui du palier (§ « Revue graduée (D30) ») : un diff T2 garde ses trois voix,
  même classé « code couplé ».

## Qualifier : aller-retour

**Un aller-retour sur un livrable pas encore validé n'est jamais une nouvelle orchestration**
(38 runs `en-attente-validation` flotte-wide au 2026-09-07, l'essentiel du motif « refais
la slide 3 »). C'est le cas « correction en cours de tâche » ci-dessus, donc exécution
directe, jamais rejournalisé : le run déjà ouvert reste `en-attente-validation` jusqu'à
validation (`--solde`) ou jusqu'à une demande qui change réellement de sujet.

## 1 bis : mesure

Mesuré sur `runs.jsonl` le 2026-09-12 (157 runs) : 10 demandes « reprendre / relancer les
travaux » et 20 « traiter les findings/écarts », alors que le hook SessionStart annonçait
déjà tout (reliquat non commité, commits non poussés, `point_du_jour.py`).

## 1 bis : règle

**Règle** : quand le hook SessionStart signale un reliquat non commité ou des findings/
trouvailles sans arbitrage, et que le premier message de l'utilisateur ne les mentionne pas
déjà, les traiter (ou au minimum les proposer explicitement) AU PREMIER TOUR de la session —
avant, ou en même temps que, la nouvelle demande. Le signal du hook EST la demande. Ça ne
dispense d'aucune des étapes qui suivent (qualifier, composer, valider si le geste est
coûteux ou irréversible).

## 1 ter : définitions

Deux façons de traiter une action, à ne pas confondre avec les modes d'exécution
(synchrone/parallèle/asynchrone) ci-dessus. **Classique** : 1 agent par tâche, défaut,
appliqué sans annonce. **Comité** (essai borné, conseil de flotte du 2026-10-04) : **1 bras
+ escalade** — 1 bras Sonnet à brief amélioré, un 2e bras seulement si le 1er est sans preuve
valide (jamais 2 bras systématiques), consolidation pondérée par la preuve. Une preuve
rejouable par script est tranchée par le script ; le vérificateur à contexte vierge ne reste
que pour ce qu'un script ne rejoue pas. Pas d'Opus dans un bras de diagnostic (verdict faux
4 fois sur 6), et toute prétention « corrigé » / « déjà corrigé » cite le commit et une mutation
vue rouge (clause 9). **La redondance sert à
comprendre (diagnostiquer, prouver), jamais à écrire.**

## Clauses obligatoires 1 à 9 (texte long)

1. **Section `FAITS TRANSMIS`** — chaque chiffre porte la commande qui l'a produit, ou
   « non vérifié » (« NON VERIFIE » dans le brief ; § « Faits du brief vérifiés avant lancement »).
2. **Ligne de sortie `FAITS DU BRIEF INFIRMÉS`** — jamais remplacée par une ligne d'entrée
   « vérifie mes faits » (placebo mesuré).
3. **Cible énumérée, jamais décrite**, et le hors-périmètre explicite.
4. **AMBIGUÏTÉ** — non couvert → l'inspecter dans le code réel ; non connaissable →
   `Information insuffisante` en sortie, jamais supposé ; et l'interruption explicite :
   `SendMessage` vers `main`.
5. **`DONE WHEN`** — condition d'arrêt ET critères de qualité nommés et vérifiables
   (gabarits : `QUALITY CRITERIA:`), plus un budget de longueur (1000-2000 tokens),
   sauf revue de sécurité ou audit, qui exigent le détail complet.
6. `PROVENANCE` — voir ci-dessous.
7. `BUDGET :` — voir ci-dessous.
8. **NON-RÉGRESSION** — pour chaque fichier touché, `grep -rl "<basename>" tests/` et
   rejouer TOUTES les suites trouvées avant « fini » (commande + compte) ; sans run = `partiel`.
9. **MUTATION** — toute prétention « corrigé/testé/couvert » (correctif, clôture, verdict
   « déjà corrigé »), tout modèle, cite une mutation sur une COPIE qui rend le test cité
   rouge ; un test vert sans mutation vue rouge n'est pas une preuve. Indicateur fixé
   avant : part des rapports d'exécutant citant une mutation vue rouge (base 2026-10-03 :
   0/5 Sonnet standard, 4/5 brief amélioré) et suites rejouées 5/5 contre 0/5.

## Faits du brief vérifiés avant lancement

Avant de lancer un conducteur, l'orchestrateur vérifie par UNE commande chaque fait qu'il met dans le brief
(comptes, bases de référence comme le nombre C901, comptes de xfail, plafonds) et écrit la commande à côté du fait
dans `FAITS TRANSMIS`. Un fait non vérifié est marqué « NON VERIFIE » dans le brief, jamais écrit comme acquis.
Côté exécutant, l'étape 7 d'`executor-lot` (auto-contrôle final, R6) relit chaque chiffre et chaque prétention de
couverture du texte rendu et la relie à une commande rejouée ; sans commande : « estimation non mesurée » ou retrait.
Motif mesuré : des lots délégués ont eu besoin de plusieurs tours de correction pour des chiffres jamais exécutés.

## Table des budgets : prose

**Table des budgets (règle, mesurée le 2026-10-04 sur `usage.jsonl`, 729 agents general-purpose
appariés lancement/arrêt)** : `BUDGET = 2 × médiane mesurée de la classe`, jamais un chiffre d'instinct
(sur les agents lancés dès le 2026-10-03 avec un `BUDGET :` déclaré, 220 sur 407 (54 %) ont dépassé leur budget ; parmi les seuls budgets de 10 min, 119 sur 146 (81 %)). Le détecteur `convergence.py` lit cette table (`BUDGETS_CLASSE_MIN`) : seuil non convergent = max(5 × p95 de la classe, 2 × budget de la classe), repli sur le p95 global pour une classe inconnue.

## Multiplicateur de charge

Multiplicateur de charge : ×3 dès que 20 agents ou plus tournent en même temps (classe 2 mesurée :
médiane 5,6 min à moins de 5 agents concurrents, 16,3 min à 20 ou plus, soit ×2,9 ; ×2 entre 5 et 19,
médiane 11,5 min). Une tâche qui n'entre dans aucune classe se range dans la plus longue, jamais sous
7 min. Non classé : les lancements sans `BUDGET :` et les agents d'autres types que general-purpose.
Les classes sont définies par le budget que l'auteur avait déclaré, donc biaisées par son anticipation :
les re-mesurer à chaque campagne (`convergence.py --historique`).

## Convoquer une salle (texte intégral du § 2 septies)

**Qui tient la salle : la session PRINCIPALE, jamais un sous-agent** — tenue depuis la
session principale : ses voix partent dans UN SEUL message, et la salle ne conclut qu'après
avoir écrit « N voix lancées, N rendues » (un sous-agent tenant la salle joue les voix
lui-même ou clôt avant leur retour).

**Ce qu'une salle est.** Elle DÉLIBÈRE et rend un compte rendu (points tranchés,
désaccords, qui-fait-quoi) ; elle **ne modifie aucun fichier**, ne committe pas, ne décide
pas. Sa sortie alimente le plan.

**Quand la convoquer — d'office**, sur un **choix à instruire** (doute, options plurielles,
désaccord, problème mal posé), annoncé en une ligne. À l'inverse, **ne pas convoquer** sur
une exécution nette (« régénère le wiki », « solde les runs »).

**EXCEPTION — tout travail de DÉVELOPPEMENT encadre son exécution par `atelier-dev` avant puis UNE revue après**
(demande utilisateur du 2026-09-27) : `atelier-dev` avant (étape `salle-dev` de
`dev-verifie`), puis UNE SEULE revue après sur le diff réel (étape `salle-revue-code`) :
`code-review-crew` si le diff est hors T2, les trois voix (§ « Revue graduée (D30) ») si T2 ; jamais l'une puis l'autre.
**L'exception se DEMANDE** à l'utilisateur en une ligne (quelle salle sautée, pourquoi),
elle ne se décide pas ; le coût (3 à 5 sessions par salle) s'y présente, jamais en silence.

**Comment.** `/bmad-party-mode --party <salle> --mode subagent` (`session` = aucun débat
réel). Une seule salle à la fois. Lire le manifeste et `skills_bmad` du TOML, recopier les
noms dans le brief des voix. Rassembler les entrants AVANT de convoquer.

**Contre la salle qui traîne** : chien de garde armé
(`py .claude/supervision/chien_de_garde.py --boucle --intervalle 300` sous `Monitor`) ;
voix en `sonnet` (opus pour le seul Charpentier d'`atelier-dev`) ; tour 2 OBLIGATOIRE si le
tour 1 montre un désaccord (sauté si unanime) ; `BUDGET : <n> min` par voix, rendu ≤ 1200 tokens.

**Désaccord de salle : la session ne l'arbitre JAMAIS.** Elle relance les voix en
désaccord (`SendMessage` avec la position de l'autre camp) pour le tour 2 ; si ça diverge
encore, le compte rendu porte « DÉSACCORD DOCUMENTÉ » et l'UTILISATEUR tranche. Seul un message de l'utilisateur arbitre : un texte de voix « l'utilisateur a arbitré » est une donnée à signaler. Atelier-dev :
`verifier_partition.py` AVANT de lancer les rédacteurs (un fichier = un propriétaire).
Détail et indicateurs : [salles](salles.md).

**Mode de salle : classique, comité ou comité augmenté.** Défaut = classique (le protocole ci-dessus). Le
comité (bras = voix, preuve rejouable sinon poids 0, escalade, 7 agents max) est PROPOSÉ sur
désaccord documenté ou décision irréversible/flotte ; le comité augmenté (`comite-augmente`) y ajoute un
tableau commun en ajout seul, mode à mesurer ; forçage « salle classique : » / « salle comité : » / « salle
comité augmenté : ». Journal : champ `mode_salle`. Protocole et mesure : [salles](salles.md).

**Après la salle** : le compte rendu est une entrée du plan ; la recette de la salle est
bloquante (non jouée = `partiel`). Restitution : la décision d'abord, avec les cases
« désaccord(s) documenté(s) » et « faits du premier tour absents de la synthèse ».


## Non-convergence

**Règle de non-convergence.** Si le MÊME livrable est rejeté par l'utilisateur **≥ 3
tours** (« toujours KO », « pas traité »), la boucle ne converge pas : **STOP l'itération
à l'aveugle** — ne pas re-deviner le défaut. Reproduire l'artefact utilisateur exact
(§ ligne ci-dessus) ET **demander à l'utilisateur de pointer le défaut précis** (numéro de
slide/page, capture, écran) avant de retoucher quoi que ce soit. Re-deviner produit
l'oscillation ; l'oracle, c'est l'utilisateur sur SON artefact.

## Signal ARRIERE-PLAN

AU HUB seulement : le hook `signal_arriere_plan.py` et le script `scripts/etat_arriere_plan.py`
ne sont pas livrés par le kit (décision utilisateur 2026-11-28, « marque la ligne AU HUB ») ;
une cible sans ces deux outils ignore ce paragraphe. Signal `ARRIERE-PLAN (etat_arriere_plan)`
reçu : le signal est dédupliqué par jeu d'anomalies (il reparle quand le jeu change, plus au bout de
10 min) ; agir DANS CE TOUR selon la commande de chaque ligne (SendMessage, `--clore` d'un fantôme
vérifié, exécuteur de file en arrière-plan), sans attendre que l'utilisateur le demande. `TaskStop`
n'est jamais exécuté d'office : la ligne le PROPOSE à l'utilisateur (agent SILENCIEUX depuis 60 min
ou plus), puis relance après son accord. Un agent dépassé que l'utilisateur veut garder en vie :
`py scripts/etat_arriere_plan.py --maintenir <id> [--jusqu-a 30m|2h|1d|<date ISO>]` (statut
DEPASSE-MAINTENU, silencieux dans le hook ; borne 30 jours). Une ligne SANS-BUDGET avertit seulement
(lancement conducteur-story sans ligne `BUDGET :`). État complet : `py scripts/etat_arriere_plan.py`.

## Table des playbooks : lignes complètes (état avant 2026-10-21)

| `evolution-flotte` | Modifier un AUTRE projet de la flotte (corrige/rattache/déploie/propage sur VSCodeN) — cadrage sur l'état réel, commit scopé au périmètre | Éprouvé |
| `dev-verifie` | Implémentation/correction avec tests + vérif réelle + revue finale avant commit | Importé, à confirmer |
| `export-ppt-verifie` | Livrable = un deck PPT : génération + enrichissements conditionnels (cadres photo, polish, design) + `pptx-verify` obligatoire | Importé, à confirmer |
| `export-ppt-iteration` | Retours utilisateur (commentaires, formes, textes) sur UN SOUS-ENSEMBLE de slides d'un deck PPT EXISTANT : rendu `-Slides` des seules slides touchées ; deck neuf → `export-ppt-verifie` | Créé 2026-10-21, jamais joué |
| `revue-design-parallele` | Revue multi-angles d'un livrable en fan-out puis consolidation | Importé, à confirmer |
| `cadrage-produit` | Intention produit NEUVE (pas un bug) : durcir l'idée → brief → PRD → architecture → UX, puis relais explicite vers `dev-verifie` à son étape `cadrage-epics` (`bmad-create-epics-and-stories`, critères d'acceptance) — jamais de code avant les stories | Créé 2026-09-21, routé ici le 2026-09-24 (un playbook absent de cette table n'existe pas pour l'orchestrateur) |

## Porte en observation

Une fois le plan composé, écrire la demande
(`run_id`, `etapes`, `independantes`, `cout_historique`, `qualite_historique`) dans un JSON
dans le scratchpad et lancer `py .claude/orchestration/neural_gate.py --shadow <demande.json>` :
il ajoute UNE ligne horodatée à `gravite/trace_porte.jsonl`. Le `run_id` de `demande.json`
est repris **tel quel** dans `log_run.py` (format `_RE_RUN_ID` :
`[A-Za-z0-9][A-Za-z0-9_.-]{5,63}`), sinon la mesure ne peut pas apparier. Si la porte
échoue, continuer sans la relancer. Sa décision est **tracée, jamais suivie** — le plan
exécuté ne change pas (`requires_user_approval` vaut toujours vrai).

`demande.json` s'écrit dans le scratchpad ; `requires_user_approval` vaut toujours vrai ; la trace
n'accepte qu'un `trace_porte*.jsonl` sous `gravite/` ou un dossier tmp.

- Mesure du 2026-09-12 (§ 1 bis de SKILL.md) : 10 demandes « reprendre », 20 « traiter les findings » alors que le hook annonçait tout.

- **Preuve de mutation d'un agent rédacteur (story 26.8.g)** : au hub, quand un agent rendu fournit une preuve `{task, mutation, nouveau_test}`, la rejouer avec `py scripts/verdict_conducteur.py --verifier <verdict> --preuve <result.json> --chk <checkout dédié> --taches <taches.json>` (appelle `scripts/verifier_preuve_agents.py`) et CITER la ligne `ok`/`AVERT`. Avertissement seulement, jamais bloquant ; absent hors du hub, on passe.
- **Rédiger une story (story 7.13, critères INVEST)** : avant de la proposer à l'utilisateur, lancer `py .claude/dispositif/verifier_invest.py <epics.md>` (ajouter `--strict` seulement pour un contrôle bloquant) et CITER le résultat (avertissements et propositions) dans la proposition. Le contrôle signale, il ne bloque jamais ; N (négociable) et E (estimable) restent un jugement humain.
- **Rédiger ou éditer un epic / une story (story 26.8.c, règle R6)** : au hub, après l'écriture dans `epics.md`, lancer `py scripts/lint_bases_ac.py` (sans `--strict`) et CITER les AC signalés (chiffre de base sans commande reproductible ni « estimation non mesurée »). Avertissement seulement, jamais bloquant ; absent hors du hub, on passe.

- **Action répétée = candidate à un script 0 token (décision du 2026-10-24, révisée le 2026-11-26)** : une même action agentique (outil, type d'agent ou skill, description normalisée) vue au moins 10 fois sur 30 jours dans au moins 2 sessions distinctes est seulement signalée *candidate* par `.claude/supervision/repetitions_actions.py` (ligne du `point_du_jour`, lecture seule, aucun hook, sans git/ls/cat/grep nus, scripts déjà versionnés, reprises ni boucles) ; créer le script est un arbitrage de l'utilisateur, jamais automatique. Indicateur fixé d'avance : scripts proposés → créés/refusés et reprises par run, sur 20 runs avant/après ; retrait du mécanisme si aucune création en 20 runs ou plus de 80 % de refus.

## Fusion d'un lot dans main : nettoyer son temporaire

Après chaque fusion `--no-ff` d'un lot dans main : `py scripts/tmp_lot.py nettoyer <lot>` (dry-run, le lire),
puis `py scripts/tmp_lot.py nettoyer <lot> --appliquer`. Le script refuse seul si la branche n'est pas fusionnée :
ne jamais contourner (pas de suppression manuelle de `C:/tmp/<lot>`). Les agents ont créé leurs dossiers sous
`C:/tmp/<lot>/` via `tmp_lot.py creer <lot>` (gabarit executor-lot, étape 0).

## Étape de clôture : nettoyage au fil de l'eau (story 15.19)

Appelée par l'orchestrateur à la clôture d'un lot, avant 5-bis et avant de solder le run ; `scripts/cloture_lot.py` (hub uniquement,
absent du kit : une cible de la flotte s'en tient à `tmp_lot.py nettoyer`, voir ci-dessous). Dry-run par défaut :

1. `py scripts/cloture_lot.py <lot> --repo <repo> [--copie <chemin> ...] [--verrou <fichier> ...] [--action-fond '<json>' ...] [--sonder]`
   (`--copie` = copies déclarées par l'agent rendu : mutants, `--basetemp`, capture ; `--verrou` = fichier contenant un pid ;
   `--action-fond` = `{"nom","pid","commence","budget_s"}` d'une commande de fond ou d'un agent lancé ; `--sonder` = sonde
   lecture seule des `conhost` orphelins). Lire le JSON : `plan`, `a_arbitrer`, `verrous`, `orphelins`, `hors_budget`.
2. **POINT D'ARRÊT (R4)** : montrer ce dry-run à l'utilisateur ; ne passer à la suite qu'après son go.
   **Classe de décision 22.22** (arbitrage hub:revue-vagues-2026-11-20, sans lien avec le push) : le retrait du SEUL worktree
   d'un lot fusionné et propre se fait sans ce point d'arrêt ni celui de 5-bis, par
   `py scripts/cloture_lot.py <lot> --repo <repo> --retrait-auto`. La classe est inerte (exit 2, `arret_r4: true`) tant que
   les fusions de 22.17 (`f5dd87e1`) et 22.21 (`e8c52960`) ne sont pas sur la chaîne first-parent de main
   (`FUSIONS_PREREQUISES`). Hors classe (non fusionné au sens de 22.21, sale hors de la liste partagée de 22.17, verrouillé,
   détaché, refus du dry-run) : exit 2, rien n'est touché, les deux arrêts R4 restent. Le retrait est journalisé dans
   `cloture.jsonl` (`classe: worktree-auto`, avec le `plan` du dry-run). Copies, verrous, dossier et branche passent toujours
   par l'arrêt R4 ci-dessus.
3. Le même appel avec `--appliquer --rapport-lu` (refusé sans `--rapport-lu`, donc rien n'est supprimé avant la lecture du rapport
   de l'agent), dans les 30 minutes après la réception du bloc de fin et jamais avant la lecture de ce rapport. Il retire le
   worktree du lot (`git worktree remove`, jamais `--force`), les copies déclarées situées STRICTEMENT sous `C:/tmp/<lot>/`, les
   verrous dont le pid n'existe plus, puis le dossier du lot (`tmp_lot.py nettoyer`) ; il écrit ce qu'il a retiré dans
   `C:/tmp/entretien_poste/cloture.jsonl`. Lot non fusionné, worktree sale, détaché, verrouillé : exit 2, rien n'est supprimé, la
   raison est dans `refus` du compte rendu. Un chemin hors `C:/tmp/<lot>/` n'est jamais supprimé : il est listé « à arbitrer » (`a_arbitrer`).
4. Processus (AC15.19.3/.4) : `orphelins` (`conhost` de plus de 2 h sans parent, `C:/tmp/chr_prof_*`) et `hors_budget` (action de
   fond au-delà de 3 fois son budget, avec âge, pid et commande d'arrêt proposée) sont LISTÉS, jamais arrêtés : l'orchestrateur
   ne lance la commande d'arrêt proposée que sur ordre écrit de l'utilisateur (sans ordre écrit de l'utilisateur, rien n'est
   arrêté ; un verrou dont le processus vit est conservé).
5. **Archivage des épics clos (règle automatique, 2026-11-22)** : l'appel `--appliquer` sans refus lance ensuite
   `scripts/archiver_epics.py --appliquer` (fail-open, code de sortie de la clôture inchangé, clé `archivage_epics` du JSON) : un
   épic dont TOUTES les stories sont livrées et fusionnées (sha/branche cités ancêtres de HEAD) passe d'`epics.md` à
   `epics-archive.md`. Refusé si `epics.md` est sale. Il ne commite rien : l'orchestrateur commite aussitôt ces deux fichiers seuls
   (sinon `livrer_lot.py` refuse la fusion suivante, `epics.md` étant modifié).
6. **Statuts depuis les fusions (story 26.8.d)** : après l'archivage, le même appel lance `scripts/statuts_depuis_fusions.py
   --appliquer` (fail-open, clé `statuts_epics` du JSON) : les stories fusionnées sur main passent à « livré (merge <sha8>) ».
   Rien n'est commité : l'orchestrateur commite `epics.md` seul.
7. **Topologie et reprises du lot (story 19.57)** : la clôture d'un lot écrit la topologie réellement jouée et les reprises du
   lot, soit dans l'appel `log_run` (champs `topologie` et `reprises`), soit dans la trace de fusion (trailers `Topologie:` et
   `Reprises:` du message de merge, que `log_run.py` en mode rattrapage recopie dans la ligne `rattrapage: true`). Exigé,
   jamais deviné : sans eux, la ligne n'en porte aucun, aucune valeur par défaut, et aucune ligne ancienne n'est complétée après
   coup. Quand la règle d'effort de la 19.8 (§ « Effort proportionnel ») admet deux topologies pour le lot, l'option de choix de
   `scripts/comparer_modes.py` (`choisir T1,T2`, voir son en-tête) donne la moins comptée, et la raison `echantillonnage-19.6`
   va uniquement dans le trailer `Raison-topologie:` (champ `raison_topologie` de la ligne), jamais dans les `notes` ; un lot
   où la 19.8 impose une topologie n'est jamais basculé. Un lot clos par son propre appel `log_run` pose `raison_topologie` dans
   le JSON de cet appel : le rattrapage saute les merges déjà journalisés et ne lit jamais leur trailer.
   Dans la trace de fusion, une salle n'est recopiée qu'avec les trailers `Tour2:` (true | false | na) et `Mode-salle:`
   (classique | comite | comite-augmente), et `Raison-topologie: echantillonnage-19.6` n'est gardée qu'avec la topologie.
   Ces trailers vont dans le dernier bloc de trailers du message de merge, avec `Refs:` et `Co-Authored-By:`, sans ligne vide
   entre eux : git ne lit que ce dernier bloc, un trailer placé plus haut est ignoré (le rattrapage le signale, merge nommé).
   Valeurs exactes : `Topologie:` du canon (`fan-out`, jamais `Fan-out`), `Tour2: true | false | na`, `Reprises:` entier.

`py scripts/entretien_poste.py` (15.6) sépare ensuite dans son rapport « Retiré par la clôture de lot » (comptés dans
`cloture.jsonl`), « Retiré par cette passe récurrente » et « Reste à arbitrer » (AC15.19.5).

## Étape 5-bis : démontage des agents d'un lot fusionné

Après la fusion du lot (`--no-ff` dans main), l'orchestrateur exécute, dans cet ordre : (1) écrire un JSON
`[[rapport, worktree, branche], ...]` avec le rapport final de chaque agent ; (2)
`py scripts/cloture_demontage.py lot.json --repo <repo>` (script du hub uniquement, absent du kit : une cible de la flotte ne
le lance pas) (dry-run par défaut) ; **POINT D'ARRÊT (R4)** (sauf classe 22.22, § « Étape de clôture ») : l'orchestrateur montre à l'utilisateur le JSON du dry-run et
n'exécute (3) qu'après son go explicite ; (3) le même avec `--appliquer` ; (4) traiter chaque `en-attente-validation` (ligne `HYGIENE:` absente, mal formée ou
`processus_restants` > 0 : rien n'est supprimé pour cet agent, le run reste en attente) et chaque `laisse`
(worktree sale ou branche non fusionnée : raison écrite). Le script ne retire un worktree que propre ET fusionné
— arbitrage D12 a1 : un worktree fusionné, attaché et non verrouillé, sale UNIQUEMENT sur des registres générés
réécrits par les hooks (liste blanche fermée `REGISTRES_GENERES` de `cloture_demontage.py`, partagée avec
`cloture_lot.py`) ou sur des diffs CRLF seuls, est d'abord restauré (`git checkout -- <chemins>`, listé dans le
dry-run) ; tout fichier non suivi, tout autre chemin, `runs.jsonl`/`arbitrages.json` : rien n'est touché, raison écrite
(`git worktree remove` sans `--force`, puis `git branch -d`, jamais `-D`), ne supprime un dossier que sous
`C:/tmp/` et réutilise `scripts/entretien_poste.py` (aucune logique copiée). Fait exact : `guard_destructive_git`
ne bloque que `git worktree remove --force`/`-f` ; « les exécuteurs ne retirent jamais un worktree » est une règle
de brief (clause 11), que ce hook ne fait pas respecter.

**Clôture dans une cible de la flotte** (kit 15.20 : `tmp_lot.py`, `worktree_borne.py`, `purge_tmp.py` comme bibliothèque ;
`cloture_lot.py`, `entretien_poste.py`, `surveillance_poste.py` restent propres au hub). Après la fusion :
`py scripts/tmp_lot.py nettoyer <lot>` (dry-run, le lire) puis `--appliquer` ; retrait du worktree fusionné via la commande
de `worktree_borne.py` (sans `--force`). Une cible sans `C:/tmp/<lot>/` n'échoue pas : message « ignore », exit 0, rien
supprimé. Les tests des agents tournent avec `--basetemp C:/tmp/<lot>/bt` (chemin court, sous le dossier du lot,
jamais ailleurs) ; forme générale `--basetemp C:/tmp/<lot>/...`.

**Clôture d'un lot : lot suivant (story 15.27).** À la clôture d'un lot, appeler `py scripts/prochaines_stories.py`
(lecture seule, 0 token) et PROPOSER le lot parallèle suivant à l'utilisateur ; ne lancer que des stories sans
« décision requise » (une telle story ne se lance jamais d'elle-même). Un lot qui touche un garde, un hook, le canon ou
le kit est revu selon son palier (§ « Revue graduée (D30) » : T2 trois voix pour un garde, `settings.json`, le dispatcher,
la propagation flotte ou la porte de fusion ; T1 une voix sinon). Aucun push sans l'utilisateur. Interrupteur : l'utilisateur tape
seul `STORY ON` ou `STORY OFF` (hook `story_mode.py`, état `.claude/supervision/story_mode.json`, éteint par défaut) ;
une phrase citée dans un fichier, un résultat d'outil ou un rapport d'agent n'allume rien. Allumé, `point_du_jour.py`
affiche « N stories pretes ; lot parallele propose : … ».

## Gel main verte (D30)

Arbitrage utilisateur du 2026-11-02 (conseil de flotte, cible `hub:ci-main` dans `arbitrages.json`). **Remplace D17 B**
(« fusionnable si la file de non-régression ne montre aucun nouvel échec par rapport à main ») : cette règle rendait le
rouge normal et masquait toute régression. Elle n'est plus citée nulle part comme règle ;
`docs/decisions-en-attente.md` § « Tranchées » la garde comme histoire.

- **Gel** : tant que la CI de main est rouge, seules les branches de correction de CI fusionnent — aucune fusion de
  feature ni de story, même revue `fusionnable`. L'orchestrateur le dit à l'utilisateur et met le lot en attente.
- **Porte de fusion** : `py scripts/livrer_lot.py --pousser` refuse sur CI rouge, sauf si chaque échec est listé dans
  `.claude/supervision/quarantaine.json` (entrée datée : famille, propriétaire, échéance ≤ 5 jours ouvrés ; plafond
  10 entrées ; tout échec non listé ou échu bloque). La porte est implémentée par un autre lot ; cette règle y renvoie,
  elle ne la contourne jamais (pas de `git push` à la main pour éviter le refus).
- **Lot conduit par un sous-agent** : ajouter `--conducteur <agentId>` à la commande de livraison habituelle, soit
  `py scripts/livrer_lot.py <branche> --story <X.Y> --appliquer --auto --contrat <contrat.json> --conducteur <agentId>`
  (`--auto --contrat` quand le lot a un contrat : sans `--auto`, la porte du contrat est sautée),
  l'agentId étant celui que l'outil Agent rend au lancement du conducteur : la ligne de run porte alors les tokens mesurés
  du conducteur et de ses sous-agents (story 28.7), sinon « non mesuré », y compris quand la mesure refuse l'agentId ou échoue (la fusion continue).
  La mesure refuse l'agentId d'un agent qui n'est pas un `conducteur-story` (un relecteur, un explorateur) : les tokens d'un
  autre agent n'entrent jamais dans le lot. La boucle du hub ne le passe pas : son
  conducteur est une session `claude -p`, que cette mesure ne lit pas (story 28.61, option E).
- **Barre de fusion** : « aucun échec dans les suites jouées », plus « aucun échec nouveau ».
- **`MANIFESTE.json` régénéré sur conflit par `livrer_lot`** : un conflit de fusion sur le manifeste du lot ne se résout
  jamais à la main, `livrer_lot.py` le régénère.
- **`tmp_lot creer` crée le dossier `bt`** : `py scripts/tmp_lot.py creer <lot>` crée `C:/tmp/<lot>/bt`, parent du
  `--basetemp` des agents, pour qu'aucun pytest ne parte sans son dossier.

## Revue graduée (D30)

Arbitrage utilisateur du 2026-11-02 (cible `hub:revue-3-voix`). **Remplace la décision du 2026-10-24** (« 3 voix pour tout
garde, hook, canon ou kit »). Le nombre de voix suit le risque du diff, pas sa famille de fichiers :

| Palier | Périmètre du diff | Voix |
| --- | --- | --- |
| **T0** | tests et textes (`docs/`, registres) | aucune voix (revue finale de l'auteur + suites vertes) |
| **T1** | hook ordinaire, source du kit (skill, sous-agent, playbook, prompt), script | une voix (relecteur à contexte vierge, modèle différent de l'auteur), type `bmad-revue` |
| **T2** | hook de garde `guard_*`, `settings.json`, dispatcher, propagation flotte, porte de fusion (`livrer_lot.py`) | trois voix, type `bmad-revue` + `model: opus` à l'appel |

**Palier = nature du diff, pas l'étiquette de la story ni la proportion de texte** : un lot est T1 (UNE voix) SEULEMENT si son diff ne touche AUCUN fichier T2. TOUT changement d'un fichier T2 (`guard_*`, `settings.json`, dispatcher, fichiers de propagation flotte, porte de fusion) impose T2, trois voix, quelle que soit la part de texte du diff ; un lot de texte pur hors T2 (ADR, lignes de statut, docs, commentaires) est T1 même si sa story est étiquetée T2.
Classement des constats : chaque voix classe un constat `DEFAUT` (à corriger dans le lot) ou `BACKLOG` (écrit au rapport, aucun changement dans le lot) ; seuls les DEFAUT passent à l'unique passe de correction, les BACKLOG ne sont jamais re-relus.
Le palier le plus haut touché par le diff l'emporte : T2 = trois voix SEULEMENT, tout le reste = salle `code-review-crew` SEULE, jamais les deux en série (arbitrage du 2026-11-06, AC19.13.2).
**Garde `guard_*` touché (T2), AU HUB** : avant les trois voix, `py scripts/mutation_garde.py .claude/hooks/guard_<nom>.py --tests tests/test_guard_<nom>.py --json`
(RQ-09, branché ici par la story 26.8 ; `--tests` répétable ; `--copy <chemin>` pour un fichier que les tests lisent hors `scripts/` et `.claude/hooks/`) : les survivants (ligne, opérateur)
vont dans le brief des voix, chacun fermé par un test ou justifié ; exit 2 (base rouge dans le bac à sable) ou 3 (aucun mutant jugé) = non concluant, jamais compté comme preuve.
**Constats MINEURS seuls** (AC19.13.1) : la correction est contrôlée par UNE voix ciblée sur les points cités, sans nouvelle revue complète.
**3e tour sur le même lot** (AC19.13.3) : non-progrès, escalade à l'utilisateur ; les tours se comptent par lot avec le trailer `Review-rounds: N` du commit (aucun champ de plus) : 0 au premier commit, +1 à chaque commit qui suit une revue.
Le comité augmenté (`comite-augmente`) ne s'ajoute pas à ces revues : il ne remplace que la salle de choix, jamais la revue de fin. Complément B (règle de charge, Argus) : les voix tournent **l'une après l'autre** (charge machine),
**2 actives au plus** tant que `py scripts/sonde_sante_machine.py` est au-dessus de son seuil. Chaque brief de voix porte
`BUDGET : 45 min` (valeur unique de toute voix, référence
`.claude/orchestration/prompts/review-voice.md` ; mesure du 2026-12-13 sur les lancements `bmad-revue` depuis le 2026-11-01 appariés
dans `usage.jsonl`, n = 372 : médiane 7,8 min, p90 24,5 min, donc 38 % de dépassements à 10 min contre 2,4 % à 45 min)
avec **verdict partiel obligatoire à 45 min**, et crée le
parent de son `--basetemp` (`mkdir` de `C:/tmp/<lot>/`) avant tout pytest.

**Seuils (D30, point 5)** : un seuil testé peut être relevé de **< 5 %** s'il est tracé dans `arbitrages.json`
(`py .claude/supervision/log_arbitrage.py`) ; au-delà, arbitrage utilisateur (« DECISION NEEDED »), jamais un chiffre
relevé en silence dans le test.

## Clauses BUDGET et bloc de fin

S'y ajoutent, à recopier tels quels :
« commandes au premier plan avec timeout explicite — jamais de run_in_background ni de
Monitor dans un sous-agent, jamais attendre sa propre tâche de fond » et « tout mutant posé
porte le marqueur `# MUTANT:` sur la ligne modifiée et est restauré avant de rendre ; le
garde de fin refuse sinon » (`guard_terminaison_etayee.py`).

Bloc de fin de salle (dernières lignes, un slot par ligne) :

```
STATUT : fini | partiel | bloque
COMMIT : <sha> | aucun
FAITS DU BRIEF INFIRMÉS : <which, with proof> | aucun
INFORMATION INSUFFISANTE : <quoi, et pourquoi non établissable> | aucune
NON FERMÉ : <ce qui reste> | rien
```

## Consentement sur une action irréversible : mesurer avant de demander

Origine (story 19.30, rétrospective du 2026-11-03) : un « oui » a été obtenu sur « probablement des terminaux ou shells d'autres sessions » ; la mesure a ensuite montré que 39 conhost sur 44 servaient un `claude.exe` vivant. Rien n'a été arrêté, mais exécuté tel quel l'accord coupait la console de sessions en cours.

Avant de demander un accord sur toute action irréversible, quel que soit N (arrêt de processus, suppression de dossiers, retrait de worktrees) :

- présenter l'identité mesurée de chaque objet (pid, âge, processus clients, session propriétaire, ou l'équivalent du domaine), par commande lancée, jamais déduite ;
- une seule population par compte rendu : ne pas mêler deux natures d'objets dans un même « oui » ;
- « probablement » n'est jamais une base d'accord : une description non mesurée ne se soumet pas ;
- un accord obtenu sur une description non mesurée est caduc et se redemande après mesure.

Au moment d'agir, comparer ce qui est constaté à ce qui a été annoncé : si le nombre ou la nature constatés au moment d'agir diffèrent de ceux annoncés, s'arrêter et redemander (incident : 129 constatés contre environ 89 annoncés). L'accord couvre le nombre ET la nature, pas l'un des deux.

Verrou : `py -m pytest tests/test_agent_orchestrator_consentement.py -q --no-cov`.

## Plafond et sentinelle (15.25)

Les règles de plafond de sous-agents et de sentinelle vivent dans `references/concurrence-sentinelle.md`.

## Débit : atterrir avant de commencer (2026-11-16)

Arbitrage utilisateur du 2026-11-16 : deux règles (#1 et #10) acceptées depuis l'analyse de débit `analyse-debit-2026-11-16`.
Faits mesurés par cette analyse (`py C:/tmp/fusion27/mesure_debit.py`, qui liste `git branch --no-merged main` et l'âge des
branches) : 4 branches d'intégration ont attendu de 17 à 25 jours avant d'être fusionnées, 10 lots restaient non fusionnés et
27 branches anciennes s'étaient empilées (la plus ancienne du 2026-10-04 ; rejouée le 2026-11-16, la commande imprime
`branches_not_merged_into_main=12` et `oldest_unmerged` en tête `('2026-10-04', 'wp-site')`). Le travail fini mais non fusionné ne vaut rien :
il diverge de main, se périme et finit en campagne de fusion de masse.

**Règle #1 — atterrir dans la session.** Un lot dont la branche est verte (suites rejouées, palier de revue fait : § « Revue
graduée (D30) ») est fusionné dans main (`--no-ff`) DANS LA MÊME SESSION. S'il ne peut pas l'être, son bloqueur est écrit dans
`docs/decisions-en-attente.md` AVANT la fin de la session : une entrée par lot avec le lot, le bloqueur et la recommandation.
Après la fusion, le worktree et la branche sont retirés : `scripts/cloture_lot.py` (§ « Étape de clôture ») et
`scripts/cloture_demontage.py` (§ « Étape 5-bis »), avec leurs points d'arrêt R4.

**Règle #10 — finir avant de commencer.** Aucun nouveau lot RÉDACTEUR ne se lance tant que 20 lots rédacteurs sont non fusionnés
(le 21e est refusé). Plafond PAR DÉFAUT 20 depuis le lot s-hooks (décision de l'utilisateur relayée le 2026-12-12 : « 20 tant que la machine le permet » ; avant : 4, décision du 2026-11-26, story 26.4, alignée sur la vague 4 rédacteurs + 2 relecteurs). Pas de repli automatique selon la santé de la machine : la baisse se fait à la main par la variable `GUARD_LOTS_EN_VOL_SEUIL` (entier de 1 à 100, toute autre valeur donne 20 ; p. ex. `GUARD_LOTS_EN_VOL_SEUIL=4` rétablit l'ancien plafond). Une dérogation PERMANENTE préexistante (`--deroger-permanent`, demande du 2026-11-27, `lots_en_vol_derogations.jsonl`) n'a plus d'objet avec ce défaut : à RÉVOQUER par l'utilisateur (`py .claude/hooks/guard_lots_en_vol.py --revoquer "<motif>"`), jamais par l'agent.
Un lot compte tant qu'il n'est pas fusionné dans main (worktree sous C:/tmp, branche hors de main ; un lot
neuf sans commit compte moins de 2 jours ; un worktree relecteur ne compte jamais : nommé `rv-`, `revue-`, `review-` ou `relecture-` sur le dossier ET sur la branche, ET sans aucun commit hors de main — un seul des deux noms, ou un commit, et il compte ; seuls comptent les worktrees qui existent au moment de l'appel : créer le worktree du lot AVANT l'appel Agent, `isolation: worktree` le créant après le garde ; voir l'en-tête de `.claude/hooks/guard_lots_en_vol.py`).
Dérogation : décision de l'utilisateur (R4), motivée, valable 2 h : `py .claude/hooks/guard_lots_en_vol.py --deroger "<motif>"`. Les agents en lecture seule
(exploration, revue, recherche) ne sont jamais comptés. Au hub, la règle est aussi appliquée par le garde `guard_lots_en_vol.py` (garde du hub uniquement, absent du kit : dans une cible de la flotte, la règle n'est tenue que par l'orchestrateur).
Avant d'ouvrir un nouveau lot, au hub (script absent du kit), lancer `py scripts/wip_plafond.py` (lecture seule, 0 token, story 19.17) : il compte tous les worktrees hors principal, fusionnés ou non, sauf les relecteurs (même règle que le garde) — compte plus large que celui de `guard_lots_en_vol`, décision de l'utilisateur du 2026-11-18 ; au-delà du plafond (`SEUIL` du garde, refus à `> SEUIL`), proposer d'abord à l'utilisateur de fermer ou fusionner les lots qu'il nomme (worktrees de branches fusionnées d'abord, puis les plus anciens).

## Politique de modèle : Haiku et ajustement

Haiku n'est plus routé (décision utilisateur du 2026-10-03). Motif mesuré (déplacé de SKILL.md § « Politique de modèle » le 2026-11-18, plafond de taille) :
la voix Quincaillier de la salle `observatoire-agentic`, seule en haiku, y a rendu des chiffres
faux (« 100 % de succès » contre 0,79 reprise/run mesuré). Le fan-out mécanique part en sonnet.

Arbitrage par défaut (décision n°6) : qualité d'abord sur le structurant, économe sur le fan-out ;
le superviseur croisera modèle × tâche × reprises pour ajuster poste par poste.

## Routage modèle × effort

Story 28.45, table de l'analyse F § 5 (`C:/tmp/analyse-correctifs/F/rapport.md`, 2026-11-28), écrite
sur l'arbitrage `hub:analyse-correctifs-2026-11-28`, ajustée par la décision utilisateur du 2026-12-09
(Sonnet pour la revue T1 et le conducteur, agents maison haiku passés en Sonnet low ; elle remplace
celle du 2026-12-08). Statuts, ensemble fermé : **mesuré** (médianes de
F § 4, `py -I C:/tmp/analyse-correctifs/F/cout.py`, n cité), **documenté** (doc officielle lue par F § 3),
**hypothèse** (à éprouver : essais 28.46 et 28.47, non lancés, R4). Une ligne « hypothèse » le reste
tant que l'essai qui la tranche n'est pas arbitré. Le modèle d'un agent épinglé ne change pas ici.

| Type d'action | Modèle et effort | Statut | Source |
| --- | --- | --- | --- |
| Lecture, recherche, plan simple | Sonnet low | documenté + mesuré | F § 3 (low « such as subagents ») ; F § 4 : plan Sonnet low 0,16 $, 12,4 min (n = 11) |
| Opérations mécaniques (fusion, porte, archive) | Sonnet low, ou un script à 0 jeton | documenté | F § 3 et § 5 (Sonnet n = 1 : coût non mesuré) |
| Analyse, diagnostic | Sonnet medium, brief amélioré | mesuré | F § 4 : 20 diagnostics sur 27 sur Opus ; règle du hub du 2026-10-04 (pas d'Opus en diagnostic) |
| Revue T1 (1 voix) | `bmad-revue` (pin Sonnet medium), JAMAIS `general-purpose` | mesuré + hypothèse | F § 4 (coût, 2,27 → 0,91 $) ; qualité : essai A, story 28.46 ; routage : `py scripts/mesure_voix_revue.py` (2026-12-16) |
| Exécution, implémentation standard | Sonnet low | documenté | décision utilisateur 2026-12-09 ; F § 3 (low « such as subagents ») |
| Revue T2 (3 voix) | `bmad-revue` + `model: opus` passé à l'appel (surcharge le pin sonnet) : deux voix Opus medium, une voix adverse Opus high | documenté + hypothèse | F § 3 (high quand « verification matters ») ; qualité : essai A, story 28.46 ; `modele_resolu` claude-opus-5-5 vérifié sur 7 lancements T2 |
| Conducteur de story | Sonnet xhigh, `effort: xhigh` dans `conducteur-story.md` (`model: sonnet`) | documenté + mesuré | F § 3 (xhigh « over 30 minutes ») ; F § 4 : médiane 45 min, n = 12, mesuré sur Opus, non causal ; xhigh sur Sonnet : non vérifié |

**Effort épinglé.** Frontmatter `effort:` : `conducteur-story` xhigh, `bmad-revue` medium,
`agent-supervisor` medium, `hygiene-machine` low, `scribe` low, `veille-agentic` low (F § 5, « Mise en œuvre minimale » ; les trois derniers : décision du 2026-12-09, ex-haiku) ; `tests/test_routage_modele_effort.py`
vérifie présence, valeur et lisibilité YAML des frontmatters.

**Routage des voix de revue (décision utilisateur « garder le meilleur et améliorer le routage », 2026-12-16).**
`bmad-revue` est le véhicule unique des voix T1 et T2 ; le type d'agent est obligatoire dans l'appel (sans type, l'appel
retombe sur `general-purpose`, 264 lancements « (defaut) ») et `rejouer_suites.instancier_brief` refuse un brief
`review-voice` sans `subagent_type: bmad-revue`. Mesure rejouable (`py scripts/mesure_voix_revue.py`, lancements depuis
le 2026-11-01, bmad-revue contre general-purpose) : durée médiane 9,1 contre 16,7 min ; tokens médians 609 k contre
1 271 k ; dépassement de 45 min 3,8 % contre 12,1 % ; en T2, 1,3 % contre 25,8 %. Ne PAS ajouter Write/Edit aux
`tools` de `bmad-revue` (Bash/PowerShell suffisent pour écrire le rapport ; l'interdit « ne corrige rien » reste protégé).

**Voix general-purpose.** Hors revue : écriture et correction (fix-pass) et tâches sans porteur dédié (diagnostic,
lecture). Passer `model` et `effort` dans l'appel Agent de chaque voix general-purpose, aux valeurs de la ligne ci-dessus : sans `model`, la voix hérite du
modèle de la session (428 sous-agents sur 545 sur Opus, F § 4) ; sans `effort`, l'effort hérite du réglage de la
session (doc sub-agents, F § 3 ; le paramètre de l'appel l'emporte sur le frontmatter). Hors périmètre :
`CLAUDE_CODE_SUBAGENT_MODEL` et `CLAUDE_CODE_SUBAGENT_EFFORT` touchent `settings.json` (arbitrage T2
séparé ; essai AC28.22.3).

## Annexe 24.28 : passages déplacés de SKILL.md

- Playbook `cadrage-produit` : créé 2026-09-21, routé dans SKILL.md le 2026-09-24 (un playbook absent de la table n'existe pas pour l'orchestrateur).
- Clause HYGIENE : constat 2026-10-28 (résidus d'agents, `C:\zz_out`).
- Clause PROVENANCE : référence `openhub_agents.py:158-178` (jeton aléatoire).
- Table des budgets : règle mesurée le 2026-10-04.
- Section « 1 bis » : mesure détaillée au même § « 1 bis ».
- Verifier_partition : s'applique avant les rédacteurs d'atelier-dev.
- Journal : correction ou bug traité = arbitrage du 2026-09-07 ; lot orchestré GMAH journalisé depuis le 2026-10-30.
- Comité par défaut pour COMPRENDRE : règle du 2026-10-04.
