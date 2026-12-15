"""Story 32.4 (AC32.4.3): read-only closure check of a lot worktree, neutral for any repository.

``verifier(repo, chemin, branche, base="main", *, git=None, restaurables=None)`` -> (ok, raison).
The worktree ``chemin`` may be torn down only when its branch is merged into ``base`` and its tree
is clean. Merged means: the tip is read ONCE from refs/heads/, it is an ancestor of ``base`` AND
it is off ``base``'s first-parent chain (a tip on that chain is a fresh lot with no commit of its
own, never a merged one). ``git`` is the caller's git runner (same signature as ``_git``);
``restaurables`` is the caller's policy for a dirty tree, a callable(chemin) returning
(paths, None) when every dirty path may go back to HEAD, else (None, reason); ``None`` refuses
any dirty tree. Same checks, same order and same messages as the check it was extracted from.
No writing git command runs here; any exception (git missing, timeout) refuses.
Two optional readers let a caller keep its own hooks: ``pointe(repo, branche)`` (the branch tip,
default ``purge_tmp.pointe`` looked up at call time) and ``entree(repo, chemin)`` (the worktree
list entry, default ``entree_worktree`` with the caller's ``git``).
"""
from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import purge_tmp  # noqa: E402
import worktree_borne  # noqa: E402

GIT_TIMEOUT_S = 120
_SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_A_LIRE = object()

_RAISONS = {
    "absente": "branche {b} introuvable (refs/heads/)",
    "en-avance": "branche {b} non fusionnee dans {base}",
    "base-illisible": "branche {b} non fusionnee dans {base}",
    "chaine-illisible": "branche {b} : chaine first-parent de {base} illisible",
    "neuve": "branche {b} non fusionnee dans {base} (lot neuf : pointe sur la chaine first-parent)",
}


def _git(repo, *args, timeout=GIT_TIMEOUT_S):
    """Bounded git call: no shell, literal pathspecs, no optional locks, no console window.

    ``-c core.fsmonitor=false``: a ``core.fsmonitor`` command set by the inspected repository
    (its own config, an ``include.path``, or an inherited ``GIT_CONFIG_*``) would run on every
    ``status``; a command-line value wins over all of them. Other config channels (a
    ``filter.<x>.clean`` named by ``.gitattributes``) are not covered by this switch."""
    return subprocess.run(["git", "-c", "core.fsmonitor=false", "--no-optional-locks",
                           "--literal-pathspecs", "-C", repo, *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, check=False,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
                          creationflags=_SANS_FENETRE)


def _norm(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def meme_chemin(a, b):
    """True when ``a`` and ``b`` name the same folder (case, links and relative forms folded)."""
    return bool(a) and bool(b) and _norm(a) == _norm(b)


def entree_worktree(repo, chemin, git=None):
    """The ``git worktree list --porcelain`` entry of ``chemin`` (worktree_borne dict) or None."""
    r = (git or _git)(repo, "worktree", "list", "--porcelain")
    if r.returncode != 0:
        return None
    for e in worktree_borne.parser_porcelain(r.stdout):
        if meme_chemin(e["chemin"], chemin):
            return e
    return None


def etat_fusion(repo, branche, base="main", *, git=None, chaine=_A_LIRE, pointe=None):
    """Read-only. (state, tip) of ``branche`` against ``base``; the tip is read ONCE.

    States: ``absente`` (no refs/heads/<branche>), ``en-avance`` (tip not an ancestor of base),
    ``base-illisible`` (merge-base failed otherwise), ``chaine-illisible``, ``neuve`` (tip on
    base's first-parent chain) and ``fusionnee``. ``chaine``: the set returned by
    ``purge_tmp.chaine_premier_parent`` when the caller reads it once for many branches;
    ``pointe``: the caller's tip reader, ``purge_tmp.pointe`` (read at call time) when None."""
    git = git or _git
    tete = (pointe or purge_tmp.pointe)(repo, branche)
    if tete is None:
        return "absente", None
    r = git(repo, "merge-base", "--is-ancestor", tete, f"refs/heads/{base}")
    if r.returncode != 0:
        return ("en-avance" if r.returncode == 1 else "base-illisible"), tete
    if chaine is _A_LIRE:
        chaine = purge_tmp.chaine_premier_parent(repo, base)
    if chaine is None:
        return "chaine-illisible", tete
    return ("neuve" if tete in chaine else "fusionnee"), tete


def raison_arbre(repo, chemin, git=None, restaurables=None, entree=None):
    """Read-only. None when the tree of ``chemin`` is clean, or dirty with every path accepted
    by the caller's ``restaurables`` policy; else the refusal reason. ``entree(repo, chemin)``:
    the caller's worktree-entry reader, ``entree_worktree`` with ``git`` when None."""
    git = git or _git
    s = git(chemin, "status", "--porcelain", "--untracked-files=all")
    if s.returncode != 0:
        return "etat du worktree illisible"
    if not s.stdout.strip():
        return None
    e = entree(repo, chemin) if entree else entree_worktree(repo, chemin, git)
    if e is None:
        return "worktree sale et non enregistre"
    if e["verrou"] or e["detache"]:
        return "worktree sale, verrouille ou detache"
    if restaurables is None:
        return "worktree sale : aucune restauration admise"
    return restaurables(chemin)[1]


def verifier(repo, chemin, branche, base="main", *, git=None, restaurables=None, entree=None):
    """Read-only. (ok, raison): clean worktree AND branch merged into base (module docstring)."""
    if not branche or branche.startswith("-"):
        return False, "branche absente ou invalide"
    if branche == base:
        return False, "branche invalide : c'est la base"
    if meme_chemin(chemin, repo):
        return False, "worktree principal : jamais retire"
    try:
        etat, _tete = etat_fusion(repo, branche, base, git=git)
        if etat != "fusionnee":
            return False, _RAISONS[etat].format(b=branche, base=base)
        if os.path.isdir(chemin):
            raison = raison_arbre(repo, chemin, git, restaurables, entree)
            if raison:
                return False, raison
    except Exception as e:  # git missing, timeout: refuse
        return False, f"illisible ({type(e).__name__})"
    return True, None
