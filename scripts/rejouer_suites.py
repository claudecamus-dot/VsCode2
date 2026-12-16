"""Story 19.33: replay test suites, full output written into the lot folder, summary only printed.

    py scripts/rejouer_suites.py <lot> <suite> [<suite> ...] [--racine C:/tmp] [--delai 900]
                                 [--max-echecs 10]
    (same as ``py scripts/tmp_lot.py rejouer ...``)

For each suite it creates a fresh ``<racine>/<lot>/bt<N>`` (parent folder included, so a
missing lot folder no longer yields setup errors), runs
``python -m pytest <suite> -q -rfE --no-cov -p no:cacheprovider --basetemp <bt<N>>`` with a
maximal delay (the whole process tree is killed when it is exceeded), writes the complete
output to ``<racine>/<lot>/sortie<N>-<suite>.txt`` and prints only the summary line of the
suite plus the ids of the failing tests, at most ``--max-echecs`` (the rest is counted).
No pipe: the output goes to a file, never through ``| tail`` or ``2>&1``.
``--racine`` is the PARENT of the lot folders (default C:/tmp), NOT the repository: the lot
folder, hence pytest's ``--basetemp``, is ``<racine>/<lot>``. A lot folder inside a git working
tree is refused (a basetemp inside the checkout makes git guard tests fail spuriously).
A timed-out suite prints ``<suite> : DELAI DEPASSE apres <n> s (...)``; the raw taskkill output
(console code page) goes to the lot output file, never to the console.
Exit code: 0 all suites green, 1 at least one red or timed-out suite, 2 refused (bad lot name,
bad parameter, lot folder inside a git working tree).

    py scripts/rejouer_suites.py <lot> --depuis-porte [--tampon PATH] [--delai 900]

Replays the ``new_failures`` node ids of the CI OFF gate stamp (default path: the gate's own
resolution, ``GATE_CI_OFF_STAMP_PATH`` else ``<repo>/.claude/supervision/gate_ci_off.json``,
``<repo>`` = ``--cwd-depot`` or the repository of this script) SERIALLY, in ONE pytest run
launched from that same ``<repo>``: no xdist
(``-p no:xdist``), ``PYTEST_ADDOPTS`` dropped from the child environment, ids passed through a
pytest ``@argsfile`` (``<lot>/porte<K>-ids.txt``), never argv (Windows command-line length).
Full stdout and stderr go to ``<lot>/sortie<N>-porte.txt``. Each id is then classified:
green in series = "parallel-induced" (``porte<K>-induits-parallele.txt``), still red = "real"
(``porte<K>-reels.txt``), neither passed nor failed (not collected, skipped, run cut short)
= undetermined (``porte<K>-indetermines.txt``). Counts are printed.
pytest runs NOTHING when one id cannot be found (``ERROR: not found``, e.g. an id cut at a
space by the gate: pytest then names it WITHOUT its ``[...`` part) or sits in a file that
cannot be collected (``ERROR: found no collectors for``, e.g. a broken import): the former
are set aside as undetermined, the latter as real, and the others are replayed again,
serially (``porte<K>-ids-trouves.txt``), while a run still sets ids aside (at most
``MAX_REJEUX`` runs), so one stale id never hides the verdict of the rest.
A stamp written for another HEAD than the replayed repository gets a warning (not a
refusal): green in series on another HEAD does not prove "parallel-induced".
Exit code: 0 every id green in series, 1 at least one real or undetermined id (or delay
exceeded), 2 refused (stamp missing, unreadable, green, or without any new failure).

Story 22.16: an id listed in the reds reference of ``main@<sha>`` (the gate's baseline
``ci_off_baseline.json`` {"origin_main": sha, "red": [ids]}; ``--reference PATH``, else
``GATE_CI_OFF_BASELINE_PATH``, else this repository's, else the main checkout's when run from a
linked worktree) is labelled "pre-existant" and NOT replayed (``porte<K>-pre-existants.txt``);
it does not count as real. When EVERY failing id is pre-existing, nothing is replayed and the
exit code is 0, said explicitly (« code 0 : tous les ids en echec sont pre-existants »); one id
absent from the reference is replayed as usual. In suite mode, a failing id of the reference gets the same label in
the summary (the exit code is unchanged). A missing or unreadable reference labels nothing.

Story 22.19:

    py scripts/rejouer_suites.py <lot> --depuis-diff main [--profil] [--delai 160]

replays the suites citing the REAL diff against ``main``: the files touched since the merge base
(committed, uncommitted and untracked), each cited by name (a ``.py`` by its module name) in a
``tests/**/test_*.py`` of the working tree OR of ``main`` (a test brought by main and absent here
is extracted for the replay, then removed). A touched test file is replayed itself.
Story 24.20 (replaces the 15-suite cap of 23.2, user decision 2026-11-25): the patterns also cover the
scripts/ modules importing a touched module (``impact_chemins.importeurs``, shipped in the kit; an
absent copy = names only), and a working-tree suite measured above ``COUPURE_VOIE`` (120 s, in
``durees_suites.json``) joins the SAME queue job as the slow ones (second lane).
The suites of the queue list (``NONREG_QUEUE_FILES`` of ``tests/conftest.py``) are NOT replayed in the foreground: they
go to the single queue (``scripts/file_nonreg.py``) as ONE job whose id is printed as the lot's
note (« notes : job file_nonreg <id> ... ») and written to ``<lot>/notes-nonreg.txt``; the exit code
is then the one of the foreground replay. ``--profil`` (any mode replaying suites) writes each
suite's duration to ``<lot>/profil.jsonl`` and regenerates BOTH lists of ``tests/conftest.py``
(user decisions of 2026-11-21): ``SLOW_TEST_FILES`` (landing list, ``slow`` marker, threshold
``SEUIL_ATTERRISSAGE`` = 60 s) and ``NONREG_QUEUE_FILES`` (queue list read by ``--depuis-diff``,
threshold ``SEUIL_LENT`` = 150 s). A measured test file above a list's threshold is added or updated
there (measure, date, command); at or under it, its entry is REMOVED; unmeasured entries are kept.
A measure is a WHOLE test file (no ``::``) ending with code 0 or 1: a node id, a collection error
or an interrupted run measures nothing. A timed-out suite counts its delay as a LOWER BOUND
(comment « killed at the cap »): it only raises a lower existing entry, never adds, lowers or
removes one; a never-listed file enters only on a complete measure. Never written: a measure
taken under load (another pytest running, CPU above ``file_nonreg.SEUIL_CPU`` or unknown, a
failing probe; probed before AND after the suite; kept in profil.jsonl with ``sous_charge``), and
a spike above ``FACTEUR_PIC`` (3x) the recorded value, unless that value is itself a lower bound.

Story 28.42: ``--echecs-seuls`` (suite mode) replays FIRST only the node ids that failed in the
previous replay of the same lot, read from its own outputs: ``<lot>/resume.json`` names, per unit,
its ``sortie<N>-<suite>.txt``, whose ``FAILED``/``ERROR`` lines give the ids (pytest's ``--lf`` has
no cache to read: ``-p no:cacheprovider``). A suite is replayed WHOLE, with a message saying why,
when there is no previous replay, when it was recorded at another HEAD (or a HEAD unknown), when the
suite is absent from it, green in it, timed out or not ended by a plain failure (code != 1), when its
output is missing or names no id, an id looks cut at a space, or more than ``MAX_CIBLES`` ids.
A targeted unit is printed and recorded as ``<suite> [echecs seuls : <k> id(s)]``, never measured
(durations, profil) nor grouped nor deposited in the queue; a resume holding one is refused by
``--reutiliser-resume`` (a partial green is not the suite's green). Default behaviour unchanged.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import difflib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tmp_lot  # noqa: E402

# Story 28.26: a recorded duration is NET of the machine's sleep (sibling scripts/veille_poste.py,
# System log). Fail-open: module absent or unloadable, log unreadable = the raw duration.
# Loaded once per process (memo, patchable by the tests).
VEILLE_POSTE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veille_poste.py")
_VEILLE: list = []


def _veille():
    if not _VEILLE:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("veille_poste", VEILLE_POSTE_PATH)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            # Memo: reloaded when the cache file changes (a serial replay crossing a sleep)
            _VEILLE.append((mod, mod.Memo() if hasattr(mod, "Memo") else mod.charger()))
        except Exception:  # noqa: BLE001 -- fail-open
            _VEILLE.append(None)
    return _VEILLE[0]


def duree_sans_veille(duree, fin):
    """``duree`` seconds of a run ending at epoch ``fin``, minus the machine's sleep inside it."""
    v = _veille()
    if v is None or duree is None:
        return duree
    try:
        veilles = v[0].resoudre(v[1]) if hasattr(v[0], "resoudre") else v[1]
        veille = float(v[0].retrancher(duree, fin, veilles)["veille_s"])
    except Exception:  # noqa: BLE001 -- fail-open
        return duree
    return round(duree - veille, 3) if veille > 0 else duree


def _fin_sortie(r):
    """End of a unit's run: last write of its output file (parallel results are read later)."""
    try:
        return os.path.getmtime(r["sortie"])
    except (OSError, KeyError, TypeError, ValueError):
        return time.time()

DELAI = 540  # seconds per suite: below the 600 s foreground cap of the Bash tool
MAX_ECHECS = 10

_RESUME = re.compile(r"\b(passed|failed|errors?|skipped|xfailed|xpassed|deselected|no tests ran)\b.*\bin [\d.]+s")
_ECHEC = re.compile(r"^(FAILED|ERROR) (\S+)")
_PASSE = re.compile(r"^PASSED (\S+)")
_INTROUVABLE = re.compile(r"^ERROR: (?:file or directory )?not found: (.+?)\s*$")
_SANS_COLLECTEUR = re.compile(r"^ERROR: found no collectors for (.+?)\s*$")
MAX_REJEUX = 5  # pytest runs of one --depuis-porte replay (each extra run sets ids aside)
RACINE_DEPOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAMPON_REL = ".claude/supervision/gate_ci_off.json"  # same as scripts/gate_ci_off.py
REFERENCE_REL = ".claude/supervision/ci_off_baseline.json"  # same as gate_ci_off.BASELINE_REL
SEUIL_ATTERRISSAGE = 60.0  # seconds: landing list SLOW_TEST_FILES (slow marker, suite_atterrissage)
SEUIL_LENT = 150.0  # seconds: queue list NONREG_QUEUE_FILES (--depuis-diff -> file_nonreg)
LISTES_LENTES = (("SLOW_TEST_FILES", SEUIL_ATTERRISSAGE), ("NONREG_QUEUE_FILES", SEUIL_LENT))
BLOC_FILE = "NONREG_QUEUE_FILES"
COUPURE_VOIE = 120.0  # story 24.20: a suite measured above it goes to the second lane (queue)
FACTEUR_PIC = 3.0  # a measure above 3x the recorded value of that file is a spike: not written
CONFTEST_REL = "tests/conftest.py"
JOBS_DEFAUT = 4  # story 24.12: suites replayed at the same time by the CLI (-j 1 = the serial behaviour)
DUREES_NOM = "durees_suites.json"  # {test file basename: last measured seconds}, next to the lot folders
SEUIL_PETITE = 1.0  # story 24.19: seconds; recorded duration below it = "small suite", grouped in one pytest process
ENV_SONDE_GIT = "REJOUER_SONDE_GIT"  # story 24.19: "<relacher>,<doute>" (0/1), read by tests/conftest.py instead of probing git
SERIE_REL = "scripts/suites_serie.json"  # versioned: {"suites": [basenames that must never run in parallel]}


