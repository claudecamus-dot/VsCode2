"""Single non-regression queue (pratique:story-on-efficacite S5, 2026-11-01).

Writers no longer launch the full suite in background and abandon it: they submit a job,
and ONE executor runs the jobs one at a time.

    py scripts/file_nonreg.py ajouter --lot <id> --worktree <path> --suites <files...>
    py scripts/file_nonreg.py executer [--emplacement K]
    py scripts/file_nonreg.py etat [--lot <id>]
    py scripts/file_nonreg.py annuler --lot <id> [--id <prefix>...] --motif <text>
    py scripts/file_nonreg.py prioriser (--devant <id>... | --derriere-lot <lot>...)

`ajouter` refuses (exit 4, naming the existing job id) a job identical to a pending one: same
lot, same worktree after path normalisation, same suites; a pending job of the same worktree
whose suites are a superset is reported. `annuler` and `prioriser` only touch pending jobs
(finished and running history untouched); the executor stays FIFO over the reordered list.

Queue directory: C:/tmp/file-nonreg/ (override with env FILE_NONREG_DIR). Stdlib only.

Story 28.37: `ajouter` refuses a missing worktree; when the executor takes a job it cancels it
(`annule`, never `echec`) if its worktree vanished or if the worktree's branch (never a
detached HEAD nor main) is already an ancestor of main (motif « lot fusionné », pytest never
launched); each job records `debut`,
`fin`, `sha` and the Python/ruff/mypy versions, and writes into its own folder
<base>/<lot>/<id>/ (or <racine>/<lot>/<id>/). While pytest runs, the default queue folder is
refused (BaseParDefautSousPytest): a test points FILE_NONREG_DIR under tmp_path.

Executor slots (decision hub:second-executeur-file, 2026-12-02): up to EMPLACEMENTS executors
serve one queue, one per slot (`executer --emplacement K`, default 1). Each slot has its own
lock and heartbeat; slot 1 keeps the historical names (executer.lock, heartbeat.json), so one
executor behaves and writes exactly as before; slot K >= 2 uses executer-K.lock and
heartbeat-K.json. A job is claimed under the queue lock (never twice), `executeur_vivant` is
true when ANY slot lives, and an executor re-queues only the `en-cours` jobs whose pid is dead
(never the job of a live executor). Every slot shares the same machine-wide PLAFOND_PYTEST.

Job states: en-attente, en-cours, ok, echec, annule and, since lot l9 (finding
file_nonreg:job-ok-tolere-un-rouge), ok-avec-rouge-tolere: exit code 0 only because every red
the job saw is a red of main (story 28.38). It is never green: `est_vert(job)` is the one
definition of green for ledgers and consumers, `etat` shows the state (a job finished `ok`
with `rouges_main` before the state existed is shown the same way, `statut_effectif`; the
queue file is never rewritten), `exit_code` stays 0 and `exit_code_pytest` holds pytest's code.
"""

import argparse
import contextlib
import ctypes
import json
import math
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from ctypes import wintypes

TIMEOUT_JOB = 1800  # seconds: floor of each chunk's own timeout (executer_job)
QUEUE_FILE = "queue.json"
LOCK_FILE = "executer.lock"
EMPLACEMENTS = 2  # executor slots per queue (decision hub:second-executeur-file, 2026-12-02)


def _emplacement_valide(emplacement):
    if isinstance(emplacement, bool) or not isinstance(emplacement, int) \
            or not 1 <= emplacement <= EMPLACEMENTS:
        raise ValueError(f"invalid slot {emplacement!r}: expected 1..{EMPLACEMENTS}")
    return emplacement


def _nom_emplacement(nom, emplacement=1):
    """File name of `nom` for a slot: slot 1 keeps the historical name (one executor reads and
    writes exactly what it did before slots existed), slot K >= 2 inserts -K before the
    extension (executer-2.lock, heartbeat-2.json)."""
    if _emplacement_valide(emplacement) == 1:
        return nom
    racine, ext = os.path.splitext(nom)
    return f"{racine}-{emplacement}{ext}"


ENV_BASE = "FILE_NONREG_DIR"
BASE_DEFAUT = "C:/tmp/file-nonreg"


class BaseParDefautSousPytest(RuntimeError):
    """A test reached the real queue folder (story 28.37, AC28.37.4): refused loudly."""


def _sous_pytest():
    # PYTEST_CURRENT_TEST rather than `"pytest" in sys.modules`: pytest sets it only while a
    # test runs (never in production) and a child process inherits it, so a queue CLI or a
    # hook that a test spawns without FILE_NONREG_DIR is refused too; sys.modules only sees
    # the current process.
    return "PYTEST_CURRENT_TEST" in os.environ


def _canonique(chemin):
    """Absolute and case-folded, links and 8.3 short names resolved (realpath), without the
    extended `\\\\?\\` prefix: an alias of the default folder compares equal to it (story 28.37
    review P3-1; a UNC share of it, `\\\\localhost\\C$\\...`, is not resolved)."""
    p = os.path.normcase(os.path.realpath(chemin))  # MUTANT: realpath -> abspath
    if p.startswith("\\\\?\\") and not p.startswith("\\\\?\\unc\\"):  # MUTANT: prefix kept
        p = p[4:]
    return p


def _sous_defaut(chemin):
    """True when `chemin` is the default queue folder or lies inside it (or an alias of it)."""
    a, b = (_canonique(p) for p in (chemin, BASE_DEFAUT))
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:  # another drive
        return False


TRAVAIL_SUFFIXE = "-travail"


def _dossier_travail(dossier):
    """Scratch folder of a job (pytest basetemps, main's temporary tree): the job folder
    itself, except when it lies under the default queue folder (a job queued without
    `--racine`), then the same relative path under BASE_DEFAUT + TRAVAIL_SUFFIXE. Review
    fix-2838 P1-1: a test pointing FILE_NONREG_DIR under its tmp_path would otherwise hit the
    real-queue guard on BOTH sides and be classed « préexistant sur main »."""
    if not _sous_defaut(dossier):  # MUTANT: basetemp kept under the default folder
        return dossier
    rel = os.path.relpath(_canonique(dossier), _canonique(BASE_DEFAUT))
    return os.path.join(BASE_DEFAUT + TRAVAIL_SUFFIXE, rel)


def base_dir():
    base = os.environ.get(ENV_BASE) or BASE_DEFAUT
    if _sous_pytest() and _sous_defaut(base):
        raise BaseParDefautSousPytest(
            f"queue folder {base} is the real queue ({BASE_DEFAUT}) and pytest is running: "
            f"point {ENV_BASE} under tmp_path")
    return base


def _queue_path():
    return os.path.join(base_dir(), QUEUE_FILE)


class FileCorrompue(RuntimeError):
    """queue.json exists but is unreadable: refuse loudly, never treat it as empty."""


LOT_RX = re.compile(r"[A-Za-z0-9._-]+")


def _lot_valide(lot):
    """A lot name is a single path component: never ".", ".." or only dots."""
    return bool(LOT_RX.fullmatch(lot or "")) and set(lot) != {"."}
QUEUE_LOCK = "queue.lock"
QUEUE_LOCK_STALE = 30  # seconds: a queue mutation takes milliseconds
LOCK_YOUNG = 10  # seconds: an empty/unparsable executor lock younger than this is LIVE


