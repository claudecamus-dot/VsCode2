# Fiche 06 - les 24 détecteurs (`scripts/detection_generique.py`)

## But
Dire, pour chacun des 24 critères (13 « pratiques de développement » A, 11 « pratiques agentic » B), ce qui est trouvé dans le dépôt : un état, des signaux textuels, parfois un ratio ou un niveau. Aucune note n'est calculée ici : la note est l'affaire des fiches 02, 03 et 05.

## Entrées
- Un dépôt : l'arbre des fichiers suivis (profondeur maximale `6`, au plus `20000` fichiers, fichiers texte lus jusqu'à 512 Ko) et, pour certains critères, l'historique git (500 derniers commits).
- Dossiers ignorés : `.git`, `.claude`, `node_modules`, `.venv`, `venv`, `env`, `__pycache__`, `site-packages`, `dist`, `build`, `.tox`, `.mypy_cache`, `.pytest_cache`, `template`, `templates`, `_templates`, `skeleton`, `boilerplate`, `vendor`, et les kits de méthode dont le dossier commence par `_bmad` (sauf `_bmad-output`).

## Sorties
Pour chaque critère, un enregistrement `{etat, signaux, preuve}` plus des clés facultatives (`ratio`, `n`, `niveau`, `lien_ac_test`).
- `etat` vaut `mesure`, `non mesure` ou `non applicable`.
- `mesure` + signaux non vides : pratique présente. `mesure` + signaux vides : pratique absente. `non mesure` : le détecteur ne peut pas conclure, jamais une valeur devinée. `non applicable` : le critère ne concerne pas le projet.

## Règles
- Chaque critère est évalué indépendamment ; une erreur interne se dégrade en `non mesure` (jamais en « absent »).
- Un chemin qui n'est pas un dossier : les 24 critères sont `non mesure` avec le signal « chemin introuvable ».
- Seuils estimés (aucun publié) : `SEUIL_PRESENT` 0,5 ; `SEUIL_ABSENT` 0,2 ; `SEUIL_DOC_ABSENT` 0,1 ; `SEUIL_US` 0,5 ; `SEUIL_RYTHME` 3 commits en 90 jours.
- Un LLM qui remplace ce script lit les fichiers (listage de dossier, lecture, recherche de texte), applique pour chaque critère la définition et les signaux exacts quotés ci-dessous, et écrit un enregistrement par critère. Sans historique git lisible, tout critère qui en dépend est `non mesure`.

## Cas limites
- Sans `.git` : les critères fondés sur l'historique (traçabilité, co-évolution des tests, décisions révisées, revue avant intégration selon le cas) sortent `non mesure`, jamais « absent ».
- Un fichier vide qui porte le bon nom compte comme un signal : la détection note une déclaration, pas un fonctionnement.
- Un kit de méthode installé sous un autre nom que `_bmad` est lu comme les fichiers du projet.

## Exemples
Commande : `py -c "import sys; sys.path.insert(0,'scripts'); import detection_generique as dg; print(dg.detecter('<dossier jouet>')['linter_configure'])"` (dossier jouet créé avec les fichiers cités). `detecte(critère, fichiers)` rend `(état, signaux non vides ?)`.

```exemples
EXEMPLE detecte("linter_configure", {"ruff.toml": "line-length = 100\n"}) => ('mesure', True)
EXEMPLE detecte("linter_configure", {"README.md": "x"}) => ('mesure', False)
EXEMPLE detecte("code_documente", {"a.py": "def f():\n    '''Documente la fonction f.'''\n    return 1\n"}) => ('mesure', True)
EXEMPLE detecte("code_documente", {"a.py": "def f():\n    return 1\n"}) => ('mesure', False)
EXEMPLE detecte("code_documente", {"a.py": "def _f():\n    return 1\n"}) => ('non mesure', True)
EXEMPLE detecte("tracabilite_demande_livrable", {"README.md": "x"}) => ('non mesure', True)
EXEMPLE detecte("decisions_conception_tracees", {"docs/adr/0001.md": "# ADR\nDate: 2026-01-01\n"}) => ('non mesure', True)
```