def _bloc_lent(bloc):
    return re.compile(rf"(?ms)^{bloc} = \{{\n(.*?)^\}}")


_ENTREE_LENTE = re.compile(r'^\s*"([^"]+)":\s*([0-9.]+),?\s*(?:#.*)?$')  # trailing comment allowed
AU_PLAFOND = "killed at the cap"  # comment marker of an entry recorded from a timeout (a lower bound)
_horloge = time.monotonic  # module attribute: tests simulate durations


def sonde_charge():
    """None when the machine is quiet enough for a duration to be written, else the reason.
    Reuses file_nonreg's probes (other `-m pytest` processes, then CPU vs SEUIL_CPU): the same
    rule that decides when the queue may start a job. Unknown load (no file_nonreg) = loaded."""
    try:
        import file_nonreg  # noqa: PLC0415  optional in kit copies (ImportError handled)
    except ImportError:
        return "file_nonreg.py absent : charge inconnue"
    try:
        pids = file_nonreg.autres_pytest()
        if pids:
            return f"autre(s) pytest en cours (pid {', '.join(map(str, pids))})"
        cpu = file_nonreg.cpu_pct()
    except Exception as exc:  # a failing probe (ctypes, WMI) never stops the replay: unknown = loaded
        return f"sonde en echec ({type(exc).__name__}) : charge inconnue"
    if cpu is None:
        return "CPU inconnu : charge inconnue"
    if cpu > file_nonreg.SEUIL_CPU:
        return f"CPU {cpu:.0f} % > {file_nonreg.SEUIL_CPU:.0f} %"
    return None


_sonde_charge = sonde_charge  # module attribute: tests simulate the load


def _creer_bt(dossier):
    """Create the first free ``bt<N>`` atomically (mkdir), return (n, path). An ``N`` whose
    ``sortie<N>-*`` output is still there is skipped: a green replay purges its ``bt<N>`` but keeps
    the outputs, and reusing ``N`` made ``open(sortie, "xb")`` raise FileExistsError."""
    pris = {int(m.group(1)) for m in map(re.compile(r"sortie(\d+)-").match, os.listdir(dossier)) if m}
    n = 1
    while True:
        if n in pris:
            n += 1
            continue
        bt = os.path.join(dossier, f"bt{n}")
        try:
            os.mkdir(bt)
            return n, bt
        except FileExistsError:
            n += 1


def _nom_fichier(suite):
    base = os.path.basename(suite.rstrip("/\\").split("::")[0]) or "suite"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", base)[:60]


def _decoder_console(octets):
    """Decode a Windows console tool output (OEM code page, e.g. cp850 'SUCCES' accented)."""
    for enc in ("oem", "mbcs", "utf-8"):
        try:
            return octets.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return octets.decode("ascii", errors="backslashreplace")  # pragma: no cover


def _depot_englobant(chemin):
    """Return the git working tree containing ``chemin`` (walk up looking for ``.git``, a dir
    or a worktree's file; no git launched), or None."""
    d = os.path.realpath(os.path.abspath(chemin))
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _sur(texte, out):
    """``texte`` re-encodable on ``out`` (a cp1252 console cannot print U+FFFD)."""
    enc = getattr(out, "encoding", None) or "ascii"
    try:
        return texte.encode(enc, errors="replace").decode(enc)
    except LookupError:  # pragma: no cover
        return texte.encode("ascii", errors="replace").decode("ascii")


def _repli_kill(proc):
    with contextlib.suppress(OSError):
        proc.kill()


def _tuer_arbre(proc):
    """Kill ``proc`` and its children (Windows: taskkill /T; elsewhere: the process group).
    Return (arbre_tue, message, detail): arbre_tue is True only when the tree kill succeeded;
    message is short ASCII (printed), detail the raw taskkill output (lot file only)."""
    detail = ""
    if os.name == "nt":
        try:
            r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                               timeout=60, check=False)
            detail = _decoder_console(r.stdout + r.stderr).strip()
            if r.returncode == 0:
                ok, msg = True, "arbre tue (taskkill code 0)"
            else:
                _repli_kill(proc)
                ok, msg = False, (f"taskkill code {r.returncode} : "
                                  "repli proc.kill, enfants peut-etre vivants")
        except (subprocess.TimeoutExpired, OSError) as exc:
            _repli_kill(proc)
            ok, msg = False, f"taskkill en echec ({type(exc).__name__}) : repli proc.kill, enfants peut-etre vivants"
    else:  # pragma: no cover - POSIX path, not exercised here (tree-kill test is Windows-only, CI off)
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            ok, msg = True, "arbre tue (killpg)"
        except OSError as exc:
            _repli_kill(proc)
            ok, msg = False, f"killpg en echec ({exc}) : repli proc.kill"
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:  # pragma: no cover
        _repli_kill(proc)
        proc.wait()
    return ok, msg, detail


def resumer(texte, max_echecs=MAX_ECHECS):
    """(summary line or None, first failing ids, number of extra failing ids)."""
    resume = None
    ids = []
    for ligne in texte.splitlines():
        m = _ECHEC.match(ligne)
        if m:
            ids.append(f"{m.group(1)} {m.group(2)}")
        elif _RESUME.search(ligne):
            resume = ligne.strip().strip("=").strip()
    return resume, ids[:max_echecs], max(0, len(ids) - max_echecs)


_SESSION = re.compile(r"\bin (\d+(?:\.\d+)?)s\b")


def duree_pytest(resume):
    """User decision (story 24.19): the pytest session time ("... in 0.42s") of a summary line, i.e.
    the duration WITHOUT the fixed per-process overhead (interpreter start, plugin and conftest
    import, ~3.9 s measured); None when absent. pytest's clock starts at session start, so it is a
    property of the test file, not of the machine's process-spawn cost."""
    m = _SESSION.search(resume or "")
    return float(m.group(1)) if m else None


def _racine_principale(cwd):
    """Main checkout of the repository holding ``cwd`` (parent of the common git dir), or None."""
    try:
        r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd,
                           capture_output=True, timeout=30, stdin=subprocess.DEVNULL, check=False)
        commun = r.stdout.decode("utf-8", "replace").strip()
        return os.path.dirname(commun) if r.returncode == 0 and commun else None
    except (OSError, subprocess.SubprocessError):
        return None


def chemin_reference(reference=None, cwd=None):
    """The reds reference to read (see the module docstring), or None when none exists."""
    if reference:
        return reference
    if os.environ.get("GATE_CI_OFF_BASELINE_PATH"):
        return os.environ["GATE_CI_OFF_BASELINE_PATH"]
    for racine in (cwd or RACINE_DEPOT, _racine_principale(cwd or RACINE_DEPOT)):
        if racine and os.path.isfile(os.path.join(racine, *REFERENCE_REL.split("/"))):
            return os.path.join(racine, *REFERENCE_REL.split("/"))
    return None


def lire_reference(chemin):
    """(set of reference red ids, label "main@<sha10>"). Missing/unreadable: (empty set, None)."""
    if not chemin:
        return set(), None
    try:
        with open(chemin, encoding="utf-8") as fh:
            donnees = json.load(fh)
        rouges = donnees["red"]
        if not isinstance(rouges, list) or not all(isinstance(i, str) for i in rouges):
            return set(), None
    except (OSError, ValueError, KeyError, TypeError):
        return set(), None
    sha = donnees.get("origin_main")
    return {i.strip() for i in rouges if i.strip()}, f"main@{str(sha)[:10] if sha else '?'}"


def rejouer_une(dossier, suite, delai=DELAI, python=None, cwd=None, cibles=None, options=(),
                sans_env=()):
    """Run one suite. Return dict(suite, code, bt, sortie, delai_depasse).
    ``cibles`` replaces ``[suite]`` as the pytest targets (``suite`` then only names the
    output file), ``options`` are appended, ``sans_env`` variables are dropped for the child."""
    n, bt = _creer_bt(dossier)
    sortie = os.path.join(dossier, f"sortie{n}-{_nom_fichier(suite)}.txt")
    cmd = [python or sys.executable, "-m", "pytest", *(cibles or [suite]), "-q", "-rfE", "--no-cov",
           "-p", "no:cacheprovider", "--basetemp", bt, *options]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for nom in sans_env:
        env.pop(nom, None)
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    depasse, arret, detail = False, None, ""
    with open(sortie, "xb") as fh:
        fh.write(("$ " + " ".join(cmd) + "\n").encode("utf-8"))
        fh.flush()
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                cwd=cwd, env=env, **kw)
        try:
            code = proc.wait(timeout=delai)
        except subprocess.TimeoutExpired:
            depasse = True
            _ok, arret, detail = _tuer_arbre(proc)
            code = None
        except BaseException:  # parent killed / Ctrl+C: the child has its own group, kill it too
            _tuer_arbre(proc)
            raise
    if depasse:
        with open(sortie, "ab") as fh:
            fh.write(f"\n[rejouer_suites] delai depasse ({delai:g} s) : {arret}\n"
                     f"[rejouer_suites] sortie de taskkill : {detail}\n".encode())
    return {"suite": suite, "code": code, "bt": bt, "sortie": sortie, "delai_depasse": depasse,
            "arret": arret}


RESUME_NOM = "resume.json"
MAX_CIBLES = 100  # story 28.42: above it the suite is replayed whole (argv length, little to gain)
ETIQUETTE_CIBLES = "[echecs seuls : {k} id(s)]"
_HEX = re.compile(r"[0-9a-f]{4,64}")


def _resoudre_tete(ref, cwd):
    """Full sha of commit ``ref`` in ``cwd`` (hex only, no git option injection), or None."""
    if not isinstance(ref, str) or not _HEX.fullmatch(ref.strip().lower()):
        return None
    try:
        r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref.strip().lower() + "^{commit}"],
                           cwd=cwd, capture_output=True, timeout=30, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    tete = r.stdout.decode("ascii", "replace").strip()
    return tete if r.returncode == 0 and _HEX.fullmatch(tete) else None


