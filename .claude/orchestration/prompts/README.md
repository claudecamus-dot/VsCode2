# Sub-agent brief templates (versioned prompts)

The hub's sub-agent briefs ARE its prompts. Until 2026-09-29 they were retyped by hand in a
temp scratchpad for every run (`salles7_commun.md`, `lot2_bascule_brief.md`,
`correctifs_hub_commun.md`...) and lost at session end — never compared, never improved.
These templates were extracted from those real briefs; the orchestrator starts from one,
fills the `{{placeholders}}`, and writes only the task-specific part by hand.

| Template | When |
| --- | --- |
| `parallel-common.md` | common rules file shared by N executors running at the same time in one repo |
| `executor-lot.md` | one executor lot (implement + test red/green + mutant + scoped commit) |
| `review-room.md` | read-only review / deliberation room (changes no file) |
| `fleet-propagation.md` | apply a hub change to ONE fleet repo (evolution-flotte playbook) |
| `user-simulation.md` | `utilisateur-produit` walk-through of a fleet product |
| `reaudit.md` | per-project re-audit of the dimensions at `moyen` (writes ONE audit JSON; closed statut vocabulary checked by command) |
| `sentinelle-hygiene.md` | HUB-ONLY (not in the kit while the concurrency cap is in phase 1; user arbitration 2026-11-03): read-only `hygiene-machine` sentinel for a group of >= 3 simultaneous agents or >= 2 worktrees (story 15.25; counts inside the cap; plan rules in the hub's `agent-orchestrator/references/concurrence-sentinelle.md`) |
| `review-voice.md` | read-only review voice of ONE diff (story 23.9): carries a CLAIMS block generated from the diff; reuses the writer's `resume.json` at the same HEAD, refuses it as stale at another |
| `fix-pass.md` | one writer fixing the listed review findings (story 23.9): CLAIMS block generated from the diff, red/green/mutant per finding |

Rules:
- The `gabarit` id journaled in `runs.jsonl` (field `gabarit`, read by `optimiseur.py`) is the
  template's file basename without `.md` (e.g. `executor-lot`), same as the `GABARIT :` line.
- Every template carries the mandatory clauses of `agent-orchestrator` SKILL.md § 2 ter
  (FAITS TRANSMIS, CIBLE ÉNUMÉRÉE, SendMessage `main` affordance, UNCERTAINTY, QUALITY
  CRITERIA, PROVENANCE, foreground-only, marked mutants, structured end block).
  `tests/test_prompt_templates.py` fails if one is lost. Each template also carries a stable
  line `GABARIT : <file name without .md>` right after its title: the hook journals it
  (`taille_briefs.jsonl`, field `gabarit`) and the scan counts general-purpose briefs with
  neither a gabarit nor a size (warning only). Keep the line when instantiating a template.
- `{{budget_minutes}}` / `{{writing_minutes}}` (review-room): read `classes.<class>.budget_min` in the
  generated `.claude/supervision/budgets_classe.json` (classes `1`, `2`, `2b`, `3`; 2 x the measured
  class median, rewritten at each scan by `scan_transcripts.py` when `convergence.py` is present, never
  hand edited; a missing file or class falls back to `BUDGETS_CLASSE_DEFAUT` of `convergence.py`), then
  apply the load multiplier and the floor of `agent-orchestrator/SKILL.md` § 2 ter « BUDGET »; no
  template carries a literal budget, except review-voice (next bullet).
- `{{excluded_paths}}` (parallel-common): paths the executors must not write, one `EXCLUS:` line distinct from
  `PERIMETRE ECRIT:`; `aucun` if nothing is excluded. A declared slot, so `rejouer_suites.instancier_brief`
  (strict, story 29.4) refuses a brief rendered without it.
- Review voices (`review-voice.md`): the ONE literal budget of the folder is its line `BUDGET : 45 min`
  (2 x measured p90 22.7 min); `bmad-revue.md` points to it, never restates it. Route voices to the
  `bmad-revue` agent (`subagent_type: bmad-revue`, mandatory: `instancier_brief` refuses the brief without it), not
  `general-purpose` (over 45 min: 3.8 % against 12.1 %; replay `py scripts/mesure_voix_revue.py`).
- Brief wording rules enforced by hooks (`PERIMETRE ECRIT:` paths only, `EXCLUS:` on its own line, non-modification
  directive + source in the same paragraph, relayed reports last) are written in `parallel-common.md`.
- `{{max_tool_calls}}`: the size ceiling of the brief, in tool calls (line
  `TAILLE : ≤ {{max_tool_calls}} appels d'outils ; au-delà, rendre un partiel`). Provisional
  default 16 (p90 of 25 delegations, usage.jsonl 2026-10-02); `review-room.md` declares
  `BUDGET :` instead. `guard_brief_source_primaire.py` warns (never blocks) when a
  general-purpose brief has neither line (anywhere in the brief, after a separator).
- Veille R1 R3 R4 (adopted 2026-10-02). R1 stable prefix first: no placeholder on the first
  line, stable clauses before `## This run`. Indicator: identical leading characters between
  two successive briefs of one template; template-only proxy (chars before the first `{{`)
  measured 2026-10-02 (`C:/tmp/lr_prefix.py`, find("{{")) before → after: executor-lot 2 → 1484, parallel-common 2 → 2086,
  review-room 16 → 988, fleet-propagation 22 → 1646, user-simulation 32 → 1216.
- `{{effort}}` (R4, executor-lot/parallel-common): fait simple | comparaison | recherche
  complexe (Anthropic multi-agent research blog — lab blog, juge et partie). Indicator:
  run duration vs p90 10.9 min (`convergence.py --historique`). `{{base_sha}}`: commit
  of local main the orchestrator's `git worktree add` started from.
- `{{output_path}}` (R3, review-room): optional out-of-repo file for a bulky report; the room
  returns ≤ 600 tokens + the path. Indicator: tokens returned per room, 5 rooms before/after.
- NON-REGRESSION and MUTATION PROOF (executor-lot, adopted 2026-10-03, neural test 20 agents):
  replay every suite found by `grep -rl "<basename>" tests/`; every "corrigé/testé/couvert"
  claim quotes a seen-red mutation on a copy. Indicator fixed before: share of executor
  reports with a quoted seen-red mutation (0/5 Sonnet standard, 4/5 improved brief) and
  suites replayed (0/5 vs 5/5). Locked by `tests/test_prompt_templates.py`.
- `{{postconditions}}` (executor-lot, finding `prompts:executor-lot` 2026-10-06): project-specific
  post-conditions appended to the always-present default set (no `# MUTANT:` marker on committed
  code, `git diff --cached --name-only` within the partition, JSON reloaded with original encoding).
  `reaudit.md` carries the closed statut vocabulary check. Locked by `tests/test_prompt_templates.py`.
- `{{adversarial_cases}}`, `{{decisions_before_code}}`, rendered-output post-condition (executor-lot,
  e2e plan 2026-10-24, controls 1/6/7): hostile inputs agreed before code (`none: <reason>` to leave
  empty), spec options settled before the writer starts (`none` allowed), render looked at before
  the first commit. Indicator: median fix/feat (`scripts/indicateur_iterations.py --depuis 7be6942c`).
  Locked by `tests/test_prompt_templates.py`.
- `{{story}}` (executor-lot, story 7.6, FR30, 2026-10-25): the story id of the lot as in `epics.md` (`7.5`, not `07.5`
  nor `AC7.5.1`), filled by the orchestrator. Empty = the writer starts nothing and writes to `main`
  (`Information insuffisante`); the commit ends with `Refs: <story id>` before the attribution line.
  No mechanical check of `Refs:` against `epics.md` yet. Locked by `tests/test_prompt_templates.py`.
- Improve a template HERE (a commit = a revision) when a run shows a brief gap, instead of
  patching the scratchpad copy. Evaluation set (story 25.10, hub-only, not in the kit):
  `.claude/orchestration/evals/taches.json` (replayable tasks drawn from real fleet failures),
  `holdout.json` (never read by an optimiser) and `comparer.py` (paired comparison: bootstrap
  interval and exact McNemar). `.claude/orchestration/optimiseur_gabarits.py` (story 25.11)
  compares two template versions on it (« changer / garder / non significatif »); a campaign runs
  only once its displayed cost is agreed. The clauses stay locked by `tests/test_prompt_templates.py`.
- Kit source: after editing, `py .claude/dispositif/export_agentic.py` then `--check`.
- Fixed lines (no new slot) in executor-lot, e2e plan controls 2-5, 2026-10-25: red run kept + `replay.sh`
  (missing = `partiel`), Windows/Unicode grep checklist (rule 5), git hygiene post-conditions
  (`git status --porcelain`, `git stash list`, forbidden commands), one bypass attempt per guard
  (rule 4). Locked by `tests/test_prompt_templates.py`; indicator unchanged (see the synthesis doc).

- SLOW COMMANDS (executor-lot, adopted 2026-10-29, retro of the integration agent): the harness backgrounds any command past ~180 s and an agent cannot wait on it. Replays are split by test file with timeout <= 170000, at most 8 suites per agent; suites known to exceed 150 s are named SLOW in the brief and replayed by the orchestrator.
- `{{hygiene}}` (executor-lot, story 15.21, finding 2026-10-28: agent residues, `C:\zz_out` left at a drive root): clause 11 HYGIENE of the orchestrator SKILL, filled by the orchestrator with the agent id (`{{lot_name}}`); closed slot set pinned in `tests/test_prompt_templates.py`. Final report line parsed by `scripts/analyser_ligne_hygiene.py`.
- Clause 11 carried by executor-lot only (story 15.21, round 3 review): `parallel-common.md` is a common-rules file that executor-lot briefs make the agent read FIRST (`{{common_rules_file}}`), so its agents get the clause through executor-lot; `fleet-propagation.md` briefs one agent on a TARGET repo outside this hub (its own basetemp rule `C:/tmp/<lot>/bt`), so the hub clause is not extended there; extending it is a separate decision. Read before writing: both files, no HYGIENE text in either.

- Closure in a target (story 15.20): the kit ships `tmp_lot.py`, `worktree_borne.py` and `purge_tmp.py` (library of `tmp_lot.py`); `cloture_lot.py`, `entretien_poste.py` and `surveillance_poste.py` stay hub-only (reasons: `SCRIPTS_POSTE_HUB_ONLY` in `export_agentic.py`). The `--basetemp C:/tmp/<lot>/...` clause of the briefs applies unchanged in a target.

- `{{claims}}` (review-voice, fix-pass, story 23.9): never typed; `rejouer_suites.instancier_brief(template, slots, ref, cwd)` generates it from `git diff <ref>` (files, +/- counts, added functions; an empty diff yields `CLAIMS: none`). `rejouer_suites.py` writes `<lot>/resume.json` with the full HEAD; `--reutiliser-resume <file>` reuses it at the same HEAD (no replay) and refuses it (exit 2) as stale or invalid. Locked by `tests/test_review_templates_s239.py`.

- End-block HYGIENE model (story 26.5, retro 2026-11-26: 418 form blocks of `guard_terminaison_etayee`): every template ends with a copyable `HYGIENE: dossier=C:/tmp/<id-agent> | supprimé=oui/non (+raison) | processus_restants=<n>` line after its STATUT/COMMIT block (executor-lot, at its byte ceiling, carries it through its `{{hygiene}}` slot) (parsed by `scripts/analyser_ligne_hygiene.py`). Locked by `tests/test_petits_correctifs_s265.py`.
