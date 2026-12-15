"""Portable evaluation collector: one repository, one machine, one report (story 18.3).

Standard library only, no remote execution: run it on the machine that holds the
repository, then copy the written report to the hub by hand (decision 18.1,
2026-11-18: the score only leaves the machine). Shipped by the kit next to the
detector as ``.claude/evaluation/collecteur.py``; hub source
``scripts/collecteur_evaluation.py``.

Usage::

    py collecteur.py --racine <depot> --sortie rapport.json [--machine NOM] [--depot NOM]

The report follows the schema of ``valider_rapport_evaluation.py`` (story 18.2)
and is checked against it BEFORE being written: header (detector version,
measurement date, machine), repository name (its folder name, never its path)
and the global score. Nothing else leaves: no criterion, no path, no address.

Hub data (runs, refusals, arbitrations, security lock) is NOT read here: the score
is the detector part only (the full score stays at the hub, story 18.4).

Incomplete history (no ``.git`` folder, a ``.git`` git cannot read, or a shallow
clone): every criterion founded on the git history is set to « non mesuré » —
never a guessed or zero score. Criteria that only ADD history signals (tags,
reverts, AI co-signatures, third-party trailers) to file signals keep « mesure »
on their FILE signals alone (the history signals are dropped, since a truncated
history may hold them by chance), and turn « non mesuré » when no file signal is left.

Prerequisites, checked first: Python 3.11 or newer, and ``git`` on the PATH.
Exit codes: 0 report written, 1 report refused by the schema, 2 prerequisite or
usage error (output folder missing, output is a folder), 3 the report could not
be written. Python 3.6 to 3.10 print the version message; older interpreters stop
on a SyntaxError (f-strings) before it.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone  # noqa: UP017

VERSION_MIN = (3, 11)
ICI = os.path.dirname(os.path.abspath(__file__))
# Source files whose content defines the score (hashed into ``version_detecteur``),
# plus this very file (its lists below change the score of an incomplete history);
# it is hashed by ``__file__`` because its name differs between hub and kit.
SOURCES_VERSION = ("detection_generique.py", "evaluation_agentic.py")

# Criteria founded on the git history: with an incomplete history they are
# « non mesuré », whatever the detector concluded on partial data. For
# ``decisions_conception_tracees`` the tracked documents stay readable, but their
# revision date comes from the log: neutralised by prudence.
CRITERES_HISTORIQUE = (
    "co_evolution_tests", "revue_avant_integration", "decisions_conception_tracees",
    "tracabilite_demande_livrable", "amelioration_continue", "gestion_prompts",
)
# Criteria that ADD history signals (tags, reverts, trailers) to file signals:
# their file signals are kept, their history signals dropped; nothing left turns
# « non mesuré ».
CRITERES_HISTORIQUE_PARTIELS = (
    "integration_continue", "garde_fous_agentic", "validation_humaine_tracee",
)
# Signal endings the detector writes from the git history (tags, commits) for the
# criteria above: such a signal proves nothing on an incomplete history.
SIGNAUX_HISTORIQUE = (
    "version(s) étiquetée(s)", "commit(s) d'annulation (Revert)",
    "commit(s) co-signés par une IA (part écrite identifiable)",
    "commit(s) recettés par un tiers",
)


# Redaction (story 18.5): free-text fields (machine, repository name) may carry an
# author address or a token (a folder named after them, a host name): each such
# run is replaced by a stable fingerprint, never reproduced. Only declared fields
# are kept, so no transcript, usage journal or client content can ride along.
CHAMPS_RAPPORT = ("version_schema", "depot", "globale")
CHAMPS_ENTETE = ("version_detecteur", "mesure_le", "machine")
_MOTIF_SENSIBLE = re.compile(
    r"[^\s@/\\]+@[^\s@/\\]+"                       # e-mail address (any domain)
    r"|(?:ghp|gho|ghs|ghu|github_pat|sk|xox[abp]|AKIA)[-_A-Za-z0-9]{12,}"  # known tokens
    r"|[A-Za-z0-9+/=_-]{32,}")                     # long opaque string (key, hash)


def _empreinte(texte):
    return "empreinte-" + hashlib.sha256(texte.encode("utf-8")).hexdigest()[:12]


def expurger_texte(texte):
    """``texte`` with every address or token replaced by its fingerprint."""
    return _MOTIF_SENSIBLE.sub(lambda m: _empreinte(m.group(0)), str(texte))


def expurger(rapport):
    """Copy of ``rapport`` limited to declared fields, free text fingerprinted."""
    out = {k: rapport[k] for k in CHAMPS_RAPPORT if k in rapport}
    entete = rapport.get("entete") or {}
    out["entete"] = {k: entete[k] for k in CHAMPS_ENTETE if k in entete}
    if "machine" in out["entete"]:
        out["entete"]["machine"] = expurger_texte(out["entete"]["machine"])
    if "depot" in out:
        out["depot"] = expurger_texte(out["depot"])
    return out


def _signal_historique(signal):
    return any(str(signal).endswith(fin) for fin in SIGNAUX_HISTORIQUE)


def prerequis(version=None, git=None):
    """Error message naming the missing prerequisite, or None when all is there."""
    version = tuple(sys.version_info[:3] if version is None else version)
    if version[:2] < VERSION_MIN:
        trouvee = ".".join(str(x) for x in version)
        return (f"Python {VERSION_MIN[0]}.{VERSION_MIN[1]} ou plus requis (trouvé {trouvee}) : "
                "installez une version récente de Python.")
    trouve = shutil.which("git") if git is None else git
    if not trouve:
        return ("git introuvable dans le PATH : installez git (https://git-scm.com ; "
                "Windows : winget install Git.Git ; Linux : sudo apt install git "
                "ou sudo dnf install git) puis relancez le collecteur.")
    return None


def historique_incomplet(racine):
    """Reason why the git history of ``racine`` is incomplete, or None when complete."""
    if not os.path.exists(os.path.join(racine, ".git")):
        return "pas de dossier .git"
    try:
        r = subprocess.run(["git", "-C", racine, "rev-parse", "--is-shallow-repository"],
                           capture_output=True, encoding="utf-8", errors="replace",
                           timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "git illisible"
    if r.returncode != 0:
        return "git illisible"
    if r.stdout.strip() == "true":
        return "clone partiel (historique tronqué)"
    return None


def neutraliser_historique(detection, raison):
    """Copy of ``detection`` with history-founded criteria « non mesure » (never 0)."""
    out = dict(detection)
    signal = f"historique incomplet : {raison}"
    for nom in CRITERES_HISTORIQUE + CRITERES_HISTORIQUE_PARTIELS:
        r = out.get(nom)
        if not isinstance(r, dict):
            continue
        if r.get("etat") == "non applicable":
            continue
        if nom in CRITERES_HISTORIQUE_PARTIELS and r.get("etat") == "mesure":
            fichiers = [s for s in r.get("signaux") or [] if not _signal_historique(s)]
            if fichiers:  # present from files: the history could only add to it
                out[nom] = dict(r, signaux=fichiers)
                continue
        out[nom] = dict(r, etat="non mesure", signaux=[signal])
    return out


def version_detecteur(ea, dossier=ICI, collecteur=None):
    """``v<scale>-<sha12>`` of the scoring sources and of the collector, end-of-line neutral."""
    h = hashlib.sha256()
    chemins = [os.path.join(dossier, nom) for nom in SOURCES_VERSION]
    chemins.append(os.path.abspath(__file__) if collecteur is None else collecteur)
    for chemin in chemins:
        with open(chemin, "rb") as fh:
            h.update(fh.read().replace(b"\r\n", b"\n"))
    return f"v{ea.VERSION_BAREME}-{h.hexdigest()[:12]}"


def construire_rapport(racine, machine, depot, maintenant=None):
    """(report, detail) for ``racine``; ``detail`` stays on the machine (never written)."""
    sys.path.insert(0, ICI)
    import detection_generique as dg
    import evaluation_agentic as ea
    maintenant = maintenant or datetime.now(timezone.utc)  # noqa: UP017 (datetime.UTC is 3.11+: the version check must run first)
    mesure_le = maintenant.isoformat(timespec="seconds")
    detection = dg.detecter(racine)
    raison = historique_incomplet(racine)
    if raison:
        detection = neutraliser_historique(detection, raison)
    bloc = ea.evaluer_projet(depot, detection, mesure_le, maintenant,
                             declaration=ea.lire_declaration(racine))
    rapport = {"version_schema": 1,
               "entete": {"version_detecteur": version_detecteur(ea),
                          "mesure_le": mesure_le, "machine": machine},
               "depot": depot,
               "globale": bloc["globale"]}
    return expurger(rapport), {"bloc": bloc, "historique_incomplet": raison}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    erreur = prerequis()
    if erreur:
        print(erreur, file=sys.stderr)
        return 2
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--racine", required=True, help="dépôt à mesurer (clone git complet)")
    ap.add_argument("--sortie", required=True, help="rapport JSON à écrire")
    ap.add_argument("--machine", default=None, help="identité de la machine (défaut : nom d'hôte)")
    ap.add_argument("--depot", default=None, help="nom du dépôt (défaut : nom de son dossier)")
    args = ap.parse_args(argv)
    racine = os.path.abspath(args.racine)
    if not os.path.isdir(racine):
        print(f"dossier introuvable : {args.racine}", file=sys.stderr)
        return 2
    sortie = os.path.abspath(args.sortie)
    if os.path.isdir(sortie) or not os.path.isdir(os.path.dirname(sortie)):
        print(f"sortie inutilisable (dossier parent absent, ou c'est un dossier) : "
              f"{args.sortie}", file=sys.stderr)
        return 2
    machine = args.machine or socket.gethostname()
    depot = args.depot or os.path.basename(racine.rstrip("\\/")) or "depot"
    rapport, detail = construire_rapport(racine, machine, depot)
    sys.path.insert(0, ICI)
    import valider_rapport_evaluation as vr
    errs = vr.erreurs(rapport)
    if errs:
        for e in errs:
            print(f"rapport refusé : {e}", file=sys.stderr)
        return 1
    try:
        with open(sortie, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rapport, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    except OSError as e:
        print(f"écriture impossible de la sortie {args.sortie} : {e.strerror or e}",
              file=sys.stderr)
        return 3
    if detail["historique_incomplet"]:
        print(f"historique incomplet ({detail['historique_incomplet']}) : "
              "critères fondés sur l'historique « non mesuré »")
    print(f"rapport écrit : {expurger_texte(args.sortie)} (note globale : {rapport['globale']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
