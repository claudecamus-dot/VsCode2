# Référentiel de critères — pratiques de la flotte

Établi le 2026-07-23 sur investigation des référentiels faisant autorité (sources en fin
de section). C'est la **cible d'amélioration** du dispositif : chaque domaine liste ses
critères de référence, ce que la flotte **mesure déjà** (scan déterministe ou audit), et
les **écarts à outiller** — qui alimenteront les prochains findings du superviseur.

Légende : ✅ mesuré par le scan déterministe · 🔍 couvert par l'audit qualitatif ·
⬜ non mesuré aujourd'hui (cible d'amélioration).

**Ce document et la table `CRAFT_PRATIQUES` de `scripts/scan_projets.py` mesurent deux
choses différentes, et c'est ce qui les a fait diverger** (finding
`referentiel:deux-sources-qui-se-contredisent`, revue du 2026-08-31) : ici on répond
« ce critère est-il OUTILLÉ ? » (✅/🔍/⬜) ; là-bas on répond « quel est l'ÉTAT de la
flotte sur ce critère ? » (ok/moyen/absent). Deux axes orthogonaux qui se contredisent
dès que l'un est mis à jour sans l'autre. Règle : **un ✅ posé ici nomme la fonction qui
le mesure** — sans nom de fonction, il n'est pas gagné.

---

## 1. Pratiques de développement — référentiel : DORA capabilities

