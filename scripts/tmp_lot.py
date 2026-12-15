"""Story 15.2: one temporary folder per lot, ``C:/tmp/<lot>/``, erased when the lot is merged.

    py scripts/tmp_lot.py creer <lot>  [--racine C:/tmp]
    py scripts/tmp_lot.py nettoyer <lot> [--racine C:/tmp] [--repo .] [--base main] [--appliquer]
    py scripts/tmp_lot.py rejouer <lot> <suite>... [--racine C:/tmp] [--delai 900]  (story 19.33,
        see scripts/rejouer_suites.py: full output in the lot folder, summary only printed)

``creer`` makes the folder (name ``[A-Za-z0-9_-]{1,32}``, refused otherwise; refused if it
already exists non-empty) plus its ``bt`` sub-folder, and prints the ``--basetemp`` to use. ``nettoyer`` is a dry-run
unless ``--appliquer``; it refuses when the lot branch (named like the lot) is not entirely
in ``--base``, when a worktree registered in ``--repo`` lives inside the folder, or when the
folder itself is a link. Deletion never follows a junction or symlink: a link is removed
as a link, its target is never touched.
"""
from __future__ import annotations

import argparse
import os
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import purge_tmp  # noqa: E402


def dossier_lot(racine, lot):
    if not purge_tmp.nom_lot_valide(lot):
        raise ValueError(f"nom de lot invalide : {lot!r} (attendu [A-Za-z0-9_-]{{1,32}}, hors main/HEAD/base et noms de peripheriques Windows)")
    return os.path.join(racine, lot)


BASETEMP = "bt"  # created by ``creer`` (D30 A1): the --basetemp printed must exist


def _bt_vide(d):
    bt = os.path.join(d, BASETEMP)
    return os.path.isdir(bt) and not purge_tmp._est_lien(bt) and not os.listdir(bt)


def creer(racine, lot):
    d = dossier_lot(racine, lot)
    if os.path.lexists(d):
        reste = set(os.listdir(d)) - {purge_tmp.SENTINELLE} if os.path.isdir(d) else {"?"}
        if BASETEMP in reste and _bt_vide(d):
            reste.discard(BASETEMP)
        if purge_tmp._est_lien(d) or not os.path.isdir(d) or reste:
            raise FileExistsError(f"{d} existe deja et n'est pas un dossier vide : refus")
    else:
        os.makedirs(d)
    with open(os.path.join(d, purge_tmp.SENTINELLE), "w", encoding="utf-8") as f:
        f.write(lot + "\n")
    os.makedirs(os.path.join(d, BASETEMP), exist_ok=True)
    return d


def worktrees_dans(dossier, wts):
    c = purge_tmp._norm(dossier).rstrip(os.sep) + os.sep
    return sorted(w for w in wts if (w + os.sep).startswith(c))


def refus_nettoyage(racine, lot, repo, base):
    """None if the lot folder may be erased, else the reason."""
    d = dossier_lot(racine, lot)
    if not os.path.lexists(d):
        return f"{d} n'existe pas"
    if purge_tmp._est_lien(d) or not os.path.isdir(d):
        return f"{d} est un lien ou un fichier : refus"
    if not purge_tmp.proprietaire_ok(d, lot):
        return f"{d} sans fichier {purge_tmp.SENTINELLE} de ce lot (non cree par creer) : refus"
    wts = purge_tmp.worktrees_enregistres(repo)
    if wts is None:
        return "worktrees illisibles : refus (conservateur)"
    dedans = worktrees_dans(d, wts)
    if dedans:
        return f"worktree enregistre dans le dossier du lot : {dedans[0]}"
    if not purge_tmp.branche_fusionnee(repo, lot, base):
        return f"branche {lot} absente ou non fusionnee dans {base} : refus"
    return _protege_par_arbre(d, repo)


def _protege_par_arbre(d, repo):
    """Reason string if something inside ``d`` protects it (a git repository other than a
    removed worktree of ``repo``, or an unreadable subtree), else None. Age is NOT checked:
    ``nettoyer`` is an explicit act on a merged lot whose files are naturally recent."""
    tol = purge_tmp.tolerance_gitfile(repo)
    if tol is None:
        return "depot illisible : refus (conservateur)"
    r = purge_tmp.examiner_arbre(d, None, tol)
    if r:
        return f"le dossier contient un depot git etranger ou un sous-arbre illisible ({r}) : refus"
    return None


def _supprimer_arbre(d, erreurs):
    """Delete the CONTENT of ``d`` then ``d``; links are removed, never entered."""
    try:
        entrees = list(os.scandir(d))
    except OSError as exc:
        erreurs.append(f"{d}: {exc}")
        return
    for e in entrees:
        try:
            if purge_tmp._est_lien(e.path):
                if e.is_dir(follow_symlinks=False) and not os.path.islink(e.path):
                    os.rmdir(e.path)  # junction: removes the link only
                else:
                    try:
                        os.unlink(e.path)  # file symlink
                    except OSError:
                        os.rmdir(e.path)  # directory symlink on Windows
            elif e.is_dir(follow_symlinks=False):
                _supprimer_arbre(e.path, erreurs)
            else:
                try:
                    os.unlink(e.path)
                except PermissionError:
                    os.chmod(e.path, stat.S_IWRITE)
                    os.unlink(e.path)
        except OSError as exc:
            erreurs.append(f"{e.path}: {exc}")
    try:
        os.rmdir(d)
    except OSError as exc:
        erreurs.append(f"{d}: {exc}")


def nettoyer(racine, lot, repo=".", base="main", appliquer=False):
    """Return (code, message). 0 = ok (or dry-run), 1 = partial, 2 = refused."""
    try:
        raison = refus_nettoyage(racine, lot, repo, base)
    except ValueError as exc:
        return 2, str(exc)
    d = dossier_lot(racine, lot)
    if not os.path.lexists(d):  # story 15.20 AC4: a target without the lot folder is not an error
        return 0, f"ignore : {d} n'existe pas, rien a nettoyer"
    if raison:
        return 2, f"refus : {raison}"
    if not appliquer:
        return 0, f"dry-run : {d} serait efface (branche {lot} fusionnee dans {base})"
    raison = refus_nettoyage(racine, lot, repo, base)  # TOCTOU: re-check on fresh state
    if raison:
        return 2, f"refus (re-verification) : {raison}"
    erreurs = []
    _supprimer_arbre(d, erreurs)
    if erreurs:
        return 1, f"partiel : {len(erreurs)} erreur(s) ; {erreurs[0]}"
    return 0, f"efface : {d}"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["rejouer"]:  # story 19.33, imported only here (rejouer_suites imports tmp_lot)
        import rejouer_suites  # noqa: PLC0415  import cycle: rejouer_suites imports tmp_lot
        return rejouer_suites.main(argv[1:])
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("creer")
    c.add_argument("lot")
    n = sp.add_parser("nettoyer")
    n.add_argument("lot")
    n.add_argument("--repo", default=".")
    n.add_argument("--base", default="main")
    n.add_argument("--appliquer", action="store_true")
    for p in (c, n):
        p.add_argument("--racine", default="C:/tmp")
    a = ap.parse_args(argv)
    if a.cmd == "creer":
        try:
            d = creer(a.racine, a.lot)
        except (ValueError, FileExistsError) as exc:
            print(f"refus : {exc}", file=sys.stderr)
            return 2
        print(f"cree {d}")
        print(f"--basetemp {a.racine.rstrip('/')}/{a.lot}/bt")
        return 0
    code, msg = nettoyer(a.racine, a.lot, a.repo, a.base, a.appliquer)
    print(msg, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
