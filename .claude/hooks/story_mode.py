"""UserPromptSubmit: STORY ON / STORY OFF switch for the parallel-batch mode (story 15.27, v2).

Only when the prompt REALLY typed by the user is exactly ``STORY ON`` or ``STORY OFF``
(case-sensitive, surrounding whitespace ignored, nothing else, one line) does this hook write its
state file. Proof by token: a UserPromptSubmit hook only ever receives text typed by the user, so
the phrases quoted in a file, a tool output or an agent report never reach it; a prompt that merely
CONTAINS a phrase, or spans several lines, switches nothing. Same typed-phrase idea as
provenance_gmah.py (story 14.10), without its token/HMAC machinery: this mode grants no authority
(the 3-voice review for guard/hook/canon/kit, no push and the 'decision requise' stories stay
binding), it only tells the session to call ``scripts/prochaines_stories.py``.

State: ``.claude/supervision/story_mode.json`` (``STORY_MODE_STATE`` overrides the path for tests).
OFF by default; a missing, unreadable or malformed file = OFF. The hook never launches an agent and
writes nothing but that file. When ON it prints one ASCII context line for the session.

Runs inside guard_dispatch_userpromptsubmit.py (fed through ``_FLUX_STDIN``) or standalone.
Fail-open: always returns 0, never blocks the prompt.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ICI = Path(__file__).resolve().parent
ETAT = ICI.parent / "supervision" / "story_mode.json"
# Story 22.12: "STOP" typed alone is STORY OFF (stops the boucle_hub --continu loop).
DECLENCHEURS = {"STORY ON": "allume", "STORY OFF": "eteint", "STOP": "eteint"}
CONTEXTE = ("STORY ON: run `py scripts/prochaines_stories.py`, propose the next parallel batch, "
            "launch only stories without 'decision requise', stories touching a guard/hook/canon/"
            "kit still need the 3-voice review, no push without the user.")

# --- bounded stdin read (anthropics/claude-code#87289), shared module ----------
try:
    sys.path.insert(0, str(ICI))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - helper absent: no stdin, hook stays silent
    _stdin_borne = None


def _stdin():
    try:
        return _stdin_borne(10.0) if _stdin_borne else _lsb(10.0)
    except Exception:  # noqa: BLE001
        return None


def chemin_etat() -> Path:
    brut = os.environ.get("STORY_MODE_STATE")
    return Path(brut) if brut else ETAT


def est_allume(chemin: Path | None = None) -> bool:
    """True only if the state file says so; anything else (absent, unreadable, odd) is OFF."""
    try:
        d = json.loads((chemin or chemin_etat()).read_text(encoding="utf-8"))
        return isinstance(d, dict) and d.get("etat") == "allume"
    except Exception:  # noqa: BLE001 - fail to OFF
        return False


def type_declencheur(prompt) -> str | None:
    """'allume' / 'eteint' if the prompt is exactly a trigger, else None."""
    if not isinstance(prompt, str):
        return None
    return DECLENCHEURS.get(prompt.strip())


def ecrire_etat(etat: str, chemin: Path | None = None) -> None:
    chemin = chemin or chemin_etat()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    ligne = {"etat": etat, "date": datetime.now(UTC).isoformat(timespec="seconds"),
             "par": "story_mode"}
    chemin.write_text(json.dumps(ligne, ensure_ascii=True) + "\n", encoding="utf-8", newline="\n")


def main():
    with contextlib.suppress(Exception):  # noqa: BLE001 - fail-open
        brut = _stdin()
        if isinstance(brut, bytes):
            brut = brut.decode("utf-8", "replace")
        if not brut:
            return 0
        data = json.loads(brut)
        if not isinstance(data, dict):
            return 0
        kind = type_declencheur(data.get("prompt"))
        if kind:
            try:
                ecrire_etat(kind)
            except Exception:  # noqa: BLE001 - say it, never leave the user believing the switch took
                print("STORY mode: state file not written, the mode is unchanged.")
                return 0
            if kind == "allume":
                print(CONTEXTE)
            elif data.get("prompt").strip() == "STOP":
                print("STORY OFF (STOP)")
    return 0


if __name__ == "__main__":
    try:
        main()
    finally:
        with contextlib.suppress(Exception):  # noqa: BLE001
            sys.stdout.flush()  # os._exit skips the flush: without it a piped context line is lost
        os._exit(0)
