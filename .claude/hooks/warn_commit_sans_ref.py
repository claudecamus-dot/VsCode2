r"""WARN when a `git commit` message cites no demand; BLOCK it for an orchestrated lot commit.

Block rule (proposal #9 of analyse-debit-2026-11-16, accepted by the user): a
`git commit` whose message carries a `Review-rounds:` trailer line (the mark of an
orchestrated lot commit, see the orchestrator's writer brief, line "Commit:") but
NO `Refs:` trailer line whose value, on that same line, holds an alphanumeric run
of 2+ characters (`Refs: -`, `Refs: x`, an empty `Refs:` do not count) is DENIED
(PreToolUse JSON `permissionDecision: deny`, the hub's convention, merged by
guard_dispatch_pretooluse.py). Why: only 61 of 235 stories were cited by a `Refs:`
trailer, so throughput per story could not be measured. A ticket pattern (`#12`,
`story 1.2`) elsewhere in the message does NOT satisfy the block: only a `Refs:`
trailer does. Every other commit keeps the warn-only behaviour below.
The message read for the block: every `-m`; the heredoc bodies of the command
(`-m "$(cat <<'EOF' ... EOF)"`, `<<EOF`, `<<"EOF"`, and `-F -` fed by a heredoc);
the `-F <file>` read relative to the commit's REAL directory (payload `cwd`, then
`cd X &&` / `git -C X`); `--trailer` values; the message reused by `--amend`
without -m/-F (HEAD) or by `-C/-c <commit>` (`git log -1 --format=%B`, bounded 10 s).
Message UNREADABLE (stdin without heredoc, editor, missing file, git log failure)
AND the command text contains `Review-rounds` -> DENY. Unreadable without that
word -> fail-open as before. Known limit: a `-F` file created by the same command
(`printf ... > m.txt && git commit -F m.txt`) is not on disk yet: unreadable, so
denied only if `Review-rounds` appears in the command text.
FAIL-OPEN kept: unreadable stdin/payload or any internal error -> no block, exit 0.

Why: the hub scores 2/10 on `tracabilite_demande_livrable` (0.02 of commits cite
a demand, measured 2026-09-29) although it works on demand: finding cibles
(`<projet>:<slug>`), BMAD stories, run timestamps. The commit messages simply
never cite them. Convention (agent-orchestrator SKILL.md, brief section): every
commit message ends with a trailer `Refs: <cible|story|run>`.

Accepted as "cites a demand":
- a `Refs:` trailer line with a non-empty value (the hub's natural ids), or
- any reference the evaluation detector recognises (`#12`, `US-4`, `story 1.2`,
  `issue 7`, `ticket 9`, `PROJ-42`) — pattern copied, not imported, because
  `scripts/detection_generique.py` belongs to another lot.

Honesty: the warning never suggests inventing an id. No demand = say so.

Usage:
- PreToolUse hook (Bash/PowerShell): reads the payload, inspects `git commit`
  `-m`/`-F` messages, prints a deny (lot commit without `Refs:`) or a
  systemMessage warning. Exit 0 always (the deny travels in the JSON).
- CLI: `py .claude/hooks/warn_commit_sans_ref.py --fichier <msg file>` prints
  the warning and exits 0 (1 only with `--strict`, for tests/briefs).
FAIL-OPEN on any internal error.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import threading

HOOKS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HOOKS)

RE_REFS = re.compile(r"^\s*Refs\s*:\s*\S", re.I | re.M)
RE_REVIEW_ROUNDS = re.compile(r"^[ \t]*Review-rounds[ \t]*:", re.I | re.M)
RE_REVIEW_ROUNDS_TEXTE = re.compile(r"Review-rounds", re.I)  # anywhere in the command text
# Same line only: RE_REFS's `\s*` crosses newlines, so `Refs:` followed by an empty line
# then `Co-Authored-By:` would pass as "non-empty" (the block must not inherit that).
RE_REFS_TRAILER = re.compile(r"^[ \t]*Refs[ \t]*:[ \t]*(.*)$", re.I | re.M)
RE_REFS_VALEUR = re.compile(r"[A-Za-z0-9]{2,}")  # `Refs: -` / `Refs: x` are no reference
REFUS_LOT = (
    "Commit de lot refuse : le message porte un trailer `Review-rounds:` (commit de lot "
    "orchestre) mais aucun trailer `Refs:` non vide. Ajouter `Refs: <story|cible|run>` "
    "(la VRAIE demande, ex. `Refs: story:13.4`, jamais un id invente) avant le "
    "`Co-Authored-By:`, puis relancer le commit (proposition #9, analyse-debit-2026-11-16).")


def lot_sans_refs(message: str) -> bool:
    """True for an orchestrated lot commit (`Review-rounds:` trailer) whose message has
    no non-empty `Refs:` trailer line. Pure."""
    m = message or ""
    if not RE_REVIEW_ROUNDS.search(m):
        return False
    return not any(RE_REFS_VALEUR.search(v.group(1)) for v in RE_REFS_TRAILER.finditer(m))
RE_REF_TICKET = re.compile(
    r"(?<![\w/&])#\d+\b|\b(?:US|story|issue|ticket)[\s#-]?\d+(?:\.\d+)?\b", re.I)
RE_REF_JIRA = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-\d+\b")
FAUX_TICKETS = {"UTF", "SHA", "ISO", "RFC", "HTTP", "MD", "X"}

AVERTISSEMENT = (
    "Le message de commit ne cite aucune demande. Convention (agent-orchestrator) : "
    "le terminer par un trailer `Refs: <cible|story|run>` — par exemple "
    "`Refs: VScode5:<finding-slug>`, `Refs: story 1.2`, `Refs: run 2026-09-29T10:12`. "
    "Citer la VRAIE demande que ce commit sert ; s'il n'y en a pas, ne rien mettre "
    "plutôt que d'en inventer une (avis non bloquant, le commit n'est pas empêché).")

RE_STORY_EPICS = re.compile(r"^#+\s*Story\s+(\d+\.\d+)", re.I | re.M)
RE_REFS_LIGNE = re.compile(r"^\s*Refs\s*:\s*(\S.*)$", re.I | re.M)
RE_REFS_STORY = re.compile(r"\bStory\s+(\d+\.\d+)\b", re.I)
RE_DEROGATION = re.compile(r"^derogation-utilisateur\s+\d{4}-\d{2}-\d{2}\s+\S", re.I)
EXT_CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".cs", ".rb",
            ".php", ".html", ".css", ".vue", ".sql"}
RE_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(_test|_spec|\.test|\.spec)\.[a-z]+$", re.I)
PREFIXES_NON_CODE = (".claude/", "docs/", "_bmad", "site/")
AVERTISSEMENT_STORY = (
    "Ce projet a des stories (`_bmad-output/planning-artifacts/epics.md`) et ce commit "
    "touche du code applicatif, mais son trailer `Refs:` ne cite aucun id de story "
    "(ex. `Refs: Story 14.7`). Le travail d'implémentation doit se rattacher à une story ; "
    "sans story existante dans epics.md, demander à l'utilisateur de la créer, ou sa dérogation écrite (`Refs: derogation-utilisateur <date> <raison>`, jamais accordée par l'agent)  (`bmad-create-epics-and-stories`), jamais une story inventée "
    "(avis non bloquant, le commit n'est pas empêché).")


def _fichiers_git(cwd, *args):
    # Shared bounded launcher: run(capture_output, timeout) is not bounded on Windows
    # when a descendant keeps the pipes. Helper absent -> OSError -> caller fail-open.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _lancement_borne as lb  # noqa: PLC0415 - optional helper, caller fail-open
    out = lb.lancer_borne(["git", *args], delai=10, cwd=cwd).stdout.decode("utf-8", "replace")
    return [l.strip().replace(chr(92), "/") for l in out.splitlines() if l.strip()]


def story_manquante(message: str, cwd: str, tout: bool = False,
                    amend: bool = False) -> bool:
    """True if Refs cites no story existing in epics.md (nor a user derogation), the
    project is non-hub with stories, and application code is committed."""
    try:
        refs = [m.group(1).strip() for m in RE_REFS_LIGNE.finditer(message or "")]
        if not _refs_sans_story(refs, cwd):
            return False
        return any(_est_code_applicatif(f) for f in _fichiers_commites(cwd, tout, amend))
    except Exception:  # noqa: BLE001 - fail-open
        return False


def _refs_sans_story(refs, cwd):
    """True when ``refs`` exist, carry no derogation, the project is non-hub with stories in
    epics.md, and no ref cites one of them. Raises OSError when epics.md is unreadable."""
    if not refs or any(RE_DEROGATION.match(r) for r in refs):
        return False
    if os.path.exists(os.path.join(cwd, "scripts", "scan_projets.py")):
        return False  # hub: cites run/target names legitimately
    epics = os.path.join(cwd, "_bmad-output", "planning-artifacts", "epics.md")
    with open(epics, encoding="utf-8", errors="replace") as fh:
        ids = set(RE_STORY_EPICS.findall(fh.read(2_000_000)))
    if not ids:
        return False
    return not any(m in ids for r in refs for m in RE_REFS_STORY.findall(r))


def _fichiers_commites(cwd, tout, amend):
    """Files the commit takes: staged, plus the worktree (``-a``), plus HEAD (``--amend``)."""
    fichiers = _fichiers_git(cwd, "diff", "--cached", "--name-only")
    if tout:
        fichiers += _fichiers_git(cwd, "diff", "--name-only", "HEAD")
    if amend:
        fichiers += _fichiers_git(cwd, "show", "--name-only", "--format=", "HEAD")
    return fichiers


def _est_code_applicatif(f):
    return (os.path.splitext(f)[1].lower() in EXT_CODE
            and not f.startswith(PREFIXES_NON_CODE)
            and not RE_TEST_PATH.search(f))


RE_DRYRUN = re.compile(r"^\s*Dry-run\s*:\s*\S", re.I | re.M)
FICHIERS_VIFS = ("scripts/entretien_poste.py", "scripts/conhost_orphelins.py",
                 ".claude/hooks/_faucheur_orphelins.py")
AVERTISSEMENT_DRYRUN = (
    "Ce commit touche du code qui agit sur le poste reel (entretien_poste, "
    "conhost_orphelins, _faucheur_orphelins ou un guard_*) mais son message n'a pas de "
    "ligne `Dry-run:` (commande lancee sur le poste reel + compteurs avant/apres, ex. "
    "`Dry-run: py scripts/entretien_poste.py --dry-run : 44 candidats -> 44`). Lancer "
    "l'essai a blanc et le citer (avis non bloquant, le commit n'est pas empeche).")


def _est_vif(f: str) -> bool:
    return f in FICHIERS_VIFS or bool(re.fullmatch(r"\.claude/hooks/guard_[^/]+\.py", f))


def dryrun_manquant(message: str, cwd: str, tout: bool = False,
                    amend: bool = False) -> bool:
    """True if a live-state file is committed and the message has no `Dry-run:` line."""
    try:
        if RE_DRYRUN.search(message or ""):
            return False
        return any(_est_vif(f) for f in _fichiers_commites(cwd, tout, amend))
    except Exception:  # noqa: BLE001 - fail-open
        return False


def _cible_commit(cmd: str, cwd: str):
    """-> (root, all, amend) of the first real `git commit` (honours -C / cd)."""
    import guard_registres_commit as grc  # noqa: PLC0415 - sibling hook, fail-open when absent
    for inv in grc._git_invocations(cmd):
        if inv.get("sub") != "commit":
            continue
        pc = grc._parse_commit(inv["args"])
        if pc["dry_run"]:
            continue
        return _racine_commit(cwd, inv), pc["all"], "--amend" in inv["args"]
    return cwd, False, False


def _racine_commit(cwd, inv):
    """Real directory of a git invocation: ``cwd`` then each ``cd X`` / ``-C X``."""
    root = cwd
    for d in inv.get("dirs") or []:
        root = os.path.abspath(os.path.join(root, d))
    return root


def cite_demande(message: str) -> bool:
    texte = "\n".join(l for l in (message or "").splitlines()
                      if not re.match(r"^[\w-]+-by:", l.strip(), re.I))
    if RE_REFS.search(texte) or RE_REF_TICKET.search(texte):
        return True
    return any(m.group(1) not in FAUX_TICKETS for m in RE_REF_JIRA.finditer(texte))


RE_HEREDOC = re.compile(
    r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|\)|$)", re.S)


def _corps_heredoc(cmd: str):
    """Bodies of every `<<EOF` / `<<'EOF'` / `<<"EOF"` heredoc of the command text: the
    shell tokenizer of guard_registres_commit drops them (`-m "$(cat <<'EOF' ... )"`
    reaches us as `$(cat <<'EOF'\\n)`)."""
    return [m.group(3) for m in RE_HEREDOC.finditer(cmd or "")]


_LONGUEUR_OPTION_COURTE = 2  # "-C" / "-c": a longer token glues the commit-ish to it


def _options_reutilisees(args):
    """-> (commit-ish whose message is reused or None, [--trailer values])."""
    ref, trailers = None, []
    for i, t in enumerate(args):
        suivant = args[i + 1] if i + 1 < len(args) else None
        if t in ("-C", "-c", "--reuse-message", "--reedit-message"):
            ref = suivant
        elif t.startswith(("--reuse-message=", "--reedit-message=")):
            ref = t.partition("=")[2]
        elif len(t) > _LONGUEUR_OPTION_COURTE and t[:2] in ("-C", "-c") and not t.startswith("--"):
            ref = t[2:]
        elif t == "--trailer" and suivant is not None:
            trailers.append(suivant)
        elif t.startswith("--trailer="):
            trailers.append(t.partition("=")[2])
    return ref, trailers


def _message_git(root: str, ref: str):
    """Message of an existing commit (`git log -1 --format=%B <ref>`), None if unreadable."""
    try:
        import _lancement_borne as lb  # noqa: PLC0415 - optional helper, unreadable -> None
        r = lb.lancer_borne(["git", "-C", root, "log", "-1", "--format=%B", ref, "--"],
                            delai=10)
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - unreadable -> unknowable
        return None


def _lire_messages(cmd: str, cwd: str):
    """-> (commit seen, messages, unknowable). A relative `-F` file is resolved against the
    commit's real directory (`cd X &&` / `git -C X`), like _cible_commit. `-F -` takes the
    heredoc bodies of the command. `--amend` without -m/-F and `-C/-c <commit>` reuse that
    commit's message (read with git log). `--trailer` values count as message lines."""
    import guard_registres_commit as grc  # noqa: PLC0415 - sibling hook, fail-open when absent
    msgs, vu, inconnu = [], False, False
    heredocs = _corps_heredoc(cmd)
    for inv in grc._git_invocations(cmd):
        if inv.get("sub") != "commit":
            continue
        vu = True
        p = grc._parse_commit(inv["args"])
        if p["dry_run"]:
            continue
        if _lire_invocation(inv, p, _racine_commit(cwd, inv), heredocs, msgs):
            inconnu = True
    return vu, msgs, inconnu


