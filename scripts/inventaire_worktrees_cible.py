"""Story 32.4 (AC32.4.1, AC32.4.2): read-only inventory of the worktrees of one repository.

    py scripts/inventaire_worktrees_cible.py [--repo .] [--base main]

Prints a JSON report: the generated-file list read from the repository's own
``.claude/inventaire_worktrees_cible.json`` (``{"generes": ["exact/path", "folder/"]}``; a
trailing ``/`` marks a folder prefix, anything else an exact path), then every registered worktree
with its branch, its branch state (``fusionnee``, ``en-avance``, ``neuve``, ``detachee``,
``base``, ``absente``, ``sans-branche``, ``illisible``) and its tree state (``propre``,
``propre-hors-generes``, ``sale``, ``absent``, ``illisible``). Report only: nothing is removed,
restored or written. Every git call made through ``_git`` is checked first, on its arguments
decoded once (that decoded text is what git receives): a subcommand outside the read-only list,
an argument that is not decodable, or an argument beginning with ``--output`` (``rev-list
--output=F`` makes git write F) raises ValueError; ``-o`` as a precaution too, although git 2.54
rejects it without writing anything, so a pathspec after ``--`` that begins with ``-o`` or
``--output`` is refused as well (a false positive accepted: no caller passes one). The branch tip
(``rev-parse --verify``) and the base chain (``rev-list --first-parent``) are read through the same
``_git`` (``pointe``, ``chaine_premier_parent``): no git process of an inventory runs outside the
check, and a test spies on every one of them.
Fallback field by field: a missing, unreadable or malformed configuration gives an empty list;
an entry that is not a plain relative path (``..``, absolute, drive, NUL) is dropped. Paths compare
case-sensitively after NFC normalisation (a doubt counts as dirty).
Exit codes: 0 report printed; 2 ``git worktree list`` failed or git is absent (message on stderr).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verification_cloture  # noqa: E402
import worktree_borne  # noqa: E402

CONFIG = os.path.join(".claude", "inventaire_worktrees_cible.json")
LECTURE_SEULE = frozenset({"status", "rev-parse", "merge-base", "rev-list"})
ECRITURE = ("--output", "-o")  # `rev-list --output=F HEAD` creates F; `-o` as a precaution only
CHEMIN_MAX = 1024
_ENTREE_MIN = 4  # "XY p": status, space, one path char


class InventaireErreur(RuntimeError):
    """Fatal: the worktree list cannot be read."""


def _decoder(args):
    """(texts, None) with every argument decoded ONCE (``__fspath__`` read once), or (None,
    reason) when one is neither str, bytes nor path-like, or is not decodable."""
    try:
        return [os.fsdecode(a) for a in args], None
    except (TypeError, UnicodeError) as e:
        return None, f"argument git refuse (lecture seule) : {type(e).__name__}"


def _refus_lecture_seule(args):
    """None when ``args`` is a read-only git call, else the refusal reason (never raises): the
    subcommand must be in LECTURE_SEULE (or ``worktree list``) and no argument may begin with an
    ECRITURE option."""
    textes, refus = _decoder(args)
    if refus:
        return refus
    if not textes or not (textes[0] in LECTURE_SEULE or tuple(textes[:2]) == ("worktree", "list")):
        return f"commande git refusee (lecture seule) : {textes[:2]}"
    for texte in textes:
        if texte.startswith(ECRITURE):
            return f"argument git refuse (lecture seule, ecrit un fichier) : {texte[:40]!r}"
    return None


def _git(repo, *args):
    """``verification_cloture._git`` restricted to read-only calls (``_refus_lecture_seule``);
    git receives the texts that were checked, never the original objects."""
    textes, refus = _decoder(args)
    refus = refus or _refus_lecture_seule(textes)
    if refus:
        raise ValueError(refus)
    return verification_cloture._git(repo, *textes)


def _entree_valide(x):
    """The entry as a posix relative path, or None when it is not a plain relative path."""
    if type(x) is not str or not x or len(x) > CHEMIN_MAX or "\0" in x:
        return None
    c = unicodedata.normalize("NFC", x).replace("\\", "/")
    if c.startswith("/") or ":" in c:
        return None
    segs = (c[:-1] if c.endswith("/") else c).split("/")
    if any(s in ("", ".", "..") for s in segs):
        return None
    return c


def lire_generes(repo):
    """Generated-file entries of ``<repo>/.claude/inventaire_worktrees_cible.json``, [] when the
    file is absent, unreadable, not an object, or its ``generes`` field is not a list."""
    try:
        with open(os.path.join(repo, CONFIG), encoding="utf-8-sig") as f:
            donnees = json.load(f)
    except (OSError, ValueError, RecursionError):
        return []
    valeurs = donnees.get("generes") if isinstance(donnees, dict) else None
    if not isinstance(valeurs, list):
        return []
    return list(dict.fromkeys(c for c in map(_entree_valide, valeurs) if c))


def est_genere(rel, generes):
    """True when the repo-relative git path ``rel`` is an exact entry or under a folder entry."""
    c = unicodedata.normalize("NFC", rel)
    return any(c == g or (g.endswith("/") and c.startswith(g)) for g in generes)


def chemins_sales(texte):
    """Paths of ``git status --porcelain=v1 -z``; a rename or copy record carries two paths."""
    champs = texte.split("\0")
    out, i = [], 0
    while i < len(champs):
        e = champs[i]
        i += 1
        if not e:
            continue
        out.append(e[3:] if len(e) >= _ENTREE_MIN else e)  # malformed: kept, so counted dirty
        if "R" in e[:2] or "C" in e[:2]:
            if i < len(champs) and champs[i]:
                out.append(champs[i])
            i += 1
    return out


def _lire(git, repo, *args):
    """Stdout of a read-only git call made through ``git``; None when it cannot run or fails."""
    try:
        r = git(repo, *args)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def chaine_premier_parent(repo, base="main", git=_git):
    """Set of the shas on ``base``'s first-parent chain, None when unreadable (the read of
    ``purge_tmp.chaine_premier_parent``, made through the guarded ``git``)."""
    sortie = _lire(git, repo, "rev-list", "--first-parent", f"refs/heads/{base}", "--")
    return None if sortie is None else set(sortie.split())


def pointe(repo, branche, git=_git):
    """Sha of ``refs/heads/<branche>``, None when absent or unreadable (the read of
    ``purge_tmp.pointe``, made through the guarded ``git``)."""
    sortie = _lire(git, repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branche}^{{commit}}")
    return (sortie or "").strip() or None


def etat_arbre(chemin, generes, git=_git):
    """``absent``, ``illisible``, ``propre``, ``propre-hors-generes`` or ``sale``."""
    if not os.path.isdir(chemin):
        return "absent"
    try:
        s = git(chemin, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    except (OSError, subprocess.SubprocessError):
        return "illisible"
    if s.returncode != 0:
        return "illisible"
    sales = chemins_sales(s.stdout)
    if not sales:
        return "propre"
    return "propre-hors-generes" if all(est_genere(c, generes) for c in sales) else "sale"


def etat_branche(repo, entree, base, chaine, git=_git):
    """Branch state of one worktree entry (module docstring); the tip is read once."""
    if entree["detache"]:
        return "detachee"
    if not entree["branche"]:
        return "sans-branche"
    if entree["branche"] == base:
        return "base"
    try:
        etat, _tete = verification_cloture.etat_fusion(
            repo, entree["branche"], base, git=git, chaine=chaine,
            pointe=lambda r, b: pointe(r, b, git))
    except (OSError, subprocess.SubprocessError):
        return "illisible"
    return "illisible" if etat in ("base-illisible", "chaine-illisible") else etat


def inventorier(repo, base="main", git=None):
    """Read-only report {depot, base, generes, worktrees}; InventaireErreur when the worktree
    list cannot be read (git absent, not a repository, timeout)."""
    git = git or _git
    try:
        r = git(repo, "worktree", "list", "--porcelain")
    except (OSError, subprocess.SubprocessError) as e:
        raise InventaireErreur(f"git absent ou en echec ({type(e).__name__})") from e
    if r.returncode != 0:
        raise InventaireErreur(f"git worktree list en echec (code {r.returncode}) : "
                               f"{r.stderr.strip()[:200]}")
    generes = lire_generes(repo)
    chaine = chaine_premier_parent(repo, base, git)
    worktrees = [{"chemin": e["chemin"], "branche": e["branche"], "principal": i == 0,
                  "verrou": e["verrou"], "etat_branche": etat_branche(repo, e, base, chaine, git),
                  "etat_arbre": etat_arbre(e["chemin"], generes, git)}
                 for i, e in enumerate(worktree_borne.parser_porcelain(r.stdout))]
    return {"depot": repo, "base": base, "generes": generes, "worktrees": worktrees}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="main")
    a = ap.parse_args(argv)
    try:
        rapport = inventorier(a.repo, a.base)
    except InventaireErreur as e:
        print(f"inventaire impossible : {e}", file=sys.stderr)
        return 2
    print(json.dumps(rapport, indent=1, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