def charger():
    try:
        with open(_queue_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise FileCorrompue(f"{_queue_path()} unreadable ({e}): fix or remove it by hand") from e
    if not isinstance(data, list):
        raise FileCorrompue(f"{_queue_path()} is not a JSON list")
    return data


def sauver(jobs):
    os.makedirs(base_dir(), exist_ok=True)
    tmp = f"{_queue_path()}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=1, ensure_ascii=False)
    os.replace(tmp, _queue_path())


@contextlib.contextmanager
def verrou_file():
    """Short exclusive lock around every queue read-modify-write."""
    os.makedirs(base_dir(), exist_ok=True)
    chemin = os.path.join(base_dir(), QUEUE_LOCK)
    debut = time.time()
    while True:
        try:
            os.close(os.open(chemin, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(chemin) > QUEUE_LOCK_STALE:
                    os.remove(chemin)  # holder died mid-mutation
                    continue
            except OSError:
                continue
            if time.time() - debut > 2 * QUEUE_LOCK_STALE:
                raise TimeoutError(f"queue lock {chemin} held too long") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.remove(chemin)


def ajouter(lot, worktree, suites, racine=None):
    if not _lot_valide(lot):
        raise ValueError(f"invalid --lot {lot!r}: expected [A-Za-z0-9._-]+")
    suites = list(suites)
    if not suites or any(not s or s.startswith("-") for s in suites):
        raise ValueError(f"invalid suites {suites!r}: none may be empty or start with '-'")
    if not os.path.isdir(worktree or ""):  # AC28.37.2: never queue a job that cannot launch
        raise ValueError(f"worktree {worktree!r} does not exist: job refused")
    job = {"id": uuid.uuid4().hex, "lot": lot, "worktree": worktree, "suites": suites,
           "statut": "en-attente", "ajoute": time.time()}
    if racine:  # AC19.33.7 + AC28.37.3: the job's own folder <racine>/<lot>/<id>
        job["dossier"] = os.path.join(racine, lot, job["id"])
    with verrou_file():
        jobs = charger()
        identique, surensembles = comparer(jobs, lot, worktree, suites)
        if identique is not None:  # never a second identical pending job: hand back the first
            return dict(identique, doublon=True)
        jobs.append(job)
        sauver(jobs)
    # transient keys (never persisted): the CLI refuses a doublon and reports the supersets
    return dict(job, doublon=False,
                surensembles=[{"id": j.get("id"), "lot": j.get("lot")} for j in surensembles])


# --- queue management (finding hub:file-nonreg-gestion, 2026-11-28) ---

ATTENTE = "en-attente"
ANNULE = "annule"
OK = "ok"
# finding file_nonreg:job-ok-tolere-un-rouge (lot l9, 2026-12-14): a job whose exit code is 0
# only because every red it saw is a red of main (« préexistant sur main », « rouge connu de
# main ») ends in this distinct state, never `ok`: two jobs of the lot-6 ledger were counted
# green that way while their red was still red. `exit_code` stays 0 (readers of the code are
# unchanged), `exit_code_pytest` keeps pytest's own code.
OK_AVEC_ROUGE_TOLERE = "ok-avec-rouge-tolere"
CODE_DOUBLON = 4  # CLI exit code of `ajouter` refusing a job identical to a pending one


def statut_effectif(job):
    """The state a reader must use for a job. A job finished as `ok` that carries tolerated
    reds of main (`rouges_main`: every job written before OK_AVEC_ROUGE_TOLERE existed) reads as
    OK_AVEC_ROUGE_TOLERE. A pure read: the queue file is never rewritten."""
    statut = job.get("statut")
    if statut == OK and job.get("rouges_main"):
        return OK_AVEC_ROUGE_TOLERE
    return statut


def est_vert(job):
    """The one definition of a green job for ledgers and consumers: finished `ok` and no red
    of main tolerated. An `ok-avec-rouge-tolere` job is never green."""
    return statut_effectif(job) == OK


def _statut_final(code, job):
    """Status written when a job ends: `echec` unless code 0, then OK_AVEC_ROUGE_TOLERE when
    reds of main were tolerated to reach it."""
    if code != 0:
        return "echec"
    return OK_AVEC_ROUGE_TOLERE if job.get("rouges_main") else OK


def _norm_worktree(chemin):
    r"""`C:\tmp\x`, `C:/tmp/x` and `C:/tmp/x/` name the same worktree (case-folded on Windows)."""
    return os.path.normcase(os.path.normpath(str(chemin or "").replace("\\", "/")))


def _norm_suites(suites):
    return frozenset(str(s).replace("\\", "/") for s in suites or [])


def comparer(jobs, lot, worktree, suites):
    """Return (identical pending job or None, pending jobs of the same worktree whose suites
    are a superset, other lots included). Only pending jobs count: a running job runs the
    worktree as it was at its start, a finished one is history."""
    wt, ss = _norm_worktree(worktree), _norm_suites(suites)
    identique, surensembles = None, []
    for j in jobs:
        if j.get("statut") != ATTENTE or _norm_worktree(j.get("worktree")) != wt:
            continue
        sj = _norm_suites(j.get("suites"))
        if j.get("lot") == lot and sj == ss:
            identique = identique or j
        elif sj >= ss:
            surensembles.append(j)
    return identique, surensembles


def annuler(lot, motif, prefixes=None):
    """Mark the pending jobs of `lot` (optionally whose id starts with one of `prefixes`)
    `annule` with `motif`, under the queue lock. A running or finished job is never touched.
    Return the cancelled jobs."""
    if not (motif or "").strip():
        raise ValueError("--motif must not be blank")
    prefixes = list(prefixes or [])
    if any(not p for p in prefixes):
        raise ValueError("--id prefixes must not be empty")
    with verrou_file():
        jobs = charger()
        annules = []
        for j in jobs:
            if j.get("statut") != ATTENTE or j.get("lot") != lot:
                continue
            if prefixes and not any((j.get("id") or "").startswith(p) for p in prefixes):
                continue
            j.update(statut=ANNULE, motif_annulation=motif, annule_le=time.time())
            annules.append(j)
        if annules:
            sauver(jobs)
    return annules


def _ordre_devant(attente, prefixes):
    tete = []
    for p in prefixes:
        if not p:
            raise ValueError("--devant ids must not be empty")
        trouves = [j for j in attente if (j.get("id") or "").startswith(p)]
        if not trouves:
            raise ValueError(f"no pending job id starts with {p!r}")
        if len(trouves) > 1:
            ids = ", ".join(j["id"] for j in trouves)
            raise ValueError(f"ambiguous id prefix {p!r}: {ids}")
        if not any(t is trouves[0] for t in tete):
            tete.append(trouves[0])
    return tete + [j for j in attente if not any(j is t for t in tete)]


def prioriser(devant=None, derriere_lots=None):
    """Reorder the pending jobs under the queue lock and return them in their new order.

    `devant`: the jobs whose id starts with these prefixes go first, in the given order (an
    unknown, non-pending or ambiguous prefix is refused and nothing is written).
    `derriere_lots`: the pending jobs of these lots go last. Otherwise the order is stable.
    Finished, running and cancelled jobs keep their exact position: only the pending slots
    of the list are refilled, so no job is ever dropped and the executor stays FIFO.
    """
    if bool(devant) == bool(derriere_lots):
        raise ValueError("exactly one of --devant / --derriere-lot")
    with verrou_file():
        jobs = charger()
        attente = [j for j in jobs if j.get("statut") == ATTENTE]
        if devant:
            ordre = _ordre_devant(attente, devant)
        else:
            lots = set(derriere_lots)
            ordre = ([j for j in attente if j.get("lot") not in lots]
                     + [j for j in attente if j.get("lot") in lots])
        suite = iter(ordre)
        nouveau = [next(suite) if j.get("statut") == ATTENTE else j for j in jobs]
        if [id(j) for j in nouveau] != [id(j) for j in jobs]:
            sauver(nouveau)
    return ordre


# --- machine probes (story 19.33 AC6): ctypes only, no subprocess, never os.kill ---
# os.kill(pid, <0>) TERMINATES the process on Windows; spawning a process lister costs
# ~1.3 s per call. Every probe below is a module function so tests inject fakes.

SEUIL_CPU = 80.0  # percent, fixed (story 24.16, decision 2026-11-25): above this a start waits
PLAFOND_PYTEST = 2  # max concurrent pytest (decision 2026-11-25); reaching it makes the start wait
ATTENTE_MAX = 600  # seconds: bounded wait for a free slot, then the start is refused
PAS_ATTENTE = 15  # seconds between two probes while waiting
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0
_ERROR_ACCESS_DENIED = 5
_PYTEST_RX = re.compile(r"(?:^|\s)-m\s+pytest(?:\s|$)")


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.GetProcessTimes.restype = wintypes.BOOL
    return k


def pid_vivant(pid):
    if pid <= 0:
        return False
    if os.name != "nt":
        if os.path.isdir("/proc"):
            return os.path.exists(f"/proc/{pid}")
        return True  # unknown: assume alive (never steal a live lock)
    try:
        k = _kernel32()
        h = k.OpenProcess(_SYNCHRONIZE, False, pid)
        if not h:  # access denied = exists but not ours: alive (never steal a live lock)
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
        try:  # an exit code of 259 equals STILL_ACTIVE: wait on the handle instead
            return k.WaitForSingleObject(h, 0) != _WAIT_OBJECT_0
        finally:
            k.CloseHandle(h)
    except (OSError, AttributeError):
        return True  # unknown: assume alive (never steal a live lock)


# --- a live pid is not proof that the executor lives (incident of 2026-12-04) ---
# The executor holding executer.lock (pid 5132) died without removing it, Windows gave pid
# 5132 to a svchost, and pid_vivant answered « alive » (access denied) for ever. The executor
# now records its creation time in its heartbeat and in its jobs; a live pid is the executor
# only while it is still that process, or, when the creation time is unknown, a Python
# interpreter. The lock itself keeps the pid alone: copies of this script from before
# 2026-12-04 (worktrees, the kit, other projects) share the queue directory and read the lock
# with int(); anything more would make them take a live lock over after LOCK_YOUNG.
# The image is python.exe / pythonw.exe with any suffix (3.14t, _d); never py.exe, which is
# the launcher, a parent of the executor and never the pid it writes.
_IMAGE_PYTHON_RX = re.compile(r"^pythonw?[\w.]*\.exe$")


def _creation_processus(pid):
    """Creation time of pid (FILETIME as an int), or None when unknown (not Windows, no such
    process, access refused)."""
    if os.name != "nt" or pid <= 0:
        return None
    try:
        k = _kernel32()
        h = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return None
        try:
            t = [wintypes.FILETIME() for _ in range(4)]
            if not k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
                return None
            return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
        finally:
            k.CloseHandle(h)
    except (OSError, AttributeError):
        return None


def _image_processus(pid):
    """Lower-case image name of pid (e.g. "python.exe"), or None when unknown."""
    if os.name != "nt":
        return None
    try:
        return _processus_windows().get(pid, (None, None))[1]
    except (OSError, AttributeError):
        return None


def executeur_present(pid, creation=None):
    """True while pid can still be the executor that wrote a lock, a heartbeat or a job.

    Dead pid: never. Known creation time (from the lock) that differs from the live
    process's: the pid was reused. Otherwise the image decides: only a Python interpreter can
    be the executor; an unknown image stays alive (never steal a live lock)."""
    if not pid_vivant(pid):
        return False
    if creation is not None:
        actuelle = _creation_processus(pid)
        if actuelle is not None:
            return actuelle == creation
    image = _image_processus(pid)
    return image is None or bool(_IMAGE_PYTHON_RX.match(image))


def _processus_windows():
    """Return {pid: (ppid, exe)} from a Toolhelp32 snapshot."""

    class _Entree(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k = _kernel32()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return {}
    procs = {}
    try:
        e = _Entree()
        e.dwSize = ctypes.sizeof(_Entree)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procs[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return procs


def _ligne_commande_windows(pid):
    """Command line of pid via NtQueryInformationProcess(ProcessCommandLineInformation)."""
    k = _kernel32()
    nt = ctypes.WinDLL("ntdll")
    nt.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_ulong, ctypes.c_void_p,
                                             ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
    h = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        taille = ctypes.c_ulong(0)
        nt.NtQueryInformationProcess(h, 60, None, 0, ctypes.byref(taille))
        if not taille.value:
            return ""
        buf = ctypes.create_string_buffer(taille.value)
        if nt.NtQueryInformationProcess(h, 60, buf, taille, ctypes.byref(taille)) != 0:
            return ""
        longueur = ctypes.c_ushort.from_buffer(buf, 0).value
        adresse = ctypes.c_void_p.from_buffer(buf, ctypes.sizeof(ctypes.c_void_p)).value
        return ctypes.wstring_at(adresse, longueur // 2) if adresse else ""
    finally:
        k.CloseHandle(h)


def _processus_posix():
    procs = {}
    for nom in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if nom.isdigit():
            try:
                with open(f"/proc/{nom}/stat", encoding="utf-8") as f:
                    ppid = int(f.read().rsplit(")", 1)[1].split()[1])
                with open(f"/proc/{nom}/cmdline", encoding="utf-8", errors="replace") as f:
                    cmd = f.read().replace("\0", " ")
            except (OSError, ValueError, IndexError):
                continue
            procs[int(nom)] = (ppid, cmd)
    return procs


def filtrer_pytest(procs, moi):
    """Pure core of autres_pytest: procs = {pid: (ppid, cmdline)}, moi = this pid.

    Exclude `moi` and its ancestors. One `py -m pytest` shows twice on Windows (the py.exe
    launcher and its python.exe child, both with `-m pytest`): a match whose parent also
    matches is the same run, so only the topmost matching process is kept (story 24.16).
    """
    exclus, pid = set(), moi
    while pid in procs and pid not in exclus:
        exclus.add(pid)
        pid = procs[pid][0]
    exclus.add(pid)
    trouves = {p for p, (_, cmd) in procs.items()
               if p not in exclus and _PYTEST_RX.search(cmd or "")}
    return sorted(p for p in trouves if procs[p][0] not in trouves)


def autres_pytest():
    """PIDs of running `-m pytest` runs (one per run), except this process and its ancestors."""
    if os.name == "nt":
        brut = _processus_windows()
        lignes = {pid: _ligne_commande_windows(pid) for pid, (_, exe) in brut.items()
                  if exe.startswith(("python", "py.exe", "pyw"))}
        procs = {pid: (pp, lignes.get(pid, "")) for pid, (pp, _) in brut.items()}
    else:
        procs = _processus_posix()
    return filtrer_pytest(procs, os.getpid())


def cpu_pct(intervalle=1.0):
    """System CPU load in percent over `intervalle` seconds (GetSystemTimes), or None."""
    if os.name != "nt":
        try:
            return min(100.0, 100.0 * os.getloadavg()[0] / (os.cpu_count() or 1))
        except (OSError, AttributeError):
            return None

    def _mesure():
        t = [wintypes.FILETIME() for _ in range(3)]
        if not ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in t)):
            return None
        return [(x.dwHighDateTime << 32) | x.dwLowDateTime for x in t]

    a = _mesure()
    time.sleep(intervalle)
    b = _mesure()
    if a is None or b is None:
        return None
    inactif, total = b[0] - a[0], (b[1] - a[1]) + (b[2] - a[2])  # kernel time includes idle
    return 100.0 * (total - inactif) / total if total > 0 else 0.0


def memoire():
    """Memory gauge via GlobalMemoryStatusEx (ctypes, ~10 ms): {charge_pct, libre_pct}."""
    if os.name != "nt":
        return None

    class _Mem(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    m = _Mem()
    m.dwLength = ctypes.sizeof(_Mem)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) or not m.ullTotalPhys:
        return None
    return {"charge_pct": int(m.dwMemoryLoad),
            "libre_pct": round(100.0 * m.ullAvailPhys / m.ullTotalPhys, 1)}


def attendre_creneau(sonde_pytest=None, sonde_cpu=None, attente_max=None, pas=None,
                     dormir=time.sleep, horloge=time.monotonic):
    """Wait (bounded) until fewer than PLAFOND_PYTEST other pytest run and CPU <= SEUIL_CPU.

    SEUIL_CPU is a fixed threshold (no background-noise adaptation, story 24.16).

    Return None when the slot is free, else the refusal reason after `attente_max` s.
    """
    sonde_pytest = sonde_pytest or autres_pytest
    sonde_cpu = sonde_cpu or cpu_pct
    attente_max = ATTENTE_MAX if attente_max is None else attente_max
    pas = PAS_ATTENTE if pas is None else pas
    debut = horloge()
    while True:
        pids = sonde_pytest()
        charge = None if len(pids) >= PLAFOND_PYTEST else sonde_cpu()
        if len(pids) >= PLAFOND_PYTEST:
            raison = (f"other pytest running (pid {', '.join(map(str, pids))}); "
                      f"concurrency cap {PLAFOND_PYTEST} reached")
        elif charge is not None and charge > SEUIL_CPU:
            raison = f"CPU {charge:.0f} % > {SEUIL_CPU:.0f} %"
        else:
            return None
        attendu = horloge() - debut
        if attendu >= attente_max:
            return f"start refused after {attendu:.0f}s wait: {raison}"
        dormir(min(pas, attente_max - attendu))


def _entier(txt):
    try:
        return int(txt)
    except ValueError:
        return None


def _lire_verrou(chemin):
    """Return (pid, creation, mtime): pid None if empty/unparsable, creation None when the
    lock carries none (this script writes the pid alone, see _IMAGE_PYTHON_RX; a second
    number is read when present). Raise OSError if absent."""
    st = os.stat(chemin)
    with open(chemin, encoding="utf-8") as f:
        mots = f.read().split()
    pid = _entier(mots[0]) if mots else None
    if pid is None:
        return None, None, st.st_mtime_ns
    creation = _entier(mots[1]) if len(mots) > 1 else None
    return pid, creation, st.st_mtime_ns


def _creation_valide(valeur):
    """A creation time read from JSON (heartbeat, job): an int, never a bool; else None."""
    return valeur if isinstance(valeur, int) and not isinstance(valeur, bool) else None


def _creation_battue(pid, emplacement=1):
    """Creation time that the slot's heartbeat records for pid, or None."""
    hb = lire_battement(emplacement)
    if not isinstance(hb, dict) or hb.get("pid") != pid:
        return None
    return _creation_valide(hb.get("creation"))


def _verrou_vivant(pid, creation, mtime_ns, emplacement=1):
    if pid is None:  # being written, or garbage: live while young
        return (time.time_ns() - mtime_ns) / 1e9 < LOCK_YOUNG
    if creation is None:
        creation = _creation_battue(pid, emplacement)
    return executeur_present(pid, creation)


def prendre_verrou(emplacement=1):
    """Return True if the executor lock of this slot is ours.

    The lock is created atomically WITH its PID (temp file + os.link). A stale lock is
    taken over by renaming it to a unique name, then re-checking that what was renamed is
    the lock judged stale; otherwise it is put back and we yield.
    """
    os.makedirs(base_dir(), exist_ok=True)
    chemin = os.path.join(base_dir(), _nom_emplacement(LOCK_FILE, emplacement))
    tmp = f"{chemin}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))  # the pid alone: older copies read it with int()
    try:
        for _ in range(3):
            try:
                os.link(tmp, chemin)
                return True
            except FileExistsError:
                pass
            try:
                lu = _lire_verrou(chemin)
            except OSError:
                continue  # vanished meanwhile: retry the link
            if _verrou_vivant(*lu, emplacement=emplacement):
                return False
            pris = f"{chemin}.stale.{uuid.uuid4().hex}"
            try:
                os.rename(chemin, pris)
            except OSError:
                continue
            try:
                identique = _lire_verrou(pris) == lu
            except OSError:
                identique = False
            if not identique:  # renamed a lock re-created by another executor: restore it
                with contextlib.suppress(OSError):
                    os.link(pris, chemin)
                _supprimer(pris)
                return False
            _supprimer(pris)
        return False
    finally:
        _supprimer(tmp)


def _supprimer(chemin):
    with contextlib.suppress(OSError):
        os.remove(chemin)


# --- executor heartbeat (s-bgcheck, 2026-11-27) ---
# 72 jobs waited for an executor that did not exist and nobody knew until a human looked.
# The executor now refreshes <queue dir>/heartbeat.json (pid, ts, current job) at start,
# before each slot wait, at each job start, at each chunk start (phase « tranche k/n ») and
# at each relaunch of a chunk (phase « tranche k relance r »), and removes it on exit (lot
# s-battement, 2026-12-03: one write per job made FILE-ARRETEE cry « queue stopped » during
# every job of several chunks, a 54-suite job read stale at 10 061 s with its pid alive).
# The longest gap between two writes is now ONE LAUNCH of one chunk, up to its own
# timeout_troncon = max(TIMEOUT_JOB, 2 x known duration): a single launch longer than
# HEARTBEAT_STALE is still read as a dead executor (known limit, not changed here). Past
# HEARTBEAT_STALE the heartbeat is STALE and readers never trust it, whatever its pid says.
HEARTBEAT_FILE = "heartbeat.json"
HEARTBEAT_MARGE = 300  # seconds beyond the per-job cap
HEARTBEAT_STALE = TIMEOUT_JOB + HEARTBEAT_MARGE
HEARTBEAT_FUTUR = 60  # seconds: a ts further in the future is a clock error, never fresh
PID_MAX = 2 ** 32  # a Windows pid is a DWORD


def _heartbeat_path(emplacement=1):
    return os.path.join(base_dir(), _nom_emplacement(HEARTBEAT_FILE, emplacement))


def ecrire_battement(job=None, phase="", emplacement=1):
    """Best effort: a failing heartbeat write never stops the executor. Slot 1 writes the
    historical content; a slot K >= 2 adds "emplacement": K."""
    chemin = _heartbeat_path(emplacement)
    tmp = f"{chemin}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    contenu = {"pid": os.getpid(), "ts": time.time(), "phase": phase,
               "job": ({"lot": job.get("lot"), "id": job.get("id")}
                       if isinstance(job, dict) else None)}
    creation = _creation_processus(os.getpid())
    if creation is not None:  # tells a reused pid from this executor (2026-12-04)
        contenu["creation"] = creation
    if emplacement != 1:
        contenu["emplacement"] = emplacement
    try:
        os.makedirs(base_dir(), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(contenu, f, ensure_ascii=False)
        os.replace(tmp, chemin)
    except OSError:
        _supprimer(tmp)


def battre_job(job, phase):
    """Refresh the heartbeat of the executor running `job`, in that job's slot: `executer`
    sets job["emplacement"] = K for a slot K >= 2 and removes the field in slot 1. Best effort
    like ecrire_battement: an invalid slot never stops the job."""
    k = job.get("emplacement", 1)
    with contextlib.suppress(ValueError):
        ecrire_battement(job=job, phase=phase, **({} if k == 1 else {"emplacement": k}))


def effacer_battement(emplacement=1):
    _supprimer(_heartbeat_path(emplacement))


def lire_battement(emplacement=1):
    """The heartbeat dict of a slot, or None (absent, unreadable, not a JSON object)."""
    try:
        with open(_heartbeat_path(emplacement), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def battement_frais(hb, maintenant=None, vivant=None):
    """True only for a well-formed heartbeat younger than HEARTBEAT_STALE whose pid lives.

    pid: an int (never a bool) in ]0, PID_MAX[; ts: a finite number, at most HEARTBEAT_FUTUR
    in the future (a clock going backwards never makes a dead executor look alive)."""
    if not isinstance(hb, dict):
        return False
    pid, ts = hb.get("pid"), hb.get("ts")
    if isinstance(pid, bool) or not isinstance(pid, int) or not 0 < pid < PID_MAX:
        return False
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts != ts \
            or ts in (float("inf"), float("-inf")):
        return False
    age = (time.time() if maintenant is None else maintenant) - ts
    if age < -HEARTBEAT_FUTUR or age > HEARTBEAT_STALE:
        return False
    if vivant is not None:
        return bool(vivant(pid))
    return executeur_present(pid, _creation_valide(hb.get("creation")))


def executeur_vivant(maintenant=None):
    """(alive, reason) over EVERY slot: alive when any slot is. The reason is the first live
    slot's (suffixed « [emplacement K] » for K >= 2), else slot 1's: with one executor in
    slot 1 the answer is exactly the one before slots existed."""
    premier = None
    for k in range(1, EMPLACEMENTS + 1):
        vivant, raison = _emplacement_vivant(k, maintenant)
        if k != 1:
            raison = f"{raison} [emplacement {k}]"
        if vivant:
            return True, raison
        premier = premier or (False, raison)
    return premier


def _emplacement_vivant(emplacement, maintenant=None):
    """(alive, reason) of one slot. A heartbeat, when present, decides alone; with no
    heartbeat file at all, an executor started before the heartbeat existed is recognised by
    its live lock."""
    hb = lire_battement(emplacement)
    if hb is not None or os.path.exists(_heartbeat_path(emplacement)):
        if battement_frais(hb, maintenant):
            return True, f"battement frais (pid {hb['pid']})"
        return False, "battement périmé ou invalide"
    try:
        pid, creation, _ = _lire_verrou(os.path.join(base_dir(), _nom_emplacement(LOCK_FILE, emplacement)))
    except OSError:
        return False, "aucun exécuteur (ni battement ni verrou)"
    if isinstance(pid, int) and 0 < pid < PID_MAX and executeur_present(pid, creation):
        return True, f"verrou vivant sans battement (pid {pid})"
    return False, "verrou mort, aucun battement"


def rendre_verrou(emplacement=1):
    with contextlib.suppress(OSError):
        os.remove(os.path.join(base_dir(), _nom_emplacement(LOCK_FILE, emplacement)))


def _resume(sortie):
    lignes = [line.strip() for line in sortie.splitlines() if line.strip()]
    echecs = [line.split(" ", 1)[1].split(" - ", 1)[0] for line in lignes
              if line.startswith(("FAILED ", "ERROR "))]
    resume = next((line for line in reversed(lignes)
                   if (" passed" in line or " failed" in line or " error" in line
                       or "no tests ran" in line)), "(no pytest summary line)")
    return resume, echecs


# --- local durations and chunks (story 19.33 AC5) ---

TRONCON_MAX = 480  # seconds of estimated run time per chunk
DUREE_INCONNUE = 60  # seconds assumed for a suite absent from the durations table
DUREES_FILE = "durees.json"
_ISSUE_RX = re.compile(r"\b(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b")
_NODEID_RX = re.compile(r"^(\S+::\S+)(.*)$")


def _cle_suite(suite):
    return suite.split("::", 1)[0].replace("\\", "/")


def _durees_path():
    return os.path.join(base_dir(), DUREES_FILE)


def charger_durees():
    """Local durations table {suite file: seconds}; empty when absent or unreadable."""
    try:
        with open(_durees_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: float(v) for k, v in data.items()
            if isinstance(v, (int, float))} if isinstance(data, dict) else {}


# --- per-test delay and aberrant durations (story 28.36) ---
# Both values derived from the real queue on 2026-11-29 by
# `py -I C:/tmp/s2836/mesure.py` (read-only over C:/tmp/file-nonreg/durees.json and the 68
# junit-*.xml of the job folders), never invented:
# - per-test times, n=10549: q50 0.04 s, q99 31.1 s; slowest real test 131.2 s
#   (test_export_agentic ... test_la_collecte_racine_egale_celle_de_tests); the only larger
#   one, 15 589 s, is the Modern Standby of analysis C § 1.1. DELAI_TEST = 300 s keeps the
#   value the hub's pyproject.toml already sets (`timeout = 300`; a command-line value would
#   override it, so a larger one would loosen that net) and leaves 2.3 x the slowest test.
# - successive durations of a same suite, 80 ratios over 52 suites: median 1.11, q90 2.52,
#   largest ordinary ratio 2.69 (test_file_activations 15.7 s -> 42.2 s); above it only 18.16,
#   44.70 (test_gate_ci_off 359.2 s -> 16 053.8 s, the standby), 51.84 and 212.70, the three
#   others on suites under 0.2 s. FACTEUR_REJET = 3 sits in that gap (analysis C § 5 item 1
#   proposed 3 as well); PLANCHER_REJET = DUREE_INCONNUE compares a tiny previous value to
#   the 60 s already assumed for an unknown suite, so 0.1 s -> 3.2 s stays accepted.
# A new value is REFUSED (previous one kept, refusal logged in durees_refusees.jsonl and said
# in the job output) when it is not a finite number, negative or zero, above the chunk's own
# timeout (it could not have run that long unless the clock counted a standby), or above
# FACTEUR_REJET x max(previous, PLANCHER_REJET). Exactly at the factor is accepted. R4: no
# duration is ever erased.
DELAI_TEST = 300  # seconds per test, passed as --timeout (pytest-timeout)
FACTEUR_REJET = 3
PLANCHER_REJET = DUREE_INCONNUE
REFUS_FILE = "durees_refusees.jsonl"
# User arbitration 2026-11-29 (finding P3-5): after SERIE_REFUS consecutive factor refusals of
# one test file whose durations are all within +-TOLERANCE_SERIE of each other, the new
# reference is their median, journaled in REFUS_FILE. State of the open streaks: SERIE_FILE.
SERIE_REFUS = 3
TOLERANCE_SERIE = 0.20
SERIE_FILE = "durees_serie.json"
# pytest-timeout's thread method (the only one on Windows) prints this separator then
# exits the whole pytest process via os._exit: no junit, no summary, later tests never run.
# The chunk is then relaunched with the blocked test deselected, at most RELANCES_MAX times.
RELANCES_MAX = 3
_TIMEOUT_TEST_RX = re.compile(r"\+{3,} Timeout \+{3,}")


def _fini(valeur):
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool) \
        and math.isfinite(valeur)


def motif_refus(nouvelle, precedente=None, plafond=None):
    """Why `nouvelle` (seconds) is aberrant, or None when it may be recorded."""
    if not _fini(nouvelle):
        return "not a finite number"
    if nouvelle < 0:
        return "negative"
    if nouvelle == 0:
        return "not positive"  # a skipped or empty file reports ~0 s: never a real duration
    if plafond is not None and nouvelle > plafond:
        return f"above the {plafond:.0f}s chunk timeout"
    if precedente is not None and nouvelle > FACTEUR_REJET * max(precedente, PLANCHER_REJET):
        return f"above {FACTEUR_REJET} x the previous value"
    return None


def _serie_serree(valeurs):
    return max(valeurs) <= (1 + TOLERANCE_SERIE) * min(valeurs)


def _charger_series():
    try:
        with open(os.path.join(base_dir(), SERIE_FILE), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _traiter_duree(suite, valeur, durees, series, job, plafond):
    """Apply one new duration to `durees`/`series` in place. Return (refusal or None, durees changed)."""
    precedente = durees.get(suite)
    motif = motif_refus(valeur, precedente, plafond)
    if motif is None:
        durees[suite] = valeur
        series.pop(suite, None)
        return None, True
    r = {"ts": round(time.time(), 3), "suite": suite, "job": job,
         "nouvelle": valeur if _fini(valeur) else str(valeur),
         "precedente": precedente, "facteur": FACTEUR_REJET, "motif": motif}
    if not motif.startswith("above " + str(FACTEUR_REJET)):
        return r, False  # not a candidate for a new regime: leaves the streak as it is
    serie = series.get(suite, []) + [valeur]
    if not _serie_serree(serie):
        serie = [valeur]
    if len(serie) < SERIE_REFUS:
        series[suite] = serie
        return r, False
    mediane = statistics.median(serie)
    durees[suite] = mediane
    series.pop(suite, None)
    r.update({"motif": f"new reference accepted after {SERIE_REFUS} refusals",
              "durees": serie, "mediane": mediane})
    return r, True


def _ecrire_durees(durees, series, series0, ecrit, refus):
    """Persist durations, streaks and refusals (caller holds the lock)."""
    if ecrit:
        tmp = f"{_durees_path()}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(durees, f, indent=1, sort_keys=True)
        os.replace(tmp, _durees_path())
    if json.dumps(series, sort_keys=True) != series0:
        with open(os.path.join(base_dir(), SERIE_FILE), "w", encoding="utf-8") as f:
            json.dump(series, f, indent=1, sort_keys=True)
    if refus:
        with open(os.path.join(base_dir(), REFUS_FILE), "a", encoding="utf-8") as f:
            for r in refus:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


def maj_durees(nouvelles, job=None, plafond=None):
    """Record new durations, refusing aberrant ones (see motif_refus). Return the refusals.

    A refusal "above the factor" opens or extends the file's streak; SERIE_REFUS of them within
    TOLERANCE_SERIE of each other make their median the new reference (journaled, returned with
    a "mediane" key). Any other outcome for the file (accepted, or a streak-breaking value)
    restarts the count; zero, negative, non-finite and above-timeout refusals never enter it.
    """
    if not nouvelles:
        return []
    refus = []
    with verrou_file():
        durees = charger_durees()
        series = _charger_series()
        series0 = json.dumps(series, sort_keys=True)
        ecrit = False
        for suite, valeur in nouvelles.items():
            r, ecrit_suite = _traiter_duree(suite, valeur, durees, series, job, plafond)
            ecrit = ecrit or ecrit_suite
            if r is not None:
                refus.append(r)
        _ecrire_durees(durees, series, series0, ecrit, refus)
    return refus


def _ligne_refus(r):
    if "mediane" in r:
        return (f"DURATION REFERENCE ACCEPTED: {r['suite']} durations {r['durees']} median "
                f"{r['mediane']}s (previous {r['precedente']}s; job {r['job']})")
    precedente = "none" if r["precedente"] is None else f"{r['precedente']}s"
    return (f"DURATION REFUSED: {r['suite']} {r['nouvelle']}s ({r['motif']}; previous "
            f"{precedente}; factor {r['facteur']}; job {r['job']})")


def durees_junit(chemin):
    """Sum junit testcase times per test file ({} if the file is absent or unreadable).

    The file comes from the `file` attribute when present, else from `classname`: dotted
    components up to the first test module name (test_* or *_test, pytest naming).
    """
    try:
        racine = ET.parse(chemin).getroot()  # noqa: S314  local junit report pytest just wrote; kit script is stdlib-only (no defusedxml)
    except (OSError, ET.ParseError):
        return {}
    durees = {}
    for cas in racine.iter("testcase"):
        fichier = cas.get("file")
        if not fichier:
            parties = (cas.get("classname") or "").split(".")
            i = next((n for n, p in enumerate(parties) if p.startswith("test_") or p.endswith("_test")), None)
            if i is None:
                continue
            fichier = "/".join(parties[:i + 1]) + ".py"
        if cas.get("time") is None:
            continue  # story 28.36: no duration is not a 0 s duration
        try:
            t = float(cas.get("time"))
        except ValueError:
            continue
        cle = _cle_suite(fichier)
        durees[cle] = round(durees.get(cle, 0.0) + t, 3)
    return durees


def estimer(suite, durees):
    return durees.get(_cle_suite(suite), DUREE_INCONNUE)


def decouper(suites, durees, plafond=None):
    """Order suites shortest first, pack them in chunks of at most `plafond` estimated s.

    Return [(suites, estimated seconds)]; a suite longer than the cap gets its own chunk.
    """
    plafond = TRONCON_MAX if plafond is None else plafond
    troncons = []
    for s in sorted(suites, key=lambda s: estimer(s, durees)):
        d = estimer(s, durees)
        if troncons and troncons[-1][1] + d <= plafond:
            troncons[-1][0].append(s)
            troncons[-1][1] += d
        else:
            troncons.append([[s], d])
    return [(t, d) for t, d in troncons]


def _hors_plafond(estime, plafond):
    """A single suite longer than the cap forms its own chunk: say it still exceeds."""
    return f" (exceeds the {plafond:.0f}s cap on its own)" if estime > plafond else ""


def nodeid_en_cours(sortie):
    """With `-v`, the last nodeid printed without an outcome is the test in progress."""
    dernier = None
    for line in sortie.splitlines():
        m = _NODEID_RX.match(line.strip())
        if m:
            dernier = None if _ISSUE_RX.search(m.group(2)) else m.group(1)
    return dernier


def _timeout_dispo():
    """pytest-timeout importable by the interpreter of _commande (else --timeout would make
    every job fail on an unrecognized argument): the per-test delay is then left out."""
    import importlib.util
    return importlib.util.find_spec("pytest_timeout") is not None


def _args_delai():
    """pytest arguments of the per-test delay ([] when pytest-timeout is absent).

    Kill detection (tue_par_delai_test, nodeid_tue) reads the THREAD method's separator and
    os._exit (AC28.36.1). pytest-timeout picks that method only where SIGALRM is missing
    (Windows); elsewhere its default `signal` fails the test in place, so no kill is ever seen
    (CI Linux run 46969399627: no PER-TEST TIMEOUT line). Off Windows the method is pinned;
    on Windows the command line is unchanged, byte for byte.
    """
    if not _timeout_dispo():
        return []
    methode = [] if os.name == "nt" else ["--timeout-method=thread"]  # MUTANT: guard removed
    return [f"--timeout={DELAI_TEST}", *methode]


# Exact exclusion of killed tests (voice voix-2836 P2-1). pytest's --deselect is a nodeid
# PREFIX match: `test_a` would also drop `test_ab`, and a name cut at a space
# (`test_param[a` for `test_param[a b]`) drops every sibling, which then never get a
# verdict. A tiny plugin written to the job folder removes only the items whose nodeid is
# EXACTLY one of the names passed in ENV_EXCLUSION (JSON list), and reports them deselected.
PLUGIN_EXCLUSION = "file_nonreg_deselect_exact"
ENV_EXCLUSION = "FILE_NONREG_DESELECT_EXACT"
_PLUGIN_SOURCE = f'''"""Written by scripts/file_nonreg.py: exact-nodeid exclusion (story 28.36)."""
import json
import os


def pytest_collection_modifyitems(config, items):
    exclus = set(json.loads(os.environ.get("{ENV_EXCLUSION}") or "[]"))
    retires = [it for it in items if it.nodeid in exclus]
    if retires:
        config.hook.pytest_deselected(items=retires)
        items[:] = [it for it in items if it.nodeid not in exclus]
'''
# the kill line: pytest-timeout's separator lands on the -v line of the killed test, whose
# nodeid may hold spaces and brackets; the FIRST such line is taken (output a test printed
# after the separator never replaces it)
_LIGNE_TUEE_RX = re.compile(r"^(\S+::.*?)\s*\+{3,} Timeout \+{3,}\s*$")


def nodeid_tue(sortie):
    """Full nodeid of the test killed by pytest-timeout, or None when no kill line names one."""
    for line in sortie.splitlines():
        m = _LIGNE_TUEE_RX.match(line.strip())
        if m:
            return m.group(1)
    return None


def _env_exclusion(env, dossier, exclus):
    """env for a launch that must skip `exclus` exactly: the plugin folder goes first on
    PYTHONPATH. Without names, env is returned unchanged."""
    if not exclus:
        return env
    dossier_plugin = os.path.join(dossier, "plugin")
    os.makedirs(dossier_plugin, exist_ok=True)
    with open(os.path.join(dossier_plugin, f"{PLUGIN_EXCLUSION}.py"), "w", encoding="utf-8") as f:
        f.write(_PLUGIN_SOURCE)
    chemin = os.pathsep.join(x for x in (dossier_plugin, env.get("PYTHONPATH")) if x)
    return dict(env, PYTHONPATH=chemin, **{ENV_EXCLUSION: json.dumps(list(exclus))})


def _commande(job, dossier, suites=None, n=1, deselect=()):
    """`deselect` only switches the exact-exclusion plugin on; the names travel in
    ENV_EXCLUSION (see _env_exclusion)."""
    suites = job["suites"] if suites is None else suites
    delai = _args_delai()
    exclus = ["-p", PLUGIN_EXCLUSION] if deselect else []
    # story 28.38 (AC28.38.3): a lot job never runs the tests of the hub's real state; only a
    # control job on main (worktree on branch main, see _sur_main) keeps them
    reel = [] if job.get("sur_main") else ["-m", SANS_ETAT_REEL]
    return [sys.executable, "-m", "pytest", *suites, "-v", "-rfE", "--no-cov", *reel, *delai,
            *exclus, "-p", PLUGIN_SIGNATURES,
            "--durations=15", "--junitxml", os.path.join(dossier, f"junit-{n}.xml"),
            "-p", "no:cacheprovider", "--basetemp", os.path.join(_dossier_travail(dossier), "bt")]


# Failure signatures (review fix-2838 P1-3, user arbitration 2026-11-30): « un rouge du lot
# n'est classé « préexistant sur main » que si la signature d'échec est la même sur main
# (type d'exception et ligne d'assertion), sinon le job finit echec ». A plugin written to the
# job folder records, for each failed phase, the exception type and the file:line of the
# deepest traceback entry inside the run's directory (the failing assertion of the project,
# relative, so the lot's worktree and main's tree compare equal), one JSON line per phase.
PLUGIN_SIGNATURES = "file_nonreg_signatures"
ENV_SIGNATURES = "FILE_NONREG_SIGNATURES"
_PLUGIN_SIGNATURES_SOURCE = '''"""Written by scripts/file_nonreg.py: failure signatures (story 28.38 review)."""
import json
import os


def _lieu(excinfo, racine):
    entrees = list(excinfo.traceback)
    for e in reversed(entrees):
        try:
            rel = os.path.relpath(str(e.path), racine)
        except ValueError:  # another drive
            continue
        if not rel.startswith(".."):
            return rel.replace(os.sep, "/") + ":" + str(e.lineno + 1)
    if entrees:
        return os.path.basename(str(entrees[-1].path)) + ":" + str(entrees[-1].lineno + 1)
    return "?"


def pytest_exception_interact(node, call, report):
    chemin = os.environ.get("FILE_NONREG_SIGNATURES")
    if not chemin or not hasattr(report, "when") or call.excinfo is None:
        return
    config = node.config
    sig = {"nodeid": config.cwd_relative_nodeid(report.nodeid), "quand": report.when,
           "type": call.excinfo.typename,
           "lieu": _lieu(call.excinfo, str(config.invocation_params.dir))}
    with open(chemin, "a", encoding="utf-8") as f:
        f.write(json.dumps(sig, ensure_ascii=False) + "\\n")
'''


def _env_signatures(env, dossier, chemin):
    """env for a launch whose failure signatures go to `chemin` (plugin first on PYTHONPATH)."""
    dossier_plugin = os.path.join(dossier, "plugin")
    os.makedirs(dossier_plugin, exist_ok=True)
    with open(os.path.join(dossier_plugin, f"{PLUGIN_SIGNATURES}.py"), "w",
              encoding="utf-8") as f:
        f.write(_PLUGIN_SIGNATURES_SOURCE)
    chemin_py = os.pathsep.join(x for x in (dossier_plugin, env.get("PYTHONPATH")) if x)
    return dict(env, PYTHONPATH=chemin_py, **{ENV_SIGNATURES: chemin})


def lire_signatures(chemin):
    """{nodeid: "<phase>: <type> at <file:line>" (phases joined by " ; ")}. A missing or bad
    file gives {}: a red without a signature is never classed a red of main."""
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            lignes = f.read().splitlines()
    except OSError:
        return {}
    sigs = {}
    for ligne in lignes:
        try:
            d = json.loads(ligne)
            sigs.setdefault(str(d["nodeid"]), []).append(
                f"{d['quand']}: {d['type']} at {d['lieu']}")
        except (ValueError, KeyError, TypeError):
            continue
    return {n: " ; ".join(v) for n, v in sigs.items()}


def _tuer_arbre(proc):
    """Kill proc AND its descendants (kill() alone leaves grandchildren alive on Windows)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, check=False)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=30)


def _lancer(job, cmd, env, sortie_path, entete, timeout_troncon):
    """One pytest launch appended to sortie.txt: return (exit code, -1 on the chunk timeout,
    and this launch's output). OSError propagates (launch error)."""
    debut = os.path.getsize(sortie_path)
    with open(sortie_path, "a", encoding="utf-8", errors="replace") as out:
        out.write(entete)
        out.flush()
        kw = {} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(cmd, cwd=job["worktree"], stdout=out, env=env,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
        try:
            c = proc.wait(timeout=timeout_troncon)
        except subprocess.TimeoutExpired:
            _tuer_arbre(proc)
            c = -1
    with open(sortie_path, encoding="utf-8", errors="replace") as f:
        f.seek(debut)
        return c, f.read()


def _ecrire_sortie(sortie_path, ligne):
    with open(sortie_path, "a", encoding="utf-8") as out:
        out.write(f"\n{ligne}\n")


def tue_par_delai_test(code, sortie):
    """pytest-timeout's thread method ends the output with its separator then os._exit(1):
    a nonzero exit AND the separator as the last line. A failing test whose captured output
    merely contains the separator (shown earlier, before the summary) is not a kill."""
    lignes = [line for line in sortie.splitlines() if line.strip()]
    return code != 0 and bool(lignes) and bool(_TIMEOUT_TEST_RX.search(lignes[-1]))


def executer_troncon(job, dossier, suites, n, entete, timeout_troncon, env, sortie_path):
    """Run one chunk; a test killed by the per-test delay is named and the chunk relaunched
    without it (story 28.36). Return (exit code, last output, blocked nodeids, lines)."""
    junit = os.path.join(dossier, f"junit-{n}.xml")
    signatures = os.path.join(dossier, f"signatures-{n}.jsonl")
    bloques, lignes = [], []
    while True:
        for vieux in (junit, signatures):  # never read as this run's: left by an earlier one
            with contextlib.suppress(OSError):
                os.remove(vieux)
        c, sortie = _lancer(job, _commande(job, dossier, suites, n, bloques),
                            _env_exclusion(_env_signatures(env, dossier, signatures), dossier,
                                           bloques), sortie_path, entete, timeout_troncon)
        if c == -1 or not tue_par_delai_test(c, sortie):
            return c, sortie, bloques, lignes
        bloque = nodeid_tue(sortie) or "unknown"  # never a cut name: unknown is not relaunched
        ligne = f"PER-TEST TIMEOUT after {DELAI_TEST}s: {bloque}"
        _ecrire_sortie(sortie_path, ligne)
        lignes.append(ligne)
        if bloque == "unknown" or bloque in bloques or len(bloques) >= RELANCES_MAX:
            bloques.append(bloque)
            return (c or 1), sortie, bloques, lignes
        bloques.append(bloque)
        entete = f"=== chunk {n} relaunched without {bloque}\n"
        battre_job(job, f"tranche {n} relance {len(bloques)}")  # MUTANT: relaunch beat removed


# --- launch-time controls and job trace (story 28.37) ---

MOTIF_FUSIONNE = "lot fusionné"
GIT_TIMEOUT = 30  # seconds per git probe; a probe that cannot answer never cancels a job
OUTILS = ("ruff", "mypy")
TRACE = ("dossier", "debut", "fin", "sha", "sha_raison", "controle_fusion", "versions",
         "versions_raisons", "interpreteur", "sur_main", "rouges_main", "exit_code_pytest")
# captured at import: the git probes never go through the pytest launch seam (tests replace
# subprocess.Popen to fake pytest, and a fake pytest must never answer a git probe)
_POPEN_GIT = subprocess.Popen


class JobAnnule(Exception):  # a cancellation, not an error
    """Raised by executer_job instead of a pytest launch: the job is cancelled with this motif."""


def dossier_job(job):
    """Own output folder of a job (AC28.37.3): `dossier` when the job carries one (`ajouter
    --racine` sets <racine>/<lot>/<id>), else <base>/<lot>/<id>; never the lot's shared folder.
    A job queued before story 28.37 keeps the `dossier` it was given."""
    return job.get("dossier") or os.path.join(base_dir(), job["lot"], job.get("id") or "sans-id")


def _git(worktree, *args):
    """(returncode, stdout, stderr) of `git -C worktree args`; returncode None when git could
    not answer (not installed, timeout). --no-optional-locks: `status` never takes the
    worktree's index.lock, so a writer committing meanwhile is never refused."""
    try:
        p = _POPEN_GIT(["git", "--no-optional-locks", "-C", worktree, *args], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                       encoding="utf-8", errors="replace")
    except OSError as e:
        return None, "", f"{type(e).__name__}: {e}"
    try:
        out, err = p.communicate(timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return None, "", f"timeout after {GIT_TIMEOUT}s"
    return p.returncode, out.strip(), err.strip()


def controle_fusion(worktree):
    """AC28.37.1, when the executor takes a job: return (fields to record, merged?).

    `git merge-base --is-ancestor <HEAD> main` (main of the worktree's own repository):
    rc 1 runs, rc 0 cancels, any other answer (git error) runs and is logged in
    `controle_fusion`. Never cancel on doubt: an ancestor HEAD that is DETACHED (a deliberate
    check of main at a past commit, review P2-1), that IS main's tip (a run on main) or whose
    worktree holds uncommitted work (a lot that has not committed yet: its working tree, not
    HEAD, is what the job tests) runs. Only a named branch other than main is cancelled."""
    rc, sha, err = _git(worktree, "rev-parse", "--verify", "HEAD")
    if rc != 0 or not sha:
        return {"sha": None, "sha_raison": f"git rev-parse HEAD: rc={rc} {err}"[:300],
                "controle_fusion": "HEAD unreadable: run"}, False
    champs = {"sha": sha}
    rc, _out, err = _git(worktree, "merge-base", "--is-ancestor", sha, "main")
    if rc == 1:
        champs["controle_fusion"] = "HEAD not an ancestor of main: run"
        return champs, False
    if rc != 0:
        champs["controle_fusion"] = f"git merge-base rc={rc} {err}"[:300] + ": run"
        return champs, False
    rc, branche, err = _git(worktree, "symbolic-ref", "-q", "--short", "HEAD")
    if rc != 0 or not branche:
        champs["controle_fusion"] = f"detached HEAD (no branch, symbolic-ref rc={rc}): run"
        return champs, False
    rc, sha_main, err = _git(worktree, "rev-parse", "--verify", "main")
    if rc != 0 or sha_main == sha:
        champs["controle_fusion"] = "HEAD is main's tip (or main unreadable): run"
        return champs, False
    rc, statut, err = _git(worktree, "status", "--porcelain")
    if rc != 0 or statut:
        champs["controle_fusion"] = "HEAD ancestor of main but uncommitted work (or status unreadable): run"
        return champs, False
    champs["controle_fusion"] = f"HEAD {sha[:12]} ancestor of main {sha_main[:12]}, worktree clean"
    return champs, True


def versions_outils():
    """AC28.37.3: Python, ruff and mypy versions of the interpreter `_commande` launches. It is
    sys.executable, THIS interpreter, so the versions are read in-process from its installed
    distributions instead of one subprocess per tool (`py -m ruff --version` took 8.4 s and
    `py -m mypy --version` 4.9 s on the loaded hub machine, 2026-11-30). Return (versions,
    reasons): a tool that cannot be read is None with its reason."""
    import importlib.metadata
    versions, raisons = {"python": platform.python_version()}, {}
    for nom in OUTILS:
        try:
            versions[nom] = importlib.metadata.version(nom)
        except Exception as e:  # PackageNotFoundError or a broken dist-info
            versions[nom] = None
            raisons[nom] = f"{type(e).__name__}: {e}"[:200]
    return versions, raisons


def _motif_worktree(worktree):
    """AC28.37.2 at launch: the cancellation motif when the worktree is gone, else None."""
    if os.path.isdir(worktree or ""):
        return None
    return f"worktree absent au lancement : {worktree}"


def _annuler_si_worktree_absent(job, erreur):
    """A launch error raised because the worktree vanished meanwhile cancels the job."""
    motif = _motif_worktree(job.get("worktree"))
    if motif:
        raise JobAnnule(motif) from erreur


def _trace(job):
    return {k: job[k] for k in TRACE if k in job}


def executer_job(job):
    """Launch-time controls, then the chunks. Raise JobAnnule, never launching pytest, when
    the worktree is gone (AC28.37.2) or the lot is merged (AC28.37.1); otherwise record the
    trace on `job` (AC28.37.3, persisted by the executor) and return the exit code."""
    motif = _motif_worktree(job.get("worktree"))
    if motif:
        raise JobAnnule(motif)
    champs, fusionne = controle_fusion(job["worktree"])
    job.update(champs)
    if fusionne:
        raise JobAnnule(MOTIF_FUSIONNE)
    job["sur_main"] = _sur_main(job["worktree"])  # story 28.38: control job on main or lot job
    versions, raisons = versions_outils()
    job.update(dossier=dossier_job(job), debut=time.time(), versions=versions,
               interpreteur=sys.executable)
    if raisons:
        job["versions_raisons"] = raisons
    try:
        return _executer_troncons(job, job["dossier"])
    finally:
        job["fin"] = time.time()


def _executer_troncons(job, dossier):
    """Output goes to a FILE (no pipes a grandchild could hold); timeout kills the tree."""
    os.makedirs(dossier, exist_ok=True)
    # pytest never creates the parent of --basetemp: the scratch folder is made here
    os.makedirs(_dossier_travail(dossier), exist_ok=True)  # MUTANT: scratch folder not created
    durees = charger_durees()
    troncons = decouper(job["suites"], durees)
    sortie_path = os.path.join(dossier, "sortie.txt")
    open(sortie_path, "w", encoding="utf-8").close()
    env = dict(os.environ, PYTHONUNBUFFERED="1")  # the in-progress nodeid reaches the file
    code, resumes, echecs, codes = 0, [], [], []
    signatures, inexplique = {}, False
    for n, (suites, estime) in enumerate(troncons, 1):
        # own timeout per chunk (a slow chunk never eats the next one's): twice the estimate
        # known from the table, floor TIMEOUT_JOB (unknown, zero or negative estimate)
        connu = sum(durees.get(_cle_suite(s), 0.0) for s in suites)
        timeout_troncon = max(TIMEOUT_JOB, 2 * connu)
        entete = (f"=== chunk {n}/{len(troncons)} (~{estime:.0f}s estimated): "
                  f"{' '.join(suites)}{_hors_plafond(estime, TRONCON_MAX)}\n")
        battre_job(job, f"tranche {n}/{len(troncons)}")  # MUTANT: chunk beat removed
        try:
            c, sortie, bloques, lignes = executer_troncon(job, dossier, suites, n, entete,
                                                          timeout_troncon, env, sortie_path)
        except OSError as e:
            _annuler_si_worktree_absent(job, e)  # AC28.37.2: a vanished worktree is no echec
            code = -2
            resumes.append(f"LAUNCH ERROR: {e}")
            break
        resumes.extend(lignes)
        echecs.extend(b for b in bloques if b != "unknown")
        if c == -1:
            code = -1
            ligne = (f"TIMEOUT after {timeout_troncon:.0f}s (process tree killed); "
                     f"test in progress: {nodeid_en_cours(sortie) or 'unknown'}")
            _ecrire_sortie(sortie_path, ligne)
            resumes.append(ligne)
            break
        # a file selected by nodeid, or relaunched without a blocked test, ran partly: its
        # time says nothing about the whole file
        partiels = {_cle_suite(s) for s in [*suites, *bloques] if "::" in s}
        nouvelles = {k: v for k, v in durees_junit(os.path.join(dossier, f"junit-{n}.xml")).items()
                     if k not in partiels}
        for r in (maj_durees(nouvelles, job=job.get("id"), plafond=timeout_troncon)
                  if nouvelles else []):
            _ecrire_sortie(sortie_path, _ligne_refus(r))
            resumes.append(_ligne_refus(r))
        resume, ids = _resume(sortie)
        resumes.append(resume)
        echecs.extend(ids)
        signatures.update(lire_signatures(os.path.join(dossier, f"signatures-{n}.jsonl")))
        if bloques and c == 0:
            c = 1  # a test was killed by the per-test delay: the chunk is red
        # review fix-2838 P1-2: a red no nodeid explains (a per-test kill naming no test, a
        # red chunk without any failure line) is the lot's, never absorbed by reds of main
        if "unknown" in bloques or (c != 0 and not ids and not bloques):  # MUTANT: unknown absorbed
            inexplique = True
        if c != 0 and code == 0:
            code = c
        codes.append(c)
    return _ecrire_resultat(job, dossier, code, codes, resumes, echecs, sortie_path,
                            signatures, inexplique)


# --- reds of main: replay on main's tree, known-reds registry, etat_reel (story 28.38) ---
# The registry is RUNTIME state of the queue (next to durees.json): the queue writes it each
# time a replay confirms a red on main and reads it before replaying. An entry
# {nodeid: {"commit": <main sha>, "vu": <ts>, "job": <id>, "signature": <failure signature>}}
# is trusted only while main is still at that commit AND for a lot red of the SAME failure
# signature (review fix-2838 P2-2): once main moves, or the signature differs, or the entry
# has none (written before the fix), the red is replayed again. A doubtful replay (per-test
# timeout, real-queue guard fired, no signature) writes no entry. Versioning it would make
# every lot commit it and concurrent lots conflict on it.

REGISTRE_ROUGES = "rouges_connus_main.json"
SANS_ETAT_REEL = "not etat_reel"
CONNU = "rouge connu de main"
PREEXISTANT = "préexistant sur main"
AUTRE_SIGNATURE = "rouge aussi sur main, autre signature"
REJEUX_MAIN_MAX = 20  # red nodeids replayed on main per job; beyond, they stay the lot's
DELAI_REJEU_MAIN = 600  # seconds per single-nodeid replay (its process tree is then killed)
SHA_MIN = 7  # a registry commit shorter than this matches nothing


def _sur_main(worktree):
    """A control job on main: the worktree has branch main checked out (the hub checkout),
    or a DETACHED HEAD on a commit of main (a check of main at a past commit, review fix-2838
    P2-3): its reds are never replayed on main's tip and etat_reel is kept."""
    rc, branche, _err = _git(worktree, "symbolic-ref", "--short", "-q", "HEAD")
    if rc == 0:
        return branche == "main"
    if rc != 1:  # git could not answer: a lot job (its reds are replayed, never trusted)
        return False
    rc, _out, _err = _git(worktree, "merge-base", "--is-ancestor", "HEAD", "main")
    return rc == 0  # MUTANT: detached on main treated as a lot job


def _registre_path():
    return os.path.join(base_dir(), REGISTRE_ROUGES)


def charger_registre():
    """{nodeid: entry}; a missing or unreadable registry is empty: it never blocks a job."""
    try:
        with open(_registre_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items()
            if isinstance(v, dict) and len(str(v.get("commit") or "")) >= SHA_MIN}


def inscrire_registre(confirmes, commit, job_id):
    """Record {nodeid: signature on main} confirmed red on main at `commit` (queue lock)."""
    if not confirmes:
        return
    with verrou_file():
        registre = charger_registre()
        for n, sig in confirmes.items():
            registre[n] = {"commit": commit, "vu": time.time(), "job": job_id,
                           "signature": sig}  # MUTANT: signature not stored
        tmp = f"{_registre_path()}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(registre, f, indent=1, ensure_ascii=False)
        os.replace(tmp, _registre_path())


def _commande_rejeu(nodeid, dossier, k):
    delai = _args_delai()
    return [sys.executable, "-m", "pytest", nodeid, "-q", "-rfE", "--no-cov", *delai,
            "-p", PLUGIN_SIGNATURES, "-p", "no:cacheprovider", "--basetemp",
            os.path.join(_dossier_travail(dossier), f"bt-main-{k}")]


def _doute_rejeu(code, sortie):
    """Why a red replay on main confirms nothing, or "" (review fix-2838 P1-1, P2-1)."""
    if tue_par_delai_test(code, sortie):  # MUTANT: per-test timeout on main counted as a red
        return "per-test timeout on main"
    if BaseParDefautSousPytest.__name__ in sortie:  # MUTANT: guard fired counted as a red
        return "the real-queue guard fired (the queue's own environment, not main)"
    return ""


def _retirer_arbre(job, arbre):
    """Remove main's temporary tree, files and registration, whatever is left of it."""
    rc, _out, _err = _git(job["worktree"], "worktree", "remove", "--force", arbre)
    if rc != 0 or os.path.exists(arbre):  # never leave a tree nor a registered worktree
        shutil.rmtree(arbre, ignore_errors=True)
        _git(job["worktree"], "worktree", "prune")


def rejouer_sur_main(job, dossier, nodeids, main_sha):
    """AC28.38.1: replay each nodeid ALONE on a detached worktree of main created in the job's
    scratch folder and removed after use; return {nodeid: failure signature on main} for those
    red there too (pytest exit 1). Never a confirmation on doubt: a tree that cannot be
    created, a timeout of the replay or of the test (pytest-timeout, P2-1), the real-queue
    guard firing (P1-1), a nodeid absent from main (exit 4/5) or a red without signature
    leave the red to the lot. A tree left by a crashed attempt is removed first (P3-1).
    Outputs in <job folder>/rejeu-main.txt."""
    if not nodeids:
        return {}
    arbre = os.path.join(_dossier_travail(dossier), "main")
    os.makedirs(_dossier_travail(dossier), exist_ok=True)  # parent of the bt-main-<k> basetemps
    sortie_path = os.path.join(dossier, "rejeu-main.txt")
    open(sortie_path, "a", encoding="utf-8").close()
    rc, _out, err = _git(job["worktree"], "worktree", "add", "--detach", arbre, main_sha)
    if rc != 0:  # a tree or a registration left by a crashed replay: removed, then retried
        _retirer_arbre(job, arbre)  # MUTANT: leftover tree not removed before the retry
        rc, _out, err = _git(job["worktree"], "worktree", "add", "--detach", arbre, main_sha)
    if rc != 0:
        _ecrire_sortie(sortie_path, f"MAIN REPLAY SKIPPED: git worktree add rc={rc} {err[:300]}")
        _retirer_arbre(job, arbre)
        return {}
    confirmes = {}
    try:
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        for k, n in enumerate(nodeids, 1):
            chemin_sig = os.path.join(dossier, f"signatures-main-{k}.jsonl")
            with contextlib.suppress(OSError):
                os.remove(chemin_sig)
            entete = f"=== replay alone on main {main_sha[:10]}: {n}\n"
            try:
                c, s = _lancer(dict(job, worktree=arbre), _commande_rejeu(n, dossier, k),
                               _env_signatures(env, dossier, chemin_sig), sortie_path, entete,
                               DELAI_REJEU_MAIN)
            except OSError as e:
                _ecrire_sortie(sortie_path, f"MAIN REPLAY ERROR {n}: {e}")
                continue
            if c != 1:
                continue
            sig = lire_signatures(chemin_sig).get(n)
            doute = _doute_rejeu(c, s) or ("" if sig else "no failure signature recorded")
            if doute:
                _ecrire_sortie(sortie_path, f"MAIN REPLAY DOUBT {n}: {doute}: red kept for the lot")
                continue
            confirmes[n] = sig
    finally:
        _retirer_arbre(job, arbre)
    return confirmes


def classer_rouges(job, dossier, echecs, signatures=None):
    """Split the job's red nodeids into (reds of the lot, reds of main as (nodeid, class,
    commit, signature), reds also red on main for another reason as (nodeid, lot signature,
    main signature)). A red of the lot is a red of main only with the SAME failure signature
    on main (exception type and assertion file:line, user arbitration 2026-11-30): a red
    without signature, a control job on main, a red without `::` (collection error of a
    file) or an unreadable main leaves every red to the lot."""
    signatures = signatures or {}
    rouges = list(dict.fromkeys(e for e in echecs if e and e != "unknown"))
    if not rouges or job.get("sur_main"):
        return rouges, [], []
    rc, main_sha, _err = _git(job["worktree"], "rev-parse", "--verify", "main")
    if rc != 0 or not main_sha:
        return rouges, [], []
    registre = charger_registre()
    connus = [(n, CONNU, str(registre[n]["commit"]), signatures[n]) for n in rouges
              if n in registre and main_sha.startswith(str(registre[n]["commit"]))
              and signatures.get(n)
              and registre[n].get("signature") == signatures[n]]  # MUTANT: signature match removed
    vus = {c[0] for c in connus}
    # a name read from pytest's output never becomes an option of the replay (leading "-");
    # a red without a lot signature can never match main's: not replayed
    a_rejouer = [n for n in rouges if n not in vus and "::" in n and not n.startswith("-")
                 and signatures.get(n)][:REJEUX_MAIN_MAX]
    confirmes = rejouer_sur_main(job, dossier, a_rejouer, main_sha)
    inscrire_registre(confirmes, main_sha, job.get("id"))
    meme = [n for n in a_rejouer
            if n in confirmes and confirmes[n] == signatures[n]]  # MUTANT: signature compare removed
    autres = [(n, signatures[n], confirmes[n]) for n in a_rejouer
              if n in confirmes and n not in meme]
    du_main = connus + [(n, PREEXISTANT, main_sha, signatures[n]) for n in meme]
    noms = {m[0] for m in du_main}
    return [n for n in rouges if n not in noms], du_main, autres


def _ecrire_resultat(job, dossier, code, codes, resumes, echecs, sortie_path, signatures=None,
                     inexplique=False):
    """resultat.txt: reds of the lot as FAILED lines, reds of main by class (AC28.38.1/2).
    A job whose only failures are reds of main (same failure signature) is not red for the
    lot: exit code 0, pytest's own code kept in `exit_code_pytest`, and a line naming the
    state OK_AVEC_ROUGE_TOLERE before `exit_code=` (the job is not green, lot l9). Never when a
    red is not explained by a nodeid (`inexplique`, review fix-2838 P1-2) or a chunk ended with
    another code than 0/1."""
    du_lot, du_main, autres = classer_rouges(job, dossier, echecs, signatures)
    tolere = False
    if du_main:
        job["rouges_main"] = [{"nodeid": n, "classe": c, "commit": s, "signature": g}
                              for n, c, s, g in du_main]
        if inexplique:
            _ecrire_sortie(sortie_path, "a red no nodeid explains (unnamed per-test timeout or "
                                        "red chunk without failure line): red for the lot")
        elif code == 1 and not du_lot and all(c in (0, 1) for c in codes):
            job["exit_code_pytest"], code = code, 0
            tolere = True
            _ecrire_sortie(sortie_path, "every red is a red of main: not red for the lot")
    with open(os.path.join(dossier, "resultat.txt"), "w", encoding="utf-8") as f:
        for r in resumes:
            f.write(r + "\n")
        for e in du_lot:
            f.write(f"FAILED {e}\n")
        for n, sig_lot, sig_main in autres:
            f.write(f"{AUTRE_SIGNATURE} : {n} (lot : {sig_lot} ; main : {sig_main})\n")
        for n, classe, sha, _sig in du_main:
            f.write(f"{classe} : {n} (main {sha[:10]})\n")
        if tolere:
            f.write(f"{OK_AVEC_ROUGE_TOLERE} : {len(du_main)} rouge(s) de main toleres (pytest "
                    f"code {job['exit_code_pytest']}), le job n'est PAS vert\n")
        f.write(f"exit_code={code}\n")
    return code


def _ecrire_crash(job, erreur):
    """Best effort: resultat.txt in the job folder, else in its default <base>/<lot>/<id>."""
    defaut = os.path.join(base_dir(), job["lot"], job.get("id") or "sans-id")
    for dossier in dict.fromkeys((job.get("dossier"), defaut)):
        if not dossier:
            continue
        try:
            os.makedirs(dossier, exist_ok=True)
            with open(os.path.join(dossier, "resultat.txt"), "w", encoding="utf-8") as f:
                f.write(f"CRASH in executer_job: {erreur}\nexit_code=-3\n")
            return
        except OSError:
            continue


def _reprendre_orphelins():
    """Jobs left en-cours by a dead executor are re-queued, under the queue lock. The pid
    test is what protects a live executor of another slot: its job is never taken back."""
    with verrou_file():
        jobs = charger()
        n = 0
        for j in jobs:
            if j["statut"] == "en-cours" and not executeur_present(
                    int(j.get("pid") or 0), _creation_valide(j.get("creation"))):
                j["statut"] = "en-attente"
                j["interrompu"] = j.get("interrompu", 0) + 1
                n += 1
        if n:
            sauver(jobs)
    return n


def _maj(job_id, **champs):
    with verrou_file():
        jobs = charger()
        for j in jobs:
            if j.get("id") == job_id:
                j.update(champs)
        sauver(jobs)


def garder_eveil():
    """Story 28.27: start the keep-awake helper (scripts/garder_eveil.py) if none is live.
    Best effort: it never stops nor delays the executor beyond one detached spawn; the
    helper sees this executor's heartbeat and releases once it is gone (idle delay)."""
    with contextlib.suppress(Exception):
        mod = sys.modules.get("garder_eveil")
        if mod is None:
            import importlib.util
            chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "garder_eveil.py")
            spec = importlib.util.spec_from_file_location("garder_eveil", chemin)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sys.modules["garder_eveil"] = mod
        mod.assurer()


def _executer_pris(job):
    """Run a job the executor took and write its final status: 1 when it ran, 0 when it was
    cancelled at launch (story 28.37: `annule` with a motif, never `echec`, never re-run)."""
    try:
        code, erreur = executer_job(job), None
    except JobAnnule as a:
        _maj(job["id"], statut=ANNULE, motif_annulation=str(a), annule_le=time.time(),
             **_trace(job))
        return 0
    except Exception as e:  # never leave the job en-cours, re-run and re-crash
        code, erreur = -3, f"{type(e).__name__}: {e}"
        _ecrire_crash(job, erreur)
    champs = {"erreur": erreur} if erreur else {}
    _maj(job["id"], statut=_statut_final(code, job), exit_code=code, **_trace(job), **champs)
    return 1


def executer(emplacement=1):
    """Run pending jobs one at a time in a slot. Return None if another executor holds the
    lock of that slot. Slot 1 calls the lock and heartbeat helpers without a slot argument,
    exactly as before slots existed."""
    kw = {} if _emplacement_valide(emplacement) == 1 else {"emplacement": emplacement}
    if not prendre_verrou(**kw):
        return None
    faits = 0
    try:
        ecrire_battement(phase="debut", **kw)
        eveil = False
        while True:
            # at every turn, not only at start: a job that a killed executor of ANOTHER slot
            # left en-cours comes back while this one keeps running (one executor: no-op)
            _reprendre_orphelins()
            with verrou_file():
                if not any(j["statut"] == "en-attente" for j in charger()):
                    return faits
            if not eveil:  # once, and only with a job to run (an empty queue holds nothing)
                garder_eveil()
                eveil = True
            ecrire_battement(phase="attente-creneau", **kw)
            raison = attendre_creneau()  # outside the queue lock: it may wait 10 min
            with verrou_file():
                jobs = charger()
                job = next((j for j in jobs if j["statut"] == "en-attente"), None)
                if job is None:
                    return faits
                job.setdefault("id", uuid.uuid4().hex)
                if raison:
                    job["refus"] = raison
                    sauver(jobs)
                    return faits
                job.pop("refus", None)
                job["statut"], job["pid"] = "en-cours", os.getpid()
                job["creation"] = _creation_processus(os.getpid())  # None off Windows
                if kw:
                    job["emplacement"] = emplacement
                else:  # a job requeued from slot K >= 2 never keeps K: battre_job reads it
                    job.pop("emplacement", None)
                job["memoire"] = memoire()
                sauver(jobs)
            ecrire_battement(job=job, phase="job", **kw)
            faits += _executer_pris(job)
    finally:
        effacer_battement(**kw)
        rendre_verrou(**kw)


# --- local budget per lot (story 19.33 AC7) ---

BUDGET_PREMIER_PLAN = 170  # seconds a foreground sub-agent holds
RACINE_LOTS = "C:/tmp"  # lot folders: C:/tmp/<lot>/


def budget(suites, durees=None, plafond=None):
    """Estimate a selection against the foreground cap; propose chunks that fit it."""
    durees = charger_durees() if durees is None else durees
    plafond = BUDGET_PREMIER_PLAN if plafond is None else plafond
    total = sum(estimer(s, durees) for s in suites)
    return {"total": total, "plafond": plafond, "ok": total <= plafond,
            "troncons": decouper(suites, durees, plafond)}


def rapport_budget(lot, suites, racine=None, plafond=None):
    """Return (exit code, text); the text is also written to <racine>/<lot>/budget.txt."""
    if not _lot_valide(lot):
        raise ValueError(f"invalid --lot {lot!r}: expected [A-Za-z0-9._-]+")
    b = budget(suites, plafond=plafond)
    if b["ok"]:
        lignes = [f"{lot}: estimated {b['total']:.0f}s <= {b['plafond']}s: fits in foreground"]
    else:
        lignes = [f"{lot}: estimated {b['total']:.0f}s > {b['plafond']}s: refused in foreground;"
                  f" split in {len(b['troncons'])} selections:"]
        lignes += [f"  ~{d:.0f}s: {' '.join(t)}{_hors_plafond(d, b['plafond'])}"
                   for t, d in b["troncons"]]
    texte = "\n".join(lignes) + "\n"
    dossier = os.path.join(racine or RACINE_LOTS, lot)
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, "budget.txt"), "w", encoding="utf-8") as f:
        f.write(texte)
    return (0 if b["ok"] else 3), texte


def etat(lot=None):
    """The jobs (one lot's, or all), each with its effective state (statut_effectif): copies,
    the queue file keeps what it was written (jobs finished `ok` before OK_AVEC_ROUGE_TOLERE
    existed are shown as tolerated, never rewritten)."""
    return [dict(j, statut=statut_effectif(j)) for j in charger()
            if lot is None or j["lot"] == lot]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ajouter")
    a.add_argument("--lot", required=True)
    a.add_argument("--worktree", required=True)
    a.add_argument("--suites", nargs="+", required=True)
    a.add_argument("--racine", help="write result and output to the job's own folder "
                                    "<racine>/<lot>/<id>/")
    x = sub.add_parser("executer")
    x.add_argument("--emplacement", type=int, default=1, choices=range(1, EMPLACEMENTS + 1),
                   help="executor slot (default 1); one executor per slot")
    b = sub.add_parser("budget", help=f"estimate a selection vs the {BUDGET_PREMIER_PLAN}s cap")
    b.add_argument("--lot", required=True)
    b.add_argument("--suites", nargs="+", required=True)
    b.add_argument("--racine", default=RACINE_LOTS)
    b.add_argument("--plafond", type=float, default=BUDGET_PREMIER_PLAN)
    e = sub.add_parser("etat")
    e.add_argument("--lot")
    an = sub.add_parser("annuler", help="cancel the pending jobs of a lot (never a running one)")
    an.add_argument("--lot", required=True)
    an.add_argument("--id", nargs="+", dest="ids", metavar="PREFIX", help="only these job ids")
    an.add_argument("--motif", required=True)
    pr = sub.add_parser("prioriser", help="reorder the pending jobs (executor stays FIFO)")
    mode = pr.add_mutually_exclusive_group(required=True)
    mode.add_argument("--devant", nargs="+", metavar="ID", help="these jobs first, in this order")
    mode.add_argument("--derriere-lot", nargs="+", dest="derriere_lot", metavar="LOT",
                      help="the pending jobs of these lots last")
    args = p.parse_args(argv)
    try:
        return _main(args)
    except (FileCorrompue, BaseParDefautSousPytest, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


def _cmd_ajouter(args):
    job = ajouter(args.lot, args.worktree, args.suites, racine=args.racine)
    if job["doublon"]:
        print(f"REFUSED: identical pending job {job.get('id')} (lot {job.get('lot')}, same "
              "worktree, same suites) is already queued", file=sys.stderr)
        return CODE_DOUBLON
    print(f"queued: {args.lot} job {job['id']}")
    for s in job["surensembles"]:
        print(f"NOTE: pending job {s['id']} (lot {s['lot']}) on the same worktree already "
              "runs these suites (superset)")
    return 0


def _cmd_annuler(args):
    annules = annuler(args.lot, args.motif, args.ids)
    print(f"cancelled: {len(annules)}")
    for j in annules:
        print(f"  {j.get('id')}\t{j['lot']}\t{len(j['suites'])} suite(s)")
    return 0


def _cmd_prioriser(args):
    ordre = prioriser(args.devant, args.derriere_lot)
    print(f"pending order ({len(ordre)}):")
    for n, j in enumerate(ordre, 1):
        print(f"  {n}. {j.get('id')}\t{j['lot']}\t{len(j['suites'])} suite(s)\t{j.get('worktree')}")
    return 0


def _cmd_budget(args):
    code, texte = rapport_budget(args.lot, args.suites, args.racine, args.plafond)
    print(texte, end="")
    return code


def _cmd_executer(args):
    emplacement = getattr(args, "emplacement", 1)
    n = executer() if emplacement == 1 else executer(emplacement)
    if n is None:
        print("another executor holds the lock: nothing run")
        return 0
    print(f"jobs run: {n}")
    for j in etat():
        if j["statut"] == "en-attente" and j.get("refus"):
            print(f"{j['lot']}: {j['refus']}")
            return 3
    return 0


def _cmd_etat(args):
    for j in etat(args.lot):
        print(f"{j['lot']}\t{j['statut']}\t{j.get('exit_code', '')}\t{' '.join(j['suites'])}")
    return 0


_COMMANDES = {"ajouter": _cmd_ajouter, "annuler": _cmd_annuler, "prioriser": _cmd_prioriser,
              "budget": _cmd_budget, "executer": _cmd_executer}


def _main(args):
    return _COMMANDES.get(args.cmd, _cmd_etat)(args)


if __name__ == "__main__":
    sys.exit(main())