Lecture : sans `.git`, les deux derniers critères sont `non mesure` (le signal explique pourquoi) ; une fonction publique sans docstring rend le critère « absent » ; sans aucune fonction publique, `non mesure`.

## Spécification critère par critère
Les textes ci-dessous sont les docstrings des détecteurs, recopiées à l'identique (un test refuse toute dérive). Ils font foi : « Signaux exacts » est la liste des choses à chercher, « Permet / Ne permet pas de conclure » borne la conclusion.

### Référentiel A

#### A1 - `epics_us_bien_formees` (mode de note : binaire)

    Backlog présent et user stories bien formées.

    Définition : le projet tient, dans ses propres fichiers (jamais dans des gabarits
    d'outillage), un backlog d'épiques et de user stories dont la forme est exploitable :
    rôle énoncé, critères d'acceptation attachés, dépendance déclarée. Le cadrage produit
    (persona, problème, valeur) est relevé comme signal complémentaire.
    Signaux exacts : fichier nommé epic/story/backlog/roadmap/prd avec au moins 2
    éléments (titre « Epic/Story/US n » ou case à cocher) ; fichier prd/brief/vision/
    persona portant au moins 2 marqueurs de cadrage ; pour chaque story, trois contrôles
    de forme (« En tant que… »/« As a… », critères d'acceptation, dépendance), chacun
    retenu s'il couvre au moins la moitié des stories. Présent si rôle ET critères sont
    retenus ; la dépendance est un signal, pas une condition.
    Pourquoi : un besoin écrit et découpé rend le travail discutable et priorisable
    (Scrum Guide 2020, « Product Backlog ») ; la grille INVEST (B. Wake, 2003) décrit
    une story exploitable.
    Permet de conclure : un backlog existe et ses stories ont une forme exploitable.
    Ne permet pas de conclure : les qualités I/N/V/E d'INVEST (indépendance,
    négociabilité, valeur, estimabilité), qui demandent une lecture humaine ; ni que le
    backlog est à jour ou bien priorisé. Les gabarits d'un kit de méthode ne sont
    écartés que si le kit est installé sous un nom de dossier connu (aujourd'hui
    _bmad) ; sous un autre nom, ils seraient lus comme le backlog du projet.
    Backlog sans story analysable : non mesuré.

#### A2 - `criteres_acceptance` (mode de note : binaire)

    Critères d'acceptation.

    Définition : part des user stories qui portent des critères d'acceptation, et
    lien de ces critères vers les tests.
    Signaux exacts : section « Acceptance Criteria » / « Critères d'acceptation », ou
    formulation Given/When/Then (y compris des « **Given** » seuls, sans When/Then).
    Présent si au moins la moitié des stories en portent. Signal complémentaire :
    fichiers de test qui citent une story ou un critère (« Story 1.2 », « US-3 », « AC2 »).
    Pourquoi : un critère écrit avant le développement dit quand la story est finie
    (D. North, « Introducing BDD », 2006).
    Permet de conclure : l'habitude d'écrire les attendus, et s'ils sont reliés aux tests.
    Ne permet pas de conclure : que ces critères sont effectivement vérifiés ou tenus.
    Sans story trouvée : non mesuré.

#### A3 - `decisions_conception_tracees` (mode de note : binaire)

    Décisions de conception tracées.

    Définition : les décisions d'architecture sont écrites, datées et versionnées avec
    le code (registre de décisions dit « ADR », ou document d'architecture).
    Signaux exacts : fichiers .md dans un dossier adr/, adrs/, decisions/, doc(s)/
    architecture/, ou nommés architecture*.md / *decision*.md, suivis par git ; une date
    (AAAA-MM-JJ ou « Date: ») dans le fichier ; date de dernière révision (git log).
    Pourquoi : une décision non écrite se re-débat et se perd avec les personnes
    (M. Nygard, « Documenting Architecture Decisions », 2011 ; adr.github.io).
    Permet de conclure : des décisions sont tracées et quand elles ont été révisées.
    Ne permet pas de conclure : que les décisions sont bonnes, ni qu'elles sont
    appliquées dans le code. Sans historique git : non mesuré.

#### A4 - `tracabilite_demande_livrable` (mode de note : binaire)

    Traçabilité de la demande au livrable.

    Définition : les commits citent la demande qu'ils servent (user story, ticket,
    issue), ce qui permet de remonter d'une ligne de code au besoin.
    Signaux exacts : dans les 500 derniers messages de commit (lignes de signature
    exclues), une référence « #123 », « US-4 », « story 1.2 », « issue 7 », « ticket 9 »
    ou « PROJ-42 » (hors UTF-8, SHA-256…), ou une ligne de pied « Refs: <id> » non
    vide (« Refs: VScode5:<slug> », « Refs: run 2026-09-29T10:12 ») ; présent si
    au moins la moitié des commits en portent, absent sous 20 % (seuils estimés, non publiés).
    Pourquoi : lier le changement à sa demande rend l'impact et l'origine vérifiables
    (Conventional Commits, pied « Refs » ; GitHub/GitLab, « closing keywords »).
    Permet de conclure : l'habitude de relier le code à une demande tracée.
    Ne permet pas de conclure : que la demande citée existe ou est satisfaite.
    Entre les seuils, sans historique git ou avec moins de 10 commits : non mesuré.

#### A5 - `code_documente` (mode de note : binaire)

    Code documenté.

    Définition : part des fonctions publiques Python dotées d'une docstring non triviale
    (au moins 10 caractères).
    Signaux exacts : analyse syntaxique (module ast) des fichiers .py hors tests ;
    fonction publique = nom sans « _ » initial, au niveau module ou dans une classe
    publique. Absent sous 0,1 (seuil estimé), présent au-delà ; ratio affiché à titre
    informatif.
    Pourquoi : la docstring est la documentation que l'outillage retrouve (PEP 257).
    Permet de conclure : une habitude de documenter l'interface du code.
    Ne permet pas de conclure : la justesse des docstrings, ni la documentation hors
    Python. Sans fonction publique Python analysable : non mesuré.

#### A6 - `linter_configure` (mode de note : binaire)

    Analyseur statique configuré.

    Définition : un outil de style et de défauts courants (linter) est configuré.
    Signaux exacts : fichiers .eslintrc*, eslint.config.*, .flake8, ruff.toml, .pylintrc,
    .prettierrc*, biome.json, .golangci.yml/.yaml/.toml/.json, checkstyle.xml,
    .rubocop.yml, clippy.toml, rustfmt.toml, .credo.exs, phpcs.xml, phpstan.neon,
    .php-cs-fixer.php, ou sections [tool.ruff]/[tool.pylint]/[flake8] ou script
    « lint » dans la configuration ; dans la chaîne d'intégration ou un Makefile :
    cargo clippy, cargo fmt, golangci-lint, mix credo.
    Pourquoi : il attrape mécaniquement une classe de défauts avant la revue
    (Google, « Software Engineering at Google », chap. 20).
    Permet de conclure : l'outil est configuré.
    Ne permet pas de conclure : qu'il est lancé, ni que le code le respecte.
    « Absent » n'est conclu que si l'écosystème dominant est Python,
    JavaScript/TypeScript ou Ruby ; ailleurs (Go, Rust, Elixir, Java…), aucun signal
    donne « non mesuré ».

#### A7 - `revue_avant_integration` (mode de note : binaire)

    Revue avant intégration par une autre personne.

    Définition : avant d'entrer dans la branche principale, un changement est approuvé
    par un compte DIFFÉRENT de son auteur, et la trace en reste dans le dépôt.
    Signaux exacts : fichier CODEOWNERS désignant au moins un relecteur qui n'est PAS
    parmi les auteurs des 500 derniers commits, un CODEOWNERS qui ne nomme que les
    auteurs ne comptant pas, et une équipe @org/equipe seule (membres illisibles hors
    forge) laissant le critère non mesuré faute d'autre signal ; dans ces
    commits, mention « Reviewed-by: » d'une adresse différente de celle de l'auteur ;
    commit de fusion dont l'auteur diffère de l'auteur de la branche fusionnée.
    Les identités sont résolues par le `.mailmap` du dépôt s'il existe (formes %aE/%aN
    de git, `git check-mailmap`) : deux adresses d'une même personne y sont une seule
    identité. Limite : sans .mailmap, deux adresses d'une même personne comptent pour
    deux personnes.
    Une co-signature par un outil d'IA (Co-Authored-By) ne compte jamais ici : elle dit
    qui écrit, pas qui approuve.
    Pourquoi : la revue par un pair diffuse la connaissance et attrape des défauts
    (Google Engineering Practices, « Code Review »).
    Permet de conclure : une approbation par un tiers est tracée dans git.
    Ne permet pas de conclure : la qualité des revues, ni une revue faite hors git
    (outil de forge non répliqué dans l'historique).

#### A8 - `securite_base` (mode de note : binaire)

    Hygiène de sécurité de base.

    Définition : les fichiers de secrets locaux sont exclus du suivi git et aucun
    secret reconnaissable n'est versionné.
    Signaux exacts : .gitignore couvrant .env ; aucun motif de clé (AWS AKIA…, clé
    privée PEM, jeton GitHub ghp_, Slack xox*, sk-…) dans les fichiers suivis.
    Pourquoi : un secret committé reste dans l'historique (OWASP Top 10, A07 ;
    GitHub, « secret scanning »).
    Permet de conclure : l'hygiène minimale est en place.
    Ne permet pas de conclure : l'absence de toute faille, ni de secrets à un format
    non reconnu. Sans historique git : non mesuré.

