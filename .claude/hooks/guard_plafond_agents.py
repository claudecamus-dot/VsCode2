"""PreToolUse (Agent) - concurrency cap by free memory, PHASE 1 = WARN ONLY (story 15.25, 32.5).

The number of agents launched at the same time should follow the free RAM of the workstation
(AC15.25.1): a cap of 4 above 6 GB free, 2 from 3 to 6 GB, 1 below 3 GB, and a warning above 2
git worktrees outside the main one. In the FULL mode this guard READS the last machine report
(``machine_dernier.json``, field ``ram.libre_go``) and NEVER probes the machine itself: a live
PowerShell probe costs seconds under load (AC15.25.2). The report folder comes from the env
``SONDE_POSTE_DOSSIER`` or from ``dossier_rapport`` of the optional ``.claude/plafond_agents.json``
of the project; with neither, there is no report to read.

TWO MODES (story 32.5, AC32.5.3). ``complet`` is the mode above. ``worktrees-seuls`` reads NO
machine report and warns ONLY on the number of worktrees outside the main one. It is chosen by the
env ``PLAFOND_AGENTS_MODE=worktrees-seuls``, by ``"mode": "worktrees-seuls"`` in
``.claude/plafond_agents.json``, or automatically when no report folder is known (a target without
a machine report). An explicit ``dossier`` argument of ``decider`` selects ``complet``.

AN UNUSABLE PROJECT JSON IS ANNOUNCED (fix pass of lot 32.5). An ABSENT ``.claude/plafond_agents.json``
is normal and silent. One that exists but cannot be used (unreadable, not JSON, not an object, a
``mode`` or ``dossier_rapport`` that is not text) makes the guard fall back (env, then
``worktrees-seuls``) AND say so: a line on stderr and a line in ``additionalContext``, still exit 0.
Without it a corrupt file silently dropped the memory ceiling of a project that depends on it.

Contract (phase 1, AC15.25.3):
  - cap exceeded, or more than 2 worktrees -> a reminder in ``additionalContext``, exit 0.
    NEVER a ``permissionDecision``, never exit 2: a hard block is only considered after the
    false-positive rate has been measured on a week of journal, then by user arbitration;
  - FULL mode: report absent, older than ``AGE_MAX_S`` (30 min, inclusive: 1800 s speaks, 1801 s is
    silent), unreadable, not an object, not measured or out of range -> silence, exit 0
    (fail-open). AC15.25.2 wrote 60 s, which would have silenced the guard almost always; the user
    arbitrated 1800 s (30 min) on 2026-11-03. The figure is a starting value, non verifie / a
    etalonner: a 30-min-old free-memory reading can lag a burst of agents.

How agents in flight are counted (FULL mode): the live entries of the perimeter registry of
``guard_perimetres_actifs.py`` (``perimetres_actifs.json``). LIMITS: it holds only agents that
DECLARE a write perimeter (a read-only ``PERIMETRE ECRIT: aucun`` agent is not registered), so the
count is a lower bound; an entry lives until SubagentStop or its TTL, so it can also be stale. The
current call is excluded (same session and description) because the perimeter guard may already
have registered it. Registry unreadable -> count unknown -> a memory-only advisory below 6 GB.

Fail-open INTEGRAL, like the other Agent guards (perimetres, rapport-donnee, source primaire): an
empty, non-JSON, non-object or truncated payload, or any internal error, is let through. Stdin reading
is the common bounded reader (``_stdin_borne.py``): the only refusal is a payload that never arrives
(exit 2, « refus prudent »). Being a guard_* wired on PreToolUse, it is listed in
``FAIL_OPEN_DOCUMENTE`` of tests/test_gardes_entree_illisible.py (5 -> 6, user arbitration 2026-11-03). Worktrees are counted from the ``worktrees`` folder of the git directory (a listing, no process).

Every threshold below is a STARTING value, « non verifie / a etalonner »; none is a measurement.
Messages are ASCII.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import math
import os
import sys
import time

ICI = os.path.dirname(os.path.abspath(__file__))

# Starting values (story 15.25 AC15.25.1): non verifie / a etalonner, none is a measurement.
# Boundaries: > 6 GB -> 4 agents; 3 to 6 GB inclusive -> 2; < 3 GB -> 1.
SEUIL_HAUT_GO = 6.0
SEUIL_BAS_GO = 3.0
PLAFOND_HAUT = 4
PLAFOND_MOYEN = 2
PLAFOND_BAS = 1
SEUIL_WORKTREES_AVERT = 2  # warn above this many worktrees outside main (non verifie / a etalonner)
AGE_MAX_S = 1800  # s; read when at most this old, inclusive (AC15.25.2 said 60; user arbitration 2026-11-03; non verifie / a etalonner)

MARQUE = "seuils non verifies, a etalonner"
RAPPORT = "machine_dernier.json"
CONFIG = os.path.join(ICI, "..", "plafond_agents.json")  # optional, per project
ENV_MODE = "PLAFOND_AGENTS_MODE"
MODE_COMPLET = "complet"
MODE_WORKTREES = "worktrees-seuls"
LECTURE_MAX = 65536  # bytes read from the (untrusted) report
LIBRE_MAX_GO = 4096


def _nombre_ok(v, haut=None):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v) and v >= 0 and (haut is None or v <= haut))


def plafond(memoire_libre_go, nb_worktrees=None):
    """-> ``(cap, worktree_warning_or_None)``; ValueError on a nonsense memory value.

    Pure. The cap counts the hygiene sentinel (a sentinel below 3 GB replaces an executor)."""
    v = memoire_libre_go
    if not _nombre_ok(v):
        raise ValueError("memoire_libre_go must be a finite number >= 0")
    if memoire_libre_go > SEUIL_HAUT_GO:
        cap = PLAFOND_HAUT
    elif memoire_libre_go >= SEUIL_BAS_GO:
        cap = PLAFOND_MOYEN
    else:
        cap = PLAFOND_BAS
    return cap, avertissement_worktrees(nb_worktrees)


def avertissement_worktrees(nb_worktrees):
    """Warning text above ``SEUIL_WORKTREES_AVERT`` worktrees outside main, else None. Pure."""
    if nb_worktrees is not None and nb_worktrees > SEUIL_WORKTREES_AVERT:
        return (f"{nb_worktrees} worktrees hors main (avertissement au-dela de "
                f"{SEUIL_WORKTREES_AVERT} ; {MARQUE}) : nettoyer ceux dont la branche est fusionnee "
                "avant d'en creer d'autres.")
    return None


_PROBLEMES = {}  # message -> None (an ordered set), reset by every call of ``decider``


def _signaler(cause):
    """Record that the project JSON is unusable: one stderr line per distinct cause and call."""
    message = (f"plafond_agents.json inutilisable ({cause}) : repli sur la variable "
               f"{ENV_MODE} ou le mode {MODE_WORKTREES} ; corriger le fichier du projet.")
    if message not in _PROBLEMES:
        _PROBLEMES[message] = None
        with contextlib.suppress(Exception):  # a closed stderr never changes the decision
            sys.stderr.write(f"guard_plafond_agents: {message}\n")


def _config():
    """The optional JSON of the project, field by field; ``{}`` when absent or unusable (an
    unusable file is announced through ``_signaler``, an absent one is normal and silent)."""
    try:
        with open(CONFIG, "rb") as f:
            brut = f.read(LECTURE_MAX)
    except FileNotFoundError:
        return {}
    except Exception as e:  # noqa: BLE001
        _signaler(f"illisible : {type(e).__name__}")
        return {}
    try:
        d = json.loads(brut.decode("utf-8-sig"))
    except Exception as e:  # noqa: BLE001
        _signaler(f"JSON invalide : {type(e).__name__}")
        return {}
    if not isinstance(d, dict):
        _signaler("le JSON n'est pas un objet")
        return {}
    for champ in ("mode", "dossier_rapport"):
        if d.get(champ) is not None and not isinstance(d[champ], str):
            _signaler(f"le champ {champ} n'est pas du texte")
            d = {k: v for k, v in d.items() if k != champ}
    return d


def _dossier_etat():
    """Folder of the machine report: env, then the project JSON; None when neither names one."""
    d = os.environ.get("SONDE_POSTE_DOSSIER") or _config().get("dossier_rapport")
    return d if isinstance(d, str) and d.strip() else None


def resoudre_mode():
    """``worktrees-seuls`` when asked (env, then project JSON) or when no report folder is known."""
    voulu = os.environ.get(ENV_MODE) or _config().get("mode")
    if isinstance(voulu, str) and voulu.strip().lower() == MODE_WORKTREES:
        return MODE_WORKTREES
    return MODE_COMPLET if _dossier_etat() else MODE_WORKTREES


def lire_etat(dossier=None, maintenant=None):
    """Free GB from the last report when it is at most ``AGE_MAX_S`` old, else None."""
    try:
        chemin = os.path.join(dossier or _dossier_etat() or "", RAPPORT)
        maintenant = time.time() if maintenant is None else maintenant
        age = maintenant - os.path.getmtime(chemin)
        if age < 0 or age > AGE_MAX_S:
            return None
        with open(chemin, "rb") as f:
            brut = f.read(LECTURE_MAX)
        r = json.loads(brut.decode("utf-8-sig"))
        if not isinstance(r, dict) or r.get("mesure") is not True:
            return None
        libre = r["ram"]["libre_go"]
        return libre if _nombre_ok(libre, LIBRE_MAX_GO) else None
    except Exception:  # noqa: BLE001
        return None  # FAIL-OPEN-ETAT


def compter_worktrees(depot):
    """Worktrees outside the main one, from the ``worktrees`` folder of the git dir; None if unknown."""
    try:
        git = os.path.join(depot, ".git")
        if os.path.isdir(git):
            dossier = os.path.join(git, "worktrees")
        else:
            with open(git, encoding="utf-8") as f:
                ligne = f.readline().strip()
            if not ligne.startswith("gitdir:"):
                return None
            dossier = os.path.dirname(ligne[len("gitdir:"):].strip())
        if not os.path.isdir(dossier):
            return 0 if os.path.isdir(git) else None
        return sum(1 for e in os.scandir(dossier) if e.is_dir())
    except Exception:  # noqa: BLE001
        return None


def _registre_defaut():
    return os.environ.get("GUARD_PERIMETRES_REGISTRE") or os.path.join(
        ICI, "..", "orchestration", "perimetres_actifs.json")


def compter_autres_en_vol(registre, data, maintenant=None):
    """Live registry entries other than the current call; None when the registry is unreadable."""
    try:
        if not os.path.exists(registre):
            return 0
        with open(registre, "rb") as f:
            d = json.loads(f.read(LECTURE_MAX * 16).decode("utf-8"))
        agents = d.get("agents") if isinstance(d, dict) else None
        if not isinstance(agents, list):
            return None
        maintenant = maintenant or datetime.datetime.now(datetime.UTC)
        ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
        moi = (str(data.get("session_id", "")), str(ti.get("description", ""))[:120])
        n = 0
        for e in agents:
            if not isinstance(e, dict):
                continue
            try:
                if datetime.datetime.fromisoformat(e["expire_utc"]) <= maintenant:
                    continue
            except (KeyError, ValueError, TypeError):
                continue
            if (str(e.get("session_id", "")), str(e.get("description", ""))) == moi:
                continue
            n += 1
        return n
    except Exception:  # noqa: BLE001
        return None


def decider(data, dossier=None, registre=None, depot=None, maintenant=None, mode=None):
    """Reminder text, or None. Never raises; None on any doubt (fail-open). An unusable project
    JSON adds its own line to the text (a message, never a block)."""
    _PROBLEMES.clear()
    texte = _decider(data, dossier, registre, depot, maintenant, mode)
    return "\n".join(t for t in (texte, *_PROBLEMES) if t) or None


def _decider(data, dossier, registre, depot, maintenant, mode):
    try:
        depot = depot or os.environ.get("CLAUDE_PROJECT_DIR") or os.path.join(ICI, "..", "..")
        mode = mode or (MODE_COMPLET if dossier else resoudre_mode())
        if mode == MODE_WORKTREES:  # no machine report read, no registry: the worktree count only
            return avertissement_worktrees(compter_worktrees(depot))
        libre = lire_etat(dossier, maintenant=maintenant.timestamp() if maintenant else None)
        if libre is None:
            return None
        cap, avert_wt = plafond(libre, compter_worktrees(depot))
        autres = compter_autres_en_vol(registre or _registre_defaut(), data, maintenant)
        textes = []
        entete = (f"Plafond de concurrence (phase 1, avertissement seul ; {MARQUE}) : "
                  f"memoire libre {libre:.1f} Go -> plafond {cap} agent(s), sentinelle d'hygiene "
                  "comprise.")
        if autres is not None:
            nb_apres = autres + 1
            if nb_apres > cap:
                textes.append(f"{entete} Avec cet agent, {nb_apres} agents ecrivains declares seraient "
                              "en vol (compte par defaut : les agents en lecture seule ne sont pas "
                              "enregistres). Attendre une fin ou serialiser ; en dessous de 3 Go, la "
                              "sentinelle remplace un executant.")
        elif cap < PLAFOND_HAUT:
            textes.append(f"{entete} Compte des agents en vol indisponible : ne pas depasser ce "
                          "plafond a la main.")
        if avert_wt:
            textes.append(avert_wt)
        return "\n".join(textes) or None
    except Exception:  # noqa: BLE001
        return None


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


class _Fd0:
    """Raw fd 0 reader: a daemon thread blocked in BufferedReader.read crashes the
    interpreter at shutdown (0xC0000005, measured); os.read holds no Python lock."""

    def read(self):
        morceaux = []
        while True:
            b = __import__("os").read(0, 65536)
            if not b:
                return b"".join(morceaux)
            morceaux.append(b)


_FLUX_STDIN = _Fd0()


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


def main():
    try:
        brut = _stdin_ou_refus()
        data = json.loads(brut.decode("utf-8-sig", "replace") if isinstance(brut, bytes) else brut)
        if not isinstance(data, dict) or data.get("tool_name") != "Agent":
            return 0
        texte = decider(data)
        if texte:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": texte}}) + "\n")
    except Exception:  # noqa: BLE001 - fail-open: this phase never blocks
        pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001
        sys.exit(0)
