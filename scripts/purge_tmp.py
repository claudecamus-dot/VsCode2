"""Story 7.11 (AC7.11.3): weekly purge of disposable ``C:/tmp`` directories.

    py scripts/purge_tmp.py --racine C:/tmp [--jours 7] [--appliquer]

Dry-run by default: only LISTS the directories of ``--racine`` older than
``--jours`` days (mtime). Never selects: ``briefs``; a name containing
backup/bak/avant (kept as « garde (sauvegarde) »); a git worktree registered in
``--repo`` or any ANCESTOR of one; any directory holding a ``.git`` entry
anywhere inside (walked without following links/junctions). Story 15.2: a first-level
folder named like a MERGED lot branch (``--repo``, ``main``; story 22.21: a branch whose tip is
on main's first-parent chain is a fresh lot, never merged) AND holding the
``.tmp_lot_owner`` sentinel is disposable even with removed worktrees (``.git`` FILES
pointing to a vanished worktree of ``--repo``) inside; age (``--jours``) and any ``.git``
directory still protect it; an unmerged lot folder stays « garde ». ``--appliquer``
re-checks age and ``.git`` just before deleting and reports partial deletions.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shutil
import subprocess
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

PROTEGES = {"briefs"}
SAUVEGARDE_RE = re.compile(r"backup|bak|avant|sauv|save|old|orig|copie", re.I)
JOURS = 7


def _norm(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def worktrees_enregistres(repo):
    try:
        r = subprocess.run(["git", "-C", repo, "worktree", "list", "--porcelain"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, check=False)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0:
        return None
    return {_norm(ligne[9:]) for ligne in r.stdout.splitlines() if ligne.startswith("worktree ")}


LOT_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")
SENTINELLE = ".tmp_lot_owner"
RESERVES = {"main", "head", "base", "con", "prn", "aux", "nul",
            *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


TRAVAILLEURS = 8

def nom_lot_valide(nom):
    """Lot name: ``[A-Za-z0-9_-]{1,32}`` and not a git ref keyword or a Windows device name."""
    return bool(nom) and LOT_RE.fullmatch(nom) is not None and nom.lower() not in RESERVES


def proprietaire_ok(dossier, nom):
    """True if ``dossier`` carries the sentinel written by ``tmp_lot.py creer`` for ``nom``."""
    try:
        with open(os.path.join(dossier, SENTINELLE), encoding="utf-8") as f:
            return f.read().strip() == nom
    except OSError:
        return False


def tolerance_gitfile(repo):
    """Callable(path of a ``.git`` FILE) -> True if it points to a worktree admin dir of
    ``repo`` that no longer exists (a removed worktree). None if ``repo`` is unreadable."""
    try:
        r = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute",
                            "--git-common-dir"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, check=False)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    wt_dir = _norm(os.path.join(r.stdout.strip(), "worktrees")) + os.sep

    def tolere(chemin):
        try:
            if os.path.isdir(chemin) or _est_lien(chemin):
                return False
            with open(chemin, encoding="utf-8", errors="replace") as f:
                ligne = f.readline().strip()
        except OSError:
            return False
        if not ligne.startswith("gitdir:"):
            return False
        # a relative gitdir is relative to the folder holding the .git file, never to the CWD
        cible = _norm(os.path.join(os.path.dirname(os.path.abspath(chemin)), ligne[7:].strip()))
        return (cible + os.sep).startswith(wt_dir) and not os.path.exists(cible)
    return tolere


def chaine_premier_parent(repo, base="main"):
    """Story 22.21: set of the shas on ``base``'s FIRST-PARENT chain, None if unreadable.

    Rule (b) of .claude/hooks/guard_lots_en_vol.py (reused as a rule, not imported: the live
    hook computes it inline and exposes no reusable function): a branch whose tip is on main's
    first-parent chain is a FRESH lot with no commit of its own, never a merged one, although
    ``git branch --merged`` / ``merge-base --is-ancestor`` call it merged. A real lot lands
    through a ``--no-ff`` merge, so its tip is reachable from main but OFF that chain."""
    try:
        r = subprocess.run(["git", "-C", repo, "rev-list", "--first-parent",
                            f"refs/heads/{base}", "--"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120, check=False)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0:
        return None
    return set(r.stdout.split())


def pointe(repo, branche):
    """Sha of ``refs/heads/<branche>``, None if absent or unreadable."""
    try:
        r = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "--quiet",
                            f"refs/heads/{branche}^{{commit}}"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, check=False)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def lot_neuf(repo, branche, base="main"):
    """Story 22.21: True if the tip of ``branche`` is on ``base``'s first-parent chain (a fresh
    lot, never merged), False if not, None if git is unreadable (callers stay conservative)."""
    tete = pointe(repo, branche)
    chaine = chaine_premier_parent(repo, base)
    if tete is None or chaine is None:
        return None
    return tete in chaine


def branche_fusionnee(repo, branche, base="main"):
    """Story 15.2: True only if ``branche`` exists AND is entirely inside ``base``.
    Story 22.21: AND its tip is NOT on ``base``'s first-parent chain (a fresh lot created on
    main without a commit is never merged). Any git failure (missing branch, unreadable repo)
    is False (conservative). The tip is resolved ONCE (review 22.21: a fresh lot committing
    between two separate reads of its ref would otherwise pass for merged)."""
    if not nom_lot_valide(branche):
        return False
    try:
        tete = pointe(repo, branche)
        if tete is None:
            return False
        if subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "--quiet",
                           f"refs/heads/{base}"], capture_output=True, timeout=60, check=False).returncode != 0:
            return False
        if subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor",
                           tete, f"refs/heads/{base}"],
                          capture_output=True, timeout=60, check=False).returncode != 0:
            return False
        chaine = chaine_premier_parent(repo, base)
        return chaine is not None and tete not in chaine
    except Exception:  # noqa: BLE001
        return False


def lots_fusionnes(racine, repo, base="main"):
    """Names of the first-level folders of ``racine`` whose lot branch is merged."""
    try:
        noms = [e.name for e in os.scandir(racine) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return set()
    noms = [n for n in noms if nom_lot_valide(n)]
    if not noms:
        return set()
    # One git call for the whole folder: a per-folder rev-parse/merge-base took over an hour
    # on a 9 600-entry C:/tmp (2026-10-27). Any git failure is the empty set (conservative).
    try:
        r = subprocess.run(["git", "-C", repo, "for-each-ref", f"--merged=refs/heads/{base}",
                            "--format=%(refname) %(objectname)", "refs/heads"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, check=False)
    except Exception:  # noqa: BLE001
        return set()
    if r.returncode != 0:
        return set()
    # story 22.21: a tip on main's first-parent chain is a fresh lot, never merged
    chaine = chaine_premier_parent(repo, base)
    if chaine is None:
        return set()
    fusionnees = set()
    for ligne in r.stdout.splitlines():
        ref, _, sha = ligne.strip().rpartition(" ")
        if ref.startswith("refs/heads/") and sha not in chaine:
            fusionnees.add(ref[len("refs/heads/"):])
    return {n for n in noms if n in fusionnees}


def _est_lien(chemin):
    try:
        return os.path.islink(chemin) or os.path.isjunction(chemin)
    except (AttributeError, OSError):
        return os.path.islink(chemin)


def _est_depot_nu(chemin):
    return (os.path.isfile(os.path.join(chemin, "HEAD"))
            and os.path.isdir(os.path.join(chemin, "objects"))
            and os.path.isdir(os.path.join(chemin, "refs")))


def examiner_arbre(chemin, limite=None, tolere=None):
    """One walk of ``chemin`` (links/junctions never followed), stopping at the first
    protecting marker. Returns "git" (``.git`` entry, ``*.git`` dir, bare repo
    HEAD + objects/ + refs/), "recent" (any file or dir, the root included, with an
    mtime >= ``limite``; skipped when ``limite`` is None), "illisible" (conservative),
    or None. Review 7.11 round 3: on Windows a fresh file deep inside does not bump
    its parents' mtime, so the whole tree is checked."""
    if limite is not None:
        try:
            if os.stat(chemin, follow_symlinks=False).st_mtime >= limite:
                return "recent"
        except OSError:
            return "illisible"
    # Breadth-first (story 15.23): a shallow .git is found before a deep sibling subtree is
    # walked; depth-first made the C:/tmp dry-run cost 47 s (2181 git-kept entries).
    pile = deque([chemin])
    while pile:
        d = pile.popleft()
        if d.lower().endswith(".git") or _est_depot_nu(d):
            return "git"
        try:
            with os.scandir(d) as it:
                for e in it:
                    if (e.name.lower().endswith(".git")
                            and not (tolere and e.name == ".git" and tolere(e.path))):
                        return "git"
                    if (limite is not None
                            and e.stat(follow_symlinks=False).st_mtime >= limite):
                        return "recent"
                    if e.is_dir(follow_symlinks=False) and not _est_lien(e.path):
                        pile.append(e.path)
        except OSError:
            return "illisible"
    return None


