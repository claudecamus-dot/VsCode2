# Point de reprise — 2026-11-19 (stories 3.6 à 3.9 fusionnées, suite complète ROUGE puis 2 régressions corrigées)

Demande utilisateur : « finalise les travaux de l'entretien libre » (stories 3.6 à 3.9, texte et AC dans
`_bmad-output/planning-artifacts/epics.md`, ignoré par git ; contexte dans
`.claude/triage/2026-11-16-revue-enregistrement-transcription.md`).

## État réel

- `main` = 5e79f4f (local, **NON poussé**). Fusions `--no-ff` : 7426ea1 (3.8), e9ae20f (3.6), d10237b (3.7), a8a81cf (3.9),
  puis e076a68 (3.6, test) et 5e79f4f (3.7, test). Commits locaux non poussés aussi : 06baac4, d828f22.
- Commits par story : 3.6 fcf1c41 · 9399388 · edcea98 | 3.7 2de1388 · 7146e83 · 2a120fa | 3.8 9d89be0 | 3.9 8a96add.
- Site 8020 relancé le 2026-11-18 18:51 (PID 34456, journal `%TEMP%\uvicorn_dev_8020_20261118_185134.log`), « FRAIS » à ce moment.
  Il a été relancé AVANT les deux commits de test (edcea98, 2a120fa : tests seuls, aucun code `app/` changé) — pas de nouveau relancement requis.
  Pas de changement de schéma, `data/app.db` intacte.
- Run `en-cours` ouvert au journal le 2026-11-18 (« corriger les constats arbitrés des revues 3.6/3.7 ») : À SOLDER.

## Suite complète sur a8a81cf (3 h 32 min 18 s) — commande : pytest -q, log `C:/tmp/full_merge/full.log`

13 failed, 2654 passed, 1 skipped, 2 xfailed, 55 errors. Tri (chaque ligne = commande de rejeu seul → résultat) :