#### A9 - `tests_automatises` (mode de note : binaire)

    Tests automatisés.

    Définition : le dépôt contient des fichiers de tests exécutables par une machine.
    Signaux exacts : fichiers nommés test_*, *_test.*, *.spec.*, *.test.*, *Test.java
    (et *Tests.java, .kt, .cs, .php, .swift), *_spec.rb ; en Rust, fichiers .rs sous
    tests/ ou attribut #[test] dans un fichier .rs ; en complément, script « test »
    réel dans package.json (le gabarit npm « no test specified » ne compte pas).
    Pourquoi : un test automatisé rejoue une vérification à coût nul à chaque
    changement (Google, « Software Engineering at Google », chap. 11).
    Permet de conclure : des tests existent dans le code du projet.
    Ne permet pas de conclure : qu'ils passent, ni qu'ils testent l'essentiel. Un
    script de test npm déclaré sans fichier de test reconnu : non mesuré (les tests
    peuvent être nommés autrement), jamais « absent ». « Absent » n'est conclu que si
    l'écosystème dominant du dépôt est Python, JavaScript/TypeScript, Java/Kotlin,
    .NET, Ruby, PHP, Go, Rust ou Elixir (conventions de nommage connues) ; pour un
    autre écosystème, aucun test reconnu donne « non mesuré ».

