"""Lot registry: one JSONL line per first-parent merge of main, derived at zero token.

Usage:
  py scripts/registre_lots.py [--depuis SHA] [--sortie PATH] [--usage PATH] [--repo DIR]
  py scripts/registre_lots.py --comparer [same options]

A lot is a first-parent merge commit (exactly two parents) of HEAD whose message carries a
`Review-rounds:` trailer or whose subject starts with "Merge branch" (merges of main into a
branch are skipped). The range starts at `--depuis` (inclusive, must be an ancestor of HEAD).
Default start: the c38-index merge ef615e81 when reachable, else the first merge of the last
30 days.

Fields (JSON, one line per lot, keyed by `sha`, append-only, idempotent):
  sha, date, branche, sujet, review_rounds (int|null), fichiers (int), fix_feat
  ('fix'|'feat'|'autre', via indicateur_iterations.classer), n_feat, n_fix (counts), agents
  and tokens_facturables (from usage.jsonl, null when not derivable), source_version (2).

Usage windows partition time: lot k gets (merge date of lot k-1, merge date of lot k]; the
first lot of the run gets [its oldest branch commit author date, its merge date]. Each usage
event is thus attributed to exactly one lot (concurrent sessions go to the lot merged first).

tokens_facturables = input + output + cache_creation of the `subagent-stop` events in the
window (cache reads excluded). The registry writes these fields itself: it cannot prove that
a choice preceded its result (see docs/protocole-ombre-20-lots.md). It activates no mode.
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from indicateur_iterations import classer  # noqa: E402  (reuse, never copy)

# story 21.7: the single comparability rule lives in gravite.py (exported with the GMAH engine,
# so present in every fleet target); gravite.py never imports scripts/.
sys.path.insert(0, str(ROOT / ".claude" / "orchestration"))
from gravite import (  # noqa: E402,F401
    SEUIL_LOTS_COMPARABLES,
    compter_lots_comparables,
    lot_comparable,
)

_NB_CHAMPS_MIN = 5
_PARENTS_FUSION = 2  # a merge commit has two parents

SOURCE_VERSION = 2
CIBLE_LOTS = SEUIL_LOTS_COMPARABLES
DEFAUT_DEPART = "ef615e81"
SORTIE_DEFAUT = ROOT / ".claude" / "supervision" / "registre_lots.jsonl"
USAGE_DEFAUT = ROOT / ".claude" / "supervision" / "usage.jsonl"
_SEP = "\x1f"
_FIN = "\x1e"
# ASCII digits only (\d would accept other scripts), 1 to 3 of them, any case of the key.
_ROUNDS = re.compile(r"^review-rounds:[ \t]*([0-9]{1,3})[ \t]*$", re.IGNORECASE | re.ASCII)
_HEX = re.compile(r"^[0-9a-fA-F]{4,40}$")
_REFS = re.compile(r"^refs:[ \t]*(\S+)[ \t]*$", re.IGNORECASE)
_BRANCHE = re.compile(r"^Merge branch '([^']+)'")


class RegistreErreur(Exception):
    """Fatal, user-facing error (message goes to stderr)."""


def _git(root, args):
    """Run git; return (returncode, stdout). Timeout and UTF-8 on every call."""
    try:
        res = subprocess.run(
            ["git", "-C", str(root), "-c", "core.quotepath=off", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False)
    except subprocess.TimeoutExpired:
        raise RegistreErreur(f"git {args[0]} timed out") from None
    except OSError as exc:
        raise RegistreErreur(f"git unavailable: {exc}") from exc
    return res.returncode, res.stdout


def parse_rounds(corps):
    """Last valid `Review-rounds: N` trailer line of a message (git trailer convention)."""
    val = None
    for ligne in corps.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = _ROUNDS.match(ligne.strip())
        if m:
            val = int(m.group(1))  # last one wins
    return val


def _branche(sujet, corps):
    m = _BRANCHE.match(sujet)
    if m:
        return m.group(1)
    nom = None
    for ligne in corps.replace("\r", "").split("\n"):
        r = _REFS.match(ligne.strip())
        if r:
            nom = r.group(1)
    return nom


def _est_lot(sujet, corps):
    return sujet.startswith("Merge branch") or parse_rounds(corps) is not None \
        or bool(re.search(r"^review-rounds:", corps, re.IGNORECASE | re.MULTILINE))


def classer_lot(sujets):
    """'feat' if any feat commit, else 'fix' if any fix commit, else 'autre'.

    Category only: indicateur_iterations reports the numeric fix/feat ratio instead
    (1 feat + 9 fix is 'feat' here, ratio 9 there); see n_feat / n_fix.
    """
    classes = [classer(s) for s in sujets]
    if "feat" in classes:
        return "feat"
    if "fix" in classes:
        return "fix"
    return "autre"


def resoudre_depart(root, depuis):
    """Return the start sha (full), validated as an ancestor of HEAD."""
    if depuis is not None:
        if not _HEX.match(depuis):
            raise RegistreErreur(f"--depuis must be a hex sha (4-40 chars), got {depuis!r}")
        cand = depuis
    else:
        rc, _ = _git(root, ["merge-base", "--is-ancestor", DEFAUT_DEPART, "HEAD"])
        if rc == 0:
            cand = DEFAUT_DEPART
        else:
            rc, out = _git(root, ["log", "--first-parent", "--merges", "--reverse",
                                  "--since=30.days.ago", "--format=%H"])
            lignes = out.split()
            if rc != 0 or not lignes:
                return None
            cand = lignes[0]
    rc, out = _git(root, ["rev-parse", "--verify", "--quiet", cand + "^{commit}"])
    if rc != 0:
        raise RegistreErreur(f"start sha {cand} not found in the repository")
    sha = out.strip()
    rc, _ = _git(root, ["merge-base", "--is-ancestor", sha, "HEAD"])
    if rc != 0:
        raise RegistreErreur(f"start sha {cand} is not an ancestor of HEAD")
    return sha


def lister_merges(root, depart):
    """First-parent merges of HEAD from `depart` (inclusive), oldest first, as raw dicts."""
    rc, _ = _git(root, ["rev-parse", "--verify", "--quiet", "HEAD"])
    if rc != 0:
        return []
    fmt = f"%H{_SEP}%P{_SEP}%aI{_SEP}%s{_SEP}%B{_FIN}"
    rc, chaine = _git(root, ["rev-list", "--first-parent", "HEAD"])
    en_chaine = depart in chaine.split()
    rc, out = _git(root, ["log", "--first-parent", "--merges", "--reverse",
                          f"--format={fmt}", f"{depart}..HEAD"])
    if rc != 0:
        raise RegistreErreur("git log failed")
    blocs = [b for b in out.split(_FIN) if b.strip()]
    if en_chaine:
        rc, un = _git(root, ["log", "-1", "--merges", f"--format={fmt}", depart])
        blocs = [b for b in un.split(_FIN) if b.strip()] + blocs
    merges = []
    for b in blocs:
        champs = b.lstrip("\n").split(_SEP)
        if len(champs) < _NB_CHAMPS_MIN:
            continue
        sha, parents, date, sujet, corps = champs[0], champs[1].split(), champs[2], \
            champs[3], _SEP.join(champs[4:])
        merges.append({"sha": sha, "parents": parents, "date": date, "sujet": sujet,
                       "corps": corps})
    return merges


def _fenetre(root, p1, p2):
    rc, out = _git(root, ["log", f"{p1}..{p2}", "--no-merges", f"--format=%aI{_SEP}%s"])
    dates, sujets = [], []
    for ligne in out.splitlines() if rc == 0 else []:
        d, _, s = ligne.partition(_SEP)
        sujets.append(s)
        with contextlib.suppress(ValueError):
            dates.append(datetime.fromisoformat(d))
    return (min(dates) if dates else None), sujets


def mesurer_usage(chemin, debut, fin, debut_exclu=False):
    """(agents, tokens_facturables) over the window by streaming usage.jsonl; None if unknown.

    Window: [debut, fin], or (debut, fin] when `debut_exclu` (partition of time between lots).
    """
    if debut is None or fin is None:
        return None, None
    agents = tokens = 0
    dernier = None  # newest timestamp seen: a log that stops before the window proves nothing
    try:
        with open(chemin, encoding="utf-8", errors="replace") as fh:
            for ligne in fh:
                try:
                    ev = json.loads(ligne)
                    ts = datetime.fromisoformat(ev["ts"])
                    if ts.tzinfo is None:
                        continue
                except (ValueError, KeyError, TypeError):
                    continue
                if dernier is None or ts > dernier:
                    dernier = ts
                if not (debut < ts if debut_exclu else debut <= ts) or not ts <= fin:
                    continue
                if ev.get("tool") == "Agent":
                    agents += 1
                if ev.get("event") == "subagent-stop":
                    det = ev.get("jetons_detail")
                    if isinstance(det, dict):
                        for cle in ("input", "output", "cache_creation"):
                            v = det.get(cle)
                            if isinstance(v, int) and not isinstance(v, bool):
                                tokens += v
    except OSError:
        return None, None
    if dernier is None or dernier < debut or (debut_exclu and dernier == debut):
        return None, None
    return agents, tokens


def construire(root, depart, usage):
    """Registry rows (oldest first) for the lots from `depart`."""
    lignes = []
    precedent = None  # merge date of the previous lot: each usage event goes to ONE lot
    for m in lister_merges(root, depart):
        if len(m["parents"]) != _PARENTS_FUSION:
            print(f"registre_lots: skipping {m['sha'][:8]} ({len(m['parents'])} parents)",
                  file=sys.stderr)
            continue
        if not _est_lot(m["sujet"], m["corps"]):
            continue
        p1, p2 = m["parents"]
        debut, sujets = _fenetre(root, p1, p2)
        rc, noms = _git(root, ["diff", "--name-only", p1, m["sha"]])
        try:
            fin = datetime.fromisoformat(m["date"])
        except ValueError:
            fin = None
        if precedent is not None and fin is not None:
            agents, tokens = mesurer_usage(usage, precedent, fin, debut_exclu=True)
        else:  # first lot of the run: window opens at its oldest branch commit
            agents, tokens = mesurer_usage(usage, debut, fin)
        if fin is not None:
            precedent = fin
        lignes.append({
            "sha": m["sha"], "date": m["date"], "branche": _branche(m["sujet"], m["corps"]),
            "sujet": m["sujet"], "review_rounds": parse_rounds(m["corps"]),
            "fichiers": len([n for n in noms.splitlines() if n]) if rc == 0 else None,
            "fix_feat": classer_lot(sujets),
            "n_feat": sum(1 for x in sujets if classer(x) == "feat"),
            "n_fix": sum(1 for x in sujets if classer(x) == "fix"), "agents": agents,
            "tokens_facturables": tokens, "source_version": SOURCE_VERSION})
    return lignes


def lire_registre(chemin):
    """Rows already registered (corrupt lines are ignored, never rewritten)."""
    # Story 12.4 (AC12.4.3): hostile input. Oversized line, NUL, integer of more than
    # _MAX_CHIFFRES digits, NaN/Infinity: line skipped. Non UTF-8 file: typed RegistreErreur.
    lignes = []
    try:
        with open(chemin, encoding="utf-8") as fh:
            for ligne in fh:
                if len(ligne) > _MAX_LIGNE or "\x00" in ligne:
                    continue
                try:
                    obj = json.loads(ligne, parse_int=_entier_borne, parse_constant=_refus)
                except (ValueError, RecursionError):
                    continue
                if isinstance(obj, dict) and "sha" in obj:
                    lignes.append(obj)
    except FileNotFoundError:
        pass
    except (OSError, UnicodeDecodeError) as exc:
        raise RegistreErreur(f"cannot read {chemin}: {exc}") from exc
    return lignes


_MAX_LIGNE = 64 * 1024
_MAX_CHIFFRES = 18


def _entier_borne(txt):
    if len(txt.lstrip("-")) > _MAX_CHIFFRES:
        raise ValueError("integer out of bounds")
    return int(txt)


def _refus(nom):
    raise ValueError(f"non-JSON constant {nom}")


def ajouter(chemin, nouvelles):
    """Append rows whose sha is not yet registered; return the number appended."""
    connus = {x["sha"] for x in lire_registre(chemin)}
    a_ecrire = [x for x in nouvelles if x["sha"] not in connus]  # idempotence guard
    if not a_ecrire:
        return 0
    texte = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in a_ecrire)
    try:
        prefixe = ""
        if os.path.exists(chemin) and os.path.getsize(chemin) > 0:
            with open(chemin, "rb") as fh:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    prefixe = "\n"
        with open(chemin, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(prefixe + texte)
    except OSError as exc:
        raise RegistreErreur(f"cannot write {chemin}: {exc}") from exc
    return len(a_ecrire)


def table(lignes):
    """Comparison table (text) of registry rows."""
    n = len(lignes)
    # story 21.7: comparable count (distinct sha) printed FIRST, no gain verdict below the target.
    k = compter_lots_comparables(lignes)
    sortie = [f"Comparable lots: {k}/{CIBLE_LOTS}"]
    if k < CIBLE_LOTS:
        sortie.append(f"GAIN VERDICT REFUSED: {k} comparable lot(s) < {CIBLE_LOTS}; "
                      "no gain can be claimed from this table.")
    sortie.append(f"Lot registry: {n}/{CIBLE_LOTS} lots")
    if n >= CIBLE_LOTS:
        sortie.append(f"STOP RULE: {CIBLE_LOTS} lots reached - comparison table below.")
    else:
        sortie.append(f"{CIBLE_LOTS - n} lot(s) missing before the comparison is complete.")
    sortie.append("sha      date        rounds  files  type   agents  tokens")
    for x in lignes:
        def v(k, x=x):
            return "-" if x.get(k) is None else str(x[k])
        sortie.append(f"{x['sha'][:8]} {str(x.get('date'))[:10]}  {v('review_rounds'):>6}  "
                      f"{v('fichiers'):>5}  {str(x.get('fix_feat')):<5}  {v('agents'):>6}  "
                      f"{v('tokens_facturables')}")
    sortie.append("Activation of any mode remains the user's decision (TODO.md "
                  "preconditions 1-6); this command activates nothing.")
    return "\n".join(sortie)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--depuis", help="start sha (hex, inclusive, ancestor of HEAD)")
    ap.add_argument("--sortie", default=os.environ.get("REGISTRE_LOTS_SORTIE"),
                    help="output JSONL (env REGISTRE_LOTS_SORTIE)")
    ap.add_argument("--usage", default=os.environ.get("REGISTRE_LOTS_USAGE"),
                    help="usage.jsonl path (env REGISTRE_LOTS_USAGE)")
    ap.add_argument("--repo", default=str(ROOT), help="git repository (default: this one)")
    ap.add_argument("--comparer", action="store_true", help="print the comparison table")
    a = ap.parse_args(argv)
    sortie = Path(a.sortie) if a.sortie else SORTIE_DEFAUT
    usage = Path(a.usage) if a.usage else USAGE_DEFAUT
    try:
        depart = resoudre_depart(a.repo, a.depuis)
        lignes = construire(a.repo, depart, usage) if depart else []
        ajoutees = ajouter(sortie, lignes)
    except RegistreErreur as exc:
        print(f"registre_lots: {exc}", file=sys.stderr)
        return 2
    if a.comparer:
        # only the lots of this range, in the registry's order
        shas = {x["sha"] for x in lignes}
        print(table([x for x in lire_registre(sortie) if x["sha"] in shas]))
    else:
        print(f"registre_lots: {len(lignes)} lot(s) seen, {ajoutees} appended to {sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