def ecrire_resume(dossier, lot, suites, code, lignes, cwd=None, unites=None):
    """Record the replay summary WITH the HEAD it was run at (``<lot>/resume.json``); a review voice
    at the same HEAD reuses it (``reutiliser_resume``) instead of replaying. Return the path.
    ``unites`` (story 28.42): per replay unit, its members, code, timeout flag, output file and
    number of targeted ids (None = whole suite), read back by ``--echecs-seuls``."""
    chemin = os.path.join(dossier, RESUME_NOM)
    donnees = {"head": _tete_depot(cwd or RACINE_DEPOT), "lot": lot, "suites": list(suites),
               "code": code, "lignes": list(lignes)}
    if unites is not None:
        donnees["unites"] = list(unites)
    with open(chemin, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(donnees, fh, ensure_ascii=False, indent=2)
    return chemin


def _id_coupe(nodeid):
    """True when a parametrised id looks cut at a space (``[`` without its ``]``)."""
    return nodeid.count("[") != nodeid.count("]")


def _echecs_de_sortie(chemin):
    """All failing node ids (``FAILED``/``ERROR`` lines) of a replay output, or None if unreadable."""
    try:
        with open(chemin, encoding="utf-8", errors="replace") as fh:
            texte = fh.read()
    except OSError:
        return None
    return [m.group(2) for m in map(_ECHEC.match, texte.splitlines()) if m]


def _cibles_unite(suite, unite):
    """(node ids to replay, None) or (None, reason to replay ``suite`` whole) from one previous unit."""
    code = unite.get("code")
    if unite.get("delai_depasse"):
        return None, "delai depasse au rejeu precedent"
    if code == 0:
        return None, "aucun echec au rejeu precedent"
    if code != 1:
        return None, f"rejeu precedent sans liste d'echecs fiable (code {code})"
    ids = _echecs_de_sortie(str(unite.get("sortie") or ""))
    if ids is None:
        return None, f"sortie du rejeu precedent illisible ({unite.get('sortie')})"
    membres = unite.get("membres") or []
    if len(membres) > 1:  # a group of small suites: keep the ids of this member's file
        ids = [i for i in ids if _base(i) == _base(suite)]
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None, "aucun id en echec nomme dans la sortie du rejeu precedent"
    if any(_id_coupe(i) for i in ids):
        return None, "id en echec coupe a un espace dans la sortie du rejeu precedent"
    if len(ids) > MAX_CIBLES:
        return None, f"plus de {MAX_CIBLES} ids en echec"
    return ids, None


def _resume_precedent(chemin, cwd):
    """(reason to replay every suite whole or None, units of the previous replay) -- story 28.42."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            resume = json.load(fh)
    except FileNotFoundError:
        return f"aucun rejeu precedent ({chemin} absent)", []
    except (OSError, ValueError):
        return f"rejeu precedent illisible ({chemin})", []
    resume = resume if isinstance(resume, dict) else {}
    unites, ancienne = resume.get("unites"), resume.get("head")
    if not isinstance(unites, list):
        return "rejeu precedent sans detail par suite (format anterieur a la story 28.42)", []
    tete = _tete_depot(cwd or RACINE_DEPOT)
    if not tete or not isinstance(ancienne, str) or ancienne.strip().lower() != tete.strip().lower():
        return (f"rejeu precedent enregistre a un autre HEAD ({str(ancienne)[:10]}, HEAD courant "
                f"{str(tete)[:10]})"), unites
    return None, unites


def cibles_echecs_seuls(racine, lot, suites, cwd=None, out=None):
    """Story 28.42: {suite: failing node ids of the previous replay of ``lot``} for the suites that
    can be replayed on their failures only; every other suite is announced as replayed whole, with
    the reason. The previous replay must have been recorded at the CURRENT HEAD of ``cwd``."""
    out = out or sys.stdout
    raison, unites = _resume_precedent(os.path.join(tmp_lot.dossier_lot(racine, lot), RESUME_NOM), cwd)
    cibles = {}
    for suite in suites:
        pourquoi = raison
        if pourquoi is None:
            unite = next((u for u in unites if isinstance(u, dict) and suite in (u.get("membres") or [])), None)
            if unite is None:
                pourquoi = "suite absente du rejeu precedent"
            else:
                ids, pourquoi = _cibles_unite(suite, unite)
                if ids:
                    cibles[suite] = ids
        if pourquoi is not None:
            print(_sur(f"echecs seuls : {suite} rejouee en entier -- {pourquoi}", out), file=out)
    return cibles


def evaluer_resume(chemin, cwd=None):
    """(state, summary): ``reutilisable`` when the recorded HEAD resolves to the repository's current
    full HEAD, ``perime`` when it resolves to another commit, ``invalide`` for anything unusable
    (missing file, non-object JSON, no/non-hex/unknown/unresolvable head, no lines list)."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            resume = json.load(fh)
    except (OSError, ValueError):
        return "invalide", None
    if not isinstance(resume, dict) or not isinstance(resume.get("lignes"), list):
        return "invalide", None
    ancienne = _resoudre_tete(resume.get("head"), cwd or RACINE_DEPOT)
    courante = _tete_depot(cwd or RACINE_DEPOT)
    if ancienne is None or courante is None:
        return "invalide", resume
    return ("reutilisable" if ancienne == courante.strip().lower() else "perime"), resume


def reutiliser_resume(chemin, cwd=None, out=None):
    """Review voice: print the writer's summary when it was recorded at the current HEAD (no replay
    launched, the recorded exit code returned); refuse it (exit 2) as stale or invalid otherwise."""
    out = out or sys.stdout
    etat, resume = evaluer_resume(chemin, cwd)
    if etat != "reutilisable":
        print(_sur(f"resume {etat} : {chemin} -- rejouer au HEAD courant", out), file=out)
        return 2
    unites = resume.get("unites") if isinstance(resume.get("unites"), list) else []
    if any(isinstance(u, dict) and u.get("cibles") for u in unites):  # story 28.42
        print(_sur(f"resume partiel (echecs seuls) : {chemin} -- rejouer les suites completes", out), file=out)
        return 2
    print(_sur(f"resume reutilise (HEAD {str(resume['head'])[:10]}, aucun rejeu)", out), file=out)
    for ligne in resume["lignes"]:
        print(_sur(str(ligne), out), file=out)
    code = resume.get("code")
    return code if isinstance(code, int) and not isinstance(code, bool) else 1


_DIFF_FICHIER = re.compile(r"^diff --git a/.*? b/(.+)$")
_DEF_AJOUTE = re.compile(r"^\+\s*(?:async\s+)?def\s+(\w+)")


def generer_claims(diff):
    """CLAIMS block of a review/fix brief, generated from a unified diff (never from memory):
    one line per touched file with its +/- counts and the functions it adds."""
    fichiers, cour = [], None
    for ligne in str(diff).splitlines():
        m = _DIFF_FICHIER.match(ligne)
        if m:
            cour = {"chemin": m.group(1), "plus": 0, "moins": 0, "defs": [], "hunk": False}
            fichiers.append(cour)
        elif cour is None:
            continue
        elif ligne.startswith("@@"):
            cour["hunk"] = True
        elif cour["hunk"] and ligne.startswith("+"):
            cour["plus"] += 1
            d = _DEF_AJOUTE.match(ligne)
            if d:
                cour["defs"].append(d.group(1))
        elif cour["hunk"] and ligne.startswith("-"):
            cour["moins"] += 1
    if not fichiers:
        return "CLAIMS: none -- the diff is empty (nothing to claim; invent none)"
    plus, moins = sum(f["plus"] for f in fichiers), sum(f["moins"] for f in fichiers)
    out = [f"CLAIMS (generated from the diff: {len(fichiers)} file(s), +{plus}/-{moins}):"]
    for f in fichiers:
        ajoute = f"; adds: {', '.join(f['defs'])}" if f["defs"] else ""
        out.append(f"- {f['chemin']}: +{f['plus']}/-{f['moins']}{ajoute}")
    return "\n".join(out)


def claims_depuis_git(ref, cwd=None):
    """``generer_claims`` of ``git diff <ref>`` (working tree included) in ``cwd``."""
    return generer_claims(_git(["diff", "--no-color", "--no-ext-diff", ref, "--"], cwd or RACINE_DEPOT))


_SLOT = re.compile(r"\{\{(\w+)\}\}")
SLOTS_GENERES = ("claims",)  # generated from the diff, never typed by the caller


class SlotsInvalides(ValueError):
    """Story 29.4: a template instantiated with a missing or an unknown slot; nothing is rendered."""

    def __init__(self, gabarit, manquants, inconnus, proches):
        self.manquants, self.inconnus, self.proches = list(manquants), list(inconnus), dict(proches)
        parties = []
        if self.manquants:
            parties.append("missing slot(s): " + ", ".join(self.manquants))
        if self.inconnus:
            decrits = []
            for nom in self.inconnus:
                if nom in SLOTS_GENERES:
                    decrits.append(f"{nom} (generated from the diff, never passed)")
                elif nom in self.proches:
                    decrits.append(f"{nom} (closest declared slot: {self.proches[nom]})")
                else:
                    decrits.append(nom)
            parties.append("unknown slot(s): " + ", ".join(decrits))
        super().__init__(f"template {os.path.basename(str(gabarit))}: " + "; ".join(parties))


GABARIT_VOIX_REVUE = "review-voice.md"
TYPE_VOIX_REVUE = "subagent_type: bmad-revue"


class RoutageInvalide(ValueError):
    """A review-voice brief rendered without ``subagent_type: bmad-revue``: without a type the Agent
    call falls back on general-purpose (measured worse on duration, tokens and budget overruns)."""

    def __init__(self, gabarit):
        super().__init__(f"template {os.path.basename(str(gabarit))}: rendered brief lacks "
                         f"`{TYPE_VOIX_REVUE}` (review voices must be launched with bmad-revue)")


def _slots_du_texte(texte):
    """Slots of a template text in order of first appearance, duplicates dropped."""
    return list(dict.fromkeys(m.group(1) for m in _SLOT.finditer(texte)))


def slots_du_gabarit(gabarit):
    """Story 29.4: exact slot list of a template file (order of first appearance), the generated
    ``claims`` left out: what a caller of ``instancier_brief`` must pass, no more, no less."""
    with open(gabarit, encoding="utf-8") as fh:
        return [s for s in _slots_du_texte(fh.read()) if s not in SLOTS_GENERES]


def instancier_brief(gabarit, slots, ref, cwd=None):
    """Instantiate a versioned template: ``{{claims}}`` is generated from the diff against ``ref``,
    the other slots come from ``slots``; ONE substitution pass (a value is never re-expanded).
    Strict (story 29.4): a declared slot left out or a slot the template does not declare raises
    ``SlotsInvalides`` naming them (with the closest declared slot for a typo); no brief rendered."""
    with open(gabarit, encoding="utf-8") as fh:
        texte = fh.read()
    declares = _slots_du_texte(texte)
    attendus = [s for s in declares if s not in SLOTS_GENERES]
    manquants = [s for s in attendus if s not in slots]
    inconnus = [s for s in slots if s not in attendus]
    if manquants or inconnus:
        proches = {}
        for nom in inconnus:
            if nom not in SLOTS_GENERES:
                trouve = difflib.get_close_matches(str(nom), attendus, n=1, cutoff=0.6)
                if trouve:
                    proches[nom] = trouve[0]
        raise SlotsInvalides(gabarit, manquants, inconnus, proches)
    valeurs = {k: str(v) for k, v in slots.items()}
    if "claims" in declares:
        valeurs["claims"] = claims_depuis_git(ref, cwd)
    rendu = _SLOT.sub(lambda m: valeurs[m.group(1)], texte)
    if os.path.basename(str(gabarit)) == GABARIT_VOIX_REVUE and TYPE_VOIX_REVUE not in rendu:
        raise RoutageInvalide(gabarit)
    return rendu


def lire_durees(chemin):
    """{basename: seconds} recorded by a previous replay; {} when missing or unreadable."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    return {k: float(v) for k, v in d.items()
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and v == v}


def ecrire_durees(chemin, nouvelles):
    """Merge ``nouvelles`` into the durations file (atomic replace); a write failure is not fatal."""
    if not nouvelles:
        return
    d = lire_durees(chemin)
    d.update(nouvelles)
    tmp = f"{chemin}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline=chr(10)) as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, chemin)
    except OSError:
        pass


def lire_serie(chemin=None):
    """Basenames of the versioned serial list (suites that break when run in parallel)."""
    chemin = chemin or os.path.join(RACINE_DEPOT, *SERIE_REL.split("/"))
    try:
        with open(chemin, encoding="utf-8") as fh:
            d = json.load(fh)
        return {x for x in d.get("suites", []) if isinstance(x, str)}
    except (OSError, ValueError, AttributeError):
        return set()


def regrouper_petites(suites, durees, serie, seuil=SEUIL_PETITE):
    """Story 24.19: units (lists of suites) where the suites with a recorded duration below ``seuil``
    (whole files, not in ``serie``) share ONE unit, placed where the first of them was; others stay alone."""
    petites = [s for s in suites if "::" not in s and _base(s) not in serie
               and 0 < durees.get(_base(s), float("inf")) < seuil]  # 0 s = no measure, not "small"
    if len(petites) < 2:
        return [[s] for s in suites]
    unites, pose = [], False
    for s in suites:
        if s in petites:
            if not pose:
                unites.append(petites)
                pose = True
        else:
            unites.append([s])
    return unites


_SONDE_GIT: list = []  # one-element cache of sonde_git()


def sonde_git(base_dir=None):
    """Story 24.19: the session git probes of tests/conftest.py, run once here and handed to every
    pytest child through ENV_SONDE_GIT ("<relacher>,<doute>"); "0,0" off Windows or without git.
    ``base_dir``: where to probe -- the replay root, beside the children's basetemps (not %TEMP%,
    whose ACL may differ)."""
    if _SONDE_GIT:
        return _SONDE_GIT[0]
    import tempfile
    rel = dou = 0
    if os.name == "nt":
        base = tempfile.mkdtemp(prefix="sonde-git-", dir=base_dir)
        try:
            def g(cwd, *a):
                return subprocess.run(["git", *a], cwd=cwd, capture_output=True, timeout=60, check=False)
            d = os.path.join(base, "a")
            os.mkdir(d, 0o700)
            rel = int(g(d, "init", "-q").returncode != 0)
            for nom, mode in (("b", None), ("c", 0o700)):
                d = os.path.join(base, nom)
                os.mkdir(d) if mode is None else os.mkdir(d, mode)
                if g(d, "init", "-q").returncode != 0:
                    continue
                r = g(d, "status", "--porcelain")
                if r.returncode != 0 and b"dubious ownership" in r.stderr:
                    dou = 1
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            shutil.rmtree(base, ignore_errors=True)
    _SONDE_GIT.append(f"{rel},{dou}")
    return _SONDE_GIT[0]


def _bt_presents(dossier):
    return {n for n in os.listdir(dossier) if re.fullmatch(r"bt\d+", n) and os.path.isdir(os.path.join(dossier, n))}


def purger_scratch(dossier, garder=frozenset()):
    """Story 24.19: remove the ``bt<N>`` basetemps created by a green replay (the outputs and resume.json stay);
    those already there before it (``garder``, e.g. a red replay of the same lot name) are kept."""
    for nom in _bt_presents(dossier) - set(garder):
        shutil.rmtree(os.path.join(dossier, nom), ignore_errors=True)


def _base(suite):
    return os.path.basename(suite.replace("\\", "/")).split("::")[0]


def ordre_lpt(suites, durees):
    """Indexes of ``suites``, longest recorded duration first; unknown durations first (worst case),
    ties and unknowns keep the given order."""
    return sorted(range(len(suites)), key=lambda i: -durees.get(_base(suites[i]), float("inf")))


def executer_parallele(suites, jobs, durees, serie, travail):
    """Run ``travail(index)`` for every suite, ``jobs`` at a time, longest first; a suite of ``serie``
    runs alone (no other suite at the same time). Return {index: result}."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    ordre = ordre_lpt(suites, durees)
    res = {}
    gros = threading.Lock()
    verrou_serie = threading.Condition()
    actifs = [0]
    exclusif = [False]

    def un(i):
        solo = _base(suites[i]) in serie
        with verrou_serie:
            if solo:
                while actifs[0] or exclusif[0]:
                    verrou_serie.wait()
                exclusif[0] = True
            else:
                while exclusif[0]:
                    verrou_serie.wait()
            actifs[0] += 1
        try:
            r = travail(i)
        finally:
            with verrou_serie:
                actifs[0] -= 1
                exclusif[0] = False
                verrou_serie.notify_all()
        with gros:
            res[i] = r

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        for f in [ex.submit(un, i) for i in ordre]:
            f.result()
    return res