def contient_git(chemin):
    """True if a git repository (or an unreadable subtree) lives under ``chemin``."""
    return examiner_arbre(chemin) is not None


def _ancetre_de_worktree(chemin, wts):
    c = _norm(chemin)
    return any(w == c or w.startswith(c.rstrip(os.sep) + os.sep) for w in wts)


def raison_garde(entree_path, nom, jours, wts, maintenant, fusionnes=(), tolere=None,
                 proteges=()):
    """None if disposable, else the reason it is kept. ``proteges``: extra case-insensitive
    globs (``--protege``) whose matching top-level entries are always kept (story 15.23)."""
    if nom.lower() in PROTEGES or any(fnmatch.fnmatchcase(nom.lower(), g.lower())
                                      for g in proteges):
        return "protege"
    if SAUVEGARDE_RE.search(nom):
        return "sauvegarde"
    if _est_lien(entree_path):
        return "lien"
    if _ancetre_de_worktree(entree_path, wts):
        return "worktree"
    if nom in fusionnes and tolere and proprietaire_ok(entree_path, nom):
        # story 15.2: owned merged lot; only .git FILES of removed worktrees are tolerated,
        # age and any .git directory / foreign repo still protect
        return examiner_arbre(entree_path, maintenant - jours * 86400, tolere)
    return examiner_arbre(entree_path, maintenant - jours * 86400)


