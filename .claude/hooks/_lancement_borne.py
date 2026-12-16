"""Bounded subprocess launch shared by the hub's hooks and the canon scan.

Why: on Windows, ``subprocess.run(cmd, capture_output=True, timeout=N)`` does not
honour N when a descendant keeps the pipes open: once the timeout expires, ``run()``
kills the direct child only and then calls ``communicate()`` again WITHOUT a bound,
waiting for a grandchild that still holds the write end of the pipe (repro
2026-10-09: timeout 3 s -> 40.9 s; file outputs + ``taskkill /T`` -> 5 s).

``lancer_borne`` is a drop-in for that call:
- outputs go to anonymous temporary files, never to pipes; stdin is DEVNULL (or
  ``entree`` through a temporary file); every temporary file is closed (hence
  deleted) in all cases;
- on expiry the whole process TREE dies (``taskkill /F /T`` by absolute path on
  Windows, ``os.killpg`` of the new session elsewhere), then
  ``subprocess.TimeoutExpired`` is raised, so existing ``except`` clauses still apply;
- stdout/stderr are BYTES; ``lancer_texte`` decodes them like ``text=True`` did;
- for git, ``GIT_PAGER=cat`` and ``GIT_TERMINAL_PROMPT=0`` are added to the env.
- for a bare ``git``, the Git for Windows ``mingw64/bin/git.exe`` is spawned instead
  of the ``Git/cmd/git.exe`` launcher found on PATH (story 19.44, ``resoudre_git``).
It never raises anything but ``subprocess.SubprocessError`` / ``OSError``.

Stdlib only, no project import: exported as a helper library next to the hooks
(same model as ``_stdin_borne.py``); callers import it with a fallback to their
previous ``subprocess.run`` call when it is absent.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile

DELAI_TASKKILL_S = 10.0  # taskkill itself is bounded (its outputs go to DEVNULL)
DELAI_APRES_ARRET_S = 5.0  # wait for the killed child to be reaped
CREATE_BREAKAWAY_FROM_JOB = 0x01000000  # not exposed by every Python's subprocess module


def _env_pour(cmd, env):
    """Environment for ``cmd``: unchanged unless the program is git."""
    try:
        prog = os.path.basename(str(cmd[0] if isinstance(cmd, (list, tuple)) else cmd).split()[0])
    except (IndexError, TypeError):
        return env
    if prog.lower() not in ("git", "git.exe"):
        return env
    base = dict(os.environ if env is None else env)
    base["GIT_PAGER"] = "cat"
    base["GIT_TERMINAL_PROMPT"] = "0"
    return base


# Story 19.44 (retrospective 2026-11-05, cause C1): `Git/cmd/git.exe` is a LAUNCHER
# that spawns `Git/mingw64/bin/git.exe` (one more process per call, B/A = 1.73-1.77
# in the story 19.39 A/B). Same resolution as tests/conftest.py anteposer_git_direct.
def resoudre_git(chemin=None, nt=None):
    """Program to spawn for a bare ``git``: the sibling ``mingw64/bin/git.exe`` of the
    ``Git/cmd`` launcher found on ``chemin`` (default: this process PATH) when it
    exists, the git already found when it is direct, else ``"git"`` (Linux, CI, no git,
    no mingw64 folder). Never raises."""
    try:
        if not (os.name == "nt" if nt is None else nt):
            return "git"
        if chemin is None:
            chemin = os.environ.get("PATH", "")
        trouve = shutil.which("git", path=chemin)
        if not trouve:
            return "git"
        dossier = os.path.dirname(os.path.abspath(trouve))
        if os.path.normcase(dossier).endswith(os.path.normcase(os.path.join("mingw64", "bin"))):
            return os.path.abspath(trouve)
        direct = os.path.join(os.path.dirname(dossier), "mingw64", "bin", "git.exe")
        return direct if os.path.isfile(direct) else "git"
    except Exception:  # noqa: BLE001 - resolution failure: the plain PATH lookup
        return "git"


def env_git_direct(env=None):
    """Copy of ``env`` (default: this process environment) whose PATH starts with the
    folder of ``resoudre_git`` when it is a direct git, for a child script that spawns
    ``git`` itself; unchanged copy otherwise. Never raises."""
    base = dict(os.environ if env is None else env)
    prog = resoudre_git(base.get("PATH", ""))
    if os.path.isabs(prog):
        dossier = os.path.dirname(prog)
        morceaux = [m for m in base.get("PATH", "").split(os.pathsep) if m]
        if not morceaux or os.path.normcase(morceaux[0]) != os.path.normcase(dossier):
            base["PATH"] = os.pathsep.join([dossier, *morceaux])
    return base


def _programme_pour(cmd, env):
    """``cmd`` with a bare ``git``/``git.exe`` replaced by ``resoudre_git``; else unchanged."""
    if not isinstance(cmd, (list, tuple)) or not cmd or not isinstance(cmd[0], str):
        return cmd
    if cmd[0].lower() not in ("git", "git.exe"):
        return cmd
    chemin = (os.environ if env is None else env).get("PATH", "")
    return [resoudre_git(chemin), *cmd[1:]]


def _taskkill():
    racine = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
    return os.path.join(racine, "System32", "taskkill.exe")


def _tuer_arbre(proc):
    """Kill ``proc`` AND its descendants. Never raises."""
    if proc.poll() is not None:
        return  # already reaped: its PID may be recycled, never kill by PID now
    with contextlib.suppress(Exception):  # noqa: BLE001 - last resort below
        if os.name == "nt":
            subprocess.run([_taskkill(), "/F", "/T", "/PID", str(proc.pid)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=DELAI_TASKKILL_S,
                           check=False)
        else:
            os.killpg(proc.pid, getattr(signal, "SIGKILL", 9))
    with contextlib.suppress(Exception):  # noqa: BLE001 - never raises
        if proc.poll() is None:
            proc.kill()


def _lire(fichier):
    try:
        fichier.seek(0)
        return fichier.read()
    except Exception:  # noqa: BLE001 - an unreadable output is an empty output
        return b""


def lancer_borne(cmd, *, delai, cwd=None, env=None, entree=None):
    """Run ``cmd`` with a REAL bound of ``delai`` seconds (+ the kill time).

    Returns ``subprocess.CompletedProcess`` (stdout/stderr as bytes). Raises
    ``subprocess.TimeoutExpired`` on expiry (the tree is killed first) and
    ``OSError`` when the program cannot be launched."""
    # A missing bound would wait forever (closing review 2026-10-10): refused with an
    # error every migrated site already catches, so the guard falls back as before.
    if delai is None or delai <= 0:
        raise subprocess.SubprocessError("delai must be a positive number of seconds")
    try:
        # Every temporary file is closed (hence deleted) on exit, in all cases.
        with contextlib.ExitStack() as fichiers:
            sortie = fichiers.enter_context(tempfile.TemporaryFile())
            erreur = fichiers.enter_context(tempfile.TemporaryFile())
            if entree is None:
                stdin = subprocess.DEVNULL
            else:
                stdin = fichiers.enter_context(tempfile.TemporaryFile())
                stdin.write(entree if isinstance(entree, bytes) else str(entree).encode("utf-8"))
                stdin.flush()
                stdin.seek(0)
            options = {}
            if os.name != "nt":
                options["start_new_session"] = True
            proc = subprocess.Popen(_programme_pour(cmd, env), cwd=cwd,
                                    env=_env_pour(cmd, env), stdin=stdin,
                                    stdout=sortie, stderr=erreur, **options)
            try:
                code = proc.wait(timeout=delai)
            except subprocess.TimeoutExpired:
                _tuer_arbre(proc)
                with contextlib.suppress(Exception):  # noqa: BLE001
                    proc.wait(timeout=DELAI_APRES_ARRET_S)
                raise subprocess.TimeoutExpired(cmd, delai, output=_lire(sortie),
                                                stderr=_lire(erreur)) from None
            return subprocess.CompletedProcess(cmd, code, _lire(sortie), _lire(erreur))
    except (subprocess.SubprocessError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001 - contract: only subprocess / OS errors
        raise subprocess.SubprocessError(f"{type(exc).__name__}: {exc}") from exc


def lancer_detache(cmd, *, cwd=None, env=None):
    """Start ``cmd`` DETACHED and return the ``Popen`` at once (never waits). Raises ``OSError``/``ValueError``
    when it cannot be launched. The caller owns the bound: the child must bound itself (see
    ``lancer_borne``), a detached process has no waiter here.

    Windows flags: CREATE_NO_WINDOW (a hidden console shared by the children; never DETACHED_PROCESS, which
    makes every git/gh child open its own visible window, finding 2026-09-24) + CREATE_NEW_PROCESS_GROUP, and
    CREATE_BREAKAWAY_FROM_JOB first so the child outlives the session's job (same as
    ``sonde_sante_machine._lancer_detache``); a job that forbids breakaway makes Popen fail: retried without
    it. Elsewhere: ``start_new_session``. Standard streams go to DEVNULL."""
    options = {"cwd": cwd, "env": env, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
               "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name != "nt":
        return subprocess.Popen(_programme_pour(cmd, env), start_new_session=True, **options)
    base = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    essais = [base | CREATE_BREAKAWAY_FROM_JOB, base]
    for i, flags in enumerate(essais):
        try:
            return subprocess.Popen(_programme_pour(cmd, env), creationflags=flags, **options)
        except OSError:
            if i == len(essais) - 1:
                raise


def en_texte(octets, encoding="utf-8", errors="strict"):
    """Decode like ``text=True`` did (universal newlines included)."""
    if octets is None:
        return None
    return octets.decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")


def lancer_texte(cmd, *, delai, cwd=None, env=None, entree=None,  # noqa: PLR0913 - public API, 8 callers outside lot pass these keywords
                 encoding="utf-8", errors="strict"):
    """``lancer_borne`` with stdout/stderr decoded as ``text=True`` would.

    A decoding failure (``errors="strict"``) raises ``subprocess.SubprocessError``."""
    r = lancer_borne(cmd, delai=delai, cwd=cwd, env=env, entree=entree)
    try:
        return subprocess.CompletedProcess(r.args, r.returncode,
                                           en_texte(r.stdout, encoding, errors),
                                           en_texte(r.stderr, encoding, errors))
    except (UnicodeDecodeError, LookupError) as exc:
        raise subprocess.SubprocessError(f"{type(exc).__name__}: {exc}") from exc