SEUIL_PORTE = 850.0  # story 26.2: gate-stamp duration above which a file enters BOTH slow lists
_NOM_SUITE = re.compile(r"[A-Za-z0-9_.-]+\.py")  # story 28.4: a list key is a plain test file name
CHARGE_PORTE = "porte complete parallele, mesure prise sous charge (arbitrage hub:retro-2026-11-26)"


def duree_connue(suite, racine, cwd=None):
    """Story 26.2: highest known duration (s) of a WHOLE test file: durees_suites.json next to the
    lot folders, then both slow lists of tests/conftest.py; None when unknown or a node id."""
    if "::" in suite:
        return None
    nom = _base(suite)
    conftest = os.path.join(cwd or RACINE_DEPOT, *CONFTEST_REL.split("/"))
    vues = [lire_durees(os.path.join(racine, DUREES_NOM)).get(nom)]
    vues += [lire_liste_lente(conftest, bloc).get(nom) for bloc, _ in LISTES_LENTES]
    vues = [v for v in vues if v is not None]
    return max(vues) if vues else None


CODE_DEPOSE = 3  # story 26.2 review T2: suites deposited in the queue, NOT run -- never read as green


def deposer_longues(racine, lot, suites, delai=DELAI, cwd=None, out=None):
    """Story 26.2 (AC26.2.1): suites whose known duration exceeds ``delai`` go to the file_nonreg
    queue as ONE job, never attempted in the foreground. Return (remaining suites, exit code):
    CODE_DEPOSE when a job is pending (not run, so not green); without file_nonreg (kit copy) the
    long suites stay in the foreground with a warning, never dropped."""
    out = out or sys.stdout
    longues = [s for s in suites if (duree_connue(s, racine, cwd) or 0.0) > delai]
    if not longues:
        return list(suites), 0
    reste = [s for s in suites if s not in longues]
    try:
        import file_nonreg  # noqa: PLC0415  optional in kit copies
    except ImportError:  # kit copy without the queue: never drop a suite, run it in the foreground
        print(_sur(f"ATTENTION : file_nonreg.py absent, suite(s) de plus de {delai:g} s rejouee(s) au premier "
                   f"plan (plafond {delai:g} s) : {' '.join(longues)}", out), file=out)
        return list(suites), 0
    dossier = tmp_lot.dossier_lot(racine, lot)
    os.makedirs(dossier, exist_ok=True)
    job = file_nonreg.ajouter(lot, os.path.abspath(cwd or RACINE_DEPOT), longues, racine=racine)
    note = (f"notes : job file_nonreg {job['id']} depose ({len(longues)} suite(s) de duree connue > "
            f"{delai:g} s : {' '.join(longues)}) ; suivi : py scripts/file_nonreg.py etat --lot {lot}")
    print(_sur(note, out), file=out)
    with open(os.path.join(dossier, "notes-nonreg.txt"), "a", encoding="utf-8", newline=chr(10)) as fh:
        fh.write(note + chr(10))
    if job.get("statut") == "ok":  # already solded green by the queue
        return reste, 0
    print(_sur(f"DÉPOSÉ, PAS EXECUTE : {' '.join(longues)} (job {job['id']}) -- code {CODE_DEPOSE}, "
               "le lot n'est PAS vert tant que le job n'est pas solde ok", out), file=out)
    return reste, CODE_DEPOSE


def maj_listes_depuis_porte(conftest, tampon, seuil=SEUIL_PORTE, charge=CHARGE_PORTE):
    """Story 26.2 (AC26.2.2): write into BOTH slow lists every file whose gate-stamp duration
    (``durees``) exceeds ``seuil``, comment = measure date + load. Measures under load are
    accepted here by arbitrage; story 23.6 (serial campaign) replaces them on a calm machine."""
    donnees = _charger_porte(tampon)
    brut = donnees.get("durees")
    if not isinstance(brut, dict):
        raise ValueError(f"tampon {tampon} : champ durees absent")
    # story 28.4: the stamp is untrusted data written into Python source, possibly committed without a
    # human (D3=B): finite numbers only (``inf`` would break conftest.py), plain test file names only
    durees = {_base(k): float(v) for k, v in brut.items()
              if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
              and float(v) > seuil and isinstance(k, str) and _NOM_SUITE.fullmatch(_base(k))}
    commande = f"gate_ci_off.json du {donnees.get('date', '?')}, charge : {charge}"
    jour = str(donnees.get("date") or "")[:10] or None
    return {bloc: regenerer_liste_lente(conftest, durees, seuil=seuil, commande=commande, bloc=bloc, jour=jour)
            for bloc, _ in LISTES_LENTES}


def rejouer(racine, *args, economiser=False, **kw):
    """Story 24.19: ``economiser`` (CLI) = git probe cached for the children, small suites grouped,
    scratch purged on a green lot; the cache variable is restored on exit."""
    ancien = os.environ.get(ENV_SONDE_GIT)
    if economiser and ancien is None:
        os.makedirs(racine, exist_ok=True)
        os.environ[ENV_SONDE_GIT] = sonde_git(racine)
    try:
        return _rejouer(racine, *args, economiser=economiser, **kw)
    finally:
        if ancien is None:
            os.environ.pop(ENV_SONDE_GIT, None)


