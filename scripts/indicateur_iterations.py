"""Iteration indicator for dev lots: fix commits per feat commit, and review rounds per lot.

Usage: py scripts/indicateur_iterations.py [--depuis REV] [--derniers N] [--json]

A lot is one first-parent merge of the hub history; its commits are `parent1..parent2`
(merges of main into a branch are skipped: their range is inflated). Per lot:
  feat    - commits whose subject starts with `feat`
  fix     - commits whose subject starts with `fix` or `revert`
  ratio   - fix / feat, only for lots with at least one feat (None otherwise)
  rounds  - the `Review-rounds: N` trailer of the merge commit when present (measured),
            else None. `revue_citee` counts subjects naming a review (proxy, not a count of
            rounds: review sub-agents leave no commit).
Summary: median / p90 of the ratio, share of lots with a fix, rounds coverage.
Decision rule (set 2026-10-24): baseline = `--derniers 20` at the freeze commit; measure the 20
lots merged after it; the upstream controls are removed if the median ratio does not drop by
at least 25 %.

Story 28.34 (0-token detector of rework). `--json` also gives:
  rounds    - distribution of `Review-rounds` per merge; merges without the trailer and merges
              with an invalid one (non-integer value, or the trailer given more than once) are
              counted apart, never as 0; median and per ISO week. A suffixed value such as
              `0 (T0)` is `invalide`, as for the strict gate (scripts/livrer_lot.py:192).
  voix      - (`--rapports-voix GLOB...`) share of review-voice findings marked
              `anticipé : oui` (already named by the writer's report), per lot and per severity
              class; a finding is a line `- **P<n>`, `### P<n>` or `1. **P<n>`; unmarked or
              contradictory findings are counted apart, never as anticipated; table rows are
              `constats_hors_format`; any other line opening on a severity makes `sans_marque` a
              floor (`sans_marque_plancher`); an unclosed fence is counted (`bloc_non_ferme`).
  runs      - (`--runs PATH`, default AGENT_ORCHESTRATION_RUNS or the hub journal) share of
              `partiel` lines carrying a `cause_partiel` among those written since
              log_run.CAUSE_PARTIEL_DEPUIS (older ones: `partiel_avant_exigence`); rattrapage
              lines without `resultat` are counted apart, never as `partiel`; per ISO week.
A share over fewer than tableau_amelioration.N_MIN items reads `non mesurable : n=<N>`.
"""
import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
import statistics
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_REVUE = re.compile(r"review|revue|round|adversar", re.IGNORECASE)
_ROUNDS = re.compile(r"^Review-rounds:\s*(\d+)\s*$", re.MULTILINE)
_ROUNDS_TOUS = re.compile(r"^review-rounds:(.*)$", re.MULTILINE | re.IGNORECASE)
_SEP = "\x1f"
PARENTS_FUSION = 2  # a lot is a merge commit with exactly two parents
# Journal field names, locked equal to log_run.py by a test (log_run is only loaded lazily, for
# CAUSE_PARTIEL_DEPUIS: the kit ships this script to targets that may lack it).
CHAMP_CAUSE_PARTIEL = "cause_partiel"
CHAMP_RATTRAPAGE = "rattrapage"
# A finding starts with `- **P<n>`, a title `### P<n>` or a numbered item `1. **P<n>` / `1) P<n>`.
_CONSTAT = re.compile(r"^\s*(?:[-*]\s+\*\*|#{1,6}\s+(?:\*\*)?|\d+[.)]\s+(?:\*\*)?)(P[1-3])(?![0-9])")
# Any other line opening on a severity: not parsed, so `sans_marque` becomes a floor.
_LIGNE_P = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+|>\s*)?(?:\*\*|__|\*|_)?\s*`?P[1-3](?![0-9])")
_CELLULE_P = re.compile(r"^\s*(?:\*\*)?P[1-3](?![0-9])")
_TITRE = re.compile(r"^\s*#")
_MARQUE = re.compile(r"(?<![a-z])anticipe\W{0,3}:\W{0,3}(oui|non)(?![a-z])")
_LOT = re.compile(r"(?<![A-Za-z0-9])(s-[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")


def _git(args, root=ROOT):
    """Run git and return stdout, or None on failure."""
    res = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=120, check=False)
    return res.stdout if res.returncode == 0 else None


def classer(sujet):
    """Return 'feat', 'fix' or 'autre' for a commit subject."""
    s = sujet.strip().lower()
    if s.startswith("feat"):
        return "feat"
    if s.startswith(("fix", "revert")):
        return "fix"
    return "autre"


def lire_rounds(corps):
    """(value|None, status) of the `Review-rounds` trailer of a merge body: `mesure`, `absent`,
    or `invalide` (non-integer value, or the trailer given more than once: ambiguous)."""
    valeurs = [v.strip() for v in _ROUNDS_TOUS.findall(corps or "")]
    if not valeurs:
        return None, "absent"
    if len(valeurs) > 1 or not re.fullmatch(r"[0-9]+", valeurs[0]):
        return None, "invalide"
    return int(valeurs[0]), "mesure"


def mesurer_lot(sujets, corps_merge=""):
    """Metrics of one lot from the subjects of its commits and the merge commit body."""
    feat = sum(1 for s in sujets if classer(s) == "feat")
    fix = sum(1 for s in sujets if classer(s) == "fix")
    rounds, statut = lire_rounds(corps_merge)
    return {"commits": len(sujets), "feat": feat, "fix": fix,
            "ratio": round(fix / feat, 3) if feat else None,
            "revue_citee": sum(1 for s in sujets if _REVUE.search(s)),
            "rounds": rounds, "rounds_statut": statut}


def lister_lots(root=ROOT, depuis=None, derniers=None):
    """Lots (first-parent merges) as dicts, oldest last in git order; main-into merges skipped."""
    args = ["log", "--first-parent", "--merges", f"--format=%H{_SEP}%P{_SEP}%cI{_SEP}%s"]
    if depuis:
        args.append(f"{depuis}..HEAD")
    if derniers:
        args.append(f"-{int(derniers) * 2}")
    sortie = _git(args, root)
    if sortie is None:
        raise RuntimeError("git log failed")
    lots = []
    for ligne in sortie.splitlines():
        sha, parents, date, sujet = (ligne.split(_SEP, 3) + ["", "", ""])[:4]
        p = parents.split()
        if len(p) != PARENTS_FUSION or re.search(r"merge branch '(main|master)'", sujet, re.IGNORECASE):
            continue
        sujets = (_git(["log", f"{p[0]}..{p[1]}", "--no-merges", "--format=%s"], root) or "")
        corps = _git(["log", "-1", "--format=%b", sha], root) or ""
        lot = mesurer_lot([s for s in sujets.splitlines() if s], corps)
        lot.update({"merge": sha[:8], "sujet": sujet, "date": date})
        lots.append(lot)
    return lots[: int(derniers)] if derniers else lots


def resume(lots):
    """Summary of a list of lots; None-valued fields when there is nothing to measure."""
    ratios = sorted(x["ratio"] for x in lots if x["ratio"] is not None)
    rounds = [x["rounds"] for x in lots if x["rounds"] is not None]
    p90 = ratios[min(len(ratios) - 1, int(0.9 * len(ratios)))] if ratios else None
    return {"lots": len(lots), "lots_avec_feat": len(ratios),
            "ratio_mediane": statistics.median(ratios) if ratios else None,
            "ratio_p90": p90,
            "part_avec_fix": round(sum(1 for x in lots if x["fix"]) / len(lots), 3)
            if lots else None,
            "rounds_renseignes": len(rounds),
            "rounds_moyenne": round(statistics.mean(rounds), 2) if rounds else None,
            "rounds_mediane": statistics.median(rounds) if rounds else None,
            "rounds_distribution": {str(k): v for k, v in sorted(Counter(rounds).items())},
            "fusions_sans_trailer": sum(1 for x in lots if x.get("rounds_statut") == "absent"),
            "fusions_trailer_invalide": sum(1 for x in lots if x.get("rounds_statut") == "invalide"),
            "rounds_par_semaine": _rounds_par_semaine(lots)}


def _semaine(ts):
    """ISO week `YYYY-Www` of a timestamp string, None when unreadable."""
    try:
        an, sem, _ = datetime.date.fromisoformat(str(ts or "")[:10]).isocalendar()
    except ValueError:
        return None
    return f"{an}-W{sem:02d}"


def _rounds_par_semaine(lots):
    groupes = defaultdict(list)
    for x in lots:
        sem = _semaine(x.get("date"))
        if sem:
            groupes[sem].append(x)
    out = {}
    for sem in sorted(groupes):
        g = groupes[sem]
        r = [x["rounds"] for x in g if x["rounds"] is not None]
        out[sem] = {"fusions": len(g), "rounds_mediane": statistics.median(r) if r else None,
                    "sans_trailer": sum(1 for x in g if x.get("rounds_statut") == "absent"),
                    "invalide": sum(1 for x in g if x.get("rounds_statut") == "invalide")}
    return out


_DEFAUT = object()


def _n_min():
    """tableau_amelioration.N_MIN, imported (never redefined); None when the module is absent
    (the kit ships this script to targets without it)."""
    ici = str(Path(__file__).resolve().parent)
    if ici not in sys.path:
        sys.path.insert(0, ici)
    try:
        from tableau_amelioration import N_MIN
    except ImportError:
        return None
    return N_MIN


def _part(num, n, n_min):
    """num / n rounded, or `non mesurable : n=<N>` under N_MIN (tableau_amelioration rule)."""
    if n_min is None:
        return "non mesurable : N_MIN absent (scripts/tableau_amelioration.py)"
    if n < n_min:
        return f"non mesurable : n={n}"
    return round(num / n, 3)


def _normaliser(texte):
    """Casefolded text without accents (NFKD also maps no-break spaces to spaces)."""
    t = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def lot_du_rapport(chemin, texte):
    """Lot of a voice report: the first `s-<name>` of its title line, else its directory name."""
    for ligne in texte.splitlines()[:5]:
        if _TITRE.match(ligne):
            m = _LOT.search(ligne)
            if m:
                return m.group(1)
            break
    return Path(chemin).parent.name


def _lignes_de_code(lignes):
    """(indices of fenced lines, unclosed fence count). A fence opens on ``` or ~~~ and closes on
    the same character; an unclosed fence is counted and dropped, so what follows is parsed."""
    code, non_fermes, debut = set(), 0, 0
    while True:
        ouverture, car = None, None
        for i in range(debut, len(lignes)):
            s = lignes[i].lstrip()
            if ouverture is None:
                if s.startswith(("```", "~~~")):
                    ouverture, car = i, s[0]
            elif s.startswith(car * 3):
                code.update(range(ouverture, i + 1))
                ouverture = None
        if ouverture is None:
            return code, non_fermes
        non_fermes += 1
        debut = ouverture + 1


def _ligne_tableau_p(ligne):
    """True for a table row with a cell opening on a severity (`| P2 | ... |`)."""
    s = ligne.strip()
    return s.startswith("|") and any(_CELLULE_P.match(c) for c in s.strip("|").split("|"))


def analyser_rapport(texte):
    """([(class P1|P2|P3, mark)], extras) of a voice report; mark is `oui`, `non`, `ambigue`
    (both given) or None (no mark). A finding runs from its line (see _CONSTAT) to the next
    finding or heading; fenced lines are ignored. extras counts `hors_format` (table rows, never
    `sans_marque`), `non_reconnues` (other lines opening on a severity) and `bloc_non_ferme`."""
    lignes = texte.splitlines()
    code, non_fermes = _lignes_de_code(lignes)
    extras = Counter(bloc_non_ferme=non_fermes)
    constats, courant = [], None

    def clore():
        if courant is not None:
            vals = set(courant[1])
            constats.append((courant[0], vals.pop() if len(vals) == 1
                             else ("ambigue" if vals else None)))

    for i, ligne in enumerate(lignes):
        if i in code:
            continue
        m = _CONSTAT.match(ligne)
        if m:
            clore()
            courant = [m.group(1), []]
        elif _ligne_tableau_p(ligne):
            clore()
            courant = None
            extras["hors_format"] += 1
        elif _TITRE.match(ligne) or _LIGNE_P.match(ligne):
            if not _TITRE.match(ligne):
                extras["non_reconnues"] += 1
            clore()
            courant = None
        if courant is not None:
            courant[1].extend(_MARQUE.findall(_normaliser(ligne)))
    clore()
    return constats, extras


def constats_du_rapport(texte):
    """[(class, mark)] of a voice report (see analyser_rapport)."""
    return analyser_rapport(texte)[0]


def mesurer_voix(chemins, n_min=_DEFAUT):
    """Share of findings marked `anticipé : oui`, global, per lot and per class (AC28.34.2)."""
    n_min = _n_min() if n_min is _DEFAUT else n_min
    tout, par_lot, par_classe = Counter(), defaultdict(Counter), defaultdict(Counter)
    rapports, extras = 0, Counter()
    for chemin in chemins:
        try:
            texte = Path(chemin).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rapports += 1
        lot = lot_du_rapport(chemin, texte)
        constats, ex = analyser_rapport(texte)
        extras.update(ex)
        for classe, marque in constats:
            cle = marque or "sans_marque"
            for c in (tout, par_lot[lot], par_classe[classe]):
                c[cle] += 1

    def bloc(c):
        return {"oui": c["oui"], "non": c["non"], "sans_marque": c["sans_marque"],
                "part_anticipee": _part(c["oui"], c["oui"] + c["non"], n_min)}

    return {"rapports": rapports, "constats": sum(tout.values()),
            "sans_marque": tout["sans_marque"], "marque_ambigue": tout["ambigue"],
            "constats_hors_format": extras["hors_format"],
            "lignes_p_non_reconnues": extras["non_reconnues"],
            "sans_marque_plancher": extras["non_reconnues"] > 0,
            "bloc_non_ferme": extras["bloc_non_ferme"],
            "global": bloc(tout), "par_lot": {k: bloc(par_lot[k]) for k in sorted(par_lot)},
            "par_classe": {k: bloc(par_classe[k]) for k in sorted(par_classe)}}


def chemin_runs():
    """Journal read by default: AGENT_ORCHESTRATION_RUNS (as log_run.py), else the hub one."""
    return os.environ.get("AGENT_ORCHESTRATION_RUNS") or str(
        ROOT / ".claude" / "orchestration" / "runs.jsonl")


def lire_runs(chemin):
    """(dict lines, unreadable line count) of a runs.jsonl; a missing journal is ([], 0)."""
    try:
        fh = open(chemin, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return [], 0
    lignes, illisibles = [], 0
    with fh:
        for brut in fh:
            if not brut.strip():
                continue
            try:
                r = json.loads(brut)
            except ValueError:
                illisibles += 1
                continue
            if isinstance(r, dict):
                lignes.append(r)
            else:
                illisibles += 1
    return lignes, illisibles


def _date_exigence():
    """log_run.CAUSE_PARTIEL_DEPUIS, imported lazily from the journal module of this repository
    (never redefined); None when absent (a kit target may ship this script without it)."""
    chemin = ROOT / ".claude" / "orchestration" / "log_run.py"
    if not chemin.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_log_run_indicateur", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception:  # noqa: BLE001 - a broken journal module must not crash the measure
        return None
    depuis = getattr(mod, "CAUSE_PARTIEL_DEPUIS", None)
    return depuis if isinstance(depuis, datetime.date) else None


def _avant_exigence(ts, depuis):
    """Same rule as log_run.ligne_anterieure_cause_partiel: ts before `depuis`, absent or
    unreadable = written before the rule (locked by a test)."""
    try:
        quand = datetime.date.fromisoformat(str(ts or "")[:10])
    except ValueError:
        return True
    return quand < depuis


def _compter_run(r, depuis=None):
    c = Counter()
    if r.get("resultat") == "partiel":
        c["partiel"] += 1
        cause = r.get(CHAMP_CAUSE_PARTIEL)
        if depuis is not None and _avant_exigence(r.get("ts"), depuis):
            c["partiel_avant_exigence"] += 1
        else:
            c["partiel_soumis"] += 1
            if isinstance(cause, str) and cause.strip():
                c["partiel_avec_cause"] += 1
    if r.get(CHAMP_RATTRAPAGE) is True and r.get("resultat") in (None, ""):
        c["rattrapage_sans_resultat"] += 1
    return c


def mesurer_runs(lu, n_min=_DEFAUT):
    """Share of `partiel` lines carrying a cause among those written under the rule (lines before
    log_run.CAUSE_PARTIEL_DEPUIS reported apart); rattrapage lines without `resultat` apart."""
    n_min = _n_min() if n_min is _DEFAUT else n_min
    depuis = _date_exigence()
    lignes, illisibles = lu
    tout, semaines = Counter(), defaultdict(Counter)
    for r in lignes:
        c = _compter_run(r, depuis)
        tout.update(c)
        sem = _semaine(r.get("ts"))
        if sem and c:
            semaines[sem].update(c)
    cles = ("partiel", "partiel_avant_exigence", "partiel_avec_cause", "rattrapage_sans_resultat")
    part = ("non mesurable : date absente" if depuis is None
            else _part(tout["partiel_avec_cause"], tout["partiel_soumis"], n_min))
    return {"lignes": len(lignes), "illisibles": illisibles, "partiel": tout["partiel"],
            "exigence_depuis": depuis.isoformat() if depuis else None,
            "partiel_avant_exigence": tout["partiel_avant_exigence"] if depuis else None,
            "partiel_avec_cause": tout["partiel_avec_cause"],
            "partiel_sans_cause": tout["partiel_soumis"] - tout["partiel_avec_cause"],
            "part_partiel_avec_cause": part,
            "rattrapage_sans_resultat": tout["rattrapage_sans_resultat"],
            "par_semaine": {s: {k: semaines[s][k] for k in cles} for s in sorted(semaines)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--depuis", help="only lots merged after this revision")
    ap.add_argument("--derniers", type=int, help="only the N most recent lots")
    ap.add_argument("--rapports-voix", nargs="+", metavar="GLOB",
                    help="review-voice reports to read (e.g. C:/tmp/voix*/rapport.md)")
    ap.add_argument("--runs", help="runs.jsonl to read (default: AGENT_ORCHESTRATION_RUNS or hub)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        lots = lister_lots(root=ROOT, depuis=a.depuis, derniers=a.derniers)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"indicateur_iterations: {exc}", file=sys.stderr)
        return 2
    res = resume(lots)
    chemins = sorted({p for g in (a.rapports_voix or []) for p in glob.glob(g, recursive=True)})
    voix = mesurer_voix(chemins)
    runs = mesurer_runs(lire_runs(a.runs or chemin_runs()))
    if a.json:
        print(json.dumps({"resume": res, "lots": lots, "voix": voix, "runs": runs},
                         ensure_ascii=False, indent=1))
    else:
        for k, v in res.items():
            print(f"{k}: {v}")
        print(f"voix: {voix['constats']} constat(s), sans marque {voix['sans_marque']}, "
              f"part anticipee {voix['global']['part_anticipee']}")
        print(f"runs: {runs['partiel']} partiel, avec cause {runs['part_partiel_avec_cause']}, "
              f"rattrapage sans resultat {runs['rattrapage_sans_resultat']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
