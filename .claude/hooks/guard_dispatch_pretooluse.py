"""PreToolUse (Bash|PowerShell, Agent, Edit|Write): one process per matcher for its guards
(P2-b, 2026-09-30; Agent and Edit|Write since 2026-10-02, stdin bound 5 -> 15 s).

Why: six separate ``py`` processes per shell command (measured 2026-09-30:
1.9-6 s per start-up each, ``py -c pass`` alone ~4 s on this machine) were
followed by bursts of « stdin non recu en 5 s — refus prudent » (254 in one day).
This dispatcher starts ONE interpreter, reads stdin ONCE with the shared bounded
reader, then runs each guard's own ``main()`` in-process, in the same order as
the former settings.json entries, feeding it the payload through the
``_FLUX_STDIN`` hook every guard already honours. Guards stay untouched and
keep working standalone.

Output contract:
- no usable stdin, or not a JSON object -> refusal, exit 2 (fail-closed, as each guard);
- EVERY guard runs (as the former separate entries did); any guard that exits 2
  (its own prudent refusal) -> all stderr texts, exit 2;
- else any deny wins; its reason joins every deny and ask reason in guard
  order (review 2026-10-02: the first deny alone dropped the others' messages);
- else a guard answering ``ask`` is kept;
- reminders (systemMessage, additionalContext) are always merged, joined by a
  blank line; ``updatedInput`` cannot be merged -> refusal, exit 2;
- a guard that crashes INSIDE main() is skipped and journaled;
- a guard that cannot be LOADED (missing file, SyntaxError, ImportError, even a
  SystemExit at import) -> refusal, exit 2: an absent guard is not a guard that
  let the command through (standalone, a missing file was `py` exit 2 too);
- the whole chain runs under a time budget (BUDGET_S) below the harness timeout
  (130 s in settings.json): past it -> refusal, exit 2. A harness kill would
  let the command through (review 2026-10-01: 1 MB payload, ~25 s per guard).

Sévérité assumée (revue 2026-10-02) : seule, une garde qui plante à l'import ou
qui n'est pas chargeable sortait en code 1, non bloquant ; via ce dispatcher,
c'est un refus (exit 2). Le dispatcher est donc PLUS strict que les entrées
séparées qu'il remplace, et c'est voulu : une garde absente ne doit jamais
laisser passer un appel sans contrôle. Une garde qui plante DANS main() reste
ignorée (journalisée, motif ``crash``), comme avant — SAUF les gardes CRITIQUES
(``CRITIQUES``: guard_destructive_git, guard_registres, guard_registres_commit, guard_export_genere, guard_service) : leur plantage est un refus, exit 2
(compromis D, 2026-10-06).

Story 23.7 (2026-11-24), two extensions of this same process:
- ONE ``git diff --cached --name-only`` per commit: while the guards run, the shared
  bounded launcher is wrapped by a per-dispatch cache for that exact command (four guards
  asked for it, each its own ``git`` process). Guards stay untouched; an error of the
  first call (timeout, OSError) is replayed to the others, so each keeps its own fail-open.
- ``--arret`` mode (SubagentStop and Stop): the same process serves those events from the
  guard list given as arguments (paths relative to this folder, e.g.
  ``../supervision/log_usage.py``). Contract of that mode, FAIL-OPEN end to end as each
  hook was alone: unreadable stdin -> each guard still runs and judges for itself; a guard
  that exits 2 -> exit 2 with all stderr; a ``decision: block`` joins every reason; reminders
  merge; budget overrun or dispatcher error -> exit 0 (never a block). ``log_usage`` loses
  its ``async`` flag here: it now runs in this process, first in the list.

Every refusal line in the log carries ``gardes``: the guards this run dispatches.

Story 28.39 (2026-11-29), Bash/PowerShell fast path: a guard listed in ``DECLENCHEURS`` is
loaded only when its trigger is present (a token of the command, read lower-cased and also
with quotes, backslashes, backticks, carets and line continuations removed; or the payload
context, sub-agent or main session, for a guard that reads no command text). Fail-closed by
construction: a guard absent from the table, any other tool, a payload without a string
command, an error in the selection or ``CLAUDE_DISPATCH_SANS_VOIE_RAPIDE=1`` -> every guard
is loaded, as before. No guard is removed (R4). The durations journal (story 26.4) now
covers every tool, with the skipped guards under ``sautees``; past its cap it rotates to
``.1`` instead of falling silent; under pytest it writes only to an explicit
``CLAUDE_DUREES_GARDES_LOG`` (a test never feeds the real measurement).
"""
from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)