def _preparer_dossier_lot(racine, lot, delai, max_echecs):
    """Check the bounds, create the lot folder; return (folder, its basetemp folders before the run)."""
    if not delai > 0:
        raise ValueError(f"--delai doit etre > 0 (recu {delai})")
    if max_echecs < 0:
        raise ValueError(f"--max-echecs doit etre >= 0 (recu {max_echecs})")
    dossier = tmp_lot.dossier_lot(racine, lot)  # ValueError on an invalid name
    depot = _depot_englobant(dossier)
    bt_avant = _bt_presents(dossier) if os.path.isdir(dossier) else set()
    if depot:
        raise ValueError(f"dossier de lot {dossier} dans le depot git {depot} : --racine est le "
                         "PARENT des dossiers de lot (defaut C:/tmp), pas le depot")
    os.makedirs(dossier, exist_ok=True)
    return dossier, bt_avant


def _unites_rejeu(suites, economiser, profil, fdurees, serie_set):
    """Replay units: one suite each, small suites grouped under ``economiser`` (never with profil)."""
    unites = [[s] for s in suites]
    if economiser and not profil:
        unites = regrouper_petites(suites, lire_durees(fdurees), serie_set)
    return unites


def _lancer_unite(i, suites, groupes, dossier, delai, python, cwd, profil, cibles=None):
    """Run unit ``i``: (rejouer_une result, wall duration, load probe or None)."""
    suite = suites[i]
    charge = _sonde_charge() if profil else None
    debut = _horloge()
    if cibles and suite in cibles:  # story 28.42: the failing ids only, output named after the suite
        r = rejouer_une(dossier, suite, delai, python, cwd, cibles=cibles[suite])
    elif i in groupes:
        r = rejouer_une(dossier, "groupe-petites", delai, python, cwd, cibles=groupes[i])
    else:
        r = rejouer_une(dossier, suite, delai, python, cwd)
    duree = _horloge() - debut
    if profil and charge is None:
        charge = _sonde_charge()
    return r, duree, charge


def _lire_sortie(r, max_echecs, duree):
    """(summary line, failed ids, remaining count, pytest duration -- wall duration when absent)."""
    with open(r["sortie"], encoding="utf-8", errors="replace") as fh:
        resume, ids, reste = resumer(fh.read(), max_echecs)
    pure = duree_pytest(resume)  # stored durations exclude the per-process overhead
    if pure is None:
        pure = duree
    return resume, ids, reste, pure


def _noter_mesure(mesurees, r, suite, n, groupes, pure, fdurees, cible=False):
    if cible:  # story 28.42: a replay of some failing ids measures nothing
        return
    if r["code"] in (0, 1) and not r["delai_depasse"] and "::" not in suite and n not in groupes:
        mesurees[_base(suite)] = round(pure, 3)
    elif r["code"] in (0, 1) and not r["delai_depasse"] and n in groupes:
        # review point 1: a group's duration is not frozen -- each member gets its share when it
        # exceeds the recorded value, so a grown suite leaves the group (never lowered: shared overhead)
        part = round(pure / len(groupes[n]), 3)
        connues = lire_durees(fdurees)
        for m in groupes[n]:
            if part > connues.get(_base(m), 0.0):
                mesurees[_base(m)] = part


def _ligne_suite(r, resume, delai):
    """(failed?, summary line) of one unit."""
    if r["delai_depasse"]:
        return True, f"DELAI DEPASSE apres {delai:g} s ({r['arret']}) -- {resume or 'pas de resume'}"
    return r["code"] != 0, resume or f"pas de ligne de resume (code {r['code']})"


def _afficher_echecs(ids, reste, r, connus, etiquette, out):
    for i in ids:
        preexistant = i.split(" ", 1)[-1] in connus
        print(_sur(f"  {i}" + (f" (pre-existant : reference {etiquette})" if preexistant else ""), out), file=out)
    if reste:
        print(f"  ... et {reste} autre(s) echec(s)", file=out)
    print(_sur(f"  sortie : {r['sortie']}", out), file=out)


def _profiler_unite(dossier, suite, r, duree, charge, delai, durees, plafonds, out):
    print(_sur(f"  duree : {duree:.1f} s" + (f" (sous charge, non ecrite : {charge})" if charge else ""),
               out), file=out)
    with open(os.path.join(dossier, "profil.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"suite": suite, "duree_s": round(duree, 3), "code": r["code"],
                             "delai_depasse": r["delai_depasse"], "sous_charge": charge}) + "\n")
    # a measure = a WHOLE test file (no `::`) that ran to its end (code 0 or 1) or was killed
    # at the cap (a lower bound, see regenerer_liste_lente); a collection error or an
    # interrupted run (code 2..5) measures nothing
    nom = os.path.basename(suite.replace("\\", "/"))
    complet = r["delai_depasse"] or r["code"] in (0, 1)
    if (charge is None and complet and "::" not in suite and nom.startswith("test_")
            and nom.endswith(".py")):
        if r["delai_depasse"]:  # a complete measure of the same file beats a lower bound
            if nom not in durees or nom in plafonds:
                plafonds.add(nom)
                durees[nom] = max(durees.get(nom, 0.0), delai)
        else:
            if nom in plafonds:
                plafonds.discard(nom)
                del durees[nom]
            durees[nom] = max(durees.get(nom, 0.0), duree)


def _regenerer_listes_profil(cwd, lot, delai, durees, plafonds, out):
    conftest = os.path.join(cwd or RACINE_DEPOT, *CONFTEST_REL.split("/"))
    commande = f"py scripts/rejouer_suites.py {lot} <suite> --profil --delai {delai:g}"
    if os.path.isfile(conftest):
        for bloc, seuil in LISTES_LENTES:
            try:
                f = regenerer_liste_lente(conftest, durees, seuil=seuil, commande=commande, bloc=bloc,
                                          plafonds=plafonds)
            except ValueError as e:
                print(_sur(f"liste {bloc} : {e}, non regeneree", out), file=out)
                continue
            parts = [f"{k} : {', '.join(v)}" for k, v in f.items() if v]
            print(_sur(f"liste {bloc} (> {seuil:g} s) : " + ("; ".join(parts) + f" -> {conftest}"
                                                             if parts else "inchangee"), out), file=out)
    else:
        print(_sur(f"liste lente : {conftest} absent, non regeneree", out), file=out)


def _valider_cibles(cibles, profil):
    """Story 28.42: the {suite: ids} to target; refused with ``profil`` (a partial replay measures nothing)."""
    cibles = dict(cibles or {})
    if cibles and profil:
        raise ValueError("--echecs-seuls ne se combine pas avec --profil (un rejeu partiel ne mesure rien)")
    return cibles


def _nom_unite(suite, cibles):
    """(number of targeted ids or None, printed name of the unit) -- story 28.42."""
    if suite not in cibles:
        return None, suite
    nb = len(cibles[suite])
    return nb, f"{suite} {ETIQUETTE_CIBLES.format(k=nb)}"


def _annoncer_cibles(cibles, out):
    if cibles:
        print(_sur(f"echecs seuls : {len(cibles)} suite(s) rejouee(s) sur leurs seuls echecs precedents -- "
                   "rejouer sans --echecs-seuls avant de conclure au vert", out), file=out)


def _rejouer(racine, lot, suites, delai=DELAI, max_echecs=MAX_ECHECS, python=None, cwd=None, out=None,
            reference=None, profil=False, jobs=1, serie=None, economiser=False, cibles=None):
    """Replay ``suites`` (``jobs`` at a time, longest recorded first, ``serie`` suites alone; profil forces 1); print the bounded summary to ``out``. Return the exit code.
    ``profil``: print and record each suite's duration, then regenerate the slow list.
    ``cibles`` (story 28.42): {suite: node ids} replayed instead of the whole suite, never measured."""
    out = out or sys.stdout
    cibles = _valider_cibles(cibles, profil)
    connus, etiquette = lire_reference(chemin_reference(reference, cwd))
    dossier, bt_avant = _preparer_dossier_lot(racine, lot, delai, max_echecs)
    rouge = False
    lignes_resume = []  # printed summary lines, recorded with the HEAD (story 23.9)
    durees, plafonds = {}, set()  # plafonds: files whose duration is a timeout (lower bound)
    fdurees = os.path.join(os.path.dirname(dossier), DUREES_NOM)
    mesurees = {}
    if profil:
        jobs = 1  # a load probe is meaningless while other suites run
    serie_set = lire_serie() if serie is None else set(serie)
    unites = _unites_rejeu(suites, economiser, profil, fdurees,
                           serie_set | {_base(s) for s in cibles})  # a targeted suite is never grouped
    groupes = {i: u for i, u in enumerate(unites) if len(u) > 1}  # keyed by position, never by label
    suites = [" ".join(u) for u in unites]
    parallele = jobs > 1 and len(suites) > 1

    def lancer(i):
        return _lancer_unite(i, suites, groupes, dossier, delai, python, cwd, profil, cibles)

    detail = []  # story 28.42: per-unit record read back by --echecs-seuls
    pre = {}
    if parallele:
        pre = executer_parallele(suites, jobs, lire_durees(fdurees),
                                 serie_set, lancer)
    for n, suite in enumerate(suites):
        r, duree, charge = pre[n] if parallele else lancer(n)
        resume, ids, reste, pure = _lire_sortie(r, max_echecs, duree)
        fin = _fin_sortie(r)  # story 28.26: durations net of the machine's sleep
        pure, duree = duree_sans_veille(pure, fin), duree_sans_veille(duree, fin)
        nb, nom = _nom_unite(suite, cibles)
        _noter_mesure(mesurees, r, suite, n, groupes, pure, fdurees, cible=nb is not None)
        echec, ligne = _ligne_suite(r, resume, delai)
        rouge = rouge or echec
        print(_sur(f"{nom} : {ligne}", out), file=out)
        lignes_resume.append(f"{nom} : {ligne}")
        detail.append({"membres": list(unites[n]), "code": r["code"], "delai_depasse": r["delai_depasse"],
                       "sortie": r["sortie"], "cibles": nb})
        _afficher_echecs(ids, reste, r, connus, etiquette, out)
        if profil:
            _profiler_unite(dossier, suite, r, duree, charge, delai, durees, plafonds, out)
    ecrire_durees(fdurees, mesurees)
    ecrire_resume(dossier, lot, suites, 1 if rouge else 0, lignes_resume, cwd, unites=detail)
    _annoncer_cibles(cibles, out)
    if economiser and not rouge:
        purger_scratch(dossier, bt_avant)  # story 24.19: a red lot keeps its own scratch
    if profil:
        _regenerer_listes_profil(cwd, lot, delai, durees, plafonds, out)
    return 1 if rouge else 0


def lire_liste_lente(conftest, bloc=BLOC_FILE):
    """{test file: measured seconds} of the dict ``bloc`` (default: the queue list) in ``conftest``
    (read as text, never imported); {} when the file or the block is missing."""
    try:
        with open(conftest, encoding="utf-8") as fh:
            m = _bloc_lent(bloc).search(fh.read().replace("\r\n", "\n"))
    except OSError:
        return {}
    if not m:
        return {}
    return {e.group(1): float(e.group(2)) for e in map(_ENTREE_LENTE.match, m.group(1).splitlines()) if e}


