"""Workstation watch for a project: report only, neutral, Windows only.

ONE read-only PowerShell/CIM query (shared with ``sonde_poste.py``) gives the RAM level (OK,
ATTENTION, ALERTE), the process count and the heaviest process families by image name; command
lines are never read (they may carry private paths or names). The probe's disk and
temporary-root figures complete the report. Prints a summary (or ``--json``). Writes
``poste_dernier.json`` and ``poste_historique.jsonl`` ONLY when a folder is given (``--dossier``,
or ``dossier_rapport`` in ``.claude/sante_poste.json``); each file is rewritten through
``os.replace``. It never stops a process, never deletes a file (the one removal is its own
``.tmp`` after a failed rewrite) and never creates a scheduled task: no flag exists that would.
The history keeps its last valid lines (ASCII, one JSON object each) read from the tail of the
file; any other line is dropped. Outside Windows: one line, exit 0. ``SANTE_POSTE_OFF``
disables it (see ``sonde_poste.py``). Any error: exit 0 (fail-open).

    py scripts/releve_poste.py [--projet DIR] [--json] [--dossier DIR]
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import threading
from datetime import UTC, datetime

_ICI = os.path.dirname(os.path.abspath(__file__))
if _ICI not in sys.path:
    sys.path.insert(0, _ICI)
import sonde_poste as sp  # noqa: E402

DERNIER = "poste_dernier.json"
HISTORIQUE = "poste_historique.jsonl"
HISTORIQUE_MAX = 500
HISTORIQUE_LECTURE_MAX = 1 << 20


def niveau_ram(libre_go, cfg):
    if libre_go is None:
        return sp.NON_MESURE
    if libre_go < cfg["seuil_ram_alerte_go"]:
        return "ALERTE"
    if libre_go < cfg["seuil_ram_attention_go"]:
        return "ATTENTION"
    return "OK"


def _entier(v):
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def familles(procs, top):
    """Heaviest image names (lower case, ``.exe`` dropped, ASCII-escaped), by working set."""
    acc = {}
    for p in procs:
        nom = str(p.get("name") or "?").lower()
        nom = sp.asc(nom[:-4] if nom.endswith(".exe") else nom, 40)
        n, ws = acc.get(nom, (0, 0))
        acc[nom] = (n + 1, ws + _entier(p.get("ws")))
    rang = sorted(acc.items(), key=lambda kv: (-kv[1][1], kv[0]))[:top]
    return [{"nom": k, "n": v[0], "mo": round(v[1] / sp.MO)} for k, v in rang]


def rapport(cfg, projet, maintenant=None):
    maintenant = datetime.now(UTC) if maintenant is None else maintenant
    d = sp.sonder(cfg["delai_s"] * 0.8) if cfg["processus"] else None
    m = sp.mesurer(cfg, projet, donnees=d, sonder_ici=False)
    r = {"horodatage": maintenant.isoformat(timespec="seconds"), "mesure": bool(d),
         "processus": m["processus"], "familles": None, "ram": {"niveau": sp.NON_MESURE},
         "disque": {"libre_go": m["disque_libre_go"], "total_go": m["disque_total_go"]},
         "tmp": {"entrees": m["entrees_tmp"], "dossiers": m["dossiers_tmp"]},
         "attentions": sp.attentions(m, cfg)}
    if d:
        libre = d["free_kb"] * 1024 / sp.GO
        r["ram"] = {"libre_go": round(libre, 2), "total_go": round(d["total_kb"] * 1024 / sp.GO, 1),
                    "niveau": niveau_ram(libre, cfg)}
        r["familles"] = familles(d["procs"], cfg["familles_max"])
    return r


def resume(r):
    v = sp._valeur
    lignes = ["Releve poste (rapport seul, rien n'est arrete ni supprime)"]
    if r["mesure"]:
        m = r["ram"]
        lignes.append(f"RAM libre {m['libre_go']} Go / {m['total_go']} Go [{m['niveau']}], "
                      f"{r['processus']} processus")
        lignes.append("Familles : " + ", ".join(f"{f['nom']} {f['n']}p/{f['mo']}Mo"
                                                 for f in r["familles"]))
    else:
        lignes.append(f"RAM et processus : {sp.NON_MESURE} (PowerShell absent, bloque ou hors delai)")
    lignes.append(f"Disque libre {v(r['disque']['libre_go'])} Go / {v(r['disque']['total_go'])} Go, "
                  f"entrees tmp {v(r['tmp']['entrees'])}")
    if r["attentions"]:
        lignes.append("Attention : " + ", ".join(r["attentions"]))
    return sp.asc("\n".join(lignes), 4000)


def _remplacer(chemin, contenu):
    """Write ``chemin + '.tmp'`` then ``os.replace``: a reader never sees a partial file. On any
    failure the original file is left as it was and the ``.tmp`` this call opened is removed (the
    one file the module ever removes; a ``.tmp`` it could not open is not its own and stays); the
    exception goes on to ``main``, which prints "rapport incomplet (erreur <type>)" and exits 0."""
    tmp = chemin + ".tmp"
    f = open(tmp, "w", encoding="ascii")  # outside the try: a failed open has nothing to remove
    try:
        with f:
            f.write(contenu)
        os.replace(tmp, chemin)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def _refuser(constante):
    raise ValueError(f"{constante} is not JSON")


def _ligne_valide(brute):
    """``brute`` (bytes) as text when it decodes as ASCII and parses as one JSON object (NaN and
    Infinity refused), else None: the history is rewritten in ASCII, so a line that is not can
    never block the rewrite again. A JSON text whose first non-blank byte is "{" is an object
    when it parses, so any other line is dropped before the parser (no exception per line)."""
    if not brute.lstrip().startswith(b"{"):
        return None
    try:
        texte = brute.decode("ascii")
        json.loads(texte, parse_constant=_refuser)
        return texte
    except (ValueError, RecursionError):
        return None


def _lire_historique(chemin, garder, n=HISTORIQUE_LECTURE_MAX):
    """The last ``garder`` valid lines (see ``_ligne_valide``) of the last ``n`` bytes of the
    history, in file order. The window is read from one byte before it: a line it cuts is
    dropped, a line it starts exactly on is kept. Missing or unreadable history: no line."""
    try:
        with open(chemin, "rb") as f:
            debut = max(0, f.seek(0, os.SEEK_END) - n)
            f.seek(max(0, debut - 1))
            donnees = f.read(n + 1 if debut else n)
    except OSError:
        return []
    if debut:
        coupe = donnees.find(b"\n")
        donnees = donnees[coupe + 1:] if coupe >= 0 else b""
    lignes = []
    for brute in reversed(donnees.splitlines()):
        if len(lignes) >= garder:
            break
        texte = _ligne_valide(brute)
        if texte is not None:
            lignes.append(texte)
    return lignes[::-1]


def ecrire(r, dossier, max_lignes=HISTORIQUE_MAX):
    os.makedirs(dossier, exist_ok=True)
    _remplacer(os.path.join(dossier, DERNIER), json.dumps(r, indent=1, ensure_ascii=True))
    hist = os.path.join(dossier, HISTORIQUE)
    ligne = {"t": r["horodatage"], "mesure": r["mesure"], "niveau": r["ram"]["niveau"],
             "processus": r["processus"], "entrees_tmp": r["tmp"]["entrees"]}
    lignes = _lire_historique(hist, max_lignes - 1) + [json.dumps(ligne, ensure_ascii=True)]
    _remplacer(hist, "\n".join(lignes[-max_lignes:]) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Workstation watch, report only (Windows).")
    ap.add_argument("--projet", default=None, help="project folder (default: CLAUDE_PROJECT_DIR, cwd)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dossier", default=None, help="write the report files there (default: none)")
    a = ap.parse_args(argv)
    if sp.desactive():
        return 0
    if not sp.est_windows():
        sp.ecrire_ligne(f"releve_poste : {sp.SANS_EFFET} (plateforme {sp.asc(sys.platform, 20)}), "
                        "rien n'est mesure")
        return 0
    projet = sp.projet_courant(a.projet)
    cfg = sp.lire_config(projet)
    dossier = a.dossier or cfg["dossier_rapport"]
    res = {}

    def _travail():
        try:
            r = rapport(cfg, projet)
            res["sortie"] = json.dumps(r, indent=1, ensure_ascii=True) if a.json else resume(r)
            if dossier:
                ecrire(r, dossier)
        except Exception as exc:  # noqa: BLE001 -- fail-open: the report never raises into its caller
            res["sortie"] = (res.get("sortie", "") + f"\nReleve poste : rapport incomplet "
                             f"(erreur {type(exc).__name__})").lstrip("\n")

    t = threading.Thread(target=_travail, daemon=True)
    t.start()
    t.join(cfg["delai_s"] + 2)
    if "sortie" in res:
        sp.ecrire_ligne(res["sortie"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
