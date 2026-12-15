"""Workstation health probe for a project: report only, neutral, Windows only.

Measures, read-only: process count and free RAM (ONE bounded PowerShell/CIM query), free space
of the project's drive (``shutil.disk_usage``) and the entries at the top of the temporary root
(``os.scandir``, links never followed). Prints ONE ASCII line. It never stops a process, never
deletes a file and never creates a scheduled task: no flag exists that would. The only process
it may end is its own PowerShell child, through ``subprocess.run``'s timeout. Outside Windows it
prints one line saying it has no effect there and exits 0. Any error: exit 0 (fail-open).

Configuration (optional): ``<project>/.claude/sante_poste.json``, read field by field: a missing
or invalid field falls back to its default, an unreadable or non-object file to all defaults.
``SANTE_POSTE_OFF=1`` disables this module and ``releve_poste.py``: exit 0, silent, nothing
measured.

    py scripts/sonde_poste.py [--projet DIR] [--json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import threading

VARIABLE_OFF = "SANTE_POSTE_OFF"
CONFIG_REL = (".claude", "sante_poste.json")
CONFIG_LECTURE_MAX = 65536
SANS_EFFET = "sans effet hors Windows"
NON_MESURE = "non mesure"
MO = 1024 ** 2
GO = 1024 ** 3
ENTREES_MAX = 100_000  # bound of the temporary-root scan

DEFAUTS = {
    "racine_tmp": None,             # None: the tmp folder at the root of the system drive
    "processus": True,              # False: no PowerShell call (processes and RAM unmeasured)
    "delai_s": 15.0,                # bound of the whole measure
    "seuil_ram_libre_mo": 2048,     # < : attention
    "seuil_disque_libre_go": 10.0,  # < : attention
    "seuil_entrees_tmp": 2000,      # > : attention
    "seuil_ram_alerte_go": 3.0,     # releve_poste: RAM level ALERTE below
    "seuil_ram_attention_go": 5.0,  # releve_poste: RAM level ATTENTION below
    "familles_max": 8,              # releve_poste: process families listed
    "dossier_rapport": None,        # releve_poste: report folder, written only when set
}

# Read-only CIM query: names, PIDs and working sets only. Command lines are never read (they
# may carry private paths or names). Nothing here stops, removes or schedules anything.
PS_SCRIPT = (
    "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$os=Get-CimInstance Win32_OperatingSystem;"
    "$p=@(Get-CimInstance Win32_Process|ForEach-Object{[pscustomobject]@{"
    "pid=[int]$_.ProcessId;ppid=[int]$_.ParentProcessId;name=[string]$_.Name;"
    "ws=[int64]$_.WorkingSetSize}});"
    "[pscustomobject]@{total_kb=[int64]$os.TotalVisibleMemorySize;"
    "free_kb=[int64]$os.FreePhysicalMemory;procs=$p}|ConvertTo-Json -Depth 3 -Compress"
)


def asc(texte, n=200):
    """Truncated, ASCII-escaped copy of untrusted text (process names, platform)."""
    return str(texte)[:n].encode("ascii", "backslashreplace").decode("ascii")


def _nombre(v, bas, haut, entier=False):
    """int/float (never bool), finite, ``bas <= v <= haut``; else ValueError."""
    if isinstance(v, bool) or not isinstance(v, int if entier else (int, float)):
        raise ValueError("not a number")
    if not math.isfinite(v) or not bas <= v <= haut:
        raise ValueError("out of range")
    return v


def _chemin(v):
    if not isinstance(v, str) or not v.strip() or "\x00" in v or len(v) > 1024:
        raise ValueError("not a path")
    return v


def _booleen(v):
    if not isinstance(v, bool):
        raise ValueError("not a bool")
    return v


VALIDEURS = {
    "racine_tmp": _chemin,
    "processus": _booleen,
    "delai_s": lambda v: float(_nombre(v, 1, 60)),
    "seuil_ram_libre_mo": lambda v: _nombre(v, 1, 10 ** 7, entier=True),
    "seuil_disque_libre_go": lambda v: _nombre(v, 0, 10 ** 6),
    "seuil_entrees_tmp": lambda v: _nombre(v, 1, 10 ** 7, entier=True),
    "seuil_ram_alerte_go": lambda v: _nombre(v, 0, 10 ** 4),
    "seuil_ram_attention_go": lambda v: _nombre(v, 0, 10 ** 4),
    "familles_max": lambda v: _nombre(v, 1, 50, entier=True),
    "dossier_rapport": _chemin,
}


def lire_config(projet):
    """Defaults overridden field by field by ``<projet>/.claude/sante_poste.json``. Never raises:
    absent, unreadable, truncated (> 64 KiB), not JSON, not an object -> all defaults; an invalid
    field -> its default only; unknown fields are ignored. Relative paths are taken from
    ``projet``."""
    cfg = dict(DEFAUTS)
    try:
        with open(os.path.join(projet, *CONFIG_REL), "rb") as f:
            d = json.loads(f.read(CONFIG_LECTURE_MAX).decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return cfg
    if not isinstance(d, dict):
        return cfg
    for cle, valider in VALIDEURS.items():
        if cle in d:
            try:
                cfg[cle] = valider(d[cle])
            except (ValueError, TypeError, OverflowError):
                pass
    for cle in ("racine_tmp", "dossier_rapport"):
        if cfg[cle]:
            cfg[cle] = os.path.join(projet, cfg[cle])
    return cfg


def desactive(env=None):
    """``SANTE_POSTE_OFF=1`` only: ``false``, ``0`` or empty never disable by surprise."""
    env = os.environ if env is None else env
    return env.get(VARIABLE_OFF, "").strip() == "1"


def est_windows():
    return sys.platform == "win32"


def projet_courant(argument=None):
    return argument or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def racine_tmp(cfg, env=None):
    """Configured temporary root, else the ``tmp`` folder at the root of the system drive."""
    if cfg.get("racine_tmp"):
        return cfg["racine_tmp"]
    env = os.environ if env is None else env
    return os.path.join((env.get("SystemDrive") or "C:") + os.sep, "tmp")


def analyser(texte):
    """Parse the probe output; None on any garbage (fail-soft). Null fields (process of another
    user read without admin rights) are kept as empty values."""
    try:
        d = json.loads(texte.lstrip("\ufeff"))  # a UTF-8 console may prefix a BOM
        procs = d["procs"]
        if procs is None:
            procs = []
        elif isinstance(procs, dict):
            procs = [procs]
        if not isinstance(procs, list):
            return None
        total, libre = int(d["total_kb"]), int(d["free_kb"])
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return None
    if isinstance(d["total_kb"], bool) or total <= 0 or not 0 <= libre <= total:
        return None
    return {"total_kb": total, "free_kb": libre, "procs": [p for p in procs if isinstance(p, dict)]}


def sonder(delai=15.0):
    """ONE read-only PowerShell/CIM call. None when PowerShell is missing or blocked, on timeout
    (``subprocess.run`` ends its own child), on a non-zero exit or on garbage output."""
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=delai, stdin=subprocess.DEVNULL, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    return analyser(getattr(r, "stdout", "") or "")


def disque(chemin, usage=None):
    """(free GB, total GB) of the drive holding ``chemin``; (None, None) when unreadable."""
    try:
        u = (usage or shutil.disk_usage)(chemin)
        return round(u.free / GO, 1), round(u.total / GO, 1)
    except (OSError, ValueError, TypeError, AttributeError):
        return None, None


def compter_tmp(racine, lister=None, borne=ENTREES_MAX):
    """(entries, folders) at the top of ``racine``, links never followed, stopped at ``borne``;
    (None, None) when absent or unreadable (no right, broken junction)."""
    n = dossiers = 0
    try:
        with (lister or os.scandir)(racine) as it:
            for e in it:
                n += 1
                try:
                    dossiers += e.is_dir(follow_symlinks=False)
                except OSError:
                    pass
                if n >= borne:
                    break
    except OSError:
        return None, None
    return n, dossiers


def mesurer(cfg, projet, donnees=None, sonder_ici=True):
    """The probe's figures; None for anything unmeasured. ``sonder_ici=False``: use ``donnees``,
    an already parsed probe output or None (releve_poste shares its single PowerShell call)."""
    m = dict.fromkeys(("processus", "ram_libre_mo", "ram_totale_mo", "disque_libre_go",
                       "disque_total_go", "entrees_tmp", "dossiers_tmp"))
    d = donnees
    if sonder_ici:
        d = sonder(cfg["delai_s"] * 0.8) if cfg["processus"] else None
    if d:
        m.update(processus=len(d["procs"]), ram_libre_mo=d["free_kb"] // 1024,
                 ram_totale_mo=d["total_kb"] // 1024)
    m["disque_libre_go"], m["disque_total_go"] = disque(projet)
    m["entrees_tmp"], m["dossiers_tmp"] = compter_tmp(racine_tmp(cfg))
    return m


def attentions(m, cfg):
    """Figures past their threshold, as ``name=value (seuil N)``; unmeasured ones are skipped."""
    out = []
    for cle, seuil, sous in (("ram_libre_mo", "seuil_ram_libre_mo", True),
                             ("disque_libre_go", "seuil_disque_libre_go", True),
                             ("entrees_tmp", "seuil_entrees_tmp", False)):
        v = m.get(cle)
        if not isinstance(v, (int, float)):
            continue
        depasse = v < cfg[seuil] if sous else v > cfg[seuil]
        if depasse:
            out.append(f"{cle}={v} (seuil {cfg[seuil]})")
    return out


def _valeur(v):
    return NON_MESURE if v is None else v


def formater(m, cfg):
    champs = (f"processus={_valeur(m['processus'])} ram_libre_mo={_valeur(m['ram_libre_mo'])} "
              f"disque_libre_go={_valeur(m['disque_libre_go'])} entrees_tmp={_valeur(m['entrees_tmp'])}")
    trop = attentions(m, cfg)
    tete = "Sante poste (rapport seul)"
    if trop:
        tete += " : attention " + ", ".join(trop) + " |"
    else:
        tete += " :"
    return asc(f"{tete} {champs}", 600)


def ecrire_ligne(texte):
    if sys.stdout is not None:  # None under pythonw
        print(asc(texte, 4000))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Workstation health probe, report only (Windows).")
    ap.add_argument("--projet", default=None, help="project folder (default: CLAUDE_PROJECT_DIR, cwd)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if desactive():
        return 0
    if not est_windows():
        ecrire_ligne(f"sonde_poste : {SANS_EFFET} (plateforme {asc(sys.platform, 20)}), rien n'est mesure")
        return 0
    projet = projet_courant(a.projet)
    cfg = lire_config(projet)
    res = {}

    def _travail():
        try:
            m = mesurer(cfg, projet)
            res["sortie"] = json.dumps(m, ensure_ascii=True) if a.json else formater(m, cfg)
        except Exception as exc:  # noqa: BLE001 -- fail-open: a probe never raises into its caller
            res["sortie"] = f"Sante poste : {NON_MESURE} (erreur {type(exc).__name__})"

    t = threading.Thread(target=_travail, daemon=True)
    t.start()
    t.join(cfg["delai_s"] + 2)
    if "sortie" in res:
        ecrire_ligne(res["sortie"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