#### A10 - `co_evolution_tests` (mode de note : binaire)

    Tests et code évoluent ensemble.

    Définition : part des commits des 90 derniers jours qui modifient du code
    source ET touchent aussi des tests.
    Signaux exacts : git log --since=90.days --name-only ; dénominateur = commits
    touchant du code source hors tests ; présent si ratio >= 0,5, absent si < 0,2
    (seuils estimés, non publiés).
    Pourquoi : des tests écrits avec le code suivent son évolution au lieu de
    dériver (K. Beck, « Test-Driven Development by Example » ; DORA, test automation).
    Permet de conclure : l'habitude de livrer code et tests dans le même geste.
    Ne permet pas de conclure : que les tests sont écrits AVANT le code (TDD),
    ni leur qualité. Entre les seuils, sans historique git, clone partiel ou
    moins de 10 commits de code : non mesuré.

#### A11 - `couverture_configuree` (mode de note : binaire)

    Mesure de couverture configurée.

    Définition : l'outillage qui mesure quelle part du code les tests exécutent est branché.
    Signaux exacts : .coveragerc/.nycrc/.c8rc/tarpaulin.toml, ou pytest-cov, --cov,
    [tool.coverage], c8, nyc, --coverage, collectCoverage, jacoco, coverlet, simplecov
    dans un fichier de configuration ou de dépendances (dont *.csproj) ; excoveralls
    dans mix.exs ; dans la chaîne d'intégration ou un Makefile : go test -cover /
    -coverprofile, cargo tarpaulin, cargo llvm-cov, grcov.
    Pourquoi : sans mesure, les zones jamais testées restent invisibles
    (documentation coverage.py, Istanbul, JaCoCo).
    Permet de conclure : l'équipe peut mesurer sa couverture.
    Ne permet pas de conclure : le taux obtenu, ni qu'il est suivi. « Absent » n'est
    conclu que si l'écosystème dominant est Python, JavaScript/TypeScript, Java/Kotlin
    ou Ruby ; ailleurs (Go, Rust, Elixir, .NET…), aucun signal donne « non mesuré ».

