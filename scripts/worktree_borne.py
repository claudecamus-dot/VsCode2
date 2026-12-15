"""Story 7.11 (AC7.11.2): bounded worktree creation and safe removal of merged ones.

    py scripts/worktree_borne.py creer <chemin> <branche> [--base main]
    py scripts/worktree_borne.py retirer [--appliquer] [--base main]

``creer`` refuses while more than ``LIMITE`` worktrees are alive (the main one
counts). ``retirer`` lists (dry-run by default) then, with ``--appliquer``,
removes with ``git worktree remove`` -- never ``--force`` -- only worktrees whose
branch is fully merged into ``--base``, that are not locked (an agent's worktree
in progress is locked or dirty), not dirty, not detached, and not the main one.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

LIMITE = 20


def _git(repo, *args, timeout=180):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, check=False)


def parser_porcelain(texte):
    """``git worktree list --porcelain`` -> list of dicts {chemin, branche, verrou, detache}."""
    out, cur = [], None
    for ligne in texte.splitlines():
        if ligne.startswith("worktree "):
            cur = {"chemin": ligne[9:], "branche": None, "verrou": False, "detache": False}
            out.append(cur)
        elif cur is None:
            continue
        elif ligne.startswith("branch "):
            cur["branche"] = ligne[7:].removeprefix("refs/heads/")
        elif ligne == "detached":
            cur["detache"] = True
        elif ligne == "locked" or ligne.startswith("locked "):
            cur["verrou"] = True
    return out


def refuser_creation(n_vivants, limite=LIMITE):
    return n_vivants > limite


def planifier_retrait(entrees, base, est_fusionnee, est_propre):
    """Return (to_remove, kept_with_reason). entrees[0] is the main worktree."""
    retirer, gardes = [], []
    for i, e in enumerate(entrees):
        if i == 0:
            raison = "worktree principal"
        elif e["verrou"]:
            raison = "verrouille (agent en cours)"
        elif e["detache"] or not e["branche"]:
            raison = "detache"
        elif e["branche"] == base:
            raison = "branche de base"
        elif (v := est_fusionnee(e["branche"])) is not True:
            raison = v if isinstance(v, str) else "non fusionnee, sans commit propre ou trop recente"
        elif not est_propre(e["chemin"]):
            raison = "modifications non commitees"
        else:
            retirer.append(e)
            continue
        gardes.append((e, raison))
    return retirer, gardes


AGE_MIN_S = 3600


def branche_retirable(repo, branche, base, maintenant, git=None):
    return raison_branche(repo, branche, base, maintenant, git) is None


def raison_branche(repo, branche, base, maintenant, git=None):
    """None if removable, else why it is kept."""
    """Merged AND carrying at least one own commit, HEAD older than AGE_MIN_S (review 7.11 #2).

    A fresh branch with no own commit is an ancestor of ``base`` too, so ancestry
    alone would remove an agent worktree just created. Own commits are counted from
    the branch creation point (oldest reflog entry); no reflog -> not removable.
    """
    git = git or _git
    if git(repo, "merge-base", "--is-ancestor", branche, base).returncode != 0:
        return "commits non fusionnes"
    if git(repo, "rev-list", f"{base}..{branche}").stdout.strip():
        return "commits non fusionnes"
    rl = git(repo, "reflog", "show", "--format=%H", f"refs/heads/{branche}")
    shas = rl.stdout.split() if rl.returncode == 0 else []
    if not shas:
        return "reflog absent"
    if not git(repo, "rev-list", f"{shas[-1]}..{branche}").stdout.strip():
        return "sans commit propre"
    try:
        t = int(git(repo, "log", "-1", "--format=%ct", branche).stdout.strip())
    except ValueError:
        return "date illisible"
    return None if maintenant - t >= AGE_MIN_S else "trop recente"


def commande_retrait(chemin):
    return ["worktree", "remove", chemin]  # never --force (AC7.11.2)


def _entrees(repo):
    return parser_porcelain(_git(repo, "worktree", "list", "--porcelain").stdout)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("creer")
    c.add_argument("chemin")
    c.add_argument("branche")
    c.add_argument("--base", default="main")
    r = sub.add_parser("retirer")
    r.add_argument("--appliquer", action="store_true")
    r.add_argument("--base", default="main")
    ap.add_argument("--repo", default=".")
    a = ap.parse_args(argv)
    entrees = _entrees(a.repo)
    if a.cmd == "creer":
        if refuser_creation(len(entrees)):
            print(f"refus : {len(entrees)} worktrees vivants (> {LIMITE}) ; "
                  "lancer d'abord `worktree_borne.py retirer --appliquer`", file=sys.stderr)
            return 2
        p = _git(a.repo, "worktree", "add", a.chemin, "-b", a.branche, a.base)
        sys.stdout.write(p.stdout)
        sys.stderr.write(p.stderr)
        return p.returncode
    retirer, gardes = planifier_retrait(
        entrees, a.base,
        lambda b: raison_branche(a.repo, b, a.base, time.time()) or True,
        lambda ch: _git(ch, "status", "--porcelain").stdout.strip() == "")
    for e, raison in gardes:
        print(f"garde ({raison}) {e['chemin']}")
    code = 0
    for e in retirer:
        if not a.appliquer:
            print(f"retirable {e['chemin']} [{e['branche']}] (dry-run)")
            continue
        p = _git(a.repo, *commande_retrait(e["chemin"]))
        print(f"retire  {e['chemin']}" if p.returncode == 0 else
              f"echec   {e['chemin']}: {p.stderr.strip()}")
        code = code or p.returncode
    return code


if __name__ == "__main__":
    sys.exit(main())