def _lire_invocation(inv, p, root, heredocs, msgs):
    """Append to ``msgs`` the messages of one parsed `git commit`; True when unknowable."""
    inconnu = False
    for m in p["messages"]:
        if "<<" in m and heredocs:
            msgs.extend(heredocs)  # `-m "$(cat <<'EOF' ... EOF)"`
        else:
            msgs.append(m)
    if _lire_fichiers_msg(p["fichiers_msg"], root, heredocs, msgs):
        inconnu = True
    ref, trailers = _options_reutilisees(inv["args"])
    msgs.extend(trailers)
    if ref is None and "--amend" in inv["args"] and not p["messages"] \
            and not p["fichiers_msg"]:
        ref = "HEAD"
    if ref is not None:
        reutilise = _message_git(root, ref)
        if reutilise is None:
            inconnu = True
        else:
            msgs.append(reutilise)
    if not p["messages"] and not p["fichiers_msg"] and ref is None:
        inconnu = True  # editor message
    return inconnu


def _lire_fichiers_msg(fichiers_msg, root, heredocs, msgs):
    """Append the ``-F`` message files to ``msgs``; True when one is unknowable."""
    inconnu = False
    for f in fichiers_msg:
        if not f or f == "-":
            if heredocs:
                msgs.extend(heredocs)
            else:
                inconnu = True  # stdin message
            continue
        try:
            with open(os.path.join(root, f), encoding="utf-8",
                      errors="replace") as fh:
                msgs.append(fh.read(100_000))
        except OSError:
            inconnu = True  # e.g. a file created by the same command: known limit
    return inconnu