def classer(racine, jours, worktrees, maintenant=None, fusionnes=(), tolere=None, proteges=()):
    maintenant = maintenant or time.time()
    wts = {_norm(w) for w in worktrees}
    jetables, gardes = [], []
    with os.scandir(racine) as it:
        entrees = [(e.path, e.name) for e in it if e.is_dir(follow_symlinks=False)]
    # Proving a folder disposable walks its whole tree: disk-bound, so threads help (the
    # sequential walk of a 9 600-entry C:/tmp ran for over an hour on 2026-10-27).
    with ThreadPoolExecutor(max_workers=TRAVAILLEURS) as pool:
        raisons = list(pool.map(
            lambda pn: raison_garde(pn[0], pn[1], jours, wts, maintenant, fusionnes, tolere,
                                    proteges),
            entrees))
    for (chemin, _), r in zip(entrees, raisons, strict=False):
        (gardes.append((chemin, r)) if r else jetables.append(chemin))
    return sorted(jetables), sorted(gardes)


def candidats(racine, jours, worktrees, maintenant=None, fusionnes=(), tolere=None):
    return classer(racine, jours, worktrees, maintenant, fusionnes, tolere)[0]


def effacer(chemin, jours, worktrees, maintenant=None, fusionnes=(), tolere=None, repo=None,
            proteges=()):
    """Re-check then delete; return list of error strings ([] = full delete). With ``repo``,
    the merged-lot status and the worktree list are recomputed right now (TOCTOU)."""
    maintenant = maintenant or time.time()
    nom = os.path.basename(chemin)
    if repo is not None:
        fresh = worktrees_enregistres(repo)
        if fresh is None:
            return ["re-verification : worktrees illisibles"]
        worktrees = fresh
        fusionnes = {nom} if branche_fusionnee(repo, nom) else set()
    wts = {_norm(w) for w in worktrees}
    r = raison_garde(chemin, nom, jours, wts, maintenant, fusionnes, tolere, proteges)
    if r:
        return [f"re-verification : {r}"]
    erreurs = []
    shutil.rmtree(chemin, onexc=lambda f, p, exc: erreurs.append(f"{p}: {exc}"))
    return erreurs


def valider_racine(brut):
    """Return (racine absolue resolue, None) or (None, one-line refusal)."""
    if not brut or not brut.strip():
        return None, "racine vide refusee"
    absolu = os.path.abspath(brut)
    if _est_lien(absolu):
        return None, f"racine refusee (lien symbolique ou jonction) : {absolu}"
    reel = os.path.realpath(absolu)
    if os.path.dirname(reel) == reel:
        return None, f"racine refusee (racine de lecteur) : {reel}"
    if not os.path.isdir(reel):
        return None, f"racine introuvable : {reel}"
    return reel, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--racine", required=True)
    ap.add_argument("--jours", type=float, default=JOURS)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--appliquer", action="store_true")
    ap.add_argument("--protege", action="append", default=[],
                    help="glob (repeatable, case-insensitive): matching top-level entries are kept")
    a = ap.parse_args(argv)
    racine, refus = valider_racine(a.racine)  # MUTANT-ANCHOR: validation before any scan
    if refus:
        print(refus, file=sys.stderr)
        return 2
    a.racine = racine
    print(f"racine : {racine}")
    wts = worktrees_enregistres(a.repo)
    if wts is None:
        print("worktrees illisibles : purge refusee (conservateur)", file=sys.stderr)
        return 2
    fus = lots_fusionnes(a.racine, a.repo)
    tol = tolerance_gitfile(a.repo)
    liste, gardes = classer(a.racine, a.jours, wts, fusionnes=fus, tolere=tol, proteges=a.protege)
    for p, r in gardes:
        print(f"garde ({r}) {p}")
    code = 0
    for p in liste:
        if not a.appliquer:
            print(f"jetable  {p} (dry-run)")
            continue
        err = effacer(p, a.jours, wts, fusionnes=fus, tolere=tol, repo=a.repo, proteges=a.protege)
        if not err:
            print(f"efface   {p}")
        else:
            code = 1
            print(f"partiel  {p} : {len(err)} erreur(s) ; {err[0]}")
    comptes = {}
    for _, r in gardes:
        comptes[r] = comptes.get(r, 0) + 1
    detail = " ".join(f"{k}={v}" for k, v in sorted(comptes.items()))
    print(f"{'traites' if a.appliquer else 'dry-run'} : jetables={len(liste)} gardes={len(gardes)} {detail}".rstrip())
    return code


if __name__ == "__main__":
    sys.exit(main())
