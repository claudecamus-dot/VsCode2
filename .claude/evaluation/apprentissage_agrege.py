#!/usr/bin/env python3
"""Local, redacted learning aggregate (story 27.4).

A target turns its GMAH ``collecte.jsonl`` into ``apprentissage_agrege.json``:
only counters and medians per agent type leave the machine. Agent type names
and status labels are the only strings kept, each passed through the story 18.5
redaction (``expurger_texte``); every other field of an event (description,
prompt, paths, session ids...) is never read into the output. Fewer than
``MIN_EVENEMENTS`` agent events -> ``"donnees insuffisantes"``.

Usage: py apprentissage_agrege.py [PROJET] [--sortie FICHIER]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from typing import Any

ICI = os.path.dirname(os.path.abspath(__file__))
MIN_EVENEMENTS = 10
VERSION_SCHEMA = 1
CHAMPS_DUREE = ("duree_ms", "duration_ms")
_LIBELLE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _redaction():
    """Story 18.5 redaction: hub source or its kit copy, sitting next to this file."""
    for nom in ("collecteur_evaluation.py", "collecteur.py"):
        chemin = os.path.join(ICI, nom)
        if os.path.isfile(chemin):
            spec = importlib.util.spec_from_file_location("collecteur_27_4", chemin)
            mod = importlib.util.module_from_spec(spec)
            ancien = sys.dont_write_bytecode   # the kit copy ships as is: no __pycache__ in it
            sys.dont_write_bytecode = True
            try:
                spec.loader.exec_module(mod)
            finally:
                sys.dont_write_bytecode = ancien
            return mod.expurger_texte
    raise RuntimeError("story 18.5 redaction not found next to apprentissage_agrege.py")


def _jsonl(chemin):
    if not os.path.isfile(chemin):
        return []
    out = []
    with open(chemin, encoding="utf-8", errors="replace") as fh:
        for ligne in fh:
            try:
                e = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(e, dict):
                out.append(e)
    return out


def _libelle(valeur, expurger):
    """A short label, redacted; anything that is not a plain label becomes 'autre'."""
    texte = expurger(str(valeur))
    return texte if _LIBELLE.match(texte) else "autre"


def agreger(collecte: list[dict]) -> dict:
    expurger = _redaction()
    agents = [e for e in collecte if e.get("tool") in ("Agent", "Task")
              and e.get("event", "PostToolUse") == "PostToolUse"]
    out: dict[str, Any] = {"version_schema": VERSION_SCHEMA, "evenements": len(collecte),
           "evenements_agent": len(agents)}
    if len(agents) < MIN_EVENEMENTS:
        out["statut"] = "donnees insuffisantes"
        return out
    par_type: defaultdict[str, dict[str, Any]] = defaultdict(lambda: {"n": 0, "statuts": Counter(), "durees": []})
    for e in agents:
        d = par_type[_libelle(e.get("subagent_type") or "inconnu", expurger)]
        d["n"] += 1
        d["statuts"][_libelle(e.get("statut") or "inconnu", expurger)] += 1
        for champ in CHAMPS_DUREE:
            v = e.get(champ)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                d["durees"].append(v)
                break
    out["statut"] = "ok"
    out["par_type"] = {
        genre: {"appels": d["n"], "statuts": dict(sorted(d["statuts"].items())),
                "duree_mediane_ms": statistics.median(d["durees"]) if d["durees"] else None}
        for genre, d in sorted(par_type.items())}
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("projet", nargs="?", default=os.getcwd())
    p.add_argument("--sortie")
    a = p.parse_args(argv)
    grav = os.path.join(a.projet, ".claude", "orchestration", "gravite")
    collecte = _jsonl(os.path.join(grav, "collecte.1.jsonl")) + _jsonl(os.path.join(grav, "collecte.jsonl"))
    agregat = agreger(collecte)
    sortie = a.sortie or os.path.join(grav, "apprentissage_agrege.json")
    os.makedirs(os.path.dirname(os.path.abspath(sortie)), exist_ok=True)
    with open(sortie, "w", encoding="utf-8") as fh:
        json.dump(agregat, fh, ensure_ascii=False, indent=2)
    print(f"agregat ecrit ({agregat['statut']}, {agregat['evenements_agent']} evenement(s) agent)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