# Same order as the former PreToolUse "Bash|PowerShell" entries. settings.json
# passes the list as arguments (so the wiring still names every guard file);
# this default only serves a bare `py guard_dispatch_pretooluse.py`.
GARDES = (
    "guard_destructive_git",
    "warn_verif_before_commit",
    "guard_export_genere",
    "guard_service",
    "guard_registres_commit",
    "warn_commit_sans_ref",
)
DELAI = 15.0  # < every settings.json PreToolUse timeout (30 s minimum)
BUDGET_S = 100.0  # < settings.json timeout 130 s, margin for interpreter start-up
_GARDES_ACTIVES = GARDES  # set by main(); logged with every refusal
# Guards whose crash INSIDE main() is a refusal (exit 2), not a pass (compromis D,
# 2026-10-06): the destructive-git guard is the last line before irreversible loss, a
# payload crafted to crash it must not be a bypass. Other guards stay fail-open (their
# crash is journaled and shown). Extra names via CLAUDE_DISPATCH_CRITIQUES (tests).
CRITIQUES = ("guard_destructive_git", "guard_registres", "guard_registres_commit",
             "guard_export_genere", "guard_service")


NLX = "\n"


def _critiques():
    extra = tuple(x for x in os.environ.get("CLAUDE_DISPATCH_CRITIQUES", "").split(",") if x)
    return CRITIQUES + extra


def _budget():
    """BUDGET_S, lowered (never raised) by CLAUDE_DISPATCH_BUDGET_S (tests)."""
    try:
        return min(BUDGET_S, float(os.environ.get("CLAUDE_DISPATCH_BUDGET_S", BUDGET_S)))
    except ValueError:
        return BUDGET_S


# --- bounded stdin read (anthropics/claude-code#87289) -------------------------
# Single source: _stdin_borne.lier_stdin (imported via a path relative to __file__).
try:
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - exported without the helper: still bounded
    def _lsb(delai=15.0, flux=None):
        import threading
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


def _stdin_ou_refus(delai=15.0):
    """Guard hook: no stdin within the bound is a prudent refusal (fail-closed).

    Exit 2 blocks the tool call and shows stderr to Claude. ``os._exit`` skips
    interpreter shutdown, which can crash (0xC0000005) while the reader thread
    is still blocked — a crash code other than 2 would be a silent fail-open.
    """
    v = _stdin_borne(delai)
    delai = globals().get("_DELAI_S", delai)
    if v is None:
        _refus_prudent(f"stdin non recu en {delai:g} s", "delai", delai)
    return v

def _journal_refus(motif, delai):
    """One JSON line per refusal (review 4, Dana: measure before tuning the
    bound), with the measured wait ``attente_s``; 1 MB then rotation."""
    _ecrire_journal_stdin({"motif": motif, "delai_s": float(delai),
                           "attente_s": globals().get("_ATTENTE_S")})

def _refus_prudent(cause, motif, delai=15.0):
    _os = __import__("os")
    nom = _os.path.splitext(_os.path.basename(__file__))[0]
    try:  # UTF-8 bytes on fd 2: the harness reads UTF-8, a cp1252 dash is mojibake
        _journal_refus(motif, delai)
        _os.write(2, f"{nom}: {cause} — refus prudent, relancer la commande\n".encode())
    finally:
        _os._exit(2)

def _json_ou_refus(delai=15.0):
    """Guard hook: an empty, non-JSON or non-object payload is refused too
    (review 4, Vex) — only a VALID payload reaches the guard's own fail-open."""
    brut = _stdin_ou_refus(delai)
    delai = globals().get("_DELAI_S", delai)
    try:
        if isinstance(brut, bytes):
            brut = brut.decode("utf-8", "replace")
        data = __import__("json").loads(brut)
    except Exception:  # noqa: BLE001
        data = None
    if not isinstance(data, dict):
        _refus_prudent("entree illisible", "illisible", delai)
    return data