#### A12 - `test_artefact_reel` (mode de note : binaire)

    Résultat final exercé par le canal de l'utilisateur.

    Définition : au moins un test exerce le résultat final par le même canal que
    l'utilisateur — page servie et pilotée, appel HTTP, document produit puis rouvert,
    commande lancée comme en production — quel que soit l'outil de test.
    Signaux exacts : dossier e2e/ ou, dans un fichier de test, pilotage de navigateur
    (playwright, selenium, cypress, puppeteer, webdriver), client HTTP (TestClient,
    requests, httpx, supertest), réouverture d'un document (pptx, pdf, xlsx, docx) ou
    lancement d'une commande (subprocess.run) ; en Go, httptest. ou exec.Command( ;
    en Rust, assert_cmd, std::process::Command ou reqwest::.
    Pourquoi : un test unitaire vert ne garantit pas que l'assemblage fonctionne
    (M. Fowler, « TestPyramid » ; « Broad Stack Test »).
    Permet de conclure : un chemin de test de bout en bout existe.
    Ne permet pas de conclure : qu'il est exécuté régulièrement, qu'il passe, ni
    qu'un humain a regardé le rendu — la vérification visuelle humaine n'est pas couverte.
    « Absent » n'est conclu que si l'écosystème dominant est Python ou
    JavaScript/TypeScript ; ailleurs, aucun signal donne « non mesuré ».