def _messages_commande(cmd: str, cwd: str):
    """-> list of commit messages found in the command, or None if no commit or unknowable."""
    vu, msgs, inconnu = _lire_messages(cmd, cwd)
    return msgs if vu and not inconnu else None


# --- bounded stdin read (anthropics/claude-code#87289) -------------------------
# Single source: _stdin_borne.lier_stdin (imported via a path relative to __file__).
try:
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - exported without the helper: still bounded
    def _lsb(delai=15.0, flux=None):
        f = flux if flux is not None else sys.stdin
        boite = {}

        def _c():
            try:
                boite["v"] = f.read()
            except BaseException:  # noqa: BLE001
                boite["v"] = None
        t = threading.Thread(target=_c, daemon=True)
        t.start()
        t.join(delai)
        return None if t.is_alive() else boite.get("v")

    def _ecrire_journal_stdin(champs, cap=1_000_000, suffixe="", rotation=True):
        pass  # journal unavailable without the helper; the refusal itself is unchanged

    def _journal_attente(attente, delai):
        pass

    def _stdin_borne(delai=15.0):
        globals()["_DELAI_S"] = delai
        globals()["_ATTENTE_S"] = None
        return _lsb(delai, globals().get("_FLUX_STDIN"))


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--fichier" in argv:
        return _main_fichier(argv)
    with contextlib.suppress(Exception):  # noqa: BLE001 - fail-open
        brut = _stdin_borne(15.0)
        if brut is None:
            return 0  # reminder hook: fail-open, never a refusal
        if isinstance(brut, bytes):
            brut = brut.decode("utf-8", "replace")
        _traiter_commande(json.loads(brut or "{}"))
    return 0