# --- the block above is shared byte-for-byte with every guard
# (tests/test_hooks_stdin_borne.py); its writer adds ``gardes`` because this
# module defines _GARDES_ACTIVES. Crash lines keep a hard stop (no rotation).
CAP_CRASH = 500_000
_PLANTEES = []  # guards that crashed during the current dispatch (visible message)


def _lire_payload():
    """Fail-closed like each guard (same helper, same messages), then hand the
    guards the payload re-serialised: they only ever json.loads it."""
    return json.dumps(_json_ou_refus(DELAI))


def _charger(nom):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(ICI, nom + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError(f"no loader for {nom}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _journal_crash(nom, exc, brut):
    """A guard's main() raised: the command still passes, but the crash leaves a
    line in the refusal journal (motif ``crash``, ``issue: passe``) with the
    guard, the exception type and a short sha256 of the command, never its
    text. Capped at CAP_CRASH (half the refusals' cap): a guard crashing on
    every call must not fill the shared journal and silence real refusals."""
    try:
        data = json.loads(brut)
        cmd = (data.get("tool_input") or {}).get("command")
        sha = (hashlib.sha256(cmd.encode("utf-8", "replace")).hexdigest()[:12]
               if isinstance(cmd, str) else None)
        outil = str(data.get("tool_name"))[:40]
    except Exception:  # noqa: BLE001
        sha, outil = None, None
    # the exception MESSAGE is deliberately not journaled: it may quote the command
    _ecrire_journal_stdin({"motif": "crash", "issue": "passe", "garde": nom,
                           "exc": type(exc).__name__, "cmd_sha": sha, "outil": outil},
                          CAP_CRASH, rotation=False)


def _forme_ou_refus(brut):
    """Refuse (exit 2, motif ``forme``) a payload whose types the guards cannot
    read: ``tool_input`` present but not an object, or ``command`` present but
    not a string. A guard crashing on such a payload would let it pass."""
    ti = json.loads(brut).get("tool_input")
    if ti is None:
        return
    if not isinstance(ti, dict):
        _refus_prudent(f"tool_input de type {type(ti).__name__}", "forme", DELAI)
    if "command" in ti and not isinstance(ti["command"], str):
        _refus_prudent(f"command de type {type(ti['command']).__name__}", "forme", DELAI)


def _executer(nom, brut, ouvert=False):
    """Run one guard's main() in-process -> (exit_code, stdout, stderr).

    A load failure of any kind (SystemExit at import included) is a prudent
    refusal, exit 2 — never a skipped guard."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        # import-time prints go to a throwaway buffer: mixed into `out` they
        # would make the guard's JSON unparsable and silently drop a deny
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            mod = _charger(nom)
        _MODULES[nom] = mod  # A-F3: the dispatcher reads what this very run recorded
    except KeyboardInterrupt:
        raise
    except BaseException as e:  # noqa: BLE001 - fail-closed on an absent guard
        if ouvert:  # --arret: a stop event is never held by a guard that cannot load
            return 0, "", (err.getvalue() + f"{nom}: garde non chargeable ({type(e).__name__})"
                           " - ignoree (mode arret, fail-open)" + NLX)
        _refus_prudent(f"garde {nom} non chargeable ({type(e).__name__})",
                       "chargement", DELAI)
    try:
        mod._FLUX_STDIN = io.StringIO(brut)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                ret = mod.main([]) if nom == "warn_commit_sans_ref" else mod.main()
                code = ret if isinstance(ret, int) else 0
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception as e:  # noqa: BLE001 - a crashing guard never blocked
        err.write(f"{nom}: erreur interne ignoree ({type(e).__name__})"
                  " - commande NON controlee par cette garde\n")
        try:  # visibility must never turn into a second crash or a block
            _journal_crash(nom, e, brut)
            _PLANTEES.append(f"{nom} ({type(e).__name__})")
        except Exception:  # noqa: BLE001
            pass
        code = 1
        if nom in _critiques():
            err.write(f"{nom}: garde critique plantee ({type(e).__name__}) - "
                      "refus prudent, la commande n'a pas pu etre controlee. "
                      "Diagnostic : .claude/supervision/refus_stdin.jsonl (motif crash). "
                      "Sortie si le plantage se repete : retirer "
                      f"{nom}.py des arguments du dispatcher (PreToolUse) dans "
                      ".claude/settings.json, a la main, puis la corriger\n")
            code = 2
    return code, out.getvalue(), err.getvalue()


def _est_deny(obj):
    return isinstance(obj, dict) and (obj.get("hookSpecificOutput") or {}).get(
        "permissionDecision") == "deny"


def _normaliser(v):
    """Payload text safe to encode: bytes decoded with replacement (BOM dropped), a str with
    lone surrogates (non UTF-8 stdin read as text) re-decoded with replacement. "" if none."""
    if isinstance(v, bytes):
        return v.decode("utf-8-sig", "replace")
    if not isinstance(v, str):
        return ""
    try:
        v.encode("utf-8")
        return v
    except UnicodeEncodeError:
        return v.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _lire_payload_arret():
    """--arret mode: fail-OPEN read. No stdin in time or not decodable -> "" (each guard
    then judges for itself, as it did alone)."""
    flux = getattr(sys.stdin, "buffer", None)  # raw bytes: independent of the stdin encoding
    if flux is None or globals().get("_FLUX_STDIN") is not None:
        return _normaliser(_stdin_borne(DELAI))
    return _normaliser(_lsb(DELAI, flux))


def _executer_arret(nom, brut):
    """_executer with sys.stdin swapped for the payload: some hooks (log_usage) read
    sys.stdin directly instead of honouring _FLUX_STDIN. Load failures are fail-open."""
    ancien = sys.stdin
    sys.stdin = io.TextIOWrapper(io.BytesIO(brut.encode("utf-8", "replace")),
                                 encoding="utf-8-sig")
    try:
        return _executer(nom, brut, ouvert=True)
    finally:
        sys.stdin = ancien


def _sortie_arret(acc):
    """The merged JSON of a stop event (or None). Written with os.write(1): the worker
    thread may have sys.stdout redirected while the budget cut speaks."""
    fusion = {}
    if acc["block"]:
        fusion["decision"] = "block"
        if acc["raisons"]:
            fusion["reason"] = "\n\n".join(acc["raisons"])
    if acc["messages"]:
        fusion["systemMessage"] = "\n\n".join(acc["messages"])
    if acc["contextes"]:
        fusion["hookSpecificOutput"] = {"hookEventName": acc["evt"],
                                        "additionalContext": "\n\n".join(acc["contextes"])}
    return json.dumps(fusion, ensure_ascii=False) + "\n" if fusion else None


def _emettre_arret(acc):
    texte = _sortie_arret(acc)
    if texte:
        os.write(1, texte.encode("utf-8", "replace"))


def _dispatcher_arret(gardes, brut, acc) -> int:
    """SubagentStop / Stop: every guard runs. A ``decision: block`` JSON is the channel that
    bites (measured 2026-09-20: exit 2 does not block SubagentStop), so it is emitted even
    when another guard exited 2 (exit 0 then); exit 2 without any block -> exit 2 with all
    stderr. JSON outputs merge: reasons join, reminders join. Crashes stay fail-open."""
    del _PLANTEES[:]
    _MODULES.clear()
    stderr_cumul, refus = [], False
    for nom in gardes:
        code, out, err = _executer_arret(nom, brut)
        if err:
            stderr_cumul.append(err)
            _err(err)
        if code == 2:
            refus = True
            continue
        try:
            obj = json.loads(out.strip())
        except Exception:  # noqa: BLE001 - plain text: debug-only, as before
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("decision") == "block":
            acc["block"] = True
            if obj.get("reason"):
                acc["raisons"].append(obj["reason"])
        if obj.get("systemMessage"):
            acc["messages"].append(obj["systemMessage"])
        hso = obj.get("hookSpecificOutput") or {}
        if hso.get("additionalContext"):
            acc["contextes"].append(hso["additionalContext"])
            acc["evt"] = acc["evt"] or hso.get("hookEventName")
    if refus and not acc["block"]:
        return 2
    _emettre_arret(acc)
    return 0


def _main_arret(gardes) -> int:
    brut = _lire_payload_arret()
    budget = _budget()
    boite = {}
    acc = {"block": False, "raisons": [], "messages": [], "contextes": [], "evt": None}

    def _chaine():
        try:
            boite["rc"] = _dispatcher_arret(gardes, brut, acc)
        except BaseException as e:  # noqa: BLE001 - fail-open below
            boite["exc"] = e
    t = threading.Thread(target=_chaine, daemon=True)
    t.start()
    t.join(budget)
    if t.is_alive():  # fail-open, but a block already acquired is still delivered
        _journal_refus("budget", budget)
        _err(f"guard_dispatch_pretooluse: gardes d'arret non terminees en {budget:g} s - ignorees"
             + NLX)
        if acc["block"]:
            _emettre_arret(acc)
        os._exit(0)
    if "exc" in boite:
        _err(f"guard_dispatch_pretooluse: erreur du dispatcher d'arret ({type(boite['exc']).__name__})"
             " - ignoree" + NLX)
        if acc["block"]:
            _emettre_arret(acc)
        return 0
    return boite["rc"]


def main() -> int:
    global _GARDES_ACTIVES
    args = sys.argv[1:]
    arret = "--arret" in args
    gardes = tuple(a[:-3] if a.endswith(".py") else a for a in args if a != "--arret") or GARDES
    _GARDES_ACTIVES = gardes
    if arret:
        return _main_arret(gardes)
    brut = _lire_payload()
    budget = _budget()
    boite = {}

    def _chaine():
        try:
            boite["rc"] = _dispatcher(gardes, brut)
        except BaseException as e:  # noqa: BLE001 - fail-closed below
            boite["exc"] = e
    t = threading.Thread(target=_chaine, daemon=True)
    t.start()
    t.join(budget)
    if t.is_alive():
        _refus_prudent(f"gardes non terminees en {budget:g} s", "budget", budget)
    if "exc" in boite:
        _refus_prudent(f"erreur du dispatcher ({type(boite['exc']).__name__})",
                       "interne", DELAI)
    return boite["rc"]


def _err(texte):
    """UTF-8 bytes on fd 2 (the harness reads UTF-8; sys.stderr is cp1252 here)."""
    if texte:
        os.write(2, texte.encode("utf-8", "replace"))


_GARDE_PERIMETRES = "guard_perimetres_actifs"
_MODULES = {}  # guard name -> module object loaded by THIS run (_executer)


def _perimetre_enregistre():
    """What guard_perimetres_actifs really wrote during this run (its DERNIERE_ENTREE, set only
    after a successful write), or None. T2 review: an exit 0 without deny is not proof of a
    write (failed write, swallowed exception) - never infer it from the output."""
    return getattr(_MODULES.get(_GARDE_PERIMETRES), "DERNIERE_ENTREE", None)


def _annuler_perimetre(enregistre):
    """A-F3 (final review 2026-11-17): the Agent call is refused by another guard AFTER
    guard_perimetres_actifs recorded its scope; the agent never starts, no SubagentStop
    frees it. Cancel that exact entry. Best effort, never raises (the TTL still frees it)."""
    try:
        mod = _MODULES.get(_GARDE_PERIMETRES)
        if mod is not None and enregistre:
            mod.annuler(mod._chemin_registre(), enregistre)
    except Exception:  # noqa: BLE001
        pass


_DIFF_CACHED = ["git", "diff", "--cached", "--name-only"]


@contextlib.contextmanager
def _diff_cached_partage():
    """One ``git diff --cached --name-only`` per directory for the whole dispatch (the
    guards all go through ``_lancement_borne.lancer_borne``). Any other command, or one
    with its own env/stdin, goes straight through. Always restored."""
    try:
        lb = importlib.import_module("_lancement_borne")
        original = lb.lancer_borne
    except Exception:  # noqa: BLE001 - no helper: every guard launches its own, as before
        yield
        return
    cache = {}

    def partage(cmd, **kw):
        if list(cmd) != _DIFF_CACHED or kw.get("env") is not None or kw.get("entree") is not None:
            return original(cmd, **kw)
        cle = os.path.normcase(os.path.abspath(kw.get("cwd") or os.getcwd()))
        delai = kw.get("delai") or 0
        pris = cache.get(cle)
        # a failure (timeout...) is replayed only to a caller with the SAME OR A SHORTER
        # bound: a guard with a longer bound deserves its own attempt (review 23.7)
        if pris is None or (pris[1] is not None and delai > pris[2]):
            try:
                pris = (original(cmd, **kw), None, delai)
            except Exception as e:  # noqa: BLE001 - replayed to each guard
                pris = (None, e, delai)
            cache[cle] = pris
        if pris[1] is not None:
            raise pris[1]
        return pris[0]
    lb.lancer_borne = partage
    try:
        yield
    finally:
        lb.lancer_borne = original


# --- story 28.39: Bash/PowerShell fast path ------------------------------------------
# Trigger of each guard wired on the Bash|PowerShell line of settings.json, derived by
# reading the guard (file:line in the story 28.39 report). "jetons": the guard can only
# speak when one of these strings is in the command (lower-cased, and also once stripped
# of quote/escape characters). "contexte": the guard reads no command text, it acts on the
# payload context only. A guard NOT in this table is always loaded.
DECLENCHEURS = {
    # git words, sub-agent `$g stash`, protected reads (.env, secrets, credentials.json),
    # -EncodedCommand (base64, decoded by the guard), and the two shell rewritings the
    # guard undoes before reading (`$'\x67it'` ANSI-C, `${X:-g}it` default value)
    # Story 28.57 adds, for the forms of class 1 and the carrier patterns of class 2 (a): `iex` /
    # `invoke-expression` (expression computed at run time), `base64` (`base64 -d | sh`); the
    # prefixes of -EncodedCommand (`-e`, `-en`...), a glob that expands to git or to a protected
    # name (`/usr/bin/g?t`, `.en?`) and the empty expansions (`g$@it`) are read by `_textes`
    "guard_destructive_git": {"jetons": ("git", "stash", ".env", "secrets", "credentials.json",
                                         "-enc", "-ec", "$'", "${", "iex", "invoke-expression",
                                         "base64")},
    "warn_verif_before_commit": {"jetons": ("push", "commit")},
    "guard_export_genere": {"jetons": ("commit",)},  # Bash path: _COMMIT needs git ... commit
    # `git`, or a command in computed position (`$g commit`, backtick, `$(...)`)
    "guard_registres_commit": {"jetons": ("git", "$", "`")},
    "warn_commit_sans_ref": {"jetons": ("commit",)},
    "guard_push_ci_off": {"jetons": ("push",)},
    "warn_basetemp_parent_absent": {"jetons": ("--basetemp",)},
    "guard_service": {"contexte": "service"},  # sub-agent, or GUARD_SERVICE_PRINCIPALE=1
    "guard_hygiene_machine": {"contexte": "hygiene"},  # agent_type hygiene-machine only
    "guard_rm_perimetre": {"contexte": "sous-agent"},
    "temoin_stash_sous_agent": {"contexte": "sous-agent"},  # reads the repository, not the command
    "signal_arriere_plan": {"contexte": "principale"},  # background state of the main session
    # story 22.24: no token bounds this guard. It follows the cwd across `cd` (any non-reader
    # inside the protected folder is refused, with no word of the command naming it), resolves
    # globs, links and 8.3 names, and judges the Edit/Write paths: never skipped, so it loads
    # exactly as before story 28.39 (an entry rather than an absence: the table is locked
    # against a Bash guard without a declared decision)
    "guard_halt_qualite": {"contexte": "toujours"},
}
# `$@` / `$*` / `${@}` / `$()` are empty in the shell tool: `g$@it` is `git` (story 28.57, B14)
_SANS_ECHAPPEMENTS = re.compile(r"[\\`]\r?\n|['\"\\`^]|\$(?:[@*]|\{[@*]\}|\(\))")
_PREFIXES_ENCODED = tuple("-encodedcommand"[:n] for n in range(2, len("-encodedcommand") + 1))
# names a shell glob may expand to, that a guard reacts to (story 28.57, B15, B20, P14)
_NOMS_JOKER = ("git", "git.exe", "git.cmd", "git.bat", "git.ps1", ".env", "secrets",
               "credentials.json")


def _sous_agent(data):
    """Same two signals as guard_service / guard_rm_perimetre / temoin_stash_sous_agent /
    signal_arriere_plan (equality locked by a test)."""
    if data.get("agent_id") or data.get("agent_type"):
        return True
    return "/subagents/" in str(data.get("transcript_path") or "").replace("\\", "/")


_CONTEXTES = {
    "sous-agent": _sous_agent,
    "principale": lambda d: not _sous_agent(d),
    "service": lambda d: _sous_agent(d) or os.environ.get("GUARD_SERVICE_PRINCIPALE") == "1",
    # superset of guard_hygiene_machine.est_agent (exact or `plugin:hygiene-machine`)
    "hygiene": lambda d: isinstance(d.get("agent_type"), str)
    and "hygiene-machine" in d["agent_type"],
    "toujours": lambda d: True,  # guard_halt_qualite: no trigger can bound it (see DECLENCHEURS)
}


def _resolus(bas):
    """Story 28.57: the names a word of the command can DESIGNATE without spelling them: a
    shell glob that expands to git or to a protected name (`/usr/bin/g?t`, `.en?`, `.en*`:
    bash rule, a leading wildcard never matches a leading dot) and a prefix of
    `-EncodedCommand` (`-e`, `-en`: PowerShell accepts any unambiguous prefix) which reads as
    the `-enc` token. Superset only: a name added here loads a guard, never skips one."""
    noms = []
    for mot in re.split(r"[\s;|&()<>=]+", bas):
        if mot in _PREFIXES_ENCODED:
            noms.append("-enc")
        if not re.search(r"[?*\[]", mot):
            continue
        comps = [c for c in mot.replace("\\", "/").split("/") if c]
        for k, comp in enumerate(comps):
            for nom in _NOMS_JOKER:
                if not fnmatch.fnmatchcase(nom, comp):
                    continue
                if (comp.startswith(".") or not nom.startswith(".")) and (
                        k == len(comps) - 1 or nom == "secrets"):
                    noms.append(nom)
    return " ".join(noms)


def _textes(cmd):
    """The command lower-cased, the same with quotes, backslashes, backticks, carets, empty
    expansions and line continuations removed (`g'i't`, `gi\\<LF>t`, PowerShell `g`it`, cmd
    `g^it`, `g$@it` -> git), and the names its globs and option prefixes designate
    (`_resolus`). Removing characters never breaks a token that contains none of them:
    superset."""
    bas = cmd.lower()
    return bas, _SANS_ECHAPPEMENTS.sub("", bas), _resolus(bas)


def _a_charger(nom, data, textes=None):
    """True when guard ``nom`` must be loaded for this payload (fail-closed: when unsure)."""
    try:
        regle = DECLENCHEURS.get(nom)
        if regle is None or os.environ.get("CLAUDE_DISPATCH_SANS_VOIE_RAPIDE") == "1":
            return True
        if data.get("tool_name") not in ("Bash", "PowerShell"):
            return True
        ti = data.get("tool_input")
        cmd = ti.get("command") if isinstance(ti, dict) else None
        if not isinstance(cmd, str):
            return True
        if "contexte" in regle:
            return bool(_CONTEXTES[regle["contexte"]](data))
        textes = textes or _textes(cmd)
        return any(j in t for j in regle["jetons"] for t in textes)
    except Exception:  # noqa: BLE001 - a selection error loads the guard
        return True


def _selection(gardes, brut):
    """-> the guards to run, in order (all of them on any doubt)."""
    try:
        data = json.loads(brut)
        ti = data.get("tool_input")
        cmd = ti.get("command") if isinstance(ti, dict) else None
        textes = _textes(cmd) if isinstance(cmd, str) else None
        return [n for n in gardes if _a_charger(n, data, textes)]
    except Exception:  # noqa: BLE001
        return list(gardes)


def _dispatcher(gardes, brut) -> int:
    """Every guard runs, as the former separate settings.json entries did, so no
    guard's message is lost (review 2026-10-02). Verdict: any exit 2 -> exit 2
    (all refusal texts on stderr); else any deny -> deny whose reason joins every
    deny and ask reason in guard order; else the first ask; reminders
    (systemMessage, additionalContext) are always merged into the output.
    Story 28.39: a Bash/PowerShell guard whose trigger is absent is skipped (_selection)."""
    messages, contextes, stderr_cumul = [], [], []
    raisons = []
    _forme_ou_refus(brut)
    del _PLANTEES[:]
    _MODULES.clear()
    durees = []  # story 26.4: (guard, ms, verdict), journaled for every tool (story 28.39)
    a_lancer = _selection(gardes, brut)
    sautees = [n for n in gardes if n not in a_lancer]
    try:
        with _diff_cached_partage():
            _boucle_gardes(a_lancer, brut, durees, messages, contextes, stderr_cumul, raisons)
    finally:
        _journal_durees(brut, durees, sautees)
    refus = any(d[2] == "refus" for d in durees)
    deny = next((d[3] for d in durees if d[2] == "deny"), None)
    ask = next((d[3] for d in durees if d[2] == "ask"), None)
    if any(d[2] == "updatedInput" for d in durees):
        return 2
    return _conclure(refus, deny, ask, raisons, messages, contextes, stderr_cumul)


def _chemin_durees():
    return os.environ.get("CLAUDE_DUREES_GARDES_LOG") or os.path.join(
        ICI, "..", "supervision", "durees_gardes.jsonl")


CAP_DUREES = 5_000_000  # bytes; past it, the journal rotates to .1 (never a block)


def _journal_durees(brut, durees, sautees=()):
    """Story 26.4 (AC26.4.1), every tool since story 28.39: one JSONL line per call with
    each guard's duration and verdict, and the guards skipped by the fast path. Best
    effort: never raises, never changes a decision."""
    try:
        if not durees and not sautees:
            return
        if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get(
                "CLAUDE_DUREES_GARDES_LOG"):
            return  # a test never feeds the real measurement
        outil = json.loads(brut).get("tool_name")
        outil = outil[:40] if isinstance(outil, str) else None
        chemin = _chemin_durees()
        if os.path.exists(chemin) and os.path.getsize(chemin) > CAP_DUREES:
            os.replace(chemin, chemin + ".1")  # one older generation kept
        import datetime
        ligne = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "outil": outil,
                 "gardes": [{"garde": n, "ms": ms, "verdict": v} for n, ms, v, _ in durees],
                 "sautees": list(sautees)}
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne) + "\n")
    except Exception:  # noqa: BLE001 - measurement never blocks
        pass


def _boucle_gardes(gardes, brut, durees, messages, contextes, stderr_cumul, raisons):
    import time
    for nom in gardes:
        t0 = time.perf_counter()
        code, out, err = _executer(nom, brut)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        if err:
            stderr_cumul.append(err)
        if code == 2:
            durees.append((nom, ms, "refus", None))
            continue
        verdict, obj = _lire_sortie(nom, out, messages, contextes, stderr_cumul, raisons)
        durees.append((nom, ms, verdict, obj))
        if verdict == "updatedInput":
            return


def _lire_sortie(nom, out, messages, contextes, stderr_cumul, raisons):
    """Same reading as before 26.4 -> (verdict, obj)."""
    texte = out.strip()
    if not texte:
        return "passe", None
    try:
        obj = json.loads(texte)
    except Exception:  # noqa: BLE001 - plain text: debug-only, as before
        return "passe", None
    if not isinstance(obj, dict):
        return "passe", None
    hso = obj.get("hookSpecificOutput") or {}
    if "updatedInput" in hso:
        _err("".join(stderr_cumul) + f"{nom}: updatedInput non fusionnable entre gardes"
             " — refus prudent, relancer la commande\n")
        return "updatedInput", None
    decision = hso.get("permissionDecision")
    verdict = "passe"
    if decision in ("deny", "ask"):
        if hso.get("permissionDecisionReason"):
            raisons.append(hso["permissionDecisionReason"])
        verdict = decision
    if obj.get("systemMessage"):
        messages.append(obj["systemMessage"])
    if hso.get("additionalContext"):
        contextes.append(hso["additionalContext"])
    return verdict, obj


def _conclure(refus, deny, ask, raisons, messages, contextes, stderr_cumul):
    """Verdict merge, unchanged since before story 26.4."""
    enregistre = _perimetre_enregistre()
    if enregistre and (refus or deny is not None):
        _annuler_perimetre(enregistre)
    if refus:
        _err("".join(stderr_cumul) + "".join(r + "\n" for r in raisons))
        return 2
    if _PLANTEES:  # same decision, but the user is told right now
        messages.append("Garde(s) plantee(s): " + ", ".join(_PLANTEES)
                        + " - la commande n'a PAS ete controlee par elle.")
    _err("".join(stderr_cumul))
    sortie = deny or ask
    if sortie is not None:
        h = sortie["hookSpecificOutput"]
        if len(raisons) > 1:
            h["permissionDecisionReason"] = "\n\n".join(raisons)
    elif messages or contextes:
        sortie = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    else:
        return 0
    if messages:
        sortie["systemMessage"] = "\n\n".join(messages)
    if contextes:
        sortie["hookSpecificOutput"]["additionalContext"] = "\n\n".join(contextes)
    sys.stdout.write(json.dumps(sortie) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
