"""Validate an evaluation report sent back by a remote machine (story 18.2).

Stdlib only. A report is the ONLY thing that leaves a machine (decision 18.1,
2026-11-18: the user's Windows workstation, the score only, a file copied by
hand). The hub rejects anything that does not match the versioned schema below:
an undeclared field, a missing header field, a duplicate JSON key, or a clear
e-mail address anywhere (keys or values) gives a non-zero exit code.

Schema, version 1::

    {"version_schema": 1,
     "entete": {"version_detecteur": str, "mesure_le": ISO 8601 str, "machine": str},
     "depot": str,
     "globale": float in [2, 10] | "non mesuré" | "bloquant"}

Usage: ``py scripts/valider_rapport_evaluation.py rapport.json`` -> exit 0 when
valid, 1 when invalid, 2 on usage or read error. A detected address is never
echoed back.
"""
from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime

VERSION_SCHEMA = 1
CHAMPS = ("version_schema", "entete", "depot", "globale")
CHAMPS_ENTETE = ("version_detecteur", "mesure_le", "machine")
NOTES_TEXTE = ("non mesuré", "bloquant")
NOTE_MIN, NOTE_MAX = 2, 10
RX_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class CleEnDouble(ValueError):
    """A JSON object carries the same key twice (``json.load`` would keep the last one)."""


def _sans_doublon(paires):
    """``object_pairs_hook``: a duplicate key is refused, never silently dropped.

    Without it ``{"depot": "<address>", "depot": "ok"}`` would load as valid while
    the copied file still carries the address in clear.
    """
    objet = {}
    for k, v in paires:
        if k in objet:
            raise CleEnDouble(k)
        objet[k] = v
    return objet


def _chaines(x):
    """Every string (keys and values) found in ``x``, recursively."""
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from _chaines(k)
            yield from _chaines(v)
    elif isinstance(x, list):
        for v in x:
            yield from _chaines(v)


def _texte_non_vide(x):
    return isinstance(x, str) and x.strip() != ""


def _date_iso(x):
    if not _texte_non_vide(x):
        return False
    try:
        datetime.fromisoformat(x)
    except ValueError:
        return False
    return True


def _note_valide(g):
    if isinstance(g, str):
        return g in NOTES_TEXTE
    if isinstance(g, bool) or not isinstance(g, int | float):
        return False
    return math.isfinite(g) and NOTE_MIN <= g <= NOTE_MAX


def _masque(k):
    """Field name safe to print: a clear address is never echoed back."""
    return RX_EMAIL.sub("<adresse masquée>", k) if isinstance(k, str) else repr(type(k))


def _erreurs_champs(objet, attendus, ou):
    errs = [f"{ou}: champ non déclaré « {_masque(k)} »" for k in objet if k not in attendus]
    errs += [f"{ou}: champ manquant « {k} »" for k in attendus if k not in objet]
    return errs


def erreurs(rapport):
    """List of schema violations of ``rapport`` (empty list = valid)."""
    if not isinstance(rapport, dict):
        return ["le rapport n'est pas un objet JSON"]
    errs = []
    if any(RX_EMAIL.search(s) for s in _chaines(rapport)):
        errs.append("adresse e-mail en clair détectée (valeur non reproduite)")
    errs += _erreurs_champs(rapport, CHAMPS, "racine")
    v = rapport.get("version_schema")
    if "version_schema" in rapport and (type(v) is not int or v != VERSION_SCHEMA):
        errs.append(f"version_schema: attendu {VERSION_SCHEMA}")
    entete = rapport.get("entete")
    if "entete" in rapport:
        if not isinstance(entete, dict):
            errs.append("entete: objet attendu")
        else:
            errs += _erreurs_champs(entete, CHAMPS_ENTETE, "entete")
            for k in ("version_detecteur", "machine"):
                if k in entete and not _texte_non_vide(entete[k]):
                    errs.append(f"entete.{k}: texte non vide attendu")
            if "mesure_le" in entete and not _date_iso(entete["mesure_le"]):
                errs.append("entete.mesure_le: date ISO 8601 attendue")
    if "depot" in rapport and not _texte_non_vide(rapport["depot"]):
        errs.append("depot: texte non vide attendu")
    if "globale" in rapport and not _note_valide(rapport["globale"]):
        errs.append(f"globale: nombre entre {NOTE_MIN} et {NOTE_MAX} "
                    f"ou {' / '.join(NOTES_TEXTE)} attendu")
    return errs


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):  # replaced stream (tests, pipes)
            pass
    if len(argv) != 1:
        print("usage: valider_rapport_evaluation.py rapport.json", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8-sig") as fh:  # PowerShell 5.1 writes a BOM
            rapport = json.load(fh, object_pairs_hook=_sans_doublon)
    except CleEnDouble as exc:
        print(f"clé JSON en double « {_masque(exc.args[0])} »")
        return 1
    except (OSError, ValueError, RecursionError) as exc:
        print(f"rapport illisible: {type(exc).__name__}", file=sys.stderr)
        return 2
    errs = erreurs(rapport)
    for e in errs:
        print(e)
    if not errs:
        print("rapport valide")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