Les capacités techniques du programme DORA (Google Cloud), corrélées empiriquement à la
performance de livraison (déploiement fréquent, lead time court, faible taux d'échec).

| Critère | Mesure flotte |
| --- | --- |
| Gestion de version pour tout (code, config, scripts) | ✅ (repo git + cadence du dernier commit + **dette non commitée par `git status --porcelain` sur les 6 dépôts**, outillée le 2026-07-30 : la ligne annonçait cette mesure depuis le 2026-07-23 sans qu'elle existe ailleurs que sur le hub) |
| Linter/analyse statique configuré et exécuté | ✅ (dimension pratiques+rules : ruff/ESLint) |
| Intégration continue (build+tests à chaque push) | ✅ (workflow `.github/workflows/` présent — **mesuré le 2026-07-30 : 5/6**, seul VSCode3 n'en a pas. La mention « seule VSCode1 l'a » datait du 2026-07-23 et était fausse depuis : VSCode, VSCode2, VSCode4 et le hub en ont acquis une entre-temps) |
| Automatisation du déploiement | ⬜ (aucun projet n'a de déploiement outillé — pertinence à évaluer, projets locaux) |
| Trunk-based development (branches courtes, < 3 actives) | ✅ `git_etat()` (`scan_projets.py:159`, comptage `git branch` l. 184-189 ; seuil DORA < 3 appliqué au rendu) — outillé le 2026-07-30 après 7 jours de ⬜ « à ajouter au scan », **mesuré : 6/6 dépôts à une seule branche `main`** |
| Revue de code systématique avant merge/commit | ✅ (dimension revue : agent reviewer/hook pré-commit) |
| Dépendances épinglées / build reproductible | 🔍 (audit risque technique — constat : VSCode2 tout en `>=`, lockfile OK sur VSCode1) |
| Documentation du code à jour (voir § 3) | ✅ partiel |
| Rules/conventions explicites (CLAUDE.md, conventions.md) | ✅ |
| Discipline de contexte/tokens documentée (`/compact` cadré, sous-agents d'exploration, lecture ciblée) | ✅ (titre de section dans CLAUDE.md/conventions — adopté le 2026-07-30 depuis la veille du 2026-07-24 ; mesuré : 5/6, seul le hub ne l'a pas écrite) |
| — critère `/clear` (pas seulement `/compact`) dans cette même section, après deux corrections ratées consécutives | ✅ `discipline_clear_critere()` (`scan_projets.py`, extension de `discipline_tokens` à son contenu) — adopté le 2026-09-04 depuis la veille du 2026-09-02 (guide « Coder avec Claude », ch. 7) ; informatif seul, n'entre pas dans le score composé `pratiques` pour ne pas rouvrir sans arbitrage le seuil de niveau des 6 projets déjà mesurés. Non encore re-mesuré flotte-wide (hors périmètre de cette adoption, scopée hub) |

| Aucune étape de vérification en CI ne se termine par `\|\| true` ni `continue-on-error: true` — **sauf** si une garde du dépôt barre vraiment à sa place | ⬜ (mesurable à froid par grep sur `.github/workflows/*.yml` — **non outillé dans le scan ce jour** : le critère brut donnerait un faux positif sur VSCode4 et sur le hub, où le `\|\| true` est délibérément informatif et adossé à `tests/test_lint_baseline.py`. Un détecteur honnête doit croiser les deux, il reste à écrire. Adopté le 2026-09-19) |
| Tout workflow qui lance des tests publie un artefact d'exécution (`actions/upload-artifact` + `if-no-files-found: error`) — un vert sans artefact publié compte comme non exécuté | ⬜ (mesurable à froid par grep sur `.github/workflows/*.yml` — non outillé ce jour. Mesuré le 2026-09-19 : **0 occurrence sur les 8 dépôts** ; appliqué au hub le jour même, donc 1/8 désormais) |
| Baseline de lint versionnée qui barre dans les DEUX SENS (hausse = régression, baisse = dette payée non inscrite) | ✅ au hub (`tests/test_lint_baseline.py`), sur VSCode4 (`tests/test_lint_baseline.py`) et sur Vscode7-CAT (`app/tests/test_lint_baseline.py`, hausse et baisse barrées) — ⬜ sur VSCode3 (seulement `tests/test_lint_perimetre.py`, qui garde le périmètre de ruff, pas un compte) et sur Vscode8 (seulement `tests/test_lint_charte.py`, lint de charte PowerPoint, pas ruff) ; relevé le 2026-11-21 par `Test-Path` et `Glob` `**/*lint*` sur les trois dépôts (story 24.8) ; ⬜ ailleurs, et **non mesuré par le scan** : c'est la présence d'un test nommé, pas une propriété du dépôt. Porté de VSCode4 au hub le 2026-09-19 |
| Famille `PT` (flake8-pytest-style) dans le `select` ruff | ⬜ (mesurable à froid — lecture de `[tool.ruff.lint].select` dans chaque `pyproject.toml` ; **non outillé** : adoption scopée au hub, les 3 autres `pyproject.toml` n'ont pas été touchés. Portée honnête : **aucune** règle PT n'attrape nos gardes vertes par construction, qui sont sémantiques ; PT couvre la classe triviale, pas la nôtre) |
| Filet de sécurité atteint depuis un point d'entrée réel (`vulture --min-confidence 100`, whitelist **générée** depuis `settings.json`) | ⬜ — **délibérément non outillé** : instruction faite au hub le 2026-09-19 (VSCode2 étant occupé), taux de faux positifs mesuré **5/9 = 56 %** à `--min-confidence 60`, et **0 remontée** à `--min-confidence 100` (donc 0 % de FP mais 0 % d'utilité comme gate). Un critère à 56 % de bruit ne se câble pas ; l'outil reste utile **à la main**, il a trouvé le jour même 2 vraies morts dans `canon/log_run.py` |
| Configuration par variables d'environnement, jamais en dur dans le code (Twelve-Factor, facteur III) — la séparation configuration / secrets est ce qui compte | ⬜ **non outillée** : un grep à froid de motifs (`localhost:`, `http://`, chemins absolus) produirait des faux positifs en nombre, la trouvaille le dit elle-même. Adopté le 2026-09-26. **Action proposée NON appliquée** : retirer les `.env.dev`/`.env.preprod`/`.env.prod` de VSCode1 — ils y sont versionnés **à dessein** (`app/.gitignore` l. 15-29 : paramétrage sans secret, secrets dans des `.env.*.local` ignorés, `.env.example` présent, garde-fou `scripts/test-env-sans-secret.js` dans `npm test`) : c'est déjà la séparation configuration / secrets |
| Petits changements : commits sous 400 lignes changées (Google eng-practices, « Small CLs ») | ✅ `commits_hors_gabarit()` (`git log --numstat` sur les 20 derniers commits, seuil > 400 lignes ajoutées + supprimées), affiché dans Pratiques + rules, hors notation. **Mesuré le 2026-09-26 : 1 à 3 commits hors gabarit sur 20 dans chacun des 8 dépôts.** Étape `decoupage-atomique` ajoutée au playbook `evolution-flotte` ; seuil documenté dans les `conventions.md` de VSCode1 (`b8c2d6e`), VSCode2 (`47aaed7`), VSCode3 (`2a31808`), VSCode4 (`a671774`) |
| Typage statique : `[tool.mypy]` ou `[tool.pyright]` avec une cible non vide | ✅ `typage_statique()` (lecture de `pyproject.toml`), affiché, hors notation. **Mesuré le 2026-09-26 : 0/8 avant, 1/8 après** (le hub : `[tool.mypy]` sur `scripts/` et `.claude/dispositif/canon/`, `ignore_missing_imports`, **pas une gate** — première passe `py -m mypy` le 2026-09-26 : 48 erreurs dans 5 fichiers ; **re-mesuré le 2026-11-21 : 169 erreurs dans 38 fichiers** (`py -3.14 -m mypy`, mypy 2.3.1, 142 fichiers vérifiés), non corrigées — la baseline versionnée qui fait foi est celle de la story 24.3 (`tests/test_mypy_baseline.py`), pas ce chiffre recopié). VSCode4 reste à évaluer |

**Écarts à outiller** : fraîcheur des dépendances (épinglage + versions vulnérables
connues), temps de lead (commit→livrable). *La détection trunk-based figurait encore ici
alors qu'elle est outillée depuis le 2026-07-30 — retiré le 2026-08-31 : ce document se
contredisait à deux lignes d'intervalle.*

### Lire les constats SonarQube for IDE (story 24.7, essai du 2026-11-21)

SonarQube for IDE v6.4.0 (extension `SonarSource.sonarlint-vscode`) est installé dans
VS Code depuis le 2026-11-21, en **mode autonome** (aucun mode connecté) et télémétrie
coupée (`sonarlint.disableTelemetry: true` dans les réglages utilisateur). L'agent
n'installe ni ne configure rien : c'est un outil de **lecture humaine**, hors CI et hors
porte. Le câblage CI (ruff, mypy, pip-audit) reste bloqué jusqu'au 2026-12-01 (AC24.7.1).
Source : [documentation SonarQube for VS Code](https://docs.sonarsource.com/sonarqube-for-vs-code/),
pages *Investigating issues* et *Rules and languages*, lues le 2026-11-21.

- **Où lire les constats.** Soulignés dans l'éditeur (vagues pour *Warning* et
  *Information*) ; dans le panneau **PROBLEMS** (un clic mène à la ligne) pour les
  fichiers ouverts ; tous dans le panneau **SONARQUBE**. Sélectionner un constat ouvre
  la vue *SonarQube Rule Description*. Python est analysé d'office (« Supported out of
  the box ») ; la détection de flux de données Python exige le mode connecté, donc
  absente ici. Le libellé de source affiché dans PROBLEMS (« sonarqube » selon
  l'installation) : **non vérifié** dans la documentation.
- **Comparer à ruff.** Sur le **même fichier**, lancer `py -m ruff check <fichier>` et
  rapprocher les constats **par thème** (complexité, sécurité, simplification, bogue
  probable), pas par identifiant : les règles Sonar (`python:Sxxxx`) n'ont pas de table
  de correspondance avec ruff (**non vérifié** qu'il en existe une). Thèmes ruff à
  confronter : profil strict visé par les stories 24.2 et suivantes — `C90`, `S` (hors
  `S603`/`S607`), `PL`, `SIM`, `B`, `UP` ; le `select` versionné ce jour dans
  `pyproject.toml` vaut `F, I, UP, B, PT`. Un constat Sonar dont le thème est couvert
  par une famille ruff active n'est pas un écart.
- **Signaler un constat absent de ruff.** Noter fichier, ligne, clé de règle Sonar et
  thème, vérifier qu'aucune famille ruff active ne l'attrape, puis l'inscrire comme
  finding via `py .claude/supervision/write_diagnostic.py --fusionner '<json>'` —
  **jamais** par édition manuelle de `diagnostic.json`. Désactiver une règle bruyante se
  fait dans la vue **SONARQUBE SETUP > RULES** (documentée) ; la clé JSON
  `sonarlint.rules` : **non vérifiée** dans la documentation.

#### Table de correspondance Sonar vers ruff (story 28.58, 2026-12-08)

Décision du 2026-12-04 : options A + B (à l'IDE) + C, pas D. Les règles « couvertes » sont dans
`select` de `pyproject.toml` (un test le vérifie) et gelées sous la baseline comptée de
`tests/test_lint_baseline.py`. Mesure : `py -m ruff check . --select <règle> --statistics`
(ruff 0.17.6) ; les règles ruff sont vérifiées au même endroit que les anciennes (CI et porte de push).

| Sonar | ruff | Statut | Commande de mesure ou raison |
| --- | --- | --- | --- |
| S5754 | BLE001 | couverte | `py -m ruff check . --select BLE001 --statistics` (161) |
| S9409 | PERF401 | couverte | `py -m ruff check . --select PERF401 --statistics` (134) |
| S1542 | N802 | couverte | `py -m ruff check . --select N802 --statistics` (70) |
| S7494 | C401 | couverte | `py -m ruff check . --select C401 --statistics` (3) |
| S1940 | SIM201 | couverte | `py -m ruff check . --select SIM201 --statistics` (1) |
| S3776 | C901 | approchée | `py -m ruff check . --select C901 --statistics` (cyclomatique, seuil 10, et non cognitive) |
| S9454 | FURB113 | sans équivalent | FURB113 est en préversion, non acceptée (`--preview --select FURB113`, 149) ; avis IDE |
| S3923 | RUF034 | sans équivalent | rapprochement non vérifié ; `--preview --select RUF034` : 0 point, hors `select`, avis IDE |
| S5713 | aucune | sans équivalent | correspondance ruff non établie ; avis IDE |
| S7504 | C414 | sans équivalent | rapprochement non vérifié ; `--select C414` : 0 point, hors `select`, avis IDE |
| S1192 | aucune | sans équivalent | pas de règle ruff ; avis IDE (option B) |
| S3358 | aucune | sans équivalent | pas de règle ruff ; avis IDE (option B) |
| S3415 | aucune | sans équivalent | pas de règle ruff ; avis IDE (option B) |
| S6659 | aucune | sans équivalent | pas de règle ruff ; avis IDE (option B) |
| S8786 | aucune | sans équivalent | expression régulière super-linéaire, pas de règle ruff ; avis IDE (option B) |
| S9073 | PT018 | écartée | PT018 est dans `ignore` depuis le 2026-09-19 : éclater `assert a and b` perd le message d'assertion unique des gardes (`--select PT018 --config "lint.ignore=[]"` : 3 895) |
| S7632 | aucune | écartée | vise la forme `# noqa: CODE  justification` ; la justification en ligne du `noqa` est une pratique délibérée du hub |

**Éteindre S9073 et S7632 dans SonarLint (poste, `.vscode/` n'étant pas versionné).** Vue
**SONARQUBE SETUP > RULES**, chercher `python:S9073` puis `python:S7632`, les désactiver.
Forme équivalente dans les réglages utilisateur : `"sonarlint.rules": {"python:S9073": {"level": "off"}, "python:S7632": {"level": "off"}}`
(clé `sonarlint.rules` : non vérifiée dans la documentation, voir plus haut ; la vue RULES fait foi).

## 2. Pratiques de test — référentiels : pyramide de tests + ISO/IEC 25010

Pyramide (beaucoup d'unitaires rapides, moins d'intégration, peu d'e2e — mais des e2e
RÉELS sur le livrable) + les caractéristiques qualité ISO 25010 comme axes de test.

| Critère | Mesure flotte |
| --- | --- |
| Tests unitaires présents sur la logique métier | ✅ (compte de fichiers de test) |
| Couverture mesurée (pas forcément gatée) | ✅ (coverage configuré — fait sur VSCode1 84,7 % / VSCode2 ~38 %) |
| Tests fonctionnels sur l'artefact RÉEL (rendu, PDF re-parsé, navigateur) | ✅ (marqueurs puppeteer/pymupdf/Presentation/TestClient) |
| Chemin critique couvert (le cœur qui fait la valeur) | 🔍 (audit — constat : calcul de scores VSCode1 non testé, export PPT hors `npm test`) |
| Tests d'erreur/cas limites (pas seulement le chemin heureux) | 🔍 (audit robustesse) |
| Tests en CI (pas seulement en local) | ✅ (CI VSCode1) |
| Seuil de couverture gaté (une fois la mesure stabilisée) | ⬜ (décision différée volontairement : mesurer d'abord) |
| Tests de non-régression sur bug corrigé | ⬜ (non détectable automatiquement — discipline à documenter dans conventions) |
| **P5 — Tout clic utilisateur corrigé est rejoué dans un navigateur RÉEL** (test e2e qui clique comme l'utilisateur, pas un appel d'API qui contourne l'UI) | ⬜ — aucune fonction du scan ne le mesure : le marqueur puppeteer/playwright du critère « artefact réel » prouve la présence d'un e2e, pas qu'un clic corrigé y soit rejoué. Mesurable par relecture seulement. Référence : `VSCode2/CLAUDE.md` règle P5 + `VSCode2/tests/test_e2e_premiers_clics.py`. Source : finding `flotte:regle-p5-clic-navigateur-reel-a-generaliser`, reprise acceptée le 2026-09-28 |
| **Inventaire de routes figé** : un test rapide gèle la surface publique (méthode, chemin) du serveur ; rouge si une route disparaît ou apparaît sans mise à jour consciente | ⬜ — non mesuré par le scan (présence d'un test nommé, pas une propriété lue à froid). Présent sur VSCode2 (`tests/test_route_inventory.py`, `app.openapi()`) et au hub depuis le 2026-09-28 (`tests/test_serve_wiki_routes.py`, serveur `http.server` réel sur port éphémère). Source : finding `flotte:inventaire-de-routes-fige-a-generaliser` |

| Garde-fou livré avec son test → **mutation de sa propre source**, au moins un mutant tué, documenté dans le commit | ⬜ — **non outillable par le scan, et c'est définitif** : la mutation exige une EXÉCUTION, aucune lecture à froid ne peut la constater. Critère de **revue** : inscrit comme étape de la skill `revue-increment` (§ 3) le 2026-09-19, relisible après coup par le marqueur « mutant tué » dans les notes de run. Motif : 4 gardes vertes et contournables le 2026-09-09, 6 gardes vertes par construction le 2026-09-19 |

**Couverture du hub (story 24.4) — dernière mesure du 2026-12-13 : PARTIELLE 89,30 % (lot L0, ci-dessous) ; mesures du 2026-11-26 : 37 %, puis 45 % avec le lot 4.**
Méthode : `tests/test_*.py` triés (674 fichiers) en 14 lots contigus de 49 fichiers, chacun lancé depuis le
worktree par `COVERAGE_FILE=… py -m pytest <fichiers> -q -p no:cacheprovider --cov=scripts
--cov=.claude/dispositif/canon --cov-append --cov-report= --basetemp C:/tmp/cov244/bt<N>`, puis
`py -m coverage combine` et `py -m coverage report` → `TOTAL 40938 lignes, 25705 non couvertes, 37 %`.
Seuls les lots 1 à 3 sont allés au bout (`test_accents_rendu_wiki.py` → `test_directives_supervision.py`,
147/674 fichiers) : 3 305 passés, 26 échoués, 97 sautés, 7 xfail. Temps mesurés, en série : lot 1 = 23 min 42 s,
lot 2 = 28 min 39 s, lot 3 = 24 min 42 s. Les lots 3, 4 et 5 lancés à 4 en parallèle ont dépassé
25 min à environ 30 % (machine saturée, pas de gain), donc ils ont été arrêtés. **Non couverts par la mesure** : lots 4 à 14
(`test_dispatch_agent_edit.py` → `test_write_diagnostic_passe_sans_constat.py`, 527 fichiers). Ce 37 % est donc
un plancher, pas comparable au 75 % du 2026-09-01.
**Mise à jour du 2026-11-26 soir : lot 4 ajouté → PARTIELLE : 45 %** (lots 1 à 4, 196/674 fichiers,
`test_dispatch_agent_edit.py` → `test_file_activations.py`). Lot 4 lancé seul depuis le worktree `C:/tmp/w60-244`
avec la même commande (`COVERAGE_FILE=C:/tmp/s244c/cov.b4 … --basetemp C:/tmp/s244c/bt4`, liste tirée de
`C:/tmp/cov244/batches.json["4"]`) : 1 388 passés, 7 échoués, en 54 min 54 s (machine chargée par 5 autres lots).
Fusion des données lots 1-3 (chemins `C:\tmp\w41-244\` remappés vers le worktree, script `C:/tmp/s244c/merge.py`,
`CoverageData.update(map_path=…)`) puis `py -m coverage report --data-file=C:/tmp/s244c/all.cov` →
`TOTAL 41478 lignes, 22837 non couvertes, 45 %`. Lots 5 à 14 (478 fichiers) non mesurés. Échecs du lot 4 :
`test_encodage_des_sous_processus.py::test_aucun_mode_texte_sans_encodage_explicite` (dont `log_run.py`,
`candidats_lib.py`, `generes.py`, `verdict_conducteur.py`), `test_entretien_poste.py::test_ac5_mutant_liste_blanche_elargie_est_tue`,
`test_export_agentic.py::TestDerive::test_export_genere_est_a_jour`. Échecs des lots 1-3 : `test_agent_orchestrator_consentement.py::test_taille_skill_dans_le_plafond`,
`test_agent_orchestrator_taille.py::test_skill_taille_et_liens` (×2, hub + export), `test_backlog_epics.py`
(`test_chaque_story_a_une_entree_epics_reel`, `test_cli_json_sur_fichier_reel`),
`test_blog_decisions.py::test_decision_applied_in_article[4fc322c3-…]`,
`test_check_flotte.py::TestSocleAJourNEstPasUneDerive::test_la_skill_propagee_est_reconnue_a_jour_partout`,
`test_chiffres_mesures.py::TestLeBlocEstRegenere::test_les_fins_de_ligne_sont_preservees`,
`test_cloture_lot_cablage.py::test_skill_points_to_the_closing_step_within_size_budget`,
`test_convergence_relancer_correctif2.py` (6 tests), `test_convergence_relancer_robuste.py` (9 tests),
`test_deck_dispositif_chiffres_story_1516.py::test_committed_deck_is_single_dated_file_and_python_count_matches_disk`,
`test_derive_bloquante_et_carte.py::test_carte_json_publiee_est_a_jour`.

**Mise à jour du 2026-12-13 (lot L0, story 24.4) — PARTIELLE : 89,30 %, contre 70,94 % avant le lot.**
Mesure refaite sur le worktree détaché `C:/tmp/w-cov` (main @ `fd520bc7`), avec `.claude/hooks` en plus de `scripts` et du
canon (`C:/tmp/cov/l0.coveragerc` : `source` = `scripts`, `.claude/dispositif/canon`, `.claude/hooks`) et les sous-processus
tracés par `COVERAGE_PROCESS_START` + `sitecustomize` (`coverage.process_startup()`, dossier `C:/tmp/cov/pth`). Chaque job :
`py -m coverage run --rcfile=C:/tmp/cov/l0.coveragerc -m pytest tests/<fichiers> -q -p no:cacheprovider --basetemp …`
(`-m "not slow"` pour les lots) avec `COVERAGE_FILE=C:/tmp/cov/jobs/<job>/.coverage`, piloté par `C:/tmp/cov/driver_l0.py`
sur 2 flux : 34 lots « sub » (`C:/tmp/cov/jobs/sub01` à `sub34` : fichiers non lents qui lancent un sous-processus, 10 par
lot) et 127 jobs d'un fichier lent. « Avant » = 59 lots de 15 fichiers `-m "not slow"` sans traçage des sous-processus (`C:/tmp/cov/base.cov`, environ
70 min en mur d'après `C:/tmp/cov/stream0.log` et `stream1.log`). Chiffre : `py C:/tmp/cov/analyse_l0.py`, rejoué le
2026-12-13 sur une copie aux sorties redirigées (`C:/tmp/s-244/analyse_l0_copie.py`, sortie identique à
`C:/tmp/cov/analyse_out.txt` hors en-tête) → `TOTAL 71639 lignes, 7663 manquantes, 89,30 %`. Par ensemble : `scripts/`
202 fichiers 90,9 % (76,0 % avant), canon 7 fichiers 88,4 % (79,0 %), hooks 46 fichiers 83,3 % (47,7 %) ; **hors hooks,
périmètre de la commande de l'AC24.4.1 : 90,67 % (76,25 % avant)**, par `py -I C:/tmp/s-244/part_scripts_canon.py`.
Tests : 59 lots non lents, 17 341 passés et 12 échoués ; jobs lents, 6 696 passés, 117 échoués et 5 en erreur
(`py -I C:/tmp/s-244/compte_tests.py`, somme des dernières lignes de synthèse).
**Réserves, donc PARTIELLE** :
1. Lents : 125 des 127 fichiers mesurés. `test_rejouer_suites.py` et `test_tmp_lot_s152.py` n'ont jamais tourné (arrêt par
   `C:/tmp/cov/STOP`) ; `test_export_agentic.py` a fini sur un Timeout pytest (`rc=1`, 308 s dans `l0-stream1.log`), donc
   compté mesuré mais incomplet.
2. Deux fichiers restent à 0 % : `scripts/figs_art8.py` (92 lignes) et `scripts/pptx_props.py` (38 lignes).
3. Suite non verte : un test qui échoue contribue quand même ses lignes. Les 117 échecs lents sont surtout
   `test_guard_destructive_arbre_travail` (104) et `test_guard_service` (9), vus sous couverture et non classés (artefact
   d'environnement ou réel). Le classement des rouges des lots non lents est dans `C:/tmp/cov/rapport-L0.md` partie A (8 tests
   corrigés par 4 commits sur la branche `s-covfix`, non fusionnée).
4. Fusion : `C:/tmp/cov/analyse_out.txt` indique « 160 parts » puis « Combined 149 files, skipped 11 » ; les 11 parts écartées ne sont pas expliquées ni identifiées par ce lot (non investigué : l'écart peut retirer des lignes de la mesure).
5. Périmètre de test différent de la CI : la mesure combine `-m "not slow"` (59 lots) et des jobs lents, alors que `ci.yml` (ligne 126) lance `-m "not etat_reel"` ; les ensembles de tests ne sont donc pas les mêmes et 89,30 % n'est pas le chiffre que verrait la CI.
6. Mesuré sur `fd520bc7`, pas sur le HEAD de main du jour ; les numéros de ligne sont ceux de ce commit.
7. Non comparable au 45 % du 2026-11-26 (plancher, lots 1-4 sur 14) ni au 75 % du 2026-09-01 (autre périmètre, autre méthode).
8. L'AC24.4.1 n'est pas tenu à la lettre : `py -m pytest tests/ -q --cov=scripts --cov=.claude/dispositif/canon` n'a pas
   tourné d'un bloc (`rejouer_suites.py` et `file_nonreg.py` forcent `--no-cov`), et la suite n'était pas verte.
Plus grosses manquantes : `scan_transcripts.py` 371, `scan_projets.py` 368, `point_du_jour.py` 184, `log_run.py` 177 lignes.
Les outils de mesure vivent sous `C:/tmp/cov` (non versionnés) : à reprendre dans le dépôt avant toute mesure suivante.

**Plan diff-cover (rien n'est branché, à relire ; relu contre l'état réel le 2026-12-13).** Point d'appel : le job `test` de
`.github/workflows/ci.yml`. Il produit déjà `coverage.xml` (étape « Tests (pytest + couverture) » avec
`--cov-report=xml:coverage.xml`, puis « Verifier que coverage.xml existe ») et clone l'historique complet
(`fetch-depth: 0`) ; l'ancienne condition « une fois `--no-cov` retiré d'un runner » est donc périmée (`grep -n "no-cov"
.github/workflows/ci.yml` : aucune occurrence). Étape proposée juste après : `diff-cover coverage.xml
--compare-branch=origin/main --fail-under=80` (seuil proposé : 80 % des lignes modifiées, le même que la porte « code
neuf » de `docs/sonarqube-porte-80.md`). Limite : le `coverage.xml` de la CI ne couvre que `scripts` et
`.claude/dispositif/canon` (`--cov=` de la ligne de test), pas `.claude/hooks` ; les lignes modifiées d'un hook
échapperaient au contrôle tant que `--cov=.claude/hooks` n'y est pas ajouté, et les hooks sont surtout testés en
sous-processus, invisibles de `coverage.py` sans `COVERAGE_PROCESS_START` (absent de `ci.yml`, `grep` vide). Porte de push locale écartée : un lot de 49
fichiers prend 24 à 29 min sous couverture (mesure du 2026-11-26) et la mesure du 2026-12-13 a duré environ 70 min en mur
pour les seuls 59 lots non lents, hors fichiers lents (`test_entretien_poste.py` 31 min 49 s, `test_livrer_lot.py` 19 min
34 s dans les journaux de flux). `diff-cover` n'est pas installé sur le poste (revérifié le 2026-12-13 par
`py -c "import diff_cover"` → `ModuleNotFoundError`). Rien n'est ajouté ici : ni dépendance, ni étape de workflow.

**Écarts à outiller** : part unitaire/intégration/e2e (forme de la pyramide), couverture
du chemin critique identifié par projet, tendance de couverture (snapshots).

## 3. Pratiques de documentation — référentiel : Diátaxis

Quatre besoins distincts → quatre formes : **tutorial** (apprentissage), **how-to**
(objectif), **référence** (information), **explication** (compréhension). Qualité
fonctionnelle (exactitude, complétude) ET qualité profonde (répond au besoin réel).

| Critère | Mesure flotte |
| --- | --- |
| Porte d'entrée : README avec install/usage (= how-to minimal) | ✅ (dimension documentation) |
| Référence technique à jour (stack, architecture, conventions) | ✅ partiel (wiki technical présent sur 3 projets) |
| Rules d'agent (CLAUDE.md) présentes et opérantes | ✅ |
| Explication (docs de conception, pourquoi des choix) | ✅ partiel (docs/reflexions ici ; non mesuré ailleurs) |
| Doc générée jamais éditée à la main (marquée comme telle) | ✅ (pratique en place ici — wiki généré) |
| Exactitude : la doc correspond au code réel (pas de doc morte) | ✅ (dimension documentation — chemins cités dans les blocs de code de README.md/CLAUDE.md vérifiés sur disque, 0 token, dégrade la pastille sur écart) |
| Les 4 formes Diátaxis distinguées (pas un fourre-tout) | ✅ (dimension documentation — `diataxis_formes()` cherche les marqueurs usuels des 4 formes dans les titres Markdown de README.md/CLAUDE.md et les noms de fichiers sous `docs/`, 0 token ; sous-champ additif `documentation.diataxis`, ne dégrade jamais la pastille présence+exactitude) |
| `AGENTS.md` à la racine (standard ouvert Linux Foundation, à côté ou en lieu de CLAUDE.md) | ✅ `agents_md_present()`, **mesure affichée, non imposée** — l'action adoptée est « évaluer par projet », aucun fichier créé. Mesuré le 2026-09-26 : **1/8** (VScode6-learning-sprintIA) |
| Décisions d'architecture tracées en ADR (Nygard : titre, statut, contexte, décision, conséquences) sous `docs/adr/` ou `docs/decisions/` | ✅ `adr_presents()` (compte les fichiers portant les 4 sections), **mesure affichée**, aucune action généralisée : arbitrage projet par projet. Mesuré le 2026-09-26 : **0/8** |

**Écarts à outiller** : datation des sections (fraîcheur).

## 4. Cadrage produit — référentiels : 4 risques de Cagan + Opportunity Solution Tree (Torres)

Cagan (*Inspired*) : toute discovery doit adresser 4 risques — **valeur** (en veulent-ils ?),
**utilisabilité** (savent-ils s'en servir ?), **faisabilité** (peut-on le construire ?),
**viabilité** (est-ce soutenable ?). Torres : arbre outcome → opportunités (besoins) →
solutions, pour relier chaque solution à un besoin réel.

| Critère | Mesure flotte |
| --- | --- |
| Persona / utilisateur cible nommé | ✅ (marqueur persona) |
| Why / problème à résoudre explicite | ✅ (marqueur why/pourquoi) |
| Besoins / pain points formalisés | ✅ (marqueur besoins) |
| Proposition de valeur écrite | ✅ (marqueur valeur) |
| Product brief ou PRD structuré (BMAD ou autre) | ✅ (artefact product-brief détecté) |
| Les 4 risques de Cagan adressés explicitement | ⬜ (analyse qualitative — remédiation `bmad-prfaq`/`bmad-forge-idea`) |
| Lien outcome → solution (chaque feature rattachée à un besoin) | ⬜ (non mesuré — pertinent surtout sur VSCode1/VSCode2) |
| Mesure de succès définie (comment on saura que ça marche) | ⬜ (ajoutable au détecteur : marqueur « mesure de succès / KPI ») |
| Non-objectifs explicites (ce que le produit ne fait pas) | ⬜ (ajoutable au détecteur) |

**Écarts à outiller** : marqueurs « mesure de succès » et « non-objectifs » dans le scan ;
audit produit qualitatif (les 4 risques) via `bmad-agent-pm`/`bmad-prfaq` sur demande.

## 5. Sécurité — référentiels : OWASP ASVS 5.0 (~350 exigences, 17 chapitres) + SAMM (3 niveaux de maturité)

ASVS pour le **quoi vérifier** dans l'application ; SAMM pour la **maturité du
processus**. Adapté à l'échelle de la flotte (projets locaux mono-utilisateur, mais
manipulant des données réelles — PII d'interviews et de répondants).

| Critère (sous-ensemble ASVS pertinent flotte) | Mesure flotte |
| --- | --- |
| Secrets jamais commités (.env gitigné, placeholders) | ✅ proxy + 🔍 audit (VSCode1 versionne `.env.dev`/`.env.preprod`/`.env.prod` **à dessein** — paramétrage sans secret, secrets dans des `.env.*.local` ignorés, garde-fou `scripts/test-env-sans-secret.js` dans `npm test` : pas un écart, requalifié le 2026-09-26) |
| Pas d'injection de commande (subprocess en liste, jamais shell=True) | 🔍 audit (6/6 sains) |
| Pas d'eval/pickle/désérialisation non sûre | 🔍 audit (6/6 sains) |
| Entrées utilisateur validées (taille, type, chemin assaini) | 🔍 audit (constats : upload audio sans cap VSCode2, JSON→500 VSCode) |
| SQL paramétré (jamais de concaténation d'entrée) | 🔍 audit (VSCode1/VSCode2 sains) |
| **Authentification là où des données personnelles sont exposées** | 🔍 audit — **constat majeur : API VSCode1 sans aucune auth avec PII** |
| Exposition réseau minimale (bind localhost par défaut) | 🔍 audit — **constat : VSCode écoute 0.0.0.0 en exécutant PowerShell** |
| Garde-fous d'agent (deny rules, guard git destructif) | ✅ proxy |
| Dépendances sans vulnérabilité connue (audit npm/pip) | ✅ **proxy** `audit_dependances_ci()` : présence de `pip-audit`, `npm audit` ou `safety check` dans `.github/workflows/*.yml` — mesure la présence de l'audit, **pas** l'absence de vulnérabilité (les étapes ajoutées sont non bloquantes). Mesuré le 2026-09-26 : **4/8** (VSCode1 `npm audit`, ajouté `ea5e96e` ; VSCode2, VSCode3 déjà ; VSCode4 `pip-audit`, ajouté `e0a9b4e`, puis Pillow 12.2.0 → 12.3.0 `564d3cf` : 13 vulnérabilités → 0) |
| Modélisation de menace même légère (SAMM L1) | ⬜ (à faire une fois par projet à données réelles) |

**Écarts à outiller** : suivi des
2 constats majeurs (auth VSCode1, bind VSCode) comme findings.

## 6. Pratiques data — référentiel : DAMA-DMBOK (dimensions qualité) + cycle de vie

Nouveau domaine (aucune mesure aujourd'hui). Dimensions qualité DAMA : complétude,
validité, exactitude, cohérence, unicité, fraîcheur. Pertinent surtout pour VSCode1
(répondants/PII, SQLite) et VSCode2 (interviews/verbatims clients, SQLite).

| Critère | Mesure flotte |
| --- | --- |
| Inventaire des données sensibles (où sont les PII ?) | ⬜ — VSCode1 : répondants nominatifs ; VSCode2 : verbatims d'interviews clients |
| Sauvegarde outillée et testée (backup + restore) | ⬜ (VSCode1 a backup-db.js/restore — non vérifié régulièrement) |
| Isolation dev/réel (la base réelle jamais écrasée par les tests) | ✅ partiel (conventions VSCode2 : APP_DB_PATH isolé par conftest) |
| Rétention/purge définies (combien de temps garde-t-on les verbatims ?) | ⬜ |
| Migrations de schéma outillées (pas de DDL artisanal) | 🔍 audit (constat : migrations f-string VSCode2) |
| Qualité des données mesurée (complétude/validité sur les tables clés) | ⬜ |
| Anonymisation/pseudonymisation quand possible (exports, demos) | ⬜ (seed-demo existe sur VSCode1/VSCode2 — à vérifier) |

**Écarts à outiller** : détecteur data au scan (présence backup/restore, seed-demo,
isolation de test), puis audit data qualitatif sur VSCode1/VSCode2 (les 2 projets à PII).

---

## 7. Pratiques agentic — référentiels : docs providers (Anthropic/Claude Code, OpenAI, Mistral, GitHub)

Le domaine propre à cette flotte : des projets **développés avec des agents**. La cible
vient des documentations officielles des providers (pas d'un standard figé — elles
bougent vite, d'où l'alimentation continue par le volet 2 de `veille-agentic`).

| Critère | Mesure flotte |
| --- | --- |
| Contexte projet versionné (CLAUDE.md / règles d'agent par projet) | ✅ (dimension « Pratiques + rules » du scan) |
| Skills packagées pour les workflows récurrents (au lieu de prompts répétés) | ✅ (inventaire skills du scan + catalogue orchestrateur) |
| Garde-fous outillés : hooks destructifs, deny rules, permissions explicites | ✅ (dimension « Sécurité (proxy) » : guard git, deny rules) |
| Supervision de l'usage réel des agents (transcripts → métriques → diagnostic) | ✅ (dispositif étage 1+2 de ce hub — canon partagé) |
| Vérification réelle des livrables d'agent (rendu regardé, pas confiance aveugle) | ✅ (dimension « Test fonctionnel / rendu réel » + pptx-verify) |
| Boucle humaine sur les actions irréversibles (propose → arbitre → applique) | ✅ (arbitrages.json + checkpoints des playbooks) |
| Mémoire projet persistante entretenue (faits durables hors contexte de session) | ⬜ (mémoires présentes côté hub — non mesuré par projet) |
| Sous-agents scopés pour l'exploration volumineuse (contexte principal préservé) | ⬜ (règle du catalogue orchestrateur — usage non mesuré à froid) |
| Revue en contexte frais protégée du fork (le relecteur n'hérite pas du contexte de l'implémenteur) | ⬜ (règle adoptée 2026-08-31 et écrite dans les playbooks `evolution-flotte` et `export-ppt-verifie`, mais **aucun détecteur** : `grep -i fork` ne rend rien dans `scan_projets.py` ni `scan_transcripts.py`. Le ✅ posé le jour même était faux — finding `referentiel:deux-sources-qui-se-contredisent`) |
| TTL de cache prompt déclaré sur les sous-agents ré-invoqués dans une même séance (`experimental.cacheTtl`) | ⬜ (mesurable à froid par grep sur `.claude/agents/*.md` — critère adopté 2026-08-31, activation suspendue à une mesure `/cost` réelle) |
| Diagnostic confronté aux 3 catégories MAST (spécification/design, mésalignement inter-agents, vérification/terminaison), angle mort MAST nommé s'il n'apparaît depuis N cycles | ⬜ (mesurable par relecture seulement, pas à froid — MAST, arXiv:2503.13657, veille 2026-09-08) |
| Faux succès auto-déclarés détectés (« succès » sans marqueur de vérification dans les notes du run) | ✅ `succes_sans_marqueur()` (`scan_projets.py`) — affiché dans le bloc `CHIFFRES-MESURES:REPRISES` de CLAUDE.md (Confident Closing, arXiv:2606.09863, veille 2026-09-08) |
| Un fan-out dont un sous-agent est en échec/non-rendu n'est jamais journalisé succès | ✅ `log_run.py` refuse `resultat: succes` si une étape du `plan` porte `etat: echec`/`etat: non-rendu` (OrchestraBench, arXiv:2608.05263, veille 2026-09-08) |
| Sous-agent DÉCLARÉ sur disque et observé au moins une fois (jointure `.claude/agents/*.md` × agents observés) | ✅ `agents_declares_non_instrumentes()` (`scripts/scan_projets.py`) — adopté et outillé le 2026-09-19. **Ne signale que le zéro, jamais le « peu »** : aucune fenêtre d'observation n'est requise pour un ensemble vide, et la veille n'a trouvé aucune source publiée pour en justifier une. Les porteurs de `.claude/agents-en-sommeil/` sont exclus (décision tracée ≠ panne). Mesuré au hub le 2026-09-19 : 1 écart, `agent-securite` — `utilisateur-produit`, qui avait motivé la règle, a été invoqué entre-temps |
| **[RÈGLE NÉGATIVE]** Une quittance de validation produite par un agent simulant l'utilisateur **ne vaut pas** quittance : le nom en sortie doit être celui d'une **personne** | ✅ `est_identite_non_humaine()` (`.claude/dispositif/canon/log_run.py`) — adopté le 2026-09-19. Source : le taux de succès d'un agent varie **jusqu'à 9 points de pourcentage** selon le LLM qui joue l'utilisateur, avec miscalibration systématique (« Lost in Simulation »). Mettre l'agent AU PLAN ne répare rien : il répond à « qui a été simulé en train d'ouvrir l'artefact », pas à « qui l'a ouvert ». La garde refuse les identités qui **s'annoncent** non humaines — elle ne fait pas l'état civil |
| **[RÈGLE NÉGATIVE]** Un jugement de **préférence** sur une réponse d'IA (la sienne ou celle d'un pair) **ne vaut pas** critère de qualité | ⬜ — **délibérément non outillé**, aucun détecteur à froid n'est possible. Adopté le 2026-09-19. Source : `compar:IA` (arXiv:2602.06669), arène LLM de l'État français (Ministère de la Culture), **seule source francophone sérieuse** trouvée sur la qualité des échanges humain↔IA. Elle documente quatre confondants qui font préférer une réponse **sans qu'elle soit meilleure** : la **longueur**, le **format**, le **préfixe** et la **sycophantie**. Portée ici : une revue de salle, un vote entre variantes ou un « cette version est mieux » ne closent aucun critère — seule une mesure le fait. **Régime humain→IA, PAS orchestrateur→sous-agent** : l'entrée est classée *non-trouvaille* côté correctif, elle ne corrige aucun des 6 cas qui coûtent cher à cette flotte ; la règle négative est le seul résidu qui valait d'être gravé |
| Hooks de RAPPEL (fail-open, sortie 0) distingués des hooks de GATE (sortie 2 bloquante) | ⬜ — **et le gate n'est PAS câblé** : l'entrée de veille exige une preuve avant de câbler. Le 2026-09-19, un hook Stop jetable écrit **hors du dépôt** rend bien 2 sur le cas nominal et 0 quand `stop_hook_active` est vrai (la réponse publiée à « un hook bloquant fera boucler l'agent ») — mais **le blocage au niveau du harnais n'a pas été observé** : l'entrée reste classée « annoncé ». Rien n'a été câblé dans `settings.json` |
| Compte rendu de salle : désaccord(s) documenté(s) distinct de la synthèse finale, ou absence explicitement interrogée | ⬜ (mesurable par relecture seulement — Deliberative Illusion, arXiv:2606.03032, veille 2026-09-08) |
| Sous-agent long : jalon intermédiaire journalisable rendu avant la conclusion finale | ⬜ (mesurable par relecture seulement — Beyond the Leaderboard, arXiv:2607.05775, veille 2026-09-08) |
| Fiabilité mesurée en répétition (success^k) : au moins N≥3 exécutions du même cas dans le jeu de référence avec un taux de succès^k calculé, pas une seule passe | **instrument futur** — ⬜ aujourd'hui : `evaluer_constats.py` ne rejoue jamais un même cas (`ablation_mono_agent_jamais_faite=true`, aucun champ `success^k` dans `runs.jsonl`). Nécessite une option `--repeter N` à ajouter au script (hors périmètre de cet incrément — action corrective non appliquée, voir reste-à-faire). Source : ReliabilityBench, ACL 2026 Findings (revue par pairs) + arXiv:2601.06112 (préprint, écart 96,9%→88,1% sous perturbation, CITATION non reproduite localement) |
| Gate de lancement multi-salles : Δ-succès mesuré > seuil ET Δ-coût ≤ budget ET Δ-P95 ≤ budget ET pas de hausse du taux de salle-muette, sinon repli sur single-agent+outils | **instrument futur** — ⬜ aujourd'hui : `p95_salle_min` et `seuil_non_convergent_min` sont mesurés, mais aucune comparaison mono-agent vs 4-salles à budget égal n'existe (ablation jamais faite). Nécessite une instrumentation dédiée (hors périmètre de cet incrément — action corrective non appliquée, voir reste-à-faire ; à court terme, repli conseillé sur 2-3 salles tant que l'ablation n'existe pas). Source : arXiv:2512.08296 (préprint v3, labo évaluant sa propre architecture — juge et partie) + arXiv:2607.27942 (préprint), tous deux non relus par les pairs à ce jour |
| Au moins 1 cas d'injection composée (2 éléments bénins isolés, malveillants une fois routés — indirecte, différée, agent distant compromis, mémoire empoisonnée) présent dans le jeu de référence sécurité | Présence d'un tel cas : **mesurable à froid dès aujourd'hui** par comptage dans le jeu de référence (aucun cas actuellement — vérifié : `tests/` n'en contient pas, § 18 de la grille 7 bis). Le **scoring outillé** (`evaluer_constats.py --securite`) reste, lui, un **instrument futur** — pas encore écrit (hors périmètre de cet incrément — action corrective non appliquée, voir reste-à-faire). Source : ACL 2026 Findings/long (S18/S19, revus par pairs) + arXiv:2602.16901 (préprint) |
| **Clôture à jeton aléatoire** autour de tout contenu client ou non authentifié passé à un agent (le jeton est tiré à chaque appel, après l'écriture du contenu : une injonction embarquée ne peut pas refermer le bloc ni se faire passer pour une consigne). LIMITE (revue du 2026-09-28, même principe que `wiki:injonction-semantique-lisible-apres-neutralisation`) : la clôture ferme la STRUCTURE, pas la lisibilité sémantique — le contenu enfermé reste un texte que le modèle lit ; l'implémentation de référence la double d'une consigne anti-injonction explicite (`openhub_agents.py:172-174`), les deux vont ensemble | ⬜ — **présence non mesurée à froid** (aucun détecteur ; à relever par `audit-technique`/`agent-securite` dès qu'un projet passe du contenu client à un agent). Implémentation de référence de la flotte : `VSCode2/app/services/openhub_agents.py:158-178` (`_prompt_avec_contexte_non_fiable`, `uuid4` tronqué à 12 hex), correctif du constat `securite:critique` du 2026-09-04 (injection indirecte vers agent autonome). Pendant côté produit de la clause `PROVENANCE` des briefs. Source : veille du 2026-09-28 (étude OpenHub), finding `flotte:pattern-cloture-jeton-contenu-client`, arbitrage utilisateur du 2026-09-28 |
| **Repli simulé propre** quand une CLI externe dont dépend le produit est absente : message clair (quoi installer, où) et mode dégradé au lieu d'un plantage | ⬜ — mesurable par relecture ou par un test qui retire la CLI du `PATH` ; aucun détecteur à froid. Référence : `VSCode2/app/services/openhub_agents.py:251-257` (réponse « Agent simulé » + consigne d'installer `opencode` dans le `PATH`). Source : même trouvaille, arbitrage du 2026-09-28 |
| **Frontmatter d'agent déclaratif** (`id`/`label`/`description`/`mode` côté `.opencode/agents/*.md` de VSCode2) | ⬜ **déjà couvert par le frontmatter .claude/agents** (constat de LECTURE manuelle, aucune fonction de scan ne le mesure — la règle du ✅ de ce fichier exige un nom de fonction) (`name`/`description`/`tools`, plus `model` — lu sur `.claude/agents/bmad-revue.md` le 2026-09-28) : `name` tient lieu d'`id`, `mode` est implicite (tout porteur de `.claude/agents/` est un sous-agent) ; seul `label` n'a pas d'équivalent, et il ne sert qu'à l'affichage. **Rien à ajouter, aucun nouveau format** — arbitrage du 2026-09-28 |
| Veille 2026-10-05, n°4 : `SKILL.md` de chaque skill ≤ 500 lignes et description (+ `when_to_use`) ≤ 1536 caractères | ✅ `mesurer_skills()` (`scripts/scan_projets.py`, clé `skills_taille` de chaque projet) — adopté et outillé le 2026-10-05. Mesurable à froid ; le YAML du frontmatter est lu par `yaml.safe_load` avec repli sans plantage. Source : documentation d'éditeur Claude Code (skills), pas une étude |
| Veille 2026-10-05, n°2 : densité de contraintes impératives du mandat (jamais, doit, interdit, ne … pas) ≤ 6 par section de `.claude/agents/*.md`, clauses les plus difficiles en tête | 🟡 comptage ✅ `mesurer_contraintes_agent()` / `contraintes_agents()` (clé `agents_contraintes`) ; **l'ordre des clauses n'est pas mesuré** (⬜). Seuil 6 repris de la fiche, à confirmer sur nos mandats avant d'en tirer une règle. Source : préprints arXiv 2608.12426 et 2502.17204, **non relus** |
| Veille 2026-10-05, n°13 : fan-out dégénéré (un seul sous-agent réellement lancé en parallèle, ou durée murale ≈ somme des branches) | ⬜ outillé mais non mesurable : `fanout_degenere()` + `lire_fin_jsonl()` écrits et testés, **mais non mesurable aujourd'hui : 0 run de `runs.jsonl` porte `branches_lancees` / `duree_branche_max_s`** (champs acceptés par `log_run.py`, jamais renseignés). **Limite** : `duree_s` est la durée murale du run entier, étapes séquentielles comprises ; un plan mixte peut donc être marqué à tort « dégénéré » tant que la durée de la seule phase de fan-out n'est pas journalisée. Source : blog éditeur Kimi K2.5 (juge et partie), rapport arXiv 2602.02276 **non relu** |
| Veille 2026-10-05, n°15 : part des délégations dont modèle et budget sont identiques quelle que soit la tâche | 🟡 `delegations_budget_fixe()` — la part du modèle dominant se mesure sur les étapes de `plan` ; le budget (`budget_tokens`) n'est renseigné que sur une poignée de runs, donc la part budget reste « non mesurable » ailleurs, et la **difficulté de la tâche n'est pas observée**. Effet publié (NeurIPS 2025, relu par les pairs) **non reproduit** ici |
| Veille 2026-10-05, n°11 : distinguer un gain de latence d'un gain à budget égal dans les entrées de veille | ⬜ règle de procédure écrite dans `.claude/skills/agent-orchestrator/references/veille.md` (procédure) ; **aucun détecteur**. Source : préprints arXiv 2602.02276 et 2605.02801, **non relus** |
| Veille 2026-10-05, n°0 : conformité du rendu d'un sous-agent aux clauses vérifiables de son mandat (contrat de sortie, interdits), mesurée sur les transcripts | ⬜ adopté le 2026-10-05, outillage à faire — **outillage différé** (extension de `scan_transcripts.py`, canon propagé à la flotte). Source : arXiv 2603.23806 et 2603.18096, niveau de relecture non établi (préprint présumé) |
| Veille 2026-10-05, n°1 : surdéclaration — affirmations de vérification d'un rendu sans appel d'outil correspondant dans la transcription | ⬜ adopté le 2026-10-05, outillage à faire — **outillage différé** (`scan_transcripts.py`, canon). Source : arXiv 2609.20812 (OverclaimBench), préprint non relu |
| Veille 2026-10-05, n°7 : issue de la vérification aval journalisée par étape (champ nœud/étape) pour attribuer un échec | ⬜ adopté le 2026-10-05, outillage à faire — **outillage différé** (nouveau champ de `log_run.py`, canon). Aucune attribution à adopter sans reproduction sur la flotte. Source : GBC (SIGDIAL 2026), arXiv 2605.12943 et 2604.00722, niveau de relecture non établi (préprint présumé) |
| Veille 2026-10-05, n°26 : dérive entre le brief initial et le résultat sur les chaînes de sous-agents | ⬜ adopté le 2026-10-05, outillage à faire — **outillage différé** (comparaison brief/rendu à construire côté canon). Source : ICLR 2025 (relu par les pairs), « Telephone Game », hal-04714994 |
| Veille 2026-10-05, n°6 : tout gain attribué à une topologie ou un gabarit mesuré contre un bras mono-agent et un bras élagué/aléatoire, même tâche, même modèle, avec une 2e famille de tâches | ⬜ adopté le 2026-10-05, outillage à faire (gate de l'optimiseur ; champs `bras`/`topologie`/`tache_id` de `runs.jsonl`). Source : arXiv 2606.13003, 2609.05933 (EMNLP 2026) et 2604.18951, niveau de relecture non établi (préprint présumé) |
| Veille 2026-10-05, n°9 : un optimiseur de gabarit borne les rollouts par candidat et garde un front de Pareto coût/succès | ⬜ adopté le 2026-10-05, outillage à faire (comparaison sur papier d'abord, aucun code téléchargé exécuté). Source : GEPA, ICLR 2026 oral, arXiv 2507.19457 (relu par les pairs) |
| Veille 2026-10-05, n°12 : coût en tokens par run résolu suivi en fonction du rang du run dans la série, par topologie | ⬜ adopté le 2026-10-05, outillage à faire (dépend de l'optimiseur et de n ≥ 10 par bras, non atteint). Source : Puppeteer, NeurIPS 2025, arXiv 2505.19591 (relu par les pairs) |
| Veille 2026-10-05, n°8 : routage de modèle par étape sous budget, mesuré comme un bras de l'optimiseur | ⬜ **à étudier** — règle conditionnelle (« si un routage par étape est un jour testé »), pas une mesure. Source : MTRouter (ACL 2026), ProgRouter (Findings EMNLP 2026), CASTER arXiv 2601.19793 (préprint) |
| Veille 2026-10-05, n°10 : ordonner les expériences d'optimisation (gabarit avant topologie, un seul facteur par bras) | ⬜ **à étudier** — principe de conduite d'expériences, aucune mesure. Source : MASS, ICLR 2026, arXiv 2502.02533 (relu par les pairs) |
| Veille 2026-10-05, n°17 : chantier long = sous-agents à contexte vierge avec digest écrit de passation | ⬜ **à étudier** — critère à vérifier à froid dans les briefs, texte intégral non lu. Source : Engram, arXiv 2603.21321, préprint non relu |
| Veille 2026-10-05, n°19 : topologie multi-agents d'un playbook décrite dans un schéma déclaratif versionné | ⬜ **à étudier** — lire le métamodèle avant tout schéma. Source : CEA-List, cea-05595790 (relu par les pairs) |
| Veille 2026-10-05, n°23 : protocoles de hand-off orchestrateur/sous-agents spécifiés en séquences de messages vérifiables | ⬜ **à étudier** — lire le papier complet avant toute règle. Source : ZipperGen, hal-05596574, préprint non relu |
| Veille 2026-10-20, n°4 : chaque hook PreToolUse de garde destructive déclare son comportement en cas d'échec (`onFailure: block` ou fail-open documenté) | ⬜ adopté le 2026-10-20, activation par hook sur arbitrage. État mesuré : 0 `onFailure` sur 11 settings de la flotte ; au hub, `guard_dispatch_pretooluse.py` est fail-closed sur stdin illisible et garde absente (l.14, l.238), fail-open documenté pour les autres gardes (l.71). Prérequis : Claude Code ≥ 2.1.295, poste en 2.1.263 (`claude --version`). Source : changelog Claude Code (doc officielle) |
| Veille 2026-10-20, n°11 : les garde-fous bloquants sont en PreToolUse deny, jamais en PermissionRequest allow ; un hook qui produit `updatedInput` est testé avec une entrée valide | ✅ constaté le 2026-10-20 : 0 hook `PermissionRequest` dans les settings de la flotte ; seul `guard_dispatch_pretooluse.py` traite `updatedInput`, en le REFUSANT quand il n'est pas fusionnable (l.331). Source : changelog Claude Code 2.1.300 (doc officielle) |
| Veille 2026-10-20, n°12 : tout `claude -p` du dispositif déclare ses outils autorisés ; aucun événement ne porte plus de 12 hooks prompt/agent | ⬜ adopté le 2026-10-20, écart ouvert : 0 hook prompt/agent sur la flotte (max 6 hooks command par événement) ; au hub, un seul des `claude -p` de `scripts/serve_wiki.py` déclare `--tools` (l.955), les autres lancent des skills sans liste d'outils. Correctif à arbitrer. Prérequis fork par défaut : ≥ 2.1.302. Source : changelog Claude Code (doc officielle) — **mis à jour le 2026-10-20** : ✅ les 9 `claude -p` de `serve_wiki.py` déclarent `--tools` (commit da3d27dd, test `tests/test_serve_wiki_claude_tools.py`) ; **exception arbitrée** : `valider` et `adopter` (avec `--dangerously-skip-permissions`) déclarent `--tools default`, les borner casserait l'application sur d'autres dépôts |
| Veille 2026-10-20, n°1 : part des tokens d'entrée des sous-agents issue de sorties d'outils déjà lues, mesurée à froid avant tout filtrage | ✅ mesuré le 2026-10-20 : médiane **2,8 %** (0,1-6,3 %) sur 10 transcripts de sous-agents, seuils fixés avant (< 10 % écarter, ≥ 25 % essai) → **pas de filtrage** ; `py scripts/mesure_redondance_sousagents.py` (commit 3c818163). Source : AgentDiet, FSE 2026 (relu par les pairs, statut non revérifié — DOI en 403) ; le chiffre publié n'est pas repris |
| Veille 2026-10-20, n°3 : signaler les briefs de sous-agent qui recopient le contexte parent, et ne durcir le hook de taille que si la recopie coûte des reprises | ⬜ outillé le 2026-10-20, **non démontré** : 0 % de recopie sur 24 briefs, aucun groupe comparable ; seuil fixé avant (≥ 30 % de lignes recopiées, +0,3 reprise/run, ≥ 10 briefs par groupe) ; `py scripts/mesure_recopie_briefs.py -n 300` pour élargir (commit f14b9a93). Source : PerspectiveGap, arXiv 2606.08878, préprint non relu |
| Veille 2026-10-20, n°5 : réglages `idleCompaction` / `autoCompactWindow` déclarés ou écartés avec raison, par projet | ⬜ adopté le 2026-10-20 : non déclarés sur la flotte (`grep autoCompact` sur les settings) ; poste en 2.1.263, réglage absent avant 2.1.296. Hub : activé le 2026-11-22 sur décision utilisateur (arbitrage `hub:auto-compact-2026-11-22`) : `autoCompactWindow` à 400000, abaissé à **250000** le 2026-11-27 sur demande utilisateur (source : clé `autoCompactWindow` de `.claude/settings.json`), consignes de conservation par le hook PreCompact `consignes_compaction.py` ; au-delà de 250k tokens, le hook `rappel_rotation_session.py` signale que l'auto-compaction n'a pas eu lieu (filet de sécurité). Les sous-agents héritent de cette fenêtre (doc Claude Code sub-agents, « Auto-compaction ») : effet de bord en arbitrage. `idleCompaction` non déclaré. Reste de la flotte : non déclaré, décision par projet. Source : changelog Claude Code (doc officielle) |
| Veille 2026-10-20, n°6 : chaque CLAUDE.md contient une section de commandes exécutables et une liste de limites (grep des titres) | ✅ adopté le 2026-10-20, appliqué le 2026-10-21 : 6/8 conformes au titre ; les 2 écarts sont corrigés — hub : section « Commandes » ajoutée en restant à 149 lignes (commit 3ac1b55d), VSCode : commande du test unique et section « Limites » (commit 4d8ecf7, poussé). Source : GitHub Blog (éditeur, non relu) |
| Veille 2026-10-20, n°13 : chaque agent qui délègue déclare la liste fermée des sous-agents qu'il peut lancer ; la profondeur de chaînage est bornée | ✅ liste fermée constatée : seuls `agent-supervisor` et `bmad-revue` portent l'outil `Agent` (`grep -n '^tools:' .claude/agents/*.md`). ⬜ profondeur : non mesurée, et la borne n'est **pas** dans la source citée. Source : docs Mistral Agents API (handoffs) |

**Alimentation** : le volet 2 de `veille-agentic` (docs providers) propose des entrées
`pratique` avec `regle_proposee` (candidate à devenir un critère ci-dessus) et
`action_corrective` (correctif flotte arbitrable). Une pratique passée `adopte` par
l'utilisateur est intégrée ici, et au scan si mesurable à froid.

## 7 ter. Structure d'un agent — référentiel : gabarit de mandat à 9 blocs

Structure validée par l'utilisateur le 2026-09-29 ; raisons, sources (avec leur nature :
doc officielle, billet, papier relu, préprint), limites, squelette et exemple rempli dans
[`docs/reflexions/gabarit-agent.md`](../../reflexions/gabarit-agent.md). Un critère de
PRÉSENCE mesure le texte du mandat, pas la qualité du comportement de l'agent ; la preuve
du comportement (3 à 5 briefs de référence rejoués) est proposée à part, non outillée.

| Critère | Mesure flotte |
| --- | --- |
| 1. Rôle : 1 à 2 phrases fonctionnelles (qui, pour qui, ce qu'il produit) | ⬜ (exige un jugement : la qualité d'un rôle ne se lit pas à froid) |
| 2. Objectif et fin : condition d'arrêt écrite, budget de temps, pas de `maxTurns` | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : titre de section d'arrêt/budget et absence de `maxTurns` dans l'en-tête ; présence, pas justesse de la condition |
| 3. Contexte et motifs : le pourquoi de chaque contrainte | ⬜ (exige un jugement) |
| 4. Outils : chaque outil de `tools:` décrit dans le corps ; ligne « Écriture : » si Edit/Write | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : chaque nom de `tools:` cité dans le corps, ligne « Écriture : » si Edit/Write ; la citation n'est pas une description juste |
| 5. Manière de travailler : consigne générale, sans plan pas à pas | ⬜ (exige un jugement : distinguer consigne et plan figé) |
| 6. Ton et format dits en positif | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : ligne ou titre commençant par « Ton » ; « dit en positif » exige un jugement, non noté |
| 7. Interdits courts et motivés | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : titre de section d'interdits ; « courts et motivés » exige un jugement, non noté |
| 8. Exemple de départ (première action ou brief type) | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : titre « Exemple » ou « Première action » ; la pertinence de l'exemple exige un jugement |
| 9. Rappel final : contrat de sortie et provenance en fin de texte | ✅ `structure_mandats_agents()` via `blocs_mandat()` (critère B11, noté, part des 6 blocs lisibles à froid) — nature : titre de contrat de sortie ET mention de provenance dans le dernier tiers du texte |
| Ouverture de persona classée, pour chaque agent, **fonctionnelle** (change le point de vue ou le ton) ou **décorative** ; test A/B sur 5 briefs réels avec et sans la phrase de rôle, avant tout retrait | ⬜ — non outillé, **non mesurable à froid** ; le test A/B n'a pas été joué, aucun retrait de persona ne se décide sans lui. Source : Zheng et al., *Findings of EMNLP 2024* (revue par pairs) — persona en system prompt sans effet sur la justesse factuelle ; chiffre non reproduit localement. Veille adoptée le 2026-10-01 |
| Longueur de chaque agent et position relative (ligne/total) de la clause Provenance et du contrat de sortie, mesurées à froid à chaque scan (pas à la main) ; seuil fixé après mesure locale du taux d'oubli du contrat de sortie par agent dans `runs.jsonl`, pas depuis le papier ; test de position : sur 3 runs par agent long, vérifier que le contrat de sortie est respecté — signal, pas preuve | ✅ pour la MESURE : `scan_projets.mesurer_structure_agent()` / `structure_agents()` (premier titre `Provenance` et premier titre `Contrat de sortie` / `Format de sortie`, `None` si absent), rendu par projet dans `projets-supervision.md` (« Structure des sous-agents »). ⬜ pour le **seuil** (aucun : le taux d'oubli du contrat par agent n'est pas lisible dans `runs.jsonl` aujourd'hui — information insuffisante) et pour le **test de position** (3 runs par agent long, jamais joué). Aucune restructuration d'agent n'en découle sans arbitrage séparé. Sources : IFScale, arXiv:2507.11538 (préprint) ; *Lost in the Middle*, arXiv:2307.03172 (TACL, revue par pairs). Veille adoptée le 2026-10-01 |

## 7 bis. Grille de maturité agentic — domaines, avec ce que le hub mesure

Source : **grille d'audit et standard de maturité agentic fournis par l'utilisateur le
2026-09-20**. Ce paragraphe ne duplique pas le § 7 (critères outillés, un par ligne) :
il répond à la question du commanditaire — *sur les domaines du standard, où en est ce
hub, et par quelle preuve ?* Chaque ligne a été **vérifiée dans le dépôt avant d'être
écrite** ; une preuve non retrouvée serait marquée comme telle plutôt que reconduite.

Marqueurs : ✅ mesuré à froid · 🔍 audité (relecture, pas de détecteur) · ⬜ non mesuré ·
N/A avec sa raison.

| Domaine du standard | État | Preuve dans ce dépôt |
| --- | --- | --- |
| § 4 Design des agents | ✅ | Gabarit de brief du § 2 ter d'`agent-orchestrator` : slots `UNCERTAINTY` et `QUALITY CRITERIA` + bloc de fin obligatoire (commit `e0369bb`) |
| § 9 Orchestration | ✅ | Fan-out plafonné à **≤ 4 sous-agents** (table des modes, `agent-orchestrator` § « Parallèle ») ; salle non convergente au-delà de **5× le p95 mesuré** refusée par `guard_convergence_salles.py` sur `convergence.py` ; terminaison étayée (`guard_terminaison_etayee.py`, commit `cada8a1`) ; `log_run.py` REFUSE un run `succes` dont une étape porte `etat: echec` ou `non-rendu` |
| § 11 Sorties structurées | ✅ | Bloc `STATUT / COMMIT / FAITS INFIRMÉS / INFORMATION INSUFFISANTE / NON FERMÉ` en dernières lignes de tout rendu de salle, exigé **par `agent_type`** (`general-purpose`) et non par heuristique de texte |
| § 12 Évaluation | ✅ partiel | `evaluation/jeu_reference.jsonl` — **235 cas** (`wc -l`, 2026-09-20), vocabulaire fermé `CLASSES` dans `evaluer_constats.py` (commit `cc15e1e`). Partiel assumé et écrit dans le script lui-même : « ni l'utilité d'un constat fondé, ni les **faux négatifs** » — un constat jamais émis n'est pas mesurable |
| § 13 Quality gates | ✅ | **16 entrées de hooks** dans `settings.json` sur 6 événements, dont **5 bloquantes** (`guard_destructive_git`, `guard_export_genere`, `guard_salle_skills`, `guard_service`, `guard_terminaison_etayee`) ; mutation testing appliqué aux gardes elles-mêmes (`TestEpreuveParMutation`) |
| § 15 Observabilité | ✅ partiel | `log_usage.py` apparie l'`agent_id` (session × horodatage) et enregistre le `modele` demandé et le `modele_resolu`. Les jetons des sous-agents d'arrière-plan restent un chantier — non clos ici |
| § 25 Taxonomie des erreurs | ✅ | Vocabulaire fermé `CLASSES = ("fonde-et-corrige", "non-fonde", "deja-resolu", "refuse-par-choix")` (`evaluer_constats.py`) + relecture **MAST** en 3 catégories imposée avant écriture du diagnostic (`agent-supervisor` § 3 ter) |
| § 18 Sécurité agentic | 🔍 | Skill et sous-agent `agent-securite`, classification **OWASP ASI01-10**. **Aucun test d'injection** : `tests/` n'en contient pas un seul (vérifié le 2026-09-20) — l'audit est une relecture, pas une épreuve |
| § 14 KPI | ✅ partiel | Mesuré par script sur `runs.jsonl` le 2026-09-20 : **167 succès sur 197 runs**, **121 reprises soit 0,61 par run**. L'acceptation humaine (quittance qui ne vaut que sous un nom de **personne**, `est_identite_non_humaine()`) a été instaurée la veille — trop récente pour avoir une série |
| § 8 Model routing | ⬜ | La politique est **écrite** (§ modèle d'`agent-orchestrator` : fan-out mécanique en haiku, revue en sonnet…) et `log_usage.py` a commencé à enregistrer `modele`/`modele_resolu` — mais aucun croisement modèle × tâche × reprises n'est encore rendu |
| § 23 Gouvernance | ⬜ → ✅ | **Devient ✅ avec le volet A de ce chantier** : `write_diagnostic.py` pose désormais `owner` et `echeance` (`vu_le` + `SEUIL_ECHEANCE_FINDING_JOURS`) sur tout constat écrit ou reconduit, et `point_du_jour.py` NOMME au démarrage ceux dont l'échéance est passée. Avant ce jour : aucun des 19 constats ne portait de propriétaire ni de date, et 11 attendaient dans cet état |
| § 3 Valeur métier | ⬜ | Le sous-agent `utilisateur-produit` existe et est invoqué, mais **aucun KPI métier** n'est journalisé : le dispositif mesure des runs, pas de la valeur livrée |
| § 6 RAG · § 7 Mémoire · § 16 Scalabilité · § 21 Résilience fournisseur | N/A | La flotte **n'est pas une usine d'agents en production** : c'est du développement *avec* des agents. Pas de corpus servi, pas de SLA, pas de charge à absorber. Voir la réserve ci-dessous — un N/A de domaine ne vaut pas N/A de toutes ses clauses |

### Réserve sur les N/A (issue de la table ronde du 2026-09-20)

Un domaine classé N/A ne rend pas sans objet **chacune** de ses clauses. Deux résidus
sont explicitement retenus, et un N/A posé sans les relire serait une sortie par le haut :

- **§ 8.3 — « ne pas agrandir la fenêtre de contexte comme substitut à un bon
  retrieval »** décrit exactement la *discipline de gestion des tokens* du hub (lire le
  bon étage d'abord, `runs.jsonl` par la fin, sous-agent pour toute sortie volumineuse).
  La clause reste **applicable détachée du RAG** : ce n'est pas du retrieval, c'est la
  même erreur de raisonnement.
- **§ 18 — attaques composées multi-agent (S18/S19, ACL 2026)** ne sont **PAS** sans
  objet pour un orchestrateur **en étoile à briefs en texte libre** : un brief est du
  texte non contraint qui traverse plusieurs agents. Le point est **à instruire**, il
  n'est ni mesuré ni écarté.

### Ce qui n'est PAS adopté de la grille (règle négative)

Le **barème 0-4 par domaine et le score /100** de la grille fournie ne sont **pas
adoptés**. Raison : un niveau attribué à dire d'expert est un **jugement de préférence**,
et un jugement de préférence ne vaut pas critère — règle déjà inscrite au § 7 sur la
source `compar:IA` (arXiv:2602.06669, quatre confondants : longueur, format, préfixe,
sycophantie). Un score global agrège en outre des domaines N/A avec des domaines mesurés
et produit un chiffre qu'aucune commande ne reproduit, ce que R6 interdit. Ce qui est
retenu de la grille, c'est sa **structure de preuve** — preuve, risque, impact,
recommandation, propriétaire, échéance — dont le volet A rend les deux derniers champs
effectifs.

---

## Référentiel d'évaluation v3 (kit « Évaluation des pratiques »)

Barème 3 arbitré le 2026-09-29 (« ils sont notés ») : B gagne B11, structure des mandats
d'agents (§ 7 ter) ; rien d'autre ne change, une note v2 se recalcule sans B11
(`evaluation_agentic.globale_sans_ajouts`). Choix d'UN critère composite gradué plutôt
que 6 critères binaires : 6 critères auraient pesé 6/16 = 37,5 % de B sur une seule
pratique, un critère pèse 1/11 = 9 %. Sans définition d'agent : « non applicable »,
hors moyenne. Mesure de PRÉSENCE du texte, pas du comportement de l'agent.
Arbitré le 2026-09-28 (barème v2). 23 critères par projet, en deux référentiels,
chacun détecté par une fonction de `scripts/detection_generique.py` (C1 : le ✅ nomme
cette fonction) ; les textes pédagogiques complets (définition, ce qu'on regarde,
pourquoi, ce que la note permet / ne permet pas de conclure) sont les docstrings de ces
fonctions, rendus dans l'onglet « Référentiel » de `docs/evaluation-agentic.html`.
Liste générée depuis `evaluation_agentic.BAREMES` le 2026-09-28, pas écrite à la main ;
renumérotée le 2026-09-29 dans l'ordre de lecture arbitré (groupes de
`detection_generique.GROUPES`, codes attribués dans cet ordre — lot 9).

### A — Pratiques de développement (13)

| Groupe | Code | Critère | Mesure | Source publique |
| --- | --- | --- | --- | --- |
| Besoin et conception | A1 | Backlog présent et user stories bien formées | ✅ `epics_us_bien_formees()` | Scrum Guide 2020, « Product Backlog » ; B. Wake, 2003 (grille INVEST) |
| Besoin et conception | A2 | Critères d'acceptation | ✅ `criteres_acceptance()` | D. North, « Introducing BDD », 2006 |
| Besoin et conception | A3 | Décisions de conception tracées | ✅ `decisions_conception_tracees()` | M. Nygard, « Documenting Architecture Decisions », 2011 ; adr.github.io |
| Développement | A4 | Traçabilité de la demande au livrable | ✅ `tracabilite_demande_livrable()` | Conventional Commits, pied « Refs » ; GitHub/GitLab, « closing keywords » |
| Développement | A5 | Code documenté | ✅ `code_documente()` | PEP 257 |
| Développement | A6 | Analyseur statique configuré | ✅ `linter_configure()` | Google, « Software Engineering at Google », chap. 20 |
| Développement | A7 | Revue avant intégration par une autre personne | ✅ `revue_avant_integration()` | Google Engineering Practices, « Code Review » |
| Développement | A8 | Hygiène de sécurité de base | ✅ `securite_base()` | OWASP Top 10, A07 ; GitHub, « secret scanning » |
| Tests et livraison | A9 | Tests automatisés | ✅ `tests_automatises()` | Google, « Software Engineering at Google », chap. 11 |
| Tests et livraison | A10 | Tests et code évoluent ensemble | ✅ `co_evolution_tests()` | K. Beck, « Test-Driven Development by Example » ; DORA, test automation |
| Tests et livraison | A11 | Mesure de couverture configurée | ✅ `couverture_configuree()` | documentation coverage.py, Istanbul, JaCoCo |
| Tests et livraison | A12 | Résultat final exercé par le canal de l'utilisateur | ✅ `test_artefact_reel()` | M. Fowler, « TestPyramid » ; « Broad Stack Test » |
| Tests et livraison | A13 | Intégration et livraison continues | ✅ `integration_continue()` | DORA, « Continuous integration », « Continuous delivery » |

### B — Pratiques agentic (11)

| Groupe | Code | Critère | Mesure | Source publique |
| --- | --- | --- | --- | --- |
| Cadrer | B1 | Cadre agentic versionné | ✅ `cadre_agentic_versionne()` | Anthropic, « Claude Code best practices » ; agents.md |
| Cadrer | B2 | Gestion des prompts comme des artefacts — note fondée sur des déclarations | ✅ `gestion_prompts()` | OpenAI, « Evals » ; Anthropic, « Create strong empirical evaluations » |
| Cadrer | B3 | Politique de modèle et d'effort déclarée — note fondée sur des déclarations | ✅ `politique_modele_effort()` | Anthropic, « Choosing a model » |
| Borner | B4 | Garde-fous et réversibilité du travail des agents | ✅ `garde_fous_agentic()` | OWASP Top 10 for Agentic Applications, « excessive agency » ; Anthropic, « Claude Code security » |
| Borner | B5 | Niveau d'orchestration agentic (échelle à 5 niveaux) — note fondée sur des déclarations | ✅ `niveau_orchestration()` | Anthropic, « Building effective agents », 2024 |
| Exécuter | B6 | Solution agentic maîtrisée (critère conditionnel : « non applicable » sans dépendance LLM) | ✅ `solution_agentic_maitrisee()` | OWASP Top 10 for LLM Applications, LLM01, LLM05, LLM10 |
| Exécuter | B7 | Blocages du dispositif agentic tracés | ✅ `blocages_traces()` | Google SRE Book, chap. 15, « Postmortem Culture » |
| Livrer et valider | B8 | Conformité des résultats à la demande — note fondée sur des déclarations | ✅ `conformite_resultats()` | DORA, « change failure rate », par analogie |
| Livrer et valider | B9 | Validation humaine tracée après livraison | ✅ `validation_humaine_tracee()` | Scrum Guide 2020, « Definition of Done » ; ISO/IEC 25010, adéquation fonctionnelle |
| Améliorer | B10 | Amélioration continue du cadre agentic | ✅ `amelioration_continue()` | Anthropic, « Claude Code best practices » : faire évoluer CLAUDE.md ; Scrum Guide 2020, « Sprint Retrospective » |
| Structurer les agents | B11 | Structure des mandats d'agents (critère conditionnel et gradué : « non applicable » sans définition d'agent ; mesure la présence du texte, pas le comportement) | ✅ `structure_mandats_agents()` | Anthropic, « Prompting best practices » ; Liu et al., « Lost in the Middle », TACL 2024 |

Hors notation, relevant d'un audit : qualités I/N/V/E d'INVEST (A1), maîtrise réelle
d'une solution embarquant un LLM (B6). Les anciens axes propres au hub (reprises, refus
de gardes, salles, tokens) sortent du référentiel : bloc « dispositif » informatif, jamais
noté.

---

## Sources

- DORA capabilities : [dora.dev/capabilities](https://dora.dev/capabilities/) (continuous delivery, test automation, trunk-based…)
- OWASP ASVS 5.0 : [owasp.org/www-project-application-security-verification-standard](https://owasp.org/www-project-application-security-verification-standard/) · SAMM : [devguide.owasp.org…/samm](https://devguide.owasp.org/en/11-security-gap-analysis/01-guides/01-samm/)
- Diátaxis : [diataxis.fr](https://diataxis.fr/) (tutorials / how-to / reference / explanation + qualité fonctionnelle vs profonde)
- Cagan, 4 risques de discovery (*Inspired*) · Torres, Opportunity Solution Tree : [productcompass.pm](https://www.productcompass.pm/p/what-exactly-is-product-discovery)
- DAMA-DMBOK dimensions qualité : [dama.org](https://dama.org/learning-resources/dama-data-management-body-of-knowledge-dmbok/) · [DDQ research paper (DAMA-NL)](https://dama-nl.org/wp-content/uploads/2020/09/DDQ-Dimensions-of-Data-Quality-Research-Paper-version-1.2-d.d.-3-Sept-2020.pdf)
- Pratiques agentic : [docs Claude Code](https://code.claude.com/docs) · [Anthropic — building effective agents](https://www.anthropic.com/research/building-effective-agents) · [OpenAI platform — agents](https://platform.openai.com/docs/guides/agents) · [docs Mistral](https://docs.mistral.ai/) — surveillées par le volet 2 de `veille-agentic`

- **Non-trouvaille inscrite quand même** : `compar:IA` (arXiv:2602.06669) — PDF ouvert le 2026-09-19, **sections visibles seulement**. Jeux de données publics de prompts francophones et de préférences appariées, classement Bradley-Terry. Aucune action corrective : la seule chose transposable est la règle négative du § 7 ci-dessus
- Trouvailles de veille adoptées le 2026-09-19 : « Lost in Simulation » (utilisateurs simulés par LLM, jusqu'à 9 pts d'écart) · mutation testing scopée (mutmut `--paths-to-mutate`, Stryker `thresholds.break`) · hook `Stop`/`SubagentStop` à code 2 et `stop_hook_active` (docs Claude Code) · `actions/upload-artifact` + `if-no-files-found: error` · ruff `PT` (flake8-pytest-style) · `vulture` · agent déclaré non instrumenté
- **Constat, pas règle** : `copybara` (Google) est la référence attendue pour « correctif appliqué à la copie générée au lieu de la source ». Lecture faite le 2026-09-19, **il ne documente pas de garde de divergence comparable à `export_agentic.py --check`** : le dispositif maison est déjà en avance, aucune règle n'est à inscrire. `OpenFastTrace` (traçabilité exigence↔test cassant la CI) reste pertinent pour les dépôts porteurs de vraies user stories (VSCode1/VSCode2), **sans objet pour le hub qui n'en a pas** — non instruit, dépendance Java 17 à mettre en regard d'un coût d'entrée estimé ~2 h

## Gouvernance de ce référentiel

Ce document est la **cible** ; le scan et les audits sont la **mesure** ; l'écart entre
les deux alimente les findings du superviseur (`pratique-*`), arbitrés puis appliqués via
`evolution-flotte`. Réviser ce référentiel quand la veille (`veille-agentic`) détecte une
évolution des sources (ex. ASVS 5.x, révision DMBOK).