def _main_fichier(argv):
    """``--fichier <message file> [--strict]``: exit 1 (strict) when no request is cited."""
    i = argv.index("--fichier")
    try:
        with open(argv[i + 1], encoding="utf-8", errors="replace") as fh:
            ok = cite_demande(fh.read())
    except (OSError, IndexError):
        return 0
    if not ok:
        print(AVERTISSEMENT)
        return 1 if "--strict" in argv else 0
    return 0


def _traiter_commande(data):
    """PreToolUse payload: print the refusal or the reminder for a `git commit`, if any."""
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if "commit" not in cmd:
        return
    # the shell's real directory first (fix 4, review T2): a relative `-F` file is
    # resolved there, then through `cd X &&` / `git -C X`
    cwd = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    vu, msgs, inconnu = _lire_messages(cmd, cwd)
    if not vu:
        return
    if lot_sans_refs("\n\n".join(msgs)) or (
            inconnu and RE_REVIEW_ROUNDS_TEXTE.search(cmd)):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REFUS_LOT}}))
        return
    if inconnu or not msgs:
        return
    avis = []
    if not any(cite_demande(m) for m in msgs):
        avis.append(AVERTISSEMENT)
    elif story_manquante("\n\n".join(msgs), *_cible_commit(cmd, cwd)):
        avis.append(AVERTISSEMENT_STORY)
    if dryrun_manquant("\n\n".join(msgs), *_cible_commit(cmd, cwd)):
        avis.append(AVERTISSEMENT_DRYRUN)
    if not avis:
        return
    avis = " ".join(avis)
    print(json.dumps({
        "systemMessage": avis,
        "hookSpecificOutput": {"hookEventName": "PreToolUse",
                               "additionalContext": avis},
    }))


if __name__ == "__main__":
    sys.exit(main())
