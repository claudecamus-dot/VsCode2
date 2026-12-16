"""Hook SessionStart — rappelle de lancer la veille agentic si elle date de plus de 3 jours.

Lit .claude/veille/veille.json (champ derniere_veille). Sortie sur stdout = contexte
injecté en début de session. Silencieux si la veille est fraîche.

Story 21.13: also compares ``claude --version`` with the versioned floor of
.claude/dispositif/plancher_claude_code.json (integer tuples, never strings). Below the floor
= a security finding (hook and permission guards fixed after it). Fail-open: missing floor
file, ``claude`` absent, unreadable output or timeout never block (exit 0); the last three
print "version non mesurée". The hook only READS the floor: raising it is an arbitrage
proposal traced in arbitrages.json, never a silent edit.

Cost (T1 review, user decision 2026-11-19 « cache quotidien »): ``claude --version`` costs
3 to 15 s, so the version is read first from the ``CLAUDE_CODE_EXECPATH`` path at zero cost
(``...anthropic.claude-code-2.1.327-win32-x64...``). Only when the path carries no version
is the binary run, and its result is cached in .claude/supervision/version_claude_code_cache.json
(override: ``REMIND_VEILLE_VERSION_CACHE``), keyed on (binary path, mtime) and valid one day
at most. The veille reminder is computed and flushed BEFORE the floor check, so it never
depends on the measure.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

for _flux in (sys.stdout, sys.stderr):
    if hasattr(_flux, "reconfigure"):
        _flux.reconfigure(encoding="utf-8")

CADENCE_JOURS = 3
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VEILLE_PATH = os.path.join(ROOT, ".claude", "veille", "veille.json")
PLANCHER_PATH = os.path.join(ROOT, ".claude", "dispositif", "plancher_claude_code.json")
DELAI_MESURE_S = 20.0  # cap: below the 25 s watchdog and the 30 s settings.json timeout
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_EXECPATH_RE = re.compile(r"claude-code-(\d+\.\d+\.\d+)")
CACHE_ENV = "REMIND_VEILLE_VERSION_CACHE"
CACHE_PATH = os.path.join(ROOT, ".claude", "supervision", "version_claude_code_cache.json")
CACHE_VALIDITE_S = 86400.0  # daily cache: the version only changes at an update


def _armer_chien_de_garde():
    """Bounded lifetime (< the 30 s hook timeout); no-op when the helper is absent."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from _stdin_borne import armer_chien_de_garde  # noqa: PLC0415 - fail-open, optional
        armer_chien_de_garde(25.0, 0)


def _version_tuple(texte):
    m = _VERSION_RE.search(str(texte))
    return tuple(int(g) for g in m.groups()) if m else None