def regenerer_liste_lente(conftest, durees, seuil=SEUIL_LENT, commande="", bloc=BLOC_FILE, plafonds=(),
                          jour=None):
    """In the dict ``bloc`` of ``conftest``: add or update every test file of ``durees`` measured
    above ``seuil`` (comment line: measure, date, command), REMOVE (with its comment lines) every
    listed file measured at or under it, ignore a spike above FACTEUR_PIC x the recorded value.
    A file of ``plafonds`` was killed at the cap: its duration is a LOWER BOUND, which only raises
    an existing lower entry (comment marked AU_PLAFOND); it never adds, lowers or removes one.
    The spike guard does not apply against an entry marked AU_PLAFOND (itself a lower bound).
    Unmeasured entries and the rest of the file are kept, line endings included.
    ``jour`` (gate stamp date) labels the comment « porte <jour> » instead of « --profil <today> ».
    Return {"ecrits": [...], "retires": [...], "pics": [...]} (names, in order)."""
    with open(conftest, "rb") as fh:
        brut = fh.read().decode("utf-8")
    crlf = "\r\n" in brut
    texte = brut.replace("\r\n", "\n")
    m = _bloc_lent(bloc).search(texte)
    if not m:
        raise ValueError(f"{conftest} : bloc {bloc} introuvable")
    blocs, commentaires = [], []  # [comment lines, name, entry line]
    for ligne in m.group(1).splitlines():
        e = _ENTREE_LENTE.match(ligne)
        if e:
            blocs.append([commentaires, e.group(1), ligne])
            commentaires = []
        else:
            commentaires.append(ligne)
    faits = {"ecrits": [], "retires": [], "pics": []}
    for nom, duree in durees.items():
        b_nom = next((b for b in blocs if b[1] == nom), None)
        ancien = float(_ENTREE_LENTE.match(b_nom[2]).group(2)) if b_nom else None
        ancien_au_plafond = bool(b_nom) and any(AU_PLAFOND in c for c in b_nom[0])
        au_plafond = nom in plafonds
        if au_plafond and (ancien is None or not duree > ancien or not duree > seuil):
            continue  # a lower bound never adds, never lowers, never removes
        if ancien is not None and not ancien_au_plafond and duree > FACTEUR_PIC * ancien:
            faits["pics"].append(nom)  # no spike guard against an entry that is itself a lower bound
            continue
        if not duree > seuil:
            if b_nom:
                blocs.remove(b_nom)
                faits["retires"].append(nom)
            continue
        quand = f"porte {jour}" if jour else f"--profil {time.strftime('%Y-%m-%d')}"
        note = [(f"    # > {duree:.0f} s ({AU_PLAFOND}, {quand}, > {seuil:g} s): {commande}" if au_plafond
                 else f"    # {duree:.2f} s ({quand}, > {seuil:g} s): {commande}").rstrip()]
        entree = f'    "{nom}": {round(duree, 2)},'
        for b in blocs:
            if b[1] == nom:
                b[0], b[2] = note, entree
                break
        else:
            blocs.append([note, nom, entree])
        faits["ecrits"].append(nom)
    if not (faits["ecrits"] or faits["retires"]):
        return faits
    corps = "".join("".join(c + "\n" for c in b[0]) + b[2] + "\n" for b in blocs)
    corps += "".join(c + "\n" for c in commentaires)
    texte = texte[:m.start(1)] + corps + texte[m.end(1):]
    with open(conftest, "wb") as fh:
        fh.write((texte.replace("\n", "\r\n") if crlf else texte).encode("utf-8"))
    return faits


