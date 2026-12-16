"""Orphan reaper: finds and stops orphaned ``git.exe`` and hook Python processes.

Why (2026-10-10, third occurrence): 252 ``git.exe`` and 3 hook ``python.exe``
accumulated with a dead parent, saturating the workstation. A subprocess timeout
on Windows kills the direct child only, and Claude Code cancels a hook by killing
the ``py.exe`` launcher: the ``python.exe`` child and its ``git.exe`` survive.

Candidates (all conditions required):
- name ``git.exe``; or ``python.exe``/``py.exe``/``pythonw.exe`` whose command
  line targets ``.claude/hooks/`` or ``.claude/supervision/``;
- orphan: the parent PID no longer exists, OR the process holding that PID was
  created AFTER the child (PID reuse) -- a parent that exists and is older is
  ALWAYS treated as alive, the process is never touched;
- older than ``seuil_min`` (30 min by default);
- not a known detached launcher (``WHITELIST_CMD`` in the command line, or a PID
  declared in ``.claude/supervision/popen_detaches.jsonl``): those live up to
  14 min without a parent ON PURPOSE.
Two more families (2026-10-22, test debris that saturated the workstation):
- ``navigateur-test``: ``msedge.exe``/``chrome.exe`` ROOT (no ``--type=``) whose command line
  has ``--headless`` AND (``--screenshot`` OR ``--remote-debugging-port``) AND a
  ``--user-data-dir=``/``--screenshot=`` path under ``c:/tmp/`` or a scratchpad
  ``.../Temp/claude/`` folder; older than ``SEUIL_NAVIGATEUR_MIN`` (10 min); the parent may
  still exist (a headless test browser is never the user's browser);
- ``python-adhoc``: ``python.exe`` whose command line is exactly ``-`` (stdin) or starts with
  ``-c``, orphan (same rule), older than ``seuil_min``.
Two more families (2026-11-17, 4 orphans with a parent dead for hours that this reaper missed):
- ``hook-git-sh``: ``sh.exe`` whose command line runs ``.git/hooks/<name>`` (the git
  reference-transaction wrapper), orphan (same rule), older than ``seuil_min``, not under
  pytest/8020, and with no live descendant other than console hosts, ``sh`` or a hook
  Python (``.claude/hooks/``); its first argument must be the hook path (``sh -c`` never): ``taskkill /T`` never takes a foreign live child;
- ``script-disparu``: ``python.exe`` orphan, older than ``seuil_min``, whose script (first
  non-option argument) is an ABSOLUTE path under ``c:/tmp/`` that no longer exists (run from a
  worktree removed since); a relative script or a missing path elsewhere is never judged.
  Same pytest/8020 guards; never with a live non-console descendant.
Story 19.42, family ``scan-orphelin``: ``python.exe``/``py.exe``/``pythonw.exe`` whose script
(first non-option argument) is ``scripts/scan_projets.py`` followed by the exact token
``--no-refresh``, whose parent PID is ABSENT (a PID held by any process, even a younger one,
= untouched: stricter than the orphan rule), older than ``DUREE_MAX_SCAN_S`` (the launcher's
own ``DUREE_MAX_S``, 840 s, read from ``_refresh_wiki_lanceur.py``). Same whitelist and
pytest / 8020 guards; journal adds ``raison: scan-orphelin``. ``taskkill /T`` takes its
conhost and git children.
Guards for both: never a process with a live ancestor whose command line contains
``pytest``, never anything whose own or ancestor command line cites the 8020 site
(``--port 8020`` / ``serveur-dev`` / ``8020``). If ``taskkill`` fails on a single-thread
process the journal says ``bloque-noyau`` (one attempt, no retry loop).
Never by name alone. Before every stop the candidate is revalidated on a fresh
snapshot (same pid, same creation time, same name, still orphan). Stop =
``taskkill /F /T /PID`` through ``_lancement_borne.lancer_borne`` (never pipes).
Journal: ``.claude/supervision/orphelins_arretes.jsonl`` (ts, nom, age_min, pid,
resultat -- NEVER the command line; story 28.40: a ``hook`` line adds ``script``, the
basename of its ``.py`` only, never a directory nor an argument, ``autre`` when unsafe),
rotated to ``.1`` past 1 MB.

Posture (decision U4 b of 2026-12-04, applied to this reaper on 2026-12-13): what runs ALONE
(``faucher()``, fired by SessionStart and UserPromptSubmit) stops orphans at the hub, but in a
TARGET it only journals the candidate (``resultat: dry-run``) and stops nothing until BOTH hold: the
user created the marker ``.claude/supervision/faucheur_valide.json`` (UTF-8, ``{"valide": true}``: an empty
file, ``{}``, binary content or a folder arms nothing) AND one week has passed since the first sweep (clock ``faucheur_depuis.json``, model ``purge_session.py``). The hub is the project that
holds the kit source (``.claude/dispositif/export_agentic.py``). See ``appliquer_autorise``.

Stdlib only (``ctypes``); outside Windows every function returns "nothing".
Listing: Toolhelp32 snapshot + GetProcessTimes (~0.05 s for 1 000 processes, CIM
takes 5-7 s). The command line is read for Python, git and browser candidates only (name filter first), through
``NtQueryInformationProcess(ProcessCommandLineInformation)``.
"""
from __future__ import annotations

import contextlib
import datetime
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import namedtuple

try:  # Windows API through ctypes; elsewhere every function below returns "nothing"
    import ctypes
    from ctypes import wintypes
except (ImportError, ValueError):  # pragma: no cover - platform without ctypes/wintypes
    ctypes = wintypes = None

SEUIL_MIN = 30
NOMS_GIT = frozenset({"git.exe"})
# Long-lived git processes that legitimately outlive their parent (never reaped). Matched as
# whole words: the bare substring " gc" also matched `-c gc.auto=0`, carried by every git the
# editor launches, so 246 orphans escaped the reaper (2026-10-12).
GIT_DAEMONS_LEGITIMES = re.compile(r"fsmonitor--daemon|(?:^|\s)(?:gc|maintenance)(?:\s|$)")
NOMS_PYTHON = frozenset({"python.exe", "py.exe", "pythonw.exe"})
NOMS_NAVIGATEUR = frozenset({"msedge.exe", "chrome.exe"})
# Story 15.24: console hosts / shells. Candidates ONLY when orphan (parent PID gone, or held by
# a process created AFTER the child) and older than seuil_min. A live parent = never touched.
NOMS_CONSOLE = frozenset({"conhost.exe", "bash.exe"})
# 2026-11-17: `sh .git/hooks/reference-transaction <state>` left with a dead parent for hours
# (3 seen, from 2026-11-16 22:14): sh.exe was not a watched name at all.
NOMS_SH = frozenset({"sh.exe"})
_GIT_HOOK = ".git/hooks/"
# Never reap a tree with a live REAL ancestor of this name (the editor / the agent).
NOMS_ANCETRES_PROTEGES = frozenset({"claude.exe", "code.exe"})
SEUIL_NAVIGATEUR_MIN = 10
# PIDs 0 and 4 are the System Idle / System pseudo-processes: a ppid at or below this
# value is a system conhost, never a candidate.
PPID_SYSTEME_MAX = 4
# ``split(None, 1)`` of a command line: the executable and the rest (2 parts).
_EXE_ET_RESTE = 2
# Never touch a tree with such a live ancestor (full test run / the 8020 dev site).
MARQUEURS_PROTEGES = ("pytest", "--port 8020", "serveur-dev", "8020")
NOMS_ANCETRES_LUS = NOMS_PYTHON | {"pytest.exe", "powershell.exe", "pwsh.exe", "cmd.exe",
                                   "uvicorn.exe"}