| Test / fichier | Sur d828f22 | Sur main fusionné | Verdict |
| --- | --- | --- | --- |
| `test_alerte_no_speech_s21` (6 échecs) | 20 passés | échoue (3.7) | CORRIGÉ 2a120fa : bouchon node sans `sourceAvert` (variable ajoutée par 3.7). Rejeu fusionné : 20 passés. **Non prouvé** par un test rouge sans le correctif ; la variable existe bien dans la fermeture réelle (lecture de code, pas de vérif navigateur). |
| `test_interview_segment_jobs` (2 échecs + 1 erreur) | 41 passés | échoue (3.6) | CORRIGÉ edcea98 : tests périmés (3.6 garde les jobs jusqu'au confirm, arbitré) ; l'erreur était du bruit de teardown. Rejeu fusionné : 41 passés. |
| `test_mission_trame_flow::test_export_pptx_renders_cleanly_in_a_real_engine` | ERREUR (setup) | échoue | PRÉEXISTANT, hors stories. Cause non relevée (moteur de rendu ?). |
| `test_e2e_enregistrer_sans_attendre::test_enchainer_un_entretien_apres_un_entretien_aux_tranches_failed` | échoue (`FileNotFoundError`) | échoue | REJOUÉ SEUL sur 5e79f4f : 1 passé (48,4 s) → le rouge sur la base venait du worktree incomplet. (Hypothèse initiale : probablement un fichier non suivi absent du worktree jetable `C:/tmp/wbase` — non vérifié. À rejouer sur d828f22 DANS le dépôt principal (ou worktree avec fichiers non suivis). |
| `test_kpis_risques` (53 erreurs setup `PermissionError`) | — | 53 passés seul | Bruit (verrou de fichier sous suite longue). |
| `test_e2e_parcours_utilisateur`, `test_e2e_story_36::test_e3…`, `test_e2e_micro_retry` | — | passent seuls | Sensibles à la charge. |
| `test_e2e_premiers_clics::test_lancer_le_tour_de_table_depuis_la_fiche` (ERROR suite) | — | NON REJOUÉ seul | REJOUÉ SEUL sur 5e79f4f : 1 passé (39,8 s). |
| `test_e2e_premiers_clics::test_le_formulaire_de_connexion_connecte` | — | 1 échec (fichier seul), bruit Edge `LoadEnclaveImageW 577` | REJOUÉ SEUL sur 5e79f4f : 1 passé (27,9 s). |

Rejeu fusionné après correctifs (5e79f4f) : `test_alerte_no_speech_s21` 20 passés, `test_interview_segment_jobs` 41 passés ;
`test_enregistrement_libre_jobs_et_confirmation` 17 passés ; `test_story_36_lacunes` 27 passés + 1 ERROR
(`test_ac363_confirmation_incomplet_seulement_pour_un_fichier_rattache`, probable bruit de teardown) qui PASSE SEUL (1 passé, 3,9 s).
Log `C:/tmp/merge_fix.log`.

**La suite complète n'a PAS été rejouée sur 5e79f4f** : elle est rouge sur a8a81cf, les 2 régressions sont corrigées,
mais rien ne prouve encore « suite verte ». Ne pas écrire « livré » avant.

## À faire, dans l'ordre

1. FAIT : les 3 e2e restants passent seuls sur 5e79f4f (log `C:/tmp/e2e_trois.log`). Reste le seul rouge non expliqué : `test_export_pptx_renders…` (préexistant).
2. Décider : rejouer la suite complète sur 5e79f4f (≈ 3 h 30, sous-agent, un seul pytest) ou cibler par `git grep -l` des modules
   touchés (les 4 stories : interviews_*.py, audio_transcribe.py, audio_file_jobs.py, interview_segment_jobs.py, mission_backups.py,
   tri_position.py, record_libre.html, rec_*.js, autosave.js). Recommandé : cibler d'abord, suite complète ensuite.
3. Validation à l'écran PAR L'UTILISATEUR sur http://127.0.0.1:8020 (Ctrl+F5) : fiche libre, revue de retranscription, finalisation
   de mission (nom de l'entretien dans le bandeau), enregistrement libre (brouillon par onglet, alertes micro), aperçu live.
4. Solder le run `en-cours` : `py .claude/orchestration/log_run.py --solde "<horodatage du run>" en-attente-validation "<note>"`
   (jamais `succes` avant le « OK » utilisateur) ; un run par story (3.6-3.9) ; mettre à jour `epics.md` et le fichier de triage.
5. Push seulement sur accord explicite, puis `gh run watch` (CI).
6. Nettoyage APRÈS validation : `git worktree remove` C:/tmp/w36 w37 w38 w39 **et C:/tmp/wbase** ; supprimer les branches
   feat/s36-lacunes-visibles, feat/s37-client-libre, feat/s38-nettoyage-serveur, feat/s39-moteur-robuste (fichiers non suivis à
   regarder avant : bt*, logs, recordings…).

## Arbitrages utilisateur déjà rendus (ne pas redemander)

- 3.6 : tous les constats ; jobs de tranche gardés jusqu'au confirm, prédicat = `still_ko`, nom de l'entretien dans le bandeau.
  Revue du 2026-11-18 : recompte accepte `mission_id` NULL (corrigé) ; jobs gardés = pas de défaut (testé).
- 3.7 : bloquants + majeurs + identité + mineurs ; libellés « micro coupé » / « son n'a pas pu redémarrer » gardés ; `rev` sans schéma.
  Revue : F1-F4 corrigés (retrait du battement au `pagehide`, `VIVANT_MS` 90 s, `rev` non écrasé, date d'identité) ; constats 5-7 LAISSÉS.
- 3.8 : NULL en premier ; `kind` obligatoire partout ; B-14 clos sans changement. Rang d'affichage des tranches de
  `mission_backups.lister_backups` (« 1/2 », « 2/2 », tranche sans position « — », `nb_tranches` sans elle) GARDÉ ; « — » vs « ? » et
  inclusion dans `nb_tranches` NON tranchés.
- 3.9 : majeurs + mineurs ; plafond strict rétabli.

## Non traité, à garder en tête

- Revues = UN relecteur chacune, sans les couches parallèles de `bmad-code-review`, sans lecture des tests : hypothèses.
- 3.8, constats bas : défaut `kind=KIND_TOUS` de l'endpoint de statut, colonne `kind` nullable, 422 si un futur rendu oublie `segment_kind`.
- 3.9, constats bas : verrou `_ACQUISITION_PERMIS_LOCK` dans `_etendre` (non lu ailleurs), attente max 2× la borne dans `_get_model`.
- 3.6 : le test du confirm qui SUPPRIME les jobs n'a pas été relu ; `test_major1_flux_nominal_par_l_etape_2_les_jobs_survivent_jusqu_au_confirm`
  existe dans `tests/test_story_36_lacunes.py:222`.
- Preuve P1 faite par mutations à marqueur des exécuteurs, PAS par `scripts/preuve_p1.py`. Marqueur absent vérifié sur 3.6, 3.7 ;
  non revérifié sur 3.8 (9d89be0) depuis son commit.
- Reliquat supervision/wiki non commité (`.claude/supervision/*`, `docs/wiki*`) hors sujet ; `TODO.md` non commité.
- Hook SessionStart : veille agentic périmée (> 25 j) ; 8 runs sans verdict (le plus ancien 20261105T120124-42114c) ;
  5 runs à solder (EH-1, w9, SP-1, commits de dev du TODO, CR-23..27).

## Incidents de la séance (à ne pas reproduire)

- Un exécuteur a committé après un pytest rouge (chaînage inconditionnel) : exiger « commit seulement si exit 0 ».
- `grep -rn` sur `app/` + `tests/` d'un worktree > 120 s (fichiers non suivis lourds) : utiliser `git grep`.
- Mutations posées en place faute de copie rapide (`.mypy_cache`) : restaurées et vérifiées.
- Mes suites « clés » vertes (109 tests) ne couvraient pas les fichiers qui citent les modules touchés : 2 régressions vues seulement
  par la suite complète. Après un merge, rejouer `git grep -l <module>` des fichiers touchés, pas seulement les fichiers neufs.
- Un exécuteur a lancé un 2e pytest en parallèle (base distincte) malgré la consigne : résultat identique, mais à ne pas faire.
- Un worktree jetable sans fichiers non suivis (`C:/tmp/wbase`) donne des faux rouges (`FileNotFoundError`) : comparaison à d828f22 invalide pour ce test.

## Mise à jour 2026-11-19 (après push et suite complète sur 5e79f4f)

- Push fait (main = 5e79f4f) ; CI #80 verte (Linux `test` 23m36s, `test-windows` 3m55s).
- Suite complète locale sur 5e79f4f, `pytest -q -rfE`, log `C:/tmp/full2/full.log` : 4 failed, 2713 passed, 5 skipped, 2 xfailed en 1:39:54, exit=1.
- Échecs : `test_export_pptx_renders_cleanly_in_a_real_engine` (préexistant, environnement du lanceur supposé, non prouvé) ;
  3 e2e (`test_e2e_enregistrement_libre` x2, `test_e2e_parcours_donnees::test_recommandations_…`) REJOUÉS SEULS : 3 passés
  (66,99 s ; 56,93 s ; 35,69 s ; log `C:/tmp/full2/rejeu.log`) → sensibles à la charge, pas de régression établie.
- Reste inchangé : validation écran utilisateur, solde des runs, nettoyage des worktrees, arbitrages ouverts.