#### A13 - `integration_continue` (mode de note : binaire)

    Intégration et livraison continues.

    Définition : une chaîne automatique rejoue les vérifications à chaque envoi, et
    les livraisons sont repérées (versions étiquetées, notes de version).
    Signaux exacts : .github/workflows/*.yml, .gitlab-ci.yml, azure-pipelines.yml,
    Jenkinsfile, .circleci/config.yml, bitbucket-pipelines.yml ; étiquettes git
    (git tag) ; dossier releases/ ; fichier CHANGELOG*, CHANGES*, HISTORY*, RELEASE_NOTES*.
    Pourquoi : intégration et livraison continues sont des capacités prédictives de la
    performance de livraison (DORA, « Continuous integration », « Continuous delivery »).
    Permet de conclure : une chaîne d'intégration est déclarée, des livraisons sont tracées.
    Ne permet pas de conclure : que la chaîne tourne, qu'elle est verte, ni la
    fréquence réelle de livraison.

### Référentiel B

#### B1 - `cadre_agentic_versionne` (mode de note : binaire)

    Cadre agentic versionné.

    Définition : les instructions données aux agents d'IA (règles du projet, définitions
    d'agents, autorisations, contexte et mémoire transmis) sont des fichiers suivis par
    git, relus et modifiés comme du code.
    Signaux exacts : fichiers suivis parmi CLAUDE.md, AGENTS.md, GEMINI.md, .cursorrules,
    .windsurfrules, .github/copilot-instructions.md, .claude/agents|rules|commands/*.md,
    .claude/settings.json, .claude/skills/*/SKILL.md, .cursor/rules/* ; contexte ou
    mémoire : MEMORY.md, .claude/memory|context/*.md, docs/context*|memory*.md.
    Pourquoi : un cadre versionné est partagé par l'équipe et son évolution est
    traçable (Anthropic, « Claude Code best practices » ; agents.md).
    Permet de conclure : le cadre existe et vit dans le dépôt.
    Ne permet pas de conclure : qu'il est pertinent, lu ou respecté par les agents.
    Sans historique git : non mesuré.

#### B2 - `gestion_prompts` (mode de note : binaire)

    Gestion des prompts comme des artefacts.

    Définition : les prompts utilisés sont des fichiers versionnés, révisés, et si
    possible évalués par un jeu d'essai.
    Signaux exacts : fichiers suivis dans un dossier prompts/ ou nommés *.prompt,
    *.prompt.md, *.prompty (un README ou index de documentation du dossier n'est pas
    un prompt) ; nombre de commits les ayant modifiés ; jeu d'évaluation en forme de
    suite (dossier evals/, fichier eval_*.py, *_eval.py, *.eval.yaml, configuration
    promptfoo) — jamais un moteur « evaluation_*.py ». Sans jeu d'évaluation, ce
    sous-signal est « non mesuré », jamais noté.
    Pourquoi : un prompt non versionné ne se compare pas d'une version à l'autre
    (OpenAI, « Evals » ; Anthropic, « Create strong empirical evaluations »).
    Permet de conclure : des prompts sont gérés comme du code — sur DÉCLARATION :
    le score repose sur des fichiers présents, pas sur une preuve d'usage.
    Ne permet pas de conclure : la qualité des prompts ni leurs résultats.
    Sans historique git : non mesuré.

#### B3 - `politique_modele_effort` (mode de note : binaire)

    Politique de modèle et d'effort déclarée.

    Définition : le projet choisit le modèle (ou le niveau d'effort) selon la tâche,
    et suit ce que cela coûte.
    Signaux exacts : champ model:/effort: dans l'en-tête des définitions d'agents
    (.claude/agents/*.md, .github/agents/*.md, agents/*.md) et des SKILL.md, ou dans
    .claude/settings.json ; présent si au moins 2 valeurs différentes (politique
    différenciée) ; suivi de coût en signal complémentaire (fichier usage/cost/budget/
    tokens en .jsonl/.json/.csv).
    Pourquoi : un petit modèle suffit à beaucoup de tâches, pour un coût moindre
    (Anthropic, « Choosing a model »).
    Permet de conclure : une politique est DÉCLARÉE — le score repose sur des
    déclarations, pas sur une preuve d'application.
    Ne permet pas de conclure : que le choix est pertinent tâche par tâche.

#### B4 - `garde_fous_agentic` (mode de note : binaire)

    Garde-fous et réversibilité du travail des agents.

    Définition : des règles empêchent un agent de faire des actions destructrices, et le
    travail produit reste réversible ; la part écrite par une IA est identifiable.
    Signaux exacts : .claude/settings.json déclarant des interdictions (deny) ou des
    crochets (hooks) ; script de crochet (.claude/hooks, .githooks, .husky) bloquant une
    commande git destructrice (reset --hard, push --force, clean -f, branch -D) ;
    .pre-commit-config.yaml ; règles de protection de branche (.github/rulesets/*,
    .github/settings.yml avec « protection ») ; commits d'annulation (« Revert ») dans
    l'historique ; commits co-signés par une IA (Co-Authored-By).
    Pourquoi : un agent autonome doit être borné et ses erreurs rattrapables
    (OWASP Top 10 for Agentic Applications, « excessive agency » ; Anthropic, « Claude
    Code security »).
    Permet de conclure : des barrières déclarées et des traces de réversibilité.
    Ne permet pas de conclure : que les barrières tiennent ; l'absence de poussée forcée
    n'est pas observable depuis le dépôt (réécriture d'historique invisible localement).
    Ni garde-fou déclaré ni historique git : non mesuré.

#### B5 - `niveau_orchestration` (mode de note : echelle)

    Niveau d'orchestration agentic (échelle à 5 niveaux).

    Définition : jusqu'où le projet organise le travail de ses agents — 1 cadre
    d'instructions, 2 agents spécialisés définis, 3 orchestrateur déclaré, 4 procédures
    (playbooks) décrites, 5 journal d'exécution tenu. Le niveau est le dernier échelon
    atteint sans trou.
    Signaux exacts : 1 fichier de cadre (CLAUDE.md, AGENTS.md…) ; 2 définitions
    .claude/agents/*.md, .github/agents/*.md, agents/*.md ; 3 fichier ou skill dont le
    nom contient « orchestr » ; 4 dossier playbooks/ ou fichier *playbook* ou
    .claude/workflows/ ; 5 journal JSONL d'exécutions portant un statut.
    Pourquoi : la structuration du travail agentic conditionne sa reproductibilité
    (Anthropic, « Building effective agents », 2024).
    Permet de conclure : ce que le projet DÉCLARE. Avertissement : les niveaux 4 et 5
    lisent des déclarations, pas un comportement observé.
    Ne permet pas de conclure : que l'orchestration fonctionne ni qu'elle est utilisée.

#### B6 - `solution_agentic_maitrisee` (mode de note : binaire)

    Solution agentic maîtrisée (critère conditionnel).

    Définition : quand le PRODUIT embarque lui-même un modèle de langage ou des agents,
    les appels sont protégés : délai d'attente, plafond de sortie, sortie validée,
    entrées filtrées.
    Signaux exacts : d'abord une dépendance LLM déclarée (anthropic, openai, langchain,
    llama-index, mistralai, google-genai, ollama, litellm, crewai, autogen…) dans un
    fichier de dépendances ; sinon « non applicable ». Ensuite, dans le code hors tests :
    timeout=, max_tokens, validation (pydantic, jsonschema, response_format, zod),
    filtrage (moderation, guardrail, sanitize, prompt injection) ; présent si au moins
    2 des 4 protections apparaissent.
    Pourquoi : un appel de modèle non borné est une source de coûts, de pannes et
    d'injections (OWASP Top 10 for LLM Applications, LLM01, LLM05, LLM10).
    Permet de conclure : des protections sont présentes dans le code.
    Ne permet pas de conclure : qu'elles couvrent chaque appel ni qu'elles suffisent —
    ce critère relève d'un audit de code ; la détection automatique n'est qu'un repérage.

#### B7 - `blocages_traces` (mode de note : ratio_inv)

    Blocages des agents tracés.

    Définition : les exécutions d'agents sont journalisées avec leur issue, échecs
    compris, ce qui rend les blocages visibles.
    Signaux exacts : fichier JSONL nommé runs/journal/executions/history/log dont les
    lignes portent un champ de statut (resultat, result, status, statut, etat,
    outcome) ; part des exécutions en échec (echec, ko, failed, error, bloqué…),
    affichée à titre informatif.
    Pourquoi : on ne corrige que les blocages qu'on voit (Google SRE Book, chap. 15,
    « Postmortem Culture »).
    Permet de conclure : les blocages sont tracés, et leur fréquence.
    Ne permet pas de conclure : leurs causes. Sans journal d'exécution : non mesuré.

#### B8 - `conformite_resultats` (mode de note : binaire)

    Conformité des résultats à la demande.

    Définition : part des demandes livrées du premier coup, sans reprise ; se distingue
    des blocages tracés : ici l'écart entre la demande et le résultat.
    Signaux exacts : dans le journal d'exécution, le nombre de reprises (reprises,
    retries, iterations, attempts) des exécutions closes ; les exécutions encore en
    attente de validation sont exclues — un aller-retour de validation n'est pas une
    reprise. Présent si au moins la moitié sont livrées du premier coup.
    Pourquoi : les reprises mesurent le travail refait (DORA, « change failure rate »,
    par analogie).
    Permet de conclure : ce que le journal DÉCLARE — le score repose sur des
    déclarations, pas sur une preuve.
    Ne permet pas de conclure : la satisfaction réelle du demandeur.
    Sans journal ou sans champ de reprises : non mesuré.

#### B9 - `validation_humaine_tracee` (mode de note : binaire)

    Validation humaine tracée après livraison.

    Définition : la recette d'un livrable est prononcée par une autre personne que son
    auteur, et la trace en est conservée.
    Signaux exacts : dans les 500 derniers commits, mention « Approved-by: »,
    « Accepted-by: », « Validated-by: » ou « Tested-by: » d'une adresse différente de
    l'auteur ; dans le journal d'exécution, une exécution passée d'un état « en attente
    de validation » à un état clos (champ « avant » conservé).
    Pourquoi : l'acceptation par le demandeur ferme la boucle de livraison (Scrum Guide
    2020, « Definition of Done » ; ISO/IEC 25010, adéquation fonctionnelle).
    Permet de conclure : des recettes par un tiers sont tracées.
    Ne permet pas de conclure : ce qui a été vérifié lors de la recette. Une forge qui
    garde les approbations hors de git ne laisse rien ici : sans trace, non mesuré.

#### B10 - `amelioration_continue` (mode de note : binaire)

    Amélioration continue du cadre agentic.

    Définition : le cadre donné aux agents est révisé à un rythme régulier, signe que
    les leçons des erreurs y sont reversées (ce critère mesure le rythme, pas la présence
    du cadre).
    Signaux exacts : nombre de commits des 90 derniers jours touchant un fichier de cadre
    ou de mémoire ; présent à partir de 3 (seuil estimé), absent à 0 ; traces de
    rétrospective (fichier dont le nom contient retro) en signal complémentaire.
    Pourquoi : un cadre figé dérive de la pratique réelle (Anthropic, « Claude Code best
    practices » : faire évoluer CLAUDE.md ; Scrum Guide 2020, « Sprint Retrospective »).
    Permet de conclure : le cadre vit.
    Ne permet pas de conclure : que les révisions l'améliorent.
    Sans git, sans cadre ou avec 1 à 2 révisions : non mesuré.

#### B11 - `structure_mandats_agents` (mode de note : part)

    Structure des mandats d'agents (critère conditionnel, gradué).

    Définition : chaque définition d'agent suit le gabarit de référence à 9 blocs
    (docs/reflexions/gabarit-agent.md) ; les 6 blocs lisibles sans jugement sont
    présents : objectif et fin, outils décrits, ton et format, interdits, exemple de
    départ, rappel final.
    Signaux exacts : fichiers .claude/agents/*.md, .github/agents/*.md ou agents/*.md
    (hors README) ; sinon « non applicable ». Par mandat : titre de section « Condition
    d'arrêt », « budget » ou « stop » et pas de maxTurns dans l'en-tête ; chaque outil
    de la ligne tools: de l'en-tête cité dans le corps, plus une ligne « Écriture : »
    si Edit ou Write est accordé ; ligne ou titre commençant par « Ton » ; titre de
    section « Ce que tu ne fais jamais », « Interdits » ou « Never » ; titre « Exemple »
    ou « Première action » ; titre de contrat de sortie ET mention de provenance dans le
    dernier tiers du texte. La part moyenne de blocs présents fait la note.
    Pourquoi : un mandat structuré borne la tâche et place le vital en tête et en fin
    (Anthropic, « Prompting best practices » ; Anthropic, « Writing tools for agents » ;
    Liu et al., « Lost in the Middle », TACL 2024 ; Zheng et al., EMNLP Findings 2024).
    Permet de conclure : le texte des mandats porte les blocs de la structure de
    référence.
    Ne permet pas de conclure : que l'agent se comporte mieux — c'est une mesure de
    présence du texte, pas du comportement ; la qualité du rôle, les motifs et
    l'absence de plan pas à pas exigent une lecture et ne sont pas notés.