_CHEMIN_NAV = re.compile(r'--(?:user-data-dir|screenshot)=(?:"([^"]*)"|(\S+))')
_ADHOC = re.compile(r"^-(?:c(?:\s|$)|$)")
CIBLES_CMD = ("/.claude/hooks/", "/.claude/supervision/")
# Detached launchers that live without a parent on purpose (refresh_wiki_apres_action
# -> _refresh_wiki_lanceur, max 840 s). Matched on the normalised command line.
WHITELIST_CMD = ("refresh_wiki_apres_action", "_refresh_wiki_lanceur")
CAP_JOURNAL = 1_000_000
# Story 15.26: kill switch for the ``console-orphelin`` family (conhost/bash). Any value other
# than empty / 0 / false / no / off (case and surrounding spaces ignored) switches it off.
VAR_SANS_CONSOLE = "CLAUDE_FAUCHEUR_SANS_CONSOLE"
_VALEURS_NEUTRES = frozenset({"", "0", "false", "no", "off"})
# Story 24.22: kill switch for the ``claude-orphelin`` family (orphan claude.exe), same values.
VAR_SANS_CLAUDE = "CLAUDE_FAUCHEUR_SANS_CLAUDE"
FAMILLE_CLAUDE = "claude-orphelin"
BUDGET_CLAUDE_S = 5.0  # bound of the claude pass stops (each stop is itself bounded to 10 s)
# Story 15.9: only a word of this closed set is ever journaled as a git subcommand (never a
# free token: a command line may carry a secret). Anything else is "autre".
SOUS_COMMANDES_GIT = frozenset({
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file",
    "check-ignore", "checkout", "cherry-pick", "clean", "clone", "commit", "config",
    "count-objects", "describe", "diff", "diff-index", "fetch", "for-each-ref", "gc", "grep",
    "hash-object", "init", "log", "ls-files", "ls-remote", "ls-tree", "maintenance", "merge",
    "merge-base", "mv", "name-rev", "notes", "pull", "push", "read-tree", "rebase", "reflog",
    "remote", "reset", "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog", "show",
    "show-ref", "stash", "status", "submodule", "switch", "symbolic-ref", "tag",
    "update-index", "update-ref", "worktree", "write-tree"})
# global options that take a separate value (skipped with it)
_OPTIONS_GIT_VALEUR = frozenset({"-c", "-C", "--git-dir", "--work-tree", "--namespace",
                                 "--config-env"})  # --exec-path / --super-prefix: "=" form only
MAX_CMD_LU = 8192
_MOT_CMD = re.compile(r'(?:[^\s"]|"[^"]*"?)+')
DELAI_TASKKILL_S = 10.0

# debut: creation, epoch seconds or None; threads: thread count or None (unknown)
Proc = namedtuple("Proc", "pid ppid nom debut threads", defaults=(None,))

_ICI = os.path.dirname(os.path.abspath(__file__))
_SUPERVISION = os.path.join(_ICI, "..", "supervision")