def _lire_plancher():
    """(floor tuple, floor text, delay) or None when the floor file is absent or invalid."""
    try:
        with open(PLANCHER_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        texte = str(data["plancher"])
        plancher = _version_tuple(texte)
        delai = float(data.get("delai_mesure_s", DELAI_MESURE_S))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if plancher is None or not 0 < delai <= DELAI_MESURE_S:
        return None
    return plancher, texte, delai


def _version_depuis_execpath():
    """Version text read from the CLAUDE_CODE_EXECPATH path itself (zero cost) or None."""
    m = _EXECPATH_RE.search(os.environ.get("CLAUDE_CODE_EXECPATH") or "")
    return m.group(1) if m else None


def _chemin_cache():
    return os.environ.get(CACHE_ENV) or CACHE_PATH


def _cle_binaire(exe):
    """(absolute path, mtime_ns) of the binary, or None when it cannot be stat'ed."""
    try:
        return os.path.abspath(exe), os.stat(exe).st_mtime_ns
    except (OSError, TypeError, ValueError):
        return None


def _lire_cache(cle):
    """Cached ``--version`` output for this binary key, or None (absent, other key, > 1 day)."""
    try:
        with open(_chemin_cache(), encoding="utf-8") as fh:
            data = json.load(fh)
        age = dt.datetime.now().timestamp() - float(data["mesure_le"])
        if [data["exe"], int(data["mtime_ns"])] != [cle[0], cle[1]]:
            return None
        if not 0 <= age < CACHE_VALIDITE_S:
            return None
        sortie = str(data["sortie"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return sortie if _version_tuple(sortie) is not None else None


def _ecrire_cache(cle, sortie):
    """Atomic write of the measure; any error is swallowed (fail-open)."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        chemin = _chemin_cache()
        os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        tmp = f"{chemin}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"exe": cle[0], "mtime_ns": cle[1], "sortie": sortie,
                       "mesure_le": dt.datetime.now().timestamp()}, fh)
        os.replace(tmp, chemin)


def _version_mesuree(delai):
    """Version text: EXECPATH (free), then the daily cache, then ``--version`` (cached)."""
    lue = _version_depuis_execpath()
    if lue is not None:
        return lue
    exe = os.environ.get("CLAUDE_CODE_EXECPATH") or ""
    if not os.path.isfile(exe):
        exe = shutil.which("claude")
    cle = _cle_binaire(exe) if exe else None
    if cle is not None:
        en_cache = _lire_cache(cle)
        if en_cache is not None:
            return en_cache
    sortie = _mesurer_version(delai)
    if cle is not None and sortie is not None and _version_tuple(sortie) is not None:
        _ecrire_cache(cle, sortie)
    return sortie


def _mesurer_version(delai):
    """Output of ``<claude> --version`` or None (absent, error, timeout).

    The binary running this session (``CLAUDE_CODE_EXECPATH``, observed in the environment
    Claude Code gives its child processes) comes first: it is the one whose guards apply, and it can differ from the
    ``claude`` found on PATH (VS Code extension vs npm CLI, measured 2026-11-18:
    2.1.327 vs 2.1.316). ``claude`` on PATH is the fallback."""
    exe = os.environ.get("CLAUDE_CODE_EXECPATH") or ""
    if not os.path.isfile(exe):
        exe = shutil.which("claude")
    if not exe:
        return None
    try:
        # Shared helper (shipped next to the hooks): file outputs + process TREE killed
        # on expiry, so a .cmd launcher's grandchild cannot stretch the bound. No
        # subprocess.run(timeout=) fallback: under Windows it does not hold its bound when
        # a descendant keeps the pipes (test_hooks_pas_de_run_avec_timeout). Without the
        # helper the version stays "not measured" (fail-open), EXECPATH having been read first.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from _lancement_borne import lancer_borne  # noqa: PLC0415 - optional helper
        res = lancer_borne([exe, "--version"], delai=delai)
    except (ImportError, subprocess.SubprocessError, OSError):
        return None
    return res.stdout.decode("utf-8", "replace")


def verifier_plancher():
    """Print a security warning when Claude Code is below the floor; never raises."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        lu = _lire_plancher()
        if lu is None:
            return
        plancher, texte_plancher, delai = lu
        sortie = _version_mesuree(delai)
        version = _version_tuple(sortie) if sortie is not None else None
        if version is None:
            print(f"[plancher-claude-code] Version de Claude Code non mesurée "
                  f"(claude introuvable, sortie illisible ou délai de {delai:g} s "
                  f"dépassé) — plancher {texte_plancher} non contrôlé.")
            return
        if version < plancher:
            mesuree = ".".join(str(n) for n in version)
            print(f"[plancher-claude-code] Constat de sécurité : Claude Code {mesuree} "
                  f"est sous le plancher {texte_plancher} déclaré dans "
                  ".claude/dispositif/plancher_claude_code.json (gardes de hooks et de "
                  "permissions corrigées après lui). Mettre le poste à jour.")


def rappel_veille():
    """Veille reminder text, or None when the veille is fresh. Never measures anything."""
    derniere = None
    try:
        with open(VEILLE_PATH, encoding="utf-8") as fh:
            raw = json.load(fh).get("derniere_veille")
        if raw:
            derniere = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if derniere.tzinfo:
                derniere = derniere.astimezone().replace(tzinfo=None)
    except (OSError, ValueError, AttributeError):
        pass

    if derniere is None:
        return (
            "[veille-agentic] Aucune veille enregistree — lancer la skill "
            "veille-agentic (cadence 3 jours, sortie: .claude/veille/veille.json "
            "+ section 2 du wiki)."
        )
    age = (dt.datetime.now() - derniere).days
    if age >= CADENCE_JOURS:
        return (
            f"[veille-agentic] Veille agentic a lancer ou perimee — derniere veille "
            f"il y a {age} jour(s) (cadence {CADENCE_JOURS} j). Proposer de lancer "
            "la skill veille-agentic (sans interrompre une tache en cours)."
        )
    return None


def main():
    # Veille first and flushed: the watchdog ends the process with os._exit (no flush).
    with contextlib.suppress(Exception):  # noqa: BLE001
        message = rappel_veille()
        if message:
            print(message, flush=True)
    verifier_plancher()
    return 0


if __name__ == "__main__":
    _armer_chien_de_garde()
    sys.exit(main())