def _git(args, cwd):
    """stdout of ``git <args>`` in ``cwd`` (utf-8); ValueError (a refusal) when git fails."""
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=cwd, capture_output=True,
                           timeout=120, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"git {' '.join(args)} : {type(exc).__name__}") from None
    if r.returncode != 0:
        raise ValueError(f"git {' '.join(args)} (code {r.returncode}) : "
                         f"{r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout.decode("utf-8", "replace")


def _est_test(chemin):
    nom = chemin.rsplit("/", 1)[-1]
    return chemin.startswith("tests/") and nom.startswith("test_") and nom.endswith(".py")


def motifs_du_diff(touches, cwd):
    """Patterns a test must cite to be selected: each touched non-test file by its basename (a
    ``.py`` by its module name), plus (story 24.20) the scripts/ modules importing or loading a
    touched module, transitively (impact_chemins.importeurs). No impact_chemins = names only."""
    motifs = set()
    for f in touches:
        nom = f.rsplit("/", 1)[-1]
        if nom and not _est_test(f):
            motifs.add(nom[:-3] if nom.endswith(".py") and len(nom) > len(".py") else nom)
    try:
        import impact_chemins  # noqa: PLC0415  shipped in the kit; absent copy = names only
    except ImportError:
        return motifs
    try:
        return motifs | impact_chemins.importeurs(touches, cwd)
    except Exception as exc:  # noqa: BLE001  reported, then names only (same rule as gate_ci_off)
        print(f"ATTENTION : graphe d'imports indisponible ({type(exc).__name__}: {exc}) : selection par noms",
              file=sys.stderr)
        return motifs


def partager_par_duree(rapides, suites, durees, coupure=None):
    """(first lane, second lane) by known duration (story 24.20): a working-tree suite measured above
    ``coupure`` (default COUPURE_VOIE) seconds goes to the second lane (queued, story 23.2); an
    unmeasured suite, or one brought by the ref only (not queueable), stays in the first lane."""
    coupure = COUPURE_VOIE if coupure is None else coupure
    voie2 = [s for s in rapides if suites[s] == "depot" and durees.get(_base(s), 0.0) > coupure]
    return sorted(s for s in rapides if s not in voie2), sorted(voie2)


def _stems_py(valeur):
    """Module names of the ``X.py`` tokens of a string (a path or a command line)."""
    stems = set()
    for t in re.split(r"[\s'\"=,;:(){}\[\]]+", valeur):
        nom = t.replace("\\", "/").rsplit("/", 1)[-1]
        if nom.endswith(".py") and len(nom) > len(".py"):
            stems.add(nom[:-3])
    return stems


def _docstrings(arbre):
    """ids of the docstring nodes (first Expr(Constant str) of a module, class or function)."""
    ids = set()
    for n in ast.walk(arbre):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            premier = n.body[0]
            if isinstance(premier, ast.Expr) and isinstance(premier.value, ast.Constant)                     and isinstance(premier.value.value, str):
                ids.add(id(premier.value))
    return ids


def _modules_du_noeud(n, docs, mods):
    """Add to ``mods`` the modules one AST node uses: an import, an import call on a constant, or
    the ``X.py`` tokens of a string constant that is not a docstring."""
    if isinstance(n, ast.Import):
        for a in n.names:
            mods.update(a.name.split("."))
    elif isinstance(n, ast.ImportFrom):
        if n.module:
            mods.update(n.module.split("."))
        mods.update(a.name for a in n.names if a.name != "*")
    elif isinstance(n, ast.Call):
        nom = getattr(n.func, "attr", None) or getattr(n.func, "id", None)
        if nom in ("import_module", "__import__", "run_module", "run_path") and n.args and isinstance(n.args[0], ast.Constant)                     and isinstance(n.args[0].value, str):
            mods.update(n.args[0].value.split("."))
    elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
        mods |= _stems_py(n.value)


def _modules_du_code_c(constantes, mods):
    """Add to ``mods`` the modules of the code after "-c", same string or next constant: parsed,
    else every identifier (fail-closed)."""
    for i, c in enumerate(constantes):
        brut = c.strip()
        if brut == "-c":
            code = constantes[i + 1] if i + 1 < len(constantes) else ""
        elif brut.startswith("-c ") or " -c " in c:
            code = c.split("-c ", 1)[1]
        else:
            continue
        sous = modules_utilises(code)
        mods |= sous if sous is not None else set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", code))


def modules_utilises(texte):
    """Modules a test source USES (story 26.1, fail-closed after review T2): every dotted segment of
    ``import a.b`` / ``from a.b import c`` plus the imported names ``c``; every ``X.py`` token, and
    every module named after ``-m`` / by ``__import__`` / ``import_module``, found in ANY string
    constant of the module (containers, concatenations, defaults, f-string parts included). Only a
    docstring or a comment is a citation. When in doubt, keep the suite. None = unparseable."""
    try:
        with warnings.catch_warnings():  # a suite's invalid escapes are not the replay's business
            warnings.simplefilter("ignore", SyntaxWarning)
            arbre = ast.parse(texte)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    docs = _docstrings(arbre)
    mods = set()
    for n in ast.walk(arbre):
        _modules_du_noeud(n, docs, mods)
    # the token after "-m", be it in the same string ("-m cible") or the next constant (["-m", "cible"])
    constantes = [n.value for n in ast.walk(arbre)
                  if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    jetons = [t for c in constantes for t in c.split()]
    for i, t in enumerate(jetons[:-1]):
        if t == "-m":
            mods.update(jetons[i + 1].split("."))
    # a constant naming a module by itself ("cible", "scripts/cible", "scripts.cible"): kept (review T2 C)
    for c in constantes:
        nom = c.strip().replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if nom and all(p.isidentifier() for p in nom.split(".")):
            mods.update(nom.split("."))
    _modules_du_code_c(constantes, mods)
    return mods


def suites_du_diff(ref, cwd):
    """{"touches": [files touched since merge-base(ref, HEAD), working tree included],
    "suites": {test path: "depot" | ref}} -- a test cites a touched file by its basename (a
    ``.py`` by its module name); "depot" = in the working tree, ref = brought by ``ref`` only."""
    base = _git(["merge-base", ref, "HEAD"], cwd).strip()
    touches = sorted({f for f in (_git(["diff", "--name-only", base], cwd).splitlines()
                                  + _git(["ls-files", "--others", "--exclude-standard"], cwd).splitlines())
                      if f.strip()})
    motifs = motifs_du_diff(touches, cwd)
    suites = {}
    for f in touches:
        if _est_test(f) and os.path.isfile(os.path.join(cwd, *f.split("/"))):
            suites[f] = "depot"

    modules = {mo for mo in motifs if "." not in mo}  # .py stems and importers (story 26.1)
    noms = motifs - modules

    def cite(texte):
        if any(no in texte for no in noms):
            return True
        if not modules:
            return False
        utilises = modules_utilises(texte)
        if utilises is None:  # unparseable suite: name selection, never a silent drop
            return any(mo in texte for mo in modules)
        return bool(utilises & modules)
    locaux = set()
    for dossier, _sous_dossiers, fichiers in os.walk(os.path.join(cwd, "tests")):
        for nom in fichiers:
            rel = os.path.relpath(os.path.join(dossier, nom), cwd).replace("\\", "/")
            if not _est_test(rel):
                continue
            locaux.add(rel)
            with open(os.path.join(dossier, nom), encoding="utf-8", errors="replace") as fh:
                if cite(fh.read()):
                    suites.setdefault(rel, "depot")
    for rel in _git(["ls-tree", "-r", "--name-only", ref, "--", "tests"], cwd).splitlines():
        if _est_test(rel) and rel not in locaux and cite(_git(["show", f"{ref}:{rel}"], cwd)):
            suites.setdefault(rel, ref)
    return {"touches": touches, "suites": suites}


def rejouer_depuis_diff(racine, lot, ref, delai=DELAI, max_echecs=MAX_ECHECS, python=None, cwd=None,
                        out=None, reference=None, profil=False):
    """Replay the suites citing the diff against ``ref``; slow ones go to the single queue as one
    job cited in the notes. Return the exit code (1 when a slow suite brought by ``ref`` could
    not be queued: it is absent from the working tree)."""
    out = out or sys.stdout
    cwd = cwd or RACINE_DEPOT
    dossier = tmp_lot.dossier_lot(racine, lot)  # ValueError on an invalid name
    depot = _depot_englobant(dossier)
    if depot:
        raise ValueError(f"dossier de lot {dossier} dans le depot git {depot} : --racine est le "
                         "PARENT des dossiers de lot (defaut C:/tmp), pas le depot")
    sel = suites_du_diff(ref, cwd)
    lents = lire_liste_lente(os.path.join(cwd, *CONFTEST_REL.split("/")))
    suites = sel["suites"]
    print(_sur(f"diff contre {ref} : {len(sel['touches'])} fichier(s) touche(s), {len(suites)} suite(s) "
               f"citante(s)", out), file=out)
    lentes = sorted(s for s in suites if s.rsplit("/", 1)[-1] in lents)
    rapides = sorted(s for s in suites if s not in lentes)
    os.makedirs(dossier, exist_ok=True)
    code = 0
    non_deposees = [s for s in lentes if suites[s] != "depot"]
    if non_deposees:
        code = 1
        print(_sur(f"ATTENTION : suite(s) lente(s) apportee(s) par {ref}, absente(s) du depot, NON deposee(s) "
                   f"(merger {ref} puis relancer) : {' '.join(non_deposees)}", out), file=out)
    a_deposer = [s for s in lentes if suites[s] == "depot"]
    rapides, voie2 = partager_par_duree(rapides, suites,
                                        lire_durees(os.path.join(os.path.dirname(dossier), DUREES_NOM)))
    if voie2:
        print(_sur(f"{len(voie2)} suite(s) de plus de {COUPURE_VOIE:.0f} s : seconde voie (file, meme job)", out),
              file=out)
        a_deposer += voie2
    try:
        import file_nonreg  # noqa: PLC0415  optional in kit copies (ImportError handled)
    except ImportError:  # kit copy without the queue script: say it, never a silent pass
        if a_deposer:
            code = 1
            print(_sur(f"ATTENTION : file_nonreg.py absent, suite(s) lente(s) NON deposee(s) : "
                       f"{' '.join(a_deposer)}", out), file=out)
        a_deposer = []
    if a_deposer:
        job = file_nonreg.ajouter(lot, os.path.abspath(cwd), a_deposer, racine=racine)
        note = (f"notes : job file_nonreg {job['id']} depose ({len(a_deposer)} suite(s) lente(s) : "
                f"{' '.join(a_deposer)}) ; suivi : py scripts/file_nonreg.py etat --lot {lot}")
        print(_sur(note, out), file=out)
        with open(os.path.join(dossier, "notes-nonreg.txt"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(note + "\n")
    extraits = []
    try:
        for s in list(rapides):
            if suites[s] != "depot":
                chemin = os.path.join(cwd, *s.split("/"))
                if not os.path.isdir(os.path.dirname(chemin)):  # never create folders in the checkout
                    rapides.remove(s)
                    code = 1
                    print(_sur(f"ATTENTION : {s} apporte par {ref}, dossier absent du depot : NON extrait ni "
                               f"rejoue (merger {ref} puis relancer)", out), file=out)
                    continue
                with open(chemin, "x", encoding="utf-8", newline="") as fh:
                    fh.write(_git(["show", f"{ref}:{s}"], cwd))
                extraits.append(chemin)
                print(_sur(f"apporte par {ref} : {s} (extrait pour le rejeu, supprime ensuite)", out), file=out)
        if rapides:
            code = max(code, rejouer(racine, lot, rapides, delai, max_echecs, python, cwd, out, reference,
                                     profil=profil))
        else:
            print("aucune suite a rejouer au premier plan", file=out)
    finally:
        for chemin in extraits:
            try:
                os.remove(chemin)
            except OSError:
                print(_sur(f"ATTENTION : {chemin} extrait, non supprime", out), file=out)
    return code


def chemin_tampon_porte(racine=RACINE_DEPOT):
    """The gate's own stamp resolution (scripts/gate_ci_off.py chemin_tampon), copied: the gate
    is not shipped with this script."""
    return os.environ.get("GATE_CI_OFF_STAMP_PATH") or os.path.join(racine, *TAMPON_REL.split("/"))


def _charger_porte(tampon):
    try:
        with open(tampon, "rb") as fh:
            donnees = json.loads(fh.read().decode("utf-8-sig", errors="replace"))
    except FileNotFoundError:
        raise ValueError(f"tampon de la porte absent : {tampon} (lancer la porte, ou --tampon PATH)") from None
    except (OSError, ValueError) as exc:
        raise ValueError(f"tampon de la porte illisible : {tampon} ({type(exc).__name__}: {exc})") from None
    if not isinstance(donnees, dict):
        raise ValueError(f"tampon de la porte illisible : {tampon} (objet JSON attendu)")
    return donnees


def lire_porte(tampon):
    """Node ids of ``new_failures`` in the gate stamp, in order, without duplicates.
    ValueError (a refusal, exit 2) when the stamp is missing, unreadable, green or empty."""
    donnees = _charger_porte(tampon)
    if donnees.get("verdict") == "green":
        raise ValueError(f"tampon de la porte VERT ({tampon}) : rien a rejouer")
    brut = donnees.get("new_failures")
    if not isinstance(brut, list) or not all(isinstance(i, str) for i in brut):
        raise ValueError(f"tampon de la porte illisible : {tampon} (new_failures : liste de textes attendue)")
    ids = list(dict.fromkeys(i.strip() for i in brut if i.strip()))
    if not ids:
        raise ValueError(f"tampon de la porte sans nouvel echec ({tampon} ; verdict "
                         f"{donnees.get('verdict')!r}, reason {donnees.get('reason')!r}, "
                         f"{len(donnees.get('errors') or [])} erreur(s)) : rien a rejouer")
    return ids


def _sous(noeud, ident):
    return noeud == ident or noeud.startswith(ident + "::")


def classer(ids, texte):
    """(parallel-induced, real, undetermined) from a ``-rfEp`` pytest output. An id is real as
    soon as one FAILED/ERROR line is it or lies under it (file or class id); parallel-induced
    when at least one PASSED line does and none is red; undetermined otherwise."""
    rouges, verts = [], []
    for ligne in texte.splitlines():
        m = _ECHEC.match(ligne)
        if m:
            rouges.append(m.group(2))
            continue
        m = _PASSE.match(ligne)
        if m:
            verts.append(m.group(1))
    induits, reels, indetermines = [], [], []
    for i in ids:
        # red: a red line is the id or lies under it, or the id lies in a file that failed
        # to collect (`ERROR tests/x.py`, a red line without `::`)
        if any(_sous(r, i) or ("::" not in r and i.startswith(r + "::")) for r in rouges):
            reels.append(i)
        elif any(_sous(v, i) for v in verts):
            induits.append(i)
        else:
            indetermines.append(i)
    return induits, reels, indetermines


def _designes(motif, ids, texte):
    """Ids named by the ``motif`` lines of a pytest output. pytest prints an absolute path
    and drops the ``[...`` part of an id it cannot resolve (seen with 9.1.1): a target with
    no exact id falls back on the ids of that base, the cut ones (no closing ``]``) first."""
    vus = []
    for ligne in texte.splitlines():
        m = motif.match(ligne)
        if not m:
            continue
        c = m.group(1).replace("\\", "/")

        def porte(i, c=c):
            return c == i or c.endswith("/" + i)
        exacts = [i for i in ids if porte(i)]
        if not exacts:
            bases = [i for i in ids if "[" in i and porte(i.split("[", 1)[0])]
            exacts = [i for i in bases if not i.endswith("]")] or bases
        vus += [i for i in exacts if i not in vus]
    return [i for i in ids if i in vus]


def introuvables(ids, texte):
    """Ids pytest reported as ``ERROR: not found``."""
    return _designes(_INTROUVABLE, ids, texte)


def sans_collecteur(ids, texte):
    """Ids pytest refused with ``ERROR: found no collectors for`` (their file did not collect)."""
    return _designes(_SANS_COLLECTEUR, ids, texte)


def _tete_depot(cwd):
    """``git rev-parse HEAD`` of the replayed repository, or None (not a repository, no git)."""
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True, timeout=30,
                           stdin=subprocess.DEVNULL, check=False)
        tete = r.stdout.decode("ascii", "replace").strip()
        return tete if r.returncode == 0 and tete else None
    except (OSError, subprocess.SubprocessError):
        return None


def _ecrire_liste(dossier, k, nom, ids):
    chemin = os.path.join(dossier, f"porte{k}-{nom}.txt")
    with open(chemin, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join(i + "\n" for i in ids))
    return chemin


def rejouer_porte(racine, lot, tampon=None, delai=DELAI, max_echecs=MAX_ECHECS, python=None,
                  cwd=None, out=None, reference=None):
    """Replay the gate's new failures serially in one pytest run, classify, write the lists.
    Return the exit code (0 all parallel-induced or all pre-existing, 1 otherwise)."""
    out = out or sys.stdout
    if not delai > 0:
        raise ValueError(f"--delai doit etre > 0 (recu {delai})")
    if max_echecs < 0:
        raise ValueError(f"--max-echecs doit etre >= 0 (recu {max_echecs})")
    dossier = tmp_lot.dossier_lot(racine, lot)  # ValueError on an invalid name
    depot = _depot_englobant(dossier)
    if depot:
        raise ValueError(f"dossier de lot {dossier} dans le depot git {depot} : --racine est le "
                         "PARENT des dossiers de lot (defaut C:/tmp), pas le depot")
    tampon = tampon or chemin_tampon_porte(cwd or RACINE_DEPOT)  # written in the gated repo
    ids = lire_porte(tampon)
    tete_tampon, tete = _charger_porte(tampon).get("head"), _tete_depot(cwd or RACINE_DEPOT)
    if isinstance(tete_tampon, str) and tete and tete_tampon.strip() != tete:
        print(_sur(f"ATTENTION : tampon produit pour {tete_tampon.strip()[:10]}, depot rejoue sur "
                   f"{tete[:10]} : un vert en serie sur un autre HEAD ne prouve pas "
                   "\"induit par le parallele\"", out), file=out)
    os.makedirs(dossier, exist_ok=True)
    connus, etiquette = lire_reference(chemin_reference(reference, cwd))
    pre_existants = [i for i in ids if i in connus]
    ids = [i for i in ids if i not in connus]  # never replayed
    k = 1
    while True:  # first free porte<K>-ids.txt, created atomically
        fichier_ids = os.path.join(dossier, f"porte{k}-ids.txt")
        try:
            with open(fichier_ids, "x", encoding="utf-8", newline="\n") as fh:
                fh.write("".join(i + "\n" for i in ids))
            break
        except FileExistsError:
            k += 1
    if pre_existants:
        chemin = _ecrire_liste(dossier, k, "pre-existants", pre_existants)
        print(_sur(f"pre-existants (reference {etiquette}, non rejoues) : {len(pre_existants)} -> {chemin}",
                   out), file=out)
        for i in pre_existants[:max_echecs]:
            print(_sur(f"  {i}", out), file=out)
    if not ids:
        if not pre_existants:  # lire_porte refuses a stamp without new failure: never 0 on nothing
            raise ValueError(f"tampon {tampon} : aucun id a rejouer ni pre-existant")
        # explicit exit 0 WITHOUT replay: reached only when EVERY failing id is in the reference
        print(_sur(f"porte : aucun id a rejouer ({len(pre_existants)} pre-existant(s))", out), file=out)
        print(_sur(f"code 0 : tous les ids en echec sont pre-existants (reference {etiquette}), aucun rejeu",
                   out), file=out)
        return 0

    def _un_rejeu(fichier):
        r = rejouer_une(dossier, "porte", delai, python, cwd or RACINE_DEPOT,
                        cibles=["@" + fichier],
                        options=("-rfEp", "-p", "no:xdist", "--continue-on-collection-errors"),
                        sans_env=("PYTEST_ADDOPTS",))
        with open(r["sortie"], encoding="utf-8", errors="replace") as fh:
            return r, fh.read()

    r, texte = _un_rejeu(fichier_ids)
    sorties = [r["sortie"]]
    perdus, casses, trouves = [], [], list(ids)
    while len(sorties) < MAX_REJEUX and not r["delai_depasse"]:
        absents = introuvables(trouves, texte)
        non_collectes = [i for i in sans_collecteur(trouves, texte) if i not in absents]
        if not (absents or non_collectes):
            break
        perdus += absents
        casses += non_collectes
        trouves = [i for i in trouves if i not in absents and i not in non_collectes]
        if not trouves:
            break
        print(_sur(f"pytest n'a rien lance : {len(absents)} id(s) introuvable(s), {len(non_collectes)} "
                   f"dans un fichier non collecte -> nouveau rejeu en serie des {len(trouves)} "
                   "autre(s)", out), file=out)
        r, texte = _un_rejeu(_ecrire_liste(dossier, k, "ids-trouves", trouves))
        sorties.append(r["sortie"])
    resume, _ids, _reste = resumer(texte, max_echecs)
    induits, reels, indetermines = classer(trouves, texte) if trouves else ([], [], [])
    reels = [i for i in ids if i in casses or i in reels]
    indetermines = [i for i in ids if i in perdus or i in indetermines]
    if r["delai_depasse"]:
        ligne = f"DELAI DEPASSE apres {delai:g} s ({r['arret']}) -- {resume or 'pas de resume'}"
    else:
        ligne = resume or f"pas de ligne de resume (code {r['code']})"
    print(_sur(f"porte ({len(ids)} id(s) de {tampon}, rejeu en serie) : {ligne}", out), file=out)
    for titre, nom, liste in (("verts en serie (induits par le parallele)", "induits-parallele", induits),
                              ("toujours rouges (reels)", "reels", reels),
                              ("indetermines (ni passes ni echoues)", "indetermines", indetermines)):
        chemin = _ecrire_liste(dossier, k, nom, liste)
        print(_sur(f"{titre} : {len(liste)} -> {chemin}", out), file=out)
        if nom != "induits-parallele":
            for i in liste[:max_echecs]:
                print(_sur(f"  {i}", out), file=out)
            if len(liste) > max_echecs:
                print(f"  ... et {len(liste) - max_echecs} autre(s)", file=out)
    for sortie in sorties:
        print(_sur(f"  sortie : {sortie}", out), file=out)
    return 1 if (reels or indetermines or r["delai_depasse"]) else 0


def ajouter_arguments(p):
    p.add_argument("lot")
    p.add_argument("suites", nargs="*")
    p.add_argument("--depuis-porte", action="store_true",
                   help="replay serially the new_failures of the CI OFF gate stamp and classify "
                        "them (parallel-induced / real); no suite argument")
    p.add_argument("--tampon", default=None,
                   help="gate stamp to read with --depuis-porte (default: GATE_CI_OFF_STAMP_PATH, "
                        "else <--cwd-depot or this repo>/.claude/supervision/gate_ci_off.json)")
    p.add_argument("--racine", default="C:/tmp",
                   help="parent of the lot folders (default C:/tmp), NOT the repository: the lot "
                        "folder and the pytest --basetemp are <racine>/<lot>; refused inside a git "
                        "working tree")
    p.add_argument("--reference", default=None,
                   help="reds reference of main@<sha> (default: GATE_CI_OFF_BASELINE_PATH, else "
                        "<repo>/.claude/supervision/ci_off_baseline.json): its ids are labelled "
                        "pre-existing and never replayed")
    p.add_argument("--depuis-diff", metavar="REF", default=None,
                   help="replay the suites citing the files touched since merge-base(REF, HEAD), tests "
                        "brought by REF included; slow-list suites go to the file_nonreg queue")
    p.add_argument("--profil", action="store_true",
                   help=f"record each suite's duration (<lot>/profil.jsonl) and regenerate the slow "
                        f"list (> {SEUIL_LENT:g} s) in tests/conftest.py")
    p.add_argument("--reutiliser-resume", metavar="RESUME_JSON", default=None,
                   help="review voice: reuse the writer's <lot>/resume.json when it was recorded at the "
                        "current HEAD (no replay), refuse it as stale otherwise (exit 2)")
    p.add_argument("--cwd-depot", default=None, help="repository whose HEAD is compared (default: this hub)")
    p.add_argument("-j", "--jobs", type=int, default=JOBS_DEFAUT,
                   help="suites replayed at the same time (default 4, longest first; -j 1 = serial)")
    p.add_argument("--maj-listes-porte", action="store_true",
                   help=f"story 26.2: write the files above {SEUIL_PORTE:g} s of the gate stamp durations "
                        "(--tampon, default the gate's stamp) into both slow lists of tests/conftest.py")
    p.add_argument("--delai", type=float, default=DELAI,
                   help="per-suite cap; a suite of known duration above it goes to the queue (story 26.2)")
    p.add_argument("--max-echecs", type=int, default=MAX_ECHECS)
    p.add_argument("--echecs-seuls", action="store_true",
                   help="story 28.42: replay first only the ids that failed in the previous replay of the "
                        "lot (<lot>/resume.json at the current HEAD); whole suite otherwise, said")


def _verifier_echecs_seuls(a):
    """Story 28.42: True when --echecs-seuls is asked, refused outside the plain suite mode."""
    if not getattr(a, "echecs_seuls", False):
        return False
    if (getattr(a, "reutiliser_resume", None) or a.depuis_diff or a.depuis_porte
            or getattr(a, "maj_listes_porte", False) or a.profil):
        raise ValueError("--echecs-seuls ne vaut qu'en mode suites, sans --profil")
    return True


def executer(a):
    # argparse stores --cwd-depot as ``cwd_depot``; ``cwd`` stays read for callers setting it directly
    cwd = getattr(a, "cwd_depot", None) or getattr(a, "cwd", None)
    try:
        echecs_seuls = _verifier_echecs_seuls(a)
        if getattr(a, "reutiliser_resume", None):
            if a.suites or a.depuis_porte or a.depuis_diff:
                raise ValueError("--reutiliser-resume ne prend ni suite, ni --depuis-porte, ni --depuis-diff")
            return reutiliser_resume(a.reutiliser_resume, cwd)
        if a.depuis_diff:
            if a.suites or a.depuis_porte:
                raise ValueError("--depuis-diff ne prend ni suite ni --depuis-porte")
            if not a.delai > 0:
                raise ValueError(f"--delai doit etre > 0 (recu {a.delai})")
            return rejouer_depuis_diff(a.racine, a.lot, a.depuis_diff, a.delai, a.max_echecs, cwd=cwd,
                                       reference=a.reference, profil=a.profil)
        if a.depuis_porte:
            if a.suites:
                raise ValueError("--depuis-porte ne prend aucune suite (les ids viennent du tampon)")
            return rejouer_porte(a.racine, a.lot, a.tampon, a.delai, a.max_echecs, cwd=cwd,
                                 reference=a.reference)
        if getattr(a, "maj_listes_porte", False):
            conftest = os.path.join(cwd or RACINE_DEPOT, *CONFTEST_REL.split("/"))
            tampon = a.tampon or chemin_tampon_porte(cwd or RACINE_DEPOT)
            faits = maj_listes_depuis_porte(conftest, tampon)
            for bloc, f in faits.items():
                print(_sur(f"liste {bloc} : {', '.join(f['ecrits']) or 'inchangee'}", sys.stdout))
                if f["pics"]:
                    print(_sur(f"liste {bloc} : pics ignores (> {FACTEUR_PIC:g}x la valeur listee) : "
                               f"{', '.join(f['pics'])}", sys.stdout))
            return 0
        if a.tampon:
            raise ValueError("--tampon ne vaut qu'avec --depuis-porte ou --maj-listes-porte")
        if not a.suites:
            raise ValueError("au moins une suite attendue (ou --depuis-porte)")
        # review T2 voice C (26.2): validated BEFORE the deposit, no queue side effect on bad args
        if getattr(a, "jobs", JOBS_DEFAUT) < 1:
            raise ValueError(f"-j doit etre >= 1 (recu {a.jobs})")
        cibles = cibles_echecs_seuls(a.racine, a.lot, a.suites, cwd) if echecs_seuls else {}
        reste, code_file = deposer_longues(a.racine, a.lot, [s for s in a.suites if s not in cibles],
                                           a.delai, cwd)
        a.suites = [s for s in a.suites if s in cibles or s in reste]  # a targeted suite is never deposited
        if not a.suites:
            print("aucune suite a rejouer au premier plan")
            return code_file
        code = rejouer(a.racine, a.lot, a.suites, a.delai, a.max_echecs, cwd=cwd,
                       reference=a.reference, profil=a.profil,
                       jobs=getattr(a, "jobs", JOBS_DEFAUT), economiser=True, cibles=cibles)
        return code or code_file  # a red foreground wins; green + deposited = CODE_DEPOSE, not 0
    except UnicodeError:  # an encoding bug is not a refusal: let it surface as such
        raise
    except ValueError as exc:
        print(f"refus : {exc}", file=sys.stderr)
        return 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=(
        "exit codes: 0 green; 1 red or timed out; 2 refused; "
        f"{CODE_DEPOSE} DEPOSITED, NOT RUN (a suite of known duration above --delai went to the "
        "file_nonreg queue: pending, NOT green until the job is solded ok)"))
    ajouter_arguments(ap)
    return executer(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