def _duree_max_lanceur():
    """``DUREE_MAX_S`` of ``_refresh_wiki_lanceur.py`` (import has no side effect: its
    ``main`` is guarded). Fallback 840 = the value at ``_refresh_wiki_lanceur.py:28``."""
    try:
        spec = importlib.util.spec_from_file_location(
            "_refresh_wiki_lanceur_borne", os.path.join(_ICI, "_refresh_wiki_lanceur.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return int(mod.DUREE_MAX_S)
    except Exception:  # noqa: BLE001 - fail-safe: the documented value
        return 840


# Story 19.42: past the launcher's deadline a scan whose launcher lived would already be dead.
DUREE_MAX_SCAN_S = _duree_max_lanceur()
_SCAN_SCRIPT = "scripts/scan_projets.py"
_OPTIONS_PY_VALEUR = frozenset({"-X", "-W", "--check-hash-based-pycs"})
_NON_LU = object()


def est_scan_sans_refresh(cmd):
    """True when the SCRIPT run by this interpreter line is ``scripts/scan_projets.py`` (any
    case, either separator) and an exact ``--no-refresh`` token follows it. ``-c``/``-m``/``-``
    (not a script) and unreadable lines = False. Never raises."""
    try:  # None / non-str raise below -> False; "" or blanks give no word -> False
        mots = [m.replace('"', "") for m in _MOT_CMD.findall(cmd[:MAX_CMD_LU])]
        i = 1  # mots[0] = the interpreter
        while i < len(mots):
            m = mots[i]
            if m in _OPTIONS_PY_VALEUR:
                i += 2
                continue
            if m.startswith("-"):
                if m == "-" or (not m.startswith("--") and m[1:2] in ("c", "m")):
                    return False
                i += 1
                continue
            script = m.replace("\\", "/").lower()
            if script != _SCAN_SCRIPT and not script.endswith("/" + _SCAN_SCRIPT):
                return False
            return "--no-refresh" in mots[i + 1:]
        return False
    except Exception:  # noqa: BLE001
        return False


_ABSOLU_WIN = re.compile(r"^[A-Za-z]:[\\/]")


def _jeton_script(cmd):
    """First non-option argument of an interpreter line (the script), else None.

    ``-c``/``-m``/``-`` (not a script) = None. An unknown long option = None too: the next
    word may be its value (``--token SECRET.py``, fix-2840 P3-a). May raise on a non-string:
    callers guard."""
    mots = [m.replace('"', "") for m in _MOT_CMD.findall(cmd[:MAX_CMD_LU])]
    i = 1  # mots[0] = the interpreter
    while i < len(mots):
        m = mots[i]
        if m in _OPTIONS_PY_VALEUR:
            i += 2
            continue
        if m.startswith("-"):
            if m == "-" or m.startswith("--") or m[1:2] in ("c", "m"):
                return None
            i += 1
            continue
        return m
    return None


def script_python(cmd):
    """Absolute Windows path of the SCRIPT run by this interpreter line, else None.

    ``-c``/``-m``/``-`` (not a script), a relative script and unreadable lines = None (the
    existence of a relative path depends on a cwd we cannot read). Never raises."""
    try:
        m = _jeton_script(cmd)
        return m if m and _ABSOLU_WIN.match(m) else None
    except Exception:  # noqa: BLE001
        return None


# Story 28.40: journal field ``script`` = the BASENAME of a hook's ``.py``, short safe charset.
_SCRIPT_SUR = re.compile(r"[A-Za-z0-9_.-]{1,64}\.py", re.IGNORECASE)


def nom_script(cmd):
    """Basename of the ``.py`` script run by a hook interpreter line, else ``"autre"``.

    Never a directory, never an argument (the journal carries no command line by design):
    ``-c``/``-m``/``-``, a non-``.py`` script or a name outside ``_SCRIPT_SUR`` = ``"autre"``.
    Never raises."""
    try:
        m = _jeton_script(cmd)
        base = re.split(r"[\\/]", m)[-1] if m else ""
        return base if _SCRIPT_SUR.fullmatch(base) else "autre"
    except Exception:  # noqa: BLE001
        return "autre"


def _script_disparu(cmd, existe=os.path.exists):
    """True when the line runs an ABSOLUTE script under ``c:/tmp/`` (throwaway worktrees and
    agent folders) that no longer exists. Anywhere else a missing script is never judged: the
    rule targets a removed worktree, not any unknown path. Never raises."""
    script = script_python(cmd)
    if not script or not _norm(script).startswith("c:/tmp/"):
        return False
    try:
        return not existe(script)
    except Exception:  # noqa: BLE001 - unreadable = keep the process
        return False


def est_hook_git_sh(cmd):
    """True when a ``sh.exe`` line RUNS a git hook script: its first argument is a path
    ``.../.git/hooks/<name>``. ``sh -c "... .git/hooks/..."`` (an option first) is never one
    (review 2026-11-17: a sub-string anywhere matched an installer loop). Never raises."""
    try:
        mots = [m.replace('"', "") for m in _MOT_CMD.findall(cmd[:MAX_CMD_LU])]
        return len(mots) >= _EXE_ET_RESTE and not mots[1].startswith("-") and _GIT_HOOK in _norm(mots[1])
    except Exception:  # noqa: BLE001
        return False


def descendant_hors_hook(p, procs, lire_cmd, idx=None):
    """True when ``p`` has a live descendant that is NOT part of a git hook run.

    Allowed below a stuck hook ``sh``: console hosts, ``sh.exe`` and a Python whose line
    targets ``.claude/hooks/`` (the hook's own interpreter); a live ``git.exe`` is foreign work. Anything else would be lost
    by ``taskkill /T``: the candidate is then left alone. Same PID-reuse caution as
    ``descendant_vivant`` (a child older than its parent still counts)."""
    idx = index_enfants(procs) if idx is None else idx
    vus, pile = {p.pid}, [p]
    while pile:
        cur = pile.pop()
        for q in idx.get(cur.pid, ()):
            if q.pid in vus:
                continue
            vus.add(q.pid)
            if q.nom in NOMS_CONSOLE or q.nom in NOMS_SH:
                pile.append(q)
                continue
            # review 2026-11-17: a live git child (push, gc --auto) is foreign work, never
            # traversed; only the hook's own interpreter under .claude/hooks/ is.
            if q.nom in NOMS_PYTHON and "/.claude/hooks/" in _norm(lire_cmd(q.pid)):
                pile.append(q)
                continue
            return True
    return False


# --------------------------------------------------------------------- listing (Windows)
def lister_processus():
    """``{pid: Proc}`` for every process, or None outside Windows / on any error."""
    if os.name != "nt":
        return None
    try:
        return _lister_nt()
    except Exception:  # noqa: BLE001 - fail-open
        return None


def _lister_nt():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return None
    brut = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            brut.append((int(e.th32ProcessID), int(e.th32ParentProcessID), e.szExeFile.lower(),
                         int(e.cntThreads)))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    # Creation times are read only where a criterion needs them (watched names and
    # their parents): one OpenProcess per process would cost seconds under load.
    utiles = set()
    for pid, ppid, nom, _t in brut:
        if (nom in NOMS_GIT or nom in NOMS_PYTHON or nom in NOMS_NAVIGATEUR
                or nom in NOMS_CONSOLE or nom in NOMS_SH):
            utiles.update((pid, ppid))
    return {pid: Proc(pid, ppid, nom, debut_processus(pid) if pid in utiles else None, thr)
            for pid, ppid, nom, thr in brut}


def debut_processus(pid):
    """Creation time of ``pid`` (epoch seconds), or None when unreadable."""
    if os.name != "nt" or not pid:
        return None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *[ctypes.byref(f) for f in ft]):
                return None
            v = (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime
            return (v - 116444736000000000) / 1e7 if v else None
        finally:
            k32.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return None


def ligne_commande(pid):
    """Command line of ``pid`` (same user only), or None. Never logged."""
    if os.name != "nt":
        return None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                    wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return None
        try:
            taille = wintypes.ULONG(0)
            buf = ctypes.create_string_buffer(65536)
            st = ntdll.NtQueryInformationProcess(h, 60, buf, len(buf), ctypes.byref(taille))
            if st != 0:  # 60 = ProcessCommandLineInformation (Windows 8.1+)
                return None

            class UNICODE_STRING(ctypes.Structure):
                _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                            ("Buffer", ctypes.c_void_p)]
            us = UNICODE_STRING.from_buffer(buf)
            if not us.Buffer or not us.Length:
                return ""
            return ctypes.wstring_at(us.Buffer, us.Length // 2)
        finally:
            k32.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------- pure criteria
def est_orphelin(p, procs):
    """True when ``p``'s parent is gone, or the PID now belongs to a younger process.

    A parent that exists and is not younger than ``p`` (or whose creation time is
    unknown) is ALIVE: never an orphan."""
    parent = procs.get(p.ppid)
    if parent is None:
        return True
    if parent.debut is None or p.debut is None:
        return False
    return parent.debut > p.debut


def age_min(p, maintenant):
    return (maintenant - p.debut) / 60.0 if p.debut is not None else None


def vise_hooks(cmd):
    c = (cmd or "").replace("\\", "/").lower()
    return any(m in c for m in CIBLES_CMD)


def _norm(cmd):
    return (cmd or "").replace("\\", "/").lower()


def est_navigateur_test(cmd):
    """Headless test browser ROOT: --headless AND (--screenshot OR --remote-debugging-port)
    AND a --user-data-dir=/--screenshot= path under c:/tmp/ or a scratchpad Temp/claude/."""
    c = _norm(cmd)
    if not c or "--type=" in c or "--headless" not in c:
        return False
    if not (re.search(r"--screenshot(?:=|\s|$)", c) or "--remote-debugging-port" in c):
        return False
    temp = _norm(os.environ.get("TEMP") or os.environ.get("TMP") or "").rstrip("/")
    for m in _CHEMIN_NAV.finditer(c):
        chemin = (m.group(1) or m.group(2) or "").strip()
        if (chemin.startswith("c:/tmp/") or "/temp/claude/" in chemin
                or (temp and chemin.startswith(temp + "/claude/"))):
            return True
    return False


def est_python_adhoc(cmd):
    """``python.exe -`` (stdin) or ``python.exe -c ...``: the argument after the executable."""
    c = (cmd or "").strip()
    if c.startswith('"'):
        fin = c.find('"', 1)
        reste = c[fin + 1:].strip() if fin > 0 else ""
    else:
        morceaux = c.split(None, 1)
        reste = morceaux[1].strip() if len(morceaux) == _EXE_ET_RESTE else ("-" if c == "-" else "")
    return bool(_ADHOC.match(reste))


def sous_commande_git(cmd):
    """First git subcommand of ``cmd`` if it belongs to ``SOUS_COMMANDES_GIT``, else "autre"
    (or "inconnue" when the line is unreadable). Never returns any other text. Never raises."""
    try:
        if type(cmd) is not str or not cmd.strip():
            return "inconnue"
        c = cmd[:MAX_CMD_LU].strip()
        i_exe = c.lower().find("git.exe")  # robust to an unquoted path with spaces
        if i_exe >= 0:
            reste = c[i_exe + 7:].lstrip('"')
        elif c.startswith('"'):
            fin = c.find('"', 1)
            if fin < 0:
                return "autre"
            reste = c[fin + 1:]
        else:
            morceaux = c.split(None, 1)
            reste = morceaux[1] if len(morceaux) == _EXE_ET_RESTE else ""
        mots = _MOT_CMD.findall(reste)
        i = 0
        while i < len(mots):
            m = mots[i]
            if m in _OPTIONS_GIT_VALEUR:
                i += 2
                continue
            if m.startswith("-"):
                i += 1
                continue
            return m if m in SOUS_COMMANDES_GIT else "autre"
        return "autre"
    except Exception:  # noqa: BLE001
        return "autre"


def cite_protege(cmd):
    c = _norm(cmd)
    return any(m in c for m in MARQUEURS_PROTEGES)


def protege(p, procs, lire_cmd, cmd=None):
    """True when ``p``'s own line or a LIVE ancestor's line cites pytest / the 8020 site."""
    if cite_protege(lire_cmd(p.pid) if cmd is None else cmd):
        return True
    vus, cur = {p.pid}, p
    for _ in range(64):
        a = procs.get(cur.ppid)
        if a is None or a.pid in vus:
            return False
        if a.debut is not None and cur.debut is not None and a.debut > cur.debut:
            return False  # PID reused: not a real ancestor
        vus.add(a.pid)
        if (a.nom in NOMS_ANCETRES_LUS or "pytest" in a.nom) and cite_protege(lire_cmd(a.pid)):
            return True
        cur = a
    return False


def ancetre_protege(p, procs):
    """True when a LIVE real ancestor of ``p`` is a ``claude``/``code`` process (story 15.24).

    An ancestor younger than its child is a reused PID, not an ancestor (link dropped).
    LIMIT, stated plainly: the walk stops at the first missing link, so for an ORPHAN (parent
    absent or reused) it can never return True. It is defence in depth only; the REAL protection
    of live work is ``descendant_vivant`` (a candidate with a live non-console descendant is
    never stopped, because ``taskkill /T`` would take the descendant with it)."""
    vus, cur = {p.pid}, p
    for _ in range(64):
        a = procs.get(cur.ppid)
        if a is None or a.pid in vus:
            return False
        if a.debut is not None and cur.debut is not None and a.debut > cur.debut:
            return False
        if a.nom in NOMS_ANCETRES_PROTEGES:
            return True
        vus.add(a.pid)
        cur = a
    return False


def index_enfants(procs):
    """``{ppid: [Proc]}`` built once per table (O(n))."""
    idx = {}
    for q in procs.values():
        idx.setdefault(q.ppid, []).append(q)
    return idx


def descendant_vivant(p, procs, idx=None):
    """True when ``p`` has a live REAL descendant that is not itself a console host.

    ``taskkill /F /T`` kills the whole tree: any non-console descendant would be lost. A child
    created BEFORE its parent is NOT dropped: the whole subtree stays counted (safe side, a
    live work must never be killable; the cost is an orphan left alone while an old process
    shares its ppid). Unknown creation time counts as a real child too. Console descendants
    (conhost/bash) are traversed, never blocking by themselves."""
    idx = index_enfants(procs) if idx is None else idx
    vus, pile = {p.pid}, [p]
    while pile:
        cur = pile.pop()
        for q in idx.get(cur.pid, ()):
            if q.pid in vus:
                continue
            vus.add(q.pid)
            if q.nom not in NOMS_CONSOLE:
                return True
            pile.append(q)
    return False


def en_liste_blanche(p, cmd, pids_detaches):
    c = (cmd or "").replace("\\", "/").lower()
    return p.pid in pids_detaches or any(w in c for w in WHITELIST_CMD)


def pids_detaches(chemin=None):
    """PIDs declared by detached launchers in ``popen_detaches.jsonl`` (last 256 KB)."""
    chemin = chemin or os.environ.get("CLAUDE_POPEN_DETACHES_LOG") or os.path.join(
        _SUPERVISION, "popen_detaches.jsonl")
    out = set()
    with contextlib.suppress(Exception), open(chemin, "rb") as fh:  # noqa: BLE001
        fh.seek(0, 2)
        fh.seek(max(0, fh.tell() - 262144))
        for ligne in fh.read().decode("utf-8", "replace").splitlines():
            pid = _pid_declare(ligne)
            if isinstance(pid, int):
                out.add(pid)
    return out


def _pid_declare(ligne):
    """``pid`` field of one ``popen_detaches.jsonl`` line, or None when unreadable."""
    try:
        return json.loads(ligne).get("pid")
    except Exception:  # noqa: BLE001 - truncated first line
        return None


def console_desactivee():
    """True when the operator switched the ``console-orphelin`` family off (story 15.26)."""
    return os.environ.get(VAR_SANS_CONSOLE, "").strip().lower() not in _VALEURS_NEUTRES


def claude_desactive():
    """True when the operator switched the ``claude-orphelin`` family off (story 24.22)."""
    return os.environ.get(VAR_SANS_CLAUDE, "").strip().lower() not in _VALEURS_NEUTRES


def arretables(liste):
    """Candidates the reaper may really stop: ``observe`` ones are journal-only (story 15.26)."""
    return [c for c in liste if c.get("raison") != "observe"]


# Inputs shared by the per-process classification of one ``candidats`` call.
_Contexte = namedtuple("_Contexte", "procs maintenant seuil_min lire_cmd detaches existe idx")


def candidats(procs=None, *, maintenant=None, seuil_min=SEUIL_MIN, lire_cmd=ligne_commande,  # noqa: PLR0913 - public keywords used by tests and faucher()
              detaches=None, existe=os.path.exists):
    """Orphans to stop: list of dicts ``{pid, nom, debut, age_min, famille}``."""
    procs = lister_processus() if procs is None else procs
    if not procs:
        return []
    maintenant = time.time() if maintenant is None else maintenant
    detaches = pids_detaches() if detaches is None else detaches
    moi = os.getpid()
    ctx = _Contexte(procs, maintenant, seuil_min, lire_cmd, detaches, existe,
                    index_enfants(procs))
    sans_console = console_desactivee()
    out = []
    for p in procs.values():
        if not _surveille(p, moi, sans_console):
            continue
        age = age_min(p, maintenant)
        if age is None:
            continue
        classe = _classer(p, age, ctx)
        if classe is not None:
            out.append(_fiche(p, age, classe[0], classe[1], procs))
    return out


def _surveille(p, moi, sans_console):
    """True when ``p`` has a watched name (and is not this process nor a switched-off console)."""
    if p.pid == moi or (p.nom not in NOMS_GIT and p.nom not in NOMS_PYTHON
                        and p.nom not in NOMS_NAVIGATEUR and p.nom not in NOMS_CONSOLE
                        and p.nom not in NOMS_SH):
        return False
    return not (sans_console and p.nom in NOMS_CONSOLE)


def _classer(p, age, ctx):
    """``(famille, cmd)`` when ``p`` is a candidate, else None."""
    scan_cmd = _NON_LU  # story 19.42: read once, reused by the python branch below
    if (p.nom in NOMS_PYTHON and ctx.procs.get(p.ppid) is None
            and ctx.maintenant - p.debut > DUREE_MAX_SCAN_S):
        scan_cmd = ctx.lire_cmd(p.pid)
    if scan_cmd is not _NON_LU and est_scan_sans_refresh(scan_cmd):
        if (en_liste_blanche(p, scan_cmd, ctx.detaches)
                or protege(p, ctx.procs, ctx.lire_cmd, scan_cmd)):
            return None
        return "scan-orphelin", scan_cmd
    if p.nom in NOMS_NAVIGATEUR:
        return _classer_navigateur(p, age, ctx)
    return _classer_orphelin(p, age, ctx, scan_cmd)


def _classer_navigateur(p, age, ctx):
    """Root of a headless test browser: the parent may be alive, no orphan rule."""
    if age < SEUIL_NAVIGATEUR_MIN:
        return None
    cmd = ctx.lire_cmd(p.pid)
    if not est_navigateur_test(cmd) or protege(p, ctx.procs, ctx.lire_cmd, cmd):
        return None
    return "navigateur-test", cmd


def _classer_orphelin(p, age, ctx, scan_cmd):
    """Families that require an orphan older than ``seuil_min``."""
    if age < ctx.seuil_min or not est_orphelin(p, ctx.procs):
        return None
    if p.nom in NOMS_CONSOLE:
        # orphan + old enough already established above; ppid <= 4 is the System/Idle
        # pseudo-parent (a system conhost): never a candidate. Command line never read.
        if (p.ppid <= PPID_SYSTEME_MAX or ancetre_protege(p, ctx.procs)
                or descendant_vivant(p, ctx.procs, ctx.idx)):
            return None
        return "console-orphelin", None
    if p.nom in NOMS_SH:
        return _classer_sh(p, ctx)
    if p.nom in NOMS_PYTHON:
        return _classer_python(p, ctx, scan_cmd)
    return _classer_git(p, ctx)


def _classer_git(p, ctx):
    """Orphan ``git.exe``, unless a long-lived legitimate daemon."""
    cmd = ctx.lire_cmd(p.pid)
    if GIT_DAEMONS_LEGITIMES.search((cmd or "").lower()):
        return None
    return "git", cmd


def _classer_sh(p, ctx):
    """2026-11-17: a git hook run by sh, orphan and old enough. Never a sh that is not
    running `.git/hooks/`, never under pytest/8020, never with a live non-hook child."""
    cmd = ctx.lire_cmd(p.pid)
    if (not est_hook_git_sh(cmd) or protege(p, ctx.procs, ctx.lire_cmd, cmd)
            or descendant_hors_hook(p, ctx.procs, ctx.lire_cmd, ctx.idx)):
        return None
    return "hook-git-sh", cmd


def _classer_python(p, ctx, scan_cmd):
    """Orphan hook Python, ad hoc ``-``/``-c`` Python, or Python whose script vanished."""
    cmd = ctx.lire_cmd(p.pid) if scan_cmd is _NON_LU else scan_cmd
    if en_liste_blanche(p, cmd, ctx.detaches):
        return None
    if vise_hooks(cmd):
        return "hook", cmd
    if est_python_adhoc(cmd) and not protege(p, ctx.procs, ctx.lire_cmd, cmd):
        return "python-adhoc", cmd
    if (_script_disparu(cmd, ctx.existe) and not protege(p, ctx.procs, ctx.lire_cmd, cmd)
            and not descendant_vivant(p, ctx.procs, ctx.idx)):
        # 2026-11-17: `log_run.py` run from a worktree removed since (C:/tmp/d-journal):
        # its script no longer exists on disk, nothing can be waiting for it.
        return "script-disparu", cmd
    return None


def _fiche(p, age, famille, cmd, procs):
    """Candidate dict for ``p`` in ``famille`` (journal fields by family)."""
    c = {"pid": p.pid, "nom": p.nom, "debut": p.debut, "age_min": round(age),
         "famille": famille}
    if famille == "console-orphelin":
        parent = procs.get(p.ppid)
        c["ppid"] = p.ppid
        c["parent"] = ("pid-reutilise" if parent is not None else "mort")
        c["raison"] = ("parent-mort" if parent is None else "pid-parent-reutilise")
        if p.nom == "conhost.exe":
            # JOURNAL-ONLY until measured: a conhost whose parent died may still host LIVE
            # client processes on its console (detached server / pytest). The process table
            # links a conhost only to its creator, never to the clients attached to it, so
            # that cannot be ruled out here. Reported, never passed to taskkill.
            c["raison"] = "observe"
    if famille == "scan-orphelin":
        c["ppid"] = p.ppid
        c["parent"] = "mort"  # only an ABSENT parent qualifies
        c["raison"] = "scan-orphelin"
    if famille == "hook":  # story 28.40: which hook leaves orphans (basename, never arguments)
        c["script"] = nom_script(cmd)
    if famille == "git":
        c["sous_cmd"] = sous_commande_git(cmd)
        # The parent's name is unknowable (it is gone): "mort", or "pid-reutilise" when a
        # younger process now holds the PID. Never the impostor's name.
        parent = procs.get(p.ppid)
        c["parent"] = ("pid-reutilise" if parent is not None and parent.debut is not None
                       and p.debut is not None and parent.debut > p.debut else "mort")
    return c


def _nom_sur(nom):
    """Process image name restricted to a safe short charset (journal field)."""
    if type(nom) is str and re.fullmatch(r"[A-Za-z0-9_. -]{1,64}", nom):
        return nom
    return "autre"


def revalider(c, procs, lire_cmd=None):
    """Same pid, same creation time, same name, still orphan on a FRESH snapshot.

    ``navigateur-test`` has no orphan rule; both new families are also re-checked against the
    pytest / 8020 guards on the fresh snapshot when ``lire_cmd`` is given."""
    p = (procs or {}).get(c["pid"])
    if not (p is not None and p.debut is not None and p.debut == c["debut"]
            and p.nom == c["nom"]):
        return False
    if c.get("famille") != "navigateur-test" and not est_orphelin(p, procs):
        return False
    if _famille_invalidee(c, p, procs, lire_cmd):
        return False
    nouvelle = c.get("famille") in ("navigateur-test", "python-adhoc", "scan-orphelin",
                                    "hook-git-sh", "script-disparu")
    return not (nouvelle and lire_cmd is not None and protege(p, procs, lire_cmd))


def _famille_invalidee(c, p, procs, lire_cmd):
    """Family-specific revalidation of ``revalider``: True = keep the process."""
    famille = c.get("famille")
    if famille == "console-orphelin":
        return (p.nom != "bash.exe" or p.ppid <= PPID_SYSTEME_MAX or ancetre_protege(p, procs)
                or descendant_vivant(p, procs))
    if famille == "scan-orphelin":
        # story 19.42: the parent PID is held again (even by a younger process)
        return procs.get(p.ppid) is not None
    if famille == "hook-git-sh":
        # fresh snapshot: a new live non-hook child appeared -> keep (strict rule without cmd)
        return bool(descendant_hors_hook(p, procs, lire_cmd) if lire_cmd is not None
                    else descendant_vivant(p, procs))
    if famille == "script-disparu":
        return bool(descendant_vivant(p, procs))  # review 2026-11-17: taskkill /T takes a live child
    return False


# --------------------------------------------------------------------- stop + journal
def _taskkill_exe():
    racine = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
    return os.path.join(racine, "System32", "taskkill.exe")


def tuer_arbre(pid):
    """``taskkill /F /T /PID`` bounded, outputs to files (never pipes). True on success."""
    cmd = [_taskkill_exe(), "/F", "/T", "/PID", str(int(pid))]
    try:
        if _ICI not in sys.path:
            sys.path.insert(0, _ICI)
        from _lancement_borne import lancer_borne  # noqa: PLC0415 - optional, fallback below
        return lancer_borne(cmd, delai=DELAI_TASKKILL_S).returncode == 0
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 - timeout / OS error = failure
        return False
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=DELAI_TASKKILL_S,
                              check=False).returncode == 0
    except Exception:  # noqa: BLE001
        return False


def chemin_journal():
    return os.environ.get("CLAUDE_ORPHELINS_LOG") or os.path.join(
        _SUPERVISION, "orphelins_arretes.jsonl")


def journaliser(c, resultat, chemin=None, cap=CAP_JOURNAL):
    """One line per stop attempt: ts, nom, age_min, pid, resultat. Never raises."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        chemin = chemin or chemin_journal()
        if os.path.exists(chemin) and os.path.getsize(chemin) > cap:
            os.replace(chemin, chemin + ".1")
        ligne = {"ts": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                 "nom": c["nom"], "age_min": c["age_min"], "pid": c["pid"], "resultat": resultat}
        if c.get("famille") == "console-orphelin":  # story 15.24: pid, nom, parent, creation, raison
            ligne["ppid"] = c.get("ppid")
            ligne["parent"] = _nom_sur(c.get("parent"))
            ligne["debut"] = c.get("debut")
            ligne["raison"] = _nom_sur(c.get("raison"))
        if c.get("famille") == "scan-orphelin":  # story 19.42
            ligne["ppid"] = c.get("ppid")
            ligne["parent"] = "mort"
            ligne["raison"] = "scan-orphelin"
        if c.get("famille") == FAMILLE_CLAUDE:  # story 24.22: parent state and reason, no command line
            ligne["famille"] = FAMILLE_CLAUDE
            ligne["ppid"] = c.get("ppid")
            ligne["parent"] = _nom_sur(c.get("parent"))
            ligne["raison"] = _nom_sur(c.get("raison"))
        if c.get("famille") in ("hook-git-sh", "script-disparu"):  # 2026-11-17, no command line
            ligne["famille"] = c["famille"]
        if c.get("famille") == "hook":  # story 28.40: script basename only, re-checked here
            s = c.get("script")
            ligne["script"] = s if type(s) is str and _SCRIPT_SUR.fullmatch(s) else "autre"
        if c.get("famille") == "git":  # story 15.9: who creates the orphan git.exe
            sc = c.get("sous_cmd")
            ligne["sous_cmd"] = sc if sc in SOUS_COMMANDES_GIT else "autre"
            ligne["parent"] = _nom_sur(c.get("parent"))
        with open(chemin, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(ligne) + "\n")


def deja_bloques(chemin=None):
    """``{pid: [(estimated creation epoch, resultat)]}`` from the journal and the side
    ``.tentatives`` journal, each with its rotated ``.1``, tail-bounded. Never raises.

    The core fields (ts, nom, age_min, pid, resultat) are always present (git lines add
    ``sous_cmd`` and ``parent``); the creation time
    is derived as ``ts - age_min*60`` and matched within ``TOLERANCE_DEBUT_S``."""
    out = {}
    chemin = chemin or chemin_journal()
    tent = chemin_tentatives(chemin)
    lignes = []
    for fichier in (chemin + ".1", chemin, tent + ".1", tent):
        lignes += _queue(fichier)
    for ligne in lignes:
        entree = _entree_journal(ligne)
        if entree is not None:
            out.setdefault(entree[0], []).append(entree[1])
    return out


def _entree_journal(ligne):
    """``(pid, (estimated creation epoch, resultat))`` of one journal line, or None."""
    try:
        d = json.loads(ligne)
        ts = datetime.datetime.fromisoformat(d["ts"]).timestamp()
        return int(d["pid"]), (ts - float(d["age_min"]) * 60, d.get("resultat"))
    except Exception:  # noqa: BLE001
        return None


def chemin_tentatives(chemin=None):
    """Side journal of attempts written BEFORE taskkill: a kill that hangs past the hook
    bound (the thread dies before journaling bloque-noyau) is skipped after
    ``TENTATIVES_MAX`` unresolved attempts, not retried forever. Kept
    apart so ``orphelins_arretes.jsonl`` keeps one line per (pid, refusal, creation); a
    refusal not repeated there is still settled here (see ``arreter``)."""
    return (chemin or chemin_journal()) + ".tentatives"


def _queue(chemin, cap=None):
    """Lines of the last ``cap`` bytes only (seek), first partial line dropped. Never raises."""
    cap = CAP_JOURNAL if cap is None else cap
    try:
        with open(chemin, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            taille = fh.tell()
            fh.seek(max(0, taille - cap))
            data = fh.read()
    except Exception:  # noqa: BLE001
        return []
    lignes = data.decode("utf-8", "replace").splitlines()
    return lignes[1:] if taille > cap else lignes


# Real drift source: the taskkill duration between the listing (age_min computed) and the
# journal ts (up to DELAI_TASKKILL_S per earlier candidate), plus age_min rounding (+-30 s).
TOLERANCE_DEBUT_S = 90.0
TENTATIVES_MAX = 2
RESULTAT_A_BLANC = "dry-run"  # journal outcome of a candidate that a target does not stop (U4 b)


def _deja_bloque(c, bloques):
    if c.get("debut") is None:
        return False
    res = [r for d, r in bloques.get(c["pid"], ()) if abs(c["debut"] - d) <= TOLERANCE_DEBUT_S]
    if "bloque-noyau" in res:
        return True
    # a tentative without outcome may be a kill cut by the hook bound (git killable later):
    # skip only after TENTATIVES_MAX unresolved ones; any journaled outcome resolves one
    # a dry-run line (U4 b) is not an outcome of a kill attempt: it settles no tentative
    non_resolues = res.count("tentative") - sum(1 for r in res if r not in ("tentative", RESULTAT_A_BLANC))
    return non_resolues >= TENTATIVES_MAX


def _deja_journalise(c, resultat, bloques):
    """True when the journal already holds this refusal for the same pid AND creation time."""
    try:
        if c.get("debut") is None or resultat == "arrete":
            return False
        return any(r == resultat and abs(c["debut"] - d) <= TOLERANCE_DEBUT_S
                   for d, r in bloques.get(c["pid"], ()))
    except Exception:  # noqa: BLE001 - doubt = write the line
        return False


def _signaler_a_blanc(c, bloques, chemin):
    """One ``dry-run`` line per pid and creation time: the candidate that WOULD be stopped."""
    if not _deja_journalise(c, RESULTAT_A_BLANC, bloques):
        journaliser(c, RESULTAT_A_BLANC, chemin)


def arreter(liste, *, relister=lister_processus, tuer=tuer_arbre, chemin=None,
            lire_cmd=ligne_commande, appliquer=True):
    """Stop each candidate after revalidation. Returns the stopped candidates.

    ``appliquer=False`` (decision U4 b, see ``appliquer_autorise``): the same revalidation, then
    one ``dry-run`` journal line per candidate and NOTHING is stopped (no ``taskkill``, no
    attempt line, an empty return)."""
    if not liste:
        return []
    # story 7.8: git/python first, browsers last (an unkillable browser must not eat the budget)
    liste = sorted(liste, key=lambda c: c.get("famille") == "navigateur-test")
    bloques = deja_bloques(chemin)
    frais = relister()
    arretes = []
    for c in liste:
        if c.get("raison") == "observe":  # journal-only family (conhost): never stopped
            if not _deja_journalise(c, "observe", bloques):
                journaliser(c, "observe", chemin)
            continue
        if not revalider(c, frais, lire_cmd):
            continue  # gone, PID reused, parent back, or protected: never stop
        if not appliquer:
            _signaler_a_blanc(c, bloques, chemin)
            continue
        if frais[c["pid"]].threads == 1 and _deja_bloque(c, bloques):
            continue  # story 7.8: same pid, same creation, still stuck: no taskkill retry
        journaliser(c, "tentative", chemin_tentatives(chemin))  # before a kill that may hang
        ok = tuer(c["pid"])
        resultat = _resultat_arret(ok, frais[c["pid"]].threads)
        if not ok and _deja_journalise(c, resultat, bloques):
            # story 15.9: not repeated in the journal, but the attempt is still settled in the
            # side file so attempt counts (TENTATIVES_MAX) and retries stay as before
            journaliser(c, resultat, chemin_tentatives(chemin))
        else:
            journaliser(c, resultat, chemin)
        if ok:
            arretes.append(c)
    return arretes


def _resultat_arret(ok, threads):
    """Journal outcome of one ``taskkill``."""
    if ok:
        return "arrete"
    if threads == 1:
        return "bloque-noyau"  # single thread stuck in the kernel; ONE attempt, no retry
    return "echec"


def resume(arretes):
    """``"N orphelins arretes : X git.exe, Y hooks"`` or "" when nothing was stopped."""
    if not arretes:
        return ""
    n = {fam: sum(1 for c in arretes if c["famille"] == fam)
         for fam in ("git", "navigateur-test", "python-adhoc", "console-orphelin",
                     "scan-orphelin", "hook-git-sh", "script-disparu")}
    h = len(arretes) - sum(n.values())
    extra = "".join(f", {n[fam]} {lib}" for fam, lib in
                    (("navigateur-test", "navigateurs-test"), ("python-adhoc", "python ad hoc"),
                     ("console-orphelin", "conhost/bash"), ("scan-orphelin", "scans orphelins"),
                     ("hook-git-sh", "sh de hook git"), ("script-disparu", "scripts disparus"))
                    if n[fam])
    return f"{len(arretes)} orphelins arretes : {n['git']} git.exe, {h} hooks{extra}"


def _module_claude():
    """``scripts/claude_orphelins.py`` loaded by path (hub only; None elsewhere or on any error)."""
    scripts = os.path.normpath(os.path.join(_ICI, "..", "..", "scripts"))
    chemin = os.path.join(scripts, "claude_orphelins.py")
    if not os.path.exists(chemin):
        return None
    ajoute = scripts not in sys.path
    if ajoute:
        sys.path.insert(0, scripts)
    try:
        spec = importlib.util.spec_from_file_location("_claude_orphelins_faucheur", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001 - fail-open: no claude pass
        return None
    finally:
        if ajoute and scripts in sys.path:
            sys.path.remove(scripts)


def _ancetres_courants(procs=None, pid=None):
    """Pids on the parent chain of this process in a fast in-process snapshot (cycle-safe,
    depth-capped), this process included. Empty when the snapshot is unavailable."""
    try:
        procs = lister_processus() if procs is None else procs
    except Exception:  # noqa: BLE001
        return set()
    vus, courant = set(), os.getpid() if pid is None else pid
    for _ in range(64):
        p = procs.get(courant) if procs else None
        if p is None or courant in vus:
            break
        vus.add(courant)
        courant = p.ppid
    return vus


def faucher_claude(appliquer=True, *, module=None, ancetres=None, **kw):
    """Orphan claude.exe pass (story 24.22), rules of ``claude_orphelins`` (never duplicated here).

    Cadence (real, not "every turn"): called by ``faucher()``, itself fired by SessionStart (every
    session) and UserPromptSubmit through the dispatcher with ``--limite-min 20`` (one sweep per
    20 min, 5 min back-off after a sweep cut by the 10 s bound).
    Safety: single pid stop (never ``/T``), only claude.exe older than 10 min with a dead parent,
    nothing stopped on a truncated probe or without a visible VS Code session, never an ancestor of
    this process (re-checked right before each stop on a fresh in-process snapshot). Journal family
    ``claude-orphelin``. Fail-open: any error = nothing stopped.
    Switches: ``CLAUDE_FAUCHEUR_SANS_CLAUDE`` (this family) and ``CLAUDE_FAUCHEUR_SANS_CONSOLE``
    (also disables the claude stops); in both cases the probe is skipped altogether.
    Returns the pids really stopped (failures excluded); with ``appliquer`` False only lists."""
    if claude_desactive() or console_desactivee():
        return []
    try:
        mod = module or _module_claude()
        if mod is None:
            return []
        reussis = []
        base = kw.pop("tuer", None) or mod.co.tuer_un

        def tuer(pid, debut):
            if pid in (_ancetres_courants() if ancetres is None else ancetres):
                return None  # the session running this hook: never stopped
            ok = base(pid, debut)
            if ok:
                reussis.append(pid)
            return ok
        rep = mod.passe(bool(appliquer), tuer=tuer, **kw)
        return list(reussis) if rep.get("appliquer") else []
    except Exception:  # noqa: BLE001 - fail-open
        return []


DELAI_HOOK_S = 10.0  # mirror of ``faucher_orphelins.DELAI_S`` (the bound of the whole sweep)
RESTE_CLAUDE_MIN_S = 8.0  # measured: probe 3-4 s, x2 with a candidate; below this, skip the pass


def _marquer_si_limite():
    """Stamp the periodic limiter BEFORE the claude pass when the hook runs limited (its file exists:
    the hook pre-stamps it), so a sweep cut by the 10 s bound still counts as done (no 5 min loop).
    The hook file is outside this story's perimeter, hence this stamp here. Never raises."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        chemin = chemin_limiteur()
        if os.path.exists(chemin):
            marquer(chemin, time.time())


def faucher(seuil_min=SEUIL_MIN, *, apres_git=None, horloge=time.monotonic,
            delai_s=DELAI_HOOK_S, claude=None):
    """Automatic entry point: list, revalidate, stop. Returns the stopped candidates.

    ``apres_git(arretes)`` runs right after the git/console pass and BEFORE the claude pass (the
    caller stamps its limiter and keeps its summary there: a sweep cut later loses neither).
    The claude pass gets the time left of ``delai_s`` as ``budget_s`` and is skipped under
    ``RESTE_CLAUDE_MIN_S``. ``CLAUDE_FAUCHEUR_A_BLANC``: full listing path, nothing stopped, the
    claude pass only probes (``appliquer`` False). Posture (decision U4 b): ``appliquer_autorise()``
    False (a target without the user's marker, or inside its first week) = the same sweep, but
    candidates are only journaled as ``dry-run`` and the claude pass only probes."""
    if os.name != "nt":
        return []
    debut = horloge()
    claude = faucher_claude if claude is None else claude
    if os.environ.get("CLAUDE_FAUCHEUR_A_BLANC"):  # tests: full path, nothing stopped
        candidats(seuil_min=seuil_min)
        if apres_git:
            apres_git([])
        claude(False)
        return []
    appliquer = appliquer_autorise()
    arretes = arreter(candidats(seuil_min=seuil_min), appliquer=appliquer)
    if apres_git:
        apres_git(arretes)
    else:
        _marquer_si_limite()
    reste = delai_s - (horloge() - debut)
    if reste >= RESTE_CLAUDE_MIN_S:
        claude(appliquer, budget_s=reste)
    return arretes


# ---------------------------------------------------------------- periodic limiter
def chemin_limiteur():
    return os.environ.get("CLAUDE_FAUCHEUR_LIMITEUR") or os.path.join(
        _SUPERVISION, "faucheur_dernier.json")


def trop_tot(chemin, limite_min, maintenant):
    """True only when the last real sweep is less than ``limite_min`` minutes old.

    Fail-open: a missing or unreadable file, or a stamp in the future (clock set
    back), means "sweep".
    """
    try:
        with open(chemin, encoding="utf-8") as fh:
            t = float(fh.read().strip())
    except Exception:  # noqa: BLE001
        return False
    if t > maintenant:
        return False
    return (maintenant - t) < limite_min * 60


def marquer(chemin, maintenant):
    """Atomically stamp the time of the sweep (temp file + replace). Never raises."""
    tmp = f"{chemin}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(repr(float(maintenant)))
        os.replace(tmp, chemin)
    except Exception:  # noqa: BLE001
        with contextlib.suppress(OSError):
            os.remove(tmp)


# ---------------------------------------------------------------- posture (decision U4 b)
DUREE_A_BLANC_S = 7 * 24 * 3600  # one week of dry-run before the user's marker can arm the reaper


def chez_le_hub():
    """True when this copy sits in the hub: the only project that holds the kit source, so the only
    one with ``.claude/dispositif/export_agentic.py`` beside the hooks (a target never has it). A
    missing file is a target, i.e. the safe side."""
    return os.path.isfile(os.path.join(_ICI, "..", "dispositif", "export_agentic.py"))


def chemin_marqueur():
    """The file the USER creates to let a target's reaper stop orphans (never created by code); it must
    contain ``{"valide": true}`` -- see ``marqueur_valide``."""
    return os.environ.get("CLAUDE_FAUCHEUR_VALIDE") or os.path.join(
        _SUPERVISION, "faucheur_valide.json")


def chemin_depuis():
    """Clock of a target: epoch of its first sweep in dry-run (the week starts there)."""
    return os.environ.get("CLAUDE_FAUCHEUR_DEPUIS") or os.path.join(
        _SUPERVISION, "faucheur_depuis.json")


def _lire_depuis(chemin):
    """The clock as a finite float, or None when missing, unreadable or ``nan``/``inf``."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            t = float(fh.read().strip())
    except Exception:  # noqa: BLE001
        return None
    return t if math.isfinite(t) else None


def marqueur_valide(chemin):
    """True only when the user's marker SAYS so: a JSON object whose field ``valide`` is exactly ``true``
    (``{"valide": true}``, UTF-8, a BOM tolerated). A file that merely exists -- empty, ``{}``, binary,
    a stray ``touch`` -- or a folder never arms the reaper; any error reading it is "not valid"."""
    try:
        with open(chemin, encoding="utf-8-sig") as fh:
            donnees = json.load(fh)
    except Exception:  # noqa: BLE001 - unreadable, not JSON, not UTF-8, a folder, too deep: not the marker
        return False
    return isinstance(donnees, dict) and donnees.get("valide") is True


def appliquer_autorise(maintenant=None):
    """May the automatic sweep STOP what it lists? (decision U4 b, model ``purge_session.py``).

    At the hub: always (behavior unchanged). In a target: only when the user's marker
    ``faucheur_valide.json`` says ``{"valide": true}`` (``marqueur_valide``) AND a week has passed since the first sweep, whatever the age of
    the installation or of the code. The first sweep stamps the clock (``faucheur_depuis.json``); a
    missing, unreadable or non-finite clock restarts the week, and a clock in the future (system
    time set back) keeps the dry-run until it is past. Any error = dry-run."""
    try:
        if chez_le_hub():
            return True
        maintenant = time.time() if maintenant is None else maintenant
        depuis = _lire_depuis(chemin_depuis())
        if depuis is None:
            marquer(chemin_depuis(), maintenant)
            depuis = maintenant
        return maintenant - depuis >= DUREE_A_BLANC_S and marqueur_valide(chemin_marqueur())
    except Exception:  # noqa: BLE001 - fail closed: nothing is stopped on doubt
        return False
