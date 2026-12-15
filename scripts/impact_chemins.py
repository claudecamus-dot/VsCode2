"""Link each changed path to the checks and regenerations that depend on it (stories 19.28, s-impact).

0 token, stdlib only, advisory by default. Usage (from the repo root):

  py scripts/impact_chemins.py --base <sha>          # reads `git diff --name-only <sha>`
  py scripts/impact_chemins.py --chemins a.py b.md   # explicit paths, no git
  py scripts/impact_chemins.py --base <sha> --bloquant                 # exit 3 while a suite is unproven
  py scripts/impact_chemins.py --base <sha> --executer <lot> --bloquant  # replay them, exit 0 only if green

For every changed path it prints `<path> -> <command>`, one command per line:
- the commands of every rule of the versioned table `scripts/chemins_dependances.json`
  whose glob matches the path (fnmatch: `*` also crosses `/`);
- for a code path, the suites given by the non-regression clause of the briefs
  (`grep -rl "<basename>" tests/`, here the file name or an import of the module searched in
  `tests/**/*.py`, never the bare stem as a substring: story 24.14), bounded by
  `MAX_SUITES`; the rest is counted, never listed. A modified suite lists itself first.
  In `--base` mode a `.py` cited by more than `SEUIL_SYMBOLES` suites is selected by symbol
  (story 24.14, AC24.14.1): only the suites that use a top-level def/class the diff changed,
  and every suite on a doubt (module-level change, removed symbol, dynamic access...);
- for a corpus path (s-impact: any file that is neither code (`CODE_SUFFIXES`) nor a binary
  (`BINAIRES_SUFFIXES`): a skill, a reference, a template, a prompt, a fixture, any `.md` or data
  file a test reads), the suites that cite its name (`suites_corpus`; a directory: the suites that
  cite its path). The 2026-12-11 split of an orchestrator SKILL.md was replayed on ONE test while
  84 test files cite SKILL.md: the 30 reds waited 8 h 28 for the full gate (analysis of 2026-12-13,
  class B). Recall comes first (the name is searched case-insensitively, in code or comment, never
  as part of a longer name), so a very common name (SKILL.md, README.md) lists many suites: that
  is the point. The tests are read ONCE per call (`IndiceTests`), whatever the number of paths;
- a generated data file (`est_genere`: state.json, arbitrages.json, wiki.html, snapshots.jsonl, the
  daily journals... the "Donnees generees" list of the hub CLAUDE.md) selects nothing by name: it
  is regenerated, not edited, and a dirty tree full of it printed 117 commands (measured 2026-12-13);
- a "sweeper" test (`suites_balayeurs`): a suite that lists a directory by a literal glob
  (`scripts/*.py`, `"hooks", "*.py"` in an `os.path.join`) is selected by every changed file of that
  directory whose name matches the glob (a closure or a lint test that reads every script);
- a test helper (`tests/helpers/x.py`, `tests/_x.py`) is not a suite: it is resolved to the suites
  that import or cite it (`resoudre_non_suites`); a `conftest.py`, or a helper no suite imports,
  cannot be resolved and is UNPROVEN (exit 3 under `--bloquant`).

Known limits of the citation rule. It is a name search, not a data-flow analysis, so recall comes first
and precision is paid in replays. Measured 2026-12-13 on the commit of the SKILL.md split (a1a17733,
12 changed paths) against the 877 test files of the tree: recall 21/21 of the suites that went red,
152 suites designated, so a precision of 21/152 = 13.8 % (160 before the generated-data exclusion). The
review T2 measured 1 true suite among 23 designated (4 %) for a deck regeneration (not reproduced here). It does not find:
- a path built by concatenation (`"SKI" + "LL.md"`, `Path(d) / (stem + ".md")`, an f-string whose
  name is a variable) never contains the file name: the suite is not found;
- a test source encoded UTF-16 or any non-UTF-8 text is read with `errors="replace"`: its names are
  not found (the old reading did the same);
- a glob on a directory held in a variable (`DIR.glob("*.py")`) names no directory: not found;
- a generated data file (`est_genere`) selects nothing, even a suite that reads it by name.

Default behaviour (no flag): it never runs a check, so it never prints a suite's output, and the
exit code is 0 even when something is to replay (AC19.28.4), so existing callers are unchanged.
The merge-gate flags are opt-in (the user arbitrated the blocking behaviour with the mandate of
2026-12-13, improvement plan action 1):

  --executer LOT   replay the impacted suites, ONE `py scripts/rejouer_suites.py LOT -j 1 <suite>`
                   command per test file; a suite of the queue list (`NONREG_QUEUE_FILES`) or
                   measured above `COUPURE_VOIE` goes to `py scripts/file_nonreg.py ajouter` instead
                   (one job per 100 suites, never run here). Table commands (regenerations, kit
                   check) are listed, never run; a table `py -m pytest tests/x.py` is a suite.
  --bloquant       turn the verdict into the exit code: 0 nothing to replay or every suite green;
                   1 a suite is red, timed out, refused or not launched, or `tests/` is missing from
                   the root (nothing could be selected); 3 a suite is unproven (not replayed,
                   deposited in the queue: pending is never green, same code as
                   rejouer_suites.CODE_DEPOSE; a helper or conftest no suite imports; more than
                   `--max-suites` suites). Advisory table commands never block.
  --max-suites N   global budget of distinct suites (default `MAX_SUITES_GLOBAL`): beyond it nothing
                   is replayed and the verdict is "unproven" (exit 3 under `--bloquant`).

In `--base` mode the changed set is the tracked diff WITHOUT rename detection (the old AND the new
name of a moved file) plus the untracked files (`git ls-files -o --exclude-standard`).

Without `--bloquant`, `--executer` prints its results and keeps exit 0.
"""

import argparse
import ast
import fnmatch
import importlib.util
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

MAX_SUITES = 8  # suites listed per changed path; the surplus is only counted (AC19.28.3)
MAX_SUITES_GLOBAL = 200  # distinct suites for the whole call; beyond it nothing is replayed (unproven)
CODE_SUFFIXES = (".py", ".ps1", ".js", ".sh")
# A corpus path is any file that is neither code (handled by the file-name / import rule) nor a binary
# (a test never reads its name as text) nor a backup: an exclusion, not a white list (a `.css`, a `.svg`,
# a `.prompt`, a file without suffix are read by tests too).
BINAIRES_SUFFIXES = frozenset((
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".pdf", ".zip", ".gz", ".tgz", ".bz2", ".xz",
    ".7z", ".tar", ".rar", ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".whl", ".pptx", ".ppt", ".docx",
    ".doc", ".xlsx", ".xls", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".mp3", ".mp4", ".wav", ".mov", ".avi",
    ".db", ".sqlite", ".sqlite3", ".pkl", ".bin", ".enc", ".bak", ".tmp", ".swp", ".orig", ".rej"))
# Generated data (hub CLAUDE.md "Donnees generees" + the files the scans rewrite): regenerated, never edited,
# so a name match only prints noise (a dirty tree of them gave 117 commands). Lower-case base names, and
# fnmatch globs on the lower-case posix path (`*` crosses `/`).
GENERES_NOMS = frozenset((
    "state.json", "arbitrages.json", "tokens.json", "diagnostic.json", "veille.json", "wiki.html",
    "snapshots.jsonl", "routing-hints.json", "subagent_hints.json", "budgets_classe.json",
    "routage_detecteur.json", "scan_incidents.jsonl", "runs.jsonl", "usage.jsonl", "projets-supervision.md",
    "chiffres-mesures.md", "agents-supervision.md", "evaluation-agentic.html", "manifeste.json",
    "evaluation-agentic.md"))
GENERES_MOTIFS = ("docs/wiki/index.md", "docs/wiki/history/*", "docs/journees/*", "*.echec")
TABLE_DEFAUT = Path(__file__).resolve().parent / "chemins_dependances.json"
SCRIPTS = Path(__file__).resolve().parent
CODE_ROUGE = 1  # --bloquant: a suite is red, timed out, refused or not launched
CODE_NON_PROUVE = 3  # --bloquant: a suite is not replayed or only deposited (rejouer_suites.CODE_DEPOSE)
CODE_DOUBLON = 4  # file_nonreg.CODE_DOUBLON: an identical job is already pending (still pending)
DELAI_SUITE = 160.0  # --executer: per-suite cap handed to rejouer_suites (--delai)
MARGE_PROCESSUS_S = 60.0  # outer backstop above the per-suite cap (rejouer_suites kills its own tree)
DELAI_DEPOT_S = 120.0  # file_nonreg ajouter only writes a job: bounded
LOT_FILE = 100  # suites per file_nonreg job (Windows command line)
RACINE_LOTS_DEFAUT = "C:/tmp"
LIGNES_ECHEC = 6  # lines of a red suite's replay output printed


def charger_table(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f).get("regles", [])


def commandes_table(chemin, regles):
    """Commands of every rule whose glob matches the path, in table order, deduplicated."""
    sortie = []
    for regle in regles:
        if fnmatch.fnmatchcase(chemin, regle["motif"]):
            for cmd in regle.get("commandes", []):
                if cmd not in sortie:
                    sortie.append(cmd)
    return sortie


def _commande_suite(rel):
    return f"py -m pytest {rel} -q --no-cov"


def motif_citation(chemin):
    """Regex: a source cites the path by its file name not glued to a longer name (`lot.py`,
    also inside a path; never `cloture_lot.py`). Story 24.14, AC24.14.2."""
    p = Path(chemin)
    return re.compile(r"(?<![\w.\-])" + re.escape(p.name) + r"(?!\w)")


_LECTEUR: list = []  # memo of the loaded reader (one slot), kept per process


def _modules_utilises():
    """rejouer_suites.modules_utilises (story 26.1, fail-closed), or None when absent (kit copy).
    Loaded by explicit path, never through sys.path / sys.modules (a homonym elsewhere must not
    answer; review T2 of story 24.14)."""
    if _LECTEUR:
        return _LECTEUR[0]
    cible = Path(__file__).resolve().parent / "rejouer_suites.py"
    lecteur = None
    if cible.is_file():
        try:
            spec = importlib.util.spec_from_file_location("_impact_chemins_rejouer_suites", cible)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            lecteur = getattr(mod, "modules_utilises", None)
        except Exception:  # noqa: BLE001  unreadable reader = old rule (doubt keeps the suite)
            lecteur = None
    _LECTEUR.append(lecteur)
    return lecteur


def _memo(utilises, cache):
    """utilises(texte) computed once per source text for one impacts() call (review T2: ~10x)."""
    if cache is None:
        return utilises

    def lire(texte):
        if texte not in cache:
            cache[texte] = utilises(texte)
        return cache[texte]
    return lire


def cite_le_chemin(chemin, texte, utilises=None):
    """True when a test source cites the path (story 24.14, AC24.14.2).

    The bare stem was searched as a substring: `lot` (for `.claude/supervision/lot.py`) matched
    271 suites through `cloture_lot`, `pilote` or the word "lot" in prose. A citation is now the
    file name (motif_citation) or, for a `.py`, the module among those the source USES by the
    same fail-closed reading as the merge gate (rejouer_suites.modules_utilises: imports,
    `import_module`, a constant naming the module). A doubt keeps the suite (review T2):
    an attribute access `x.<stem>` (module reached through another one), an import line inside
    a string literal (child process), a non-.py code file (name built by concatenation),
    an unparseable source or an absent reader all keep the old substring rule."""
    p = Path(chemin)
    if p.stem not in texte:
        return False
    if motif_citation(chemin).search(texte):
        return True
    if p.suffix != ".py":
        return True
    st = re.escape(p.stem)
    if re.search(r"\w\." + st + r"(?!\w)", texte):
        return True
    if re.search(r"^\s*(?:import|from)\s+" + st + r"(?!\w)", texte, re.MULTILINE):
        return True
    utilises = _modules_utilises() if utilises is None else utilises
    if utilises is None:
        return True
    mods = utilises(texte)
    return mods is None or p.stem in mods


_JETON_NOM = re.compile(r"(?<![\w.\-])\w[\w.\-]*\.[A-Za-z0-9]{1,8}(?!\w)")  # a file name: `SKILL.md`
_NOM_ORDINAIRE = re.compile(r"\w[\w.\-]*\.[A-Za-z0-9]{1,8}\Z")  # a name the token index can answer: `SKILL.md`
# A literal glob over a directory, in a test: `scripts/*.py`, `.claude/skills/*/SKILL.md`, `hooks/**/*.py`
# (group 1: the directory name just before the `/*`, group 2: the pattern) and the `os.path.join` form
# `"agents", "*.md"` (group 1: the directory argument, group 2: the pattern).
_GLOB_LITTERAL = re.compile(r"(?<![\w.\-])([\w.\-]+)/(\*[\w.*\-]*(?:/[\w.*\-]+)*)")
_GLOB_JOINT = re.compile(r"""["']([\w.\-]+)["']\s*,\s*["']([^"'\n]*\*[^"'\n]*)["']""")


class IndiceTests:
    """Text of every `tests/**/*.py` of a root, read ONCE (s-impact: `impacts()` used to reread all
    the tests for each path), plus lazily the index {lower-cased file name: suites citing it}.
    A name is a citation when it is not glued to a longer name (same rule as `motif_citation`),
    whatever its case (a Windows path): recall first."""

    def __init__(self, racine):
        self.textes = {}  # {relative posix path: source text}, sorted by path
        tests = Path(racine) / "tests"
        if tests.is_dir():
            try:
                fichiers = sorted(tests.rglob("*.py"))
            except OSError:
                fichiers = []
            for f in fichiers:
                try:
                    self.textes[f.relative_to(racine).as_posix()] = f.read_text(encoding="utf-8", errors="replace")
                except (OSError, ValueError):
                    continue  # an unreadable suite cites nothing (the old reading did the same)
        self._jetons = None
        self._bas = None
        self._balais = None

    def _index(self):
        if self._jetons is None:
            self._jetons = {}
            for rel, texte in self.textes.items():
                for nom in {m.group(0).lower() for m in _JETON_NOM.finditer(texte)}:
                    self._jetons.setdefault(nom, []).append(rel)
        return self._jetons

    def _minuscules(self):
        if self._bas is None:
            self._bas = {rel: texte.lower() for rel, texte in self.textes.items()}
        return self._bas

    def citant_nom(self, nom):
        """Suites citing the file name `nom`. A name of the form `stem.ext` is answered by the token
        index; any other (no suffix, a space, an exotic character, a dot file) is searched with the same
        boundary rule (never glued to a longer name) over the lower-cased texts."""
        bas = nom.lower()
        if _NOM_ORDINAIRE.match(bas):
            return list(self._index().get(bas, ()))
        motif = re.compile(r"(?<![\w.\-])" + re.escape(bas) + r"(?!\w)")
        return [rel for rel, texte in self._minuscules().items() if motif.search(texte)]

    def _balayeurs(self):
        """{directory name (lower): [(suite, glob pattern)]} for every literal glob over a directory."""
        if self._balais is None:
            self._balais = {}
            for rel, texte in self.textes.items():
                vus = set()
                for motif in (_GLOB_LITTERAL, _GLOB_JOINT):
                    for m in motif.finditer(texte):
                        dossier, patron = m.group(1).lower(), m.group(2).lower().rsplit("/", 1)[-1] or "*"
                        if (dossier, patron) not in vus:
                            vus.add((dossier, patron))
                            self._balais.setdefault(dossier, []).append((rel, patron))
        return self._balais

    def balayant(self, dossiers, nom):
        """Suites that list one of the directories `dossiers` (names, any case) by a literal glob whose
        pattern matches the file name `nom`."""
        balais, trouvees = self._balayeurs(), []
        for d in dict.fromkeys(x.lower() for x in dossiers):
            for rel, patron in balais.get(d, ()):
                if rel not in trouvees and fnmatch.fnmatchcase(nom.lower(), patron):
                    trouvees.append(rel)
        return sorted(trouvees)

    def citant_dossier(self, dossier):
        """Suites citing the directory path (`/` separators, any case)."""
        bas = dossier.lower()
        return [rel for rel, texte in self._minuscules().items() if bas in texte]


def _indice(racine, cache):
    """The IndiceTests of `racine`, built once per `cache` (one impacts() call)."""
    if cache is None:
        return IndiceTests(racine)
    cle = ("indice-tests", str(racine))  # a tuple: never collides with the text keys of _memo
    if cle not in cache:
        cache[cle] = IndiceTests(racine)
    return cache[cle]


def suites_par_nom_de_base(chemin, racine, cache=None):
    """Test files under tests/ citing the path (cite_le_chemin); a modified suite comes first.
    `cache` (dict) memoises the tests text and the module reading of each source across the
    paths of one call."""
    p = Path(chemin)
    if p.suffix not in CODE_SUFFIXES:
        return []
    tests = Path(racine) / "tests"
    trouvees = []
    if p.parts[:1] == ("tests",) and p.name.startswith("test_") and p.suffix == ".py":
        trouvees.append(p.as_posix())
    if not tests.is_dir():
        return trouvees
    utilises = _modules_utilises()
    utilises = _memo(utilises, cache) if utilises else (lambda _t: None)
    for rel, texte in _indice(racine, cache).textes.items():
        if rel in trouvees:
            continue
        if cite_le_chemin(chemin, texte, utilises):
            trouvees.append(rel)
    return trouvees


def est_corpus(chemin):
    """True for a corpus path: any file that is neither code (CODE_SUFFIXES, the other rule) nor a
    binary or a backup (BINAIRES_SUFFIXES). A file without suffix (`LICENSE`) is a corpus path."""
    posix = chemin.replace("\\", "/")
    p = PurePosixPath(posix)
    if not p.name or posix.endswith("/"):  # empty, or a directory path (resolved by its path elsewhere)
        return False
    return p.suffix.lower() not in CODE_SUFFIXES and p.suffix.lower() not in BINAIRES_SUFFIXES


def est_genere(chemin):
    """True for a generated data file (GENERES_NOMS, GENERES_MOTIFS): it selects nothing by name."""
    posix = chemin.replace("\\", "/").lower()
    while posix.startswith("./"):
        posix = posix[2:]
    return posix.rsplit("/", 1)[-1] in GENERES_NOMS or any(fnmatch.fnmatchcase(posix, m) for m in GENERES_MOTIFS)


def _est_dossier(posix, racine):
    if posix.endswith("/"):
        return True
    try:
        return (Path(racine) / posix).is_dir()
    except (OSError, ValueError):
        return False


def suites_corpus(chemin, racine, cache=None):
    """Test files citing a corpus path by its file name (s-impact); for a directory (existing, or
    ending with `/`), the test files citing its path. Name-based on purpose: a deleted, renamed
    or not yet created file is resolved too (the 2026-12-11 split moved text out of SKILL.md).
    Never opens the corpus file itself, never follows a link."""
    posix = chemin.replace("\\", "/")
    if est_genere(posix):
        return []
    if _est_dossier(posix, racine):
        cle = posix.rstrip("/")
        return _indice(racine, cache).citant_dossier(cle) if cle else []
    if not est_corpus(posix):
        return []
    return _indice(racine, cache).citant_nom(PurePosixPath(posix).name)


def suites_balayeurs(chemin, racine, cache=None):
    """Suites that sweep the directory of `chemin` by a literal glob matching its name (a closure or a
    lint test reading every `scripts/*.py`): none for a directory or a generated data file. A glob on
    a variable (`DIR.glob("*.py")`) names no directory and is not found (documented limit)."""
    posix = chemin.replace("\\", "/")
    if posix.endswith("/") or est_genere(posix):
        return []
    p = PurePosixPath(posix)
    if not p.parent.parts or p.parent.as_posix() == ".":
        return []
    return _indice(racine, cache).balayant(p.parent.parts, p.name)


def _importeurs_de(rel, indice, utilises):
    """Test files (any `tests/**/*.py` but the file itself) that import or cite the helper `rel`."""
    return [autre for autre, texte in indice.textes.items() if autre != rel and cite_le_chemin(rel, texte, utilises)]


def resoudre_non_suites(suites, racine, cache=None):
    """`suites` with every test helper replaced by the suites that import or cite it, transitively.
    A `conftest.py` (it applies to every test under its directory) and a helper no file imports stay in
    the list as they are: `_est_suite` is False for them, which the replay reports as UNPROVEN, never
    as green (exit 0 for a corpus read only by a helper was the hole). Order: that of `suites`."""
    indice = _indice(racine, cache)
    utilises = _modules_utilises()
    utilises = _memo(utilises, cache) if utilises else (lambda _t: None)
    sortie, vus = [], set()

    def ajouter(rel, profondeur=0):
        if rel in vus:
            return
        vus.add(rel)
        if _est_suite(rel) or rel.rsplit("/", 1)[-1] == "conftest.py" or profondeur > 6:
            sortie.append(rel)
            return
        importeurs = _importeurs_de(rel, indice, utilises)
        if not importeurs:
            sortie.append(rel)
            return
        for autre in importeurs:
            ajouter(autre, profondeur + 1)
    for rel in suites:
        ajouter(rel)
    return sortie


SEUIL_SYMBOLES = 30  # a .py cited by MORE suites than this is selected by symbol (AC24.14.1)
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_DEF = re.compile(r"^(?:async\s+def|def|class)\s+(\w+)")
_ENFANT = ("run", "Popen", "check_output", "check_call", "call", "run_path", "run_module", "system", "popen")


def portees(source):
    """[(name, first line, last line)] of the top-level def/class of a module (decorators
    included), or None when the source does not parse."""
    try:
        arbre = ast.parse(source)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    sortie = []
    for n in arbre.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            debut = min([n.lineno] + [d.lineno for d in n.decorator_list])
            sortie.append((n.name, debut, n.end_lineno))
    return sortie


def _dans(spans, ligne):
    """Name of the first span holding post-change line `ligne`, or None."""
    return next((nom for nom, d, f in spans if d <= ligne <= f), None)


_NEUTRE = object()  # a blank or comment-only hunk line: it touches no symbol


def _symbole_touche(signe, corps, nouv, spans, noms):
    """Top-level symbol touched by one added ('+') or removed ('-') hunk line, `nouv` being the
    current post-change line number: _NEUTRE for a blank or comment-only line (ignored), None when
    no def/class holds it (doubt)."""
    if not corps.strip() or corps.strip().startswith("#"):
        return _NEUTRE
    if signe == "+":
        return _dans(spans, nouv)
    if corps[:1].isspace():  # removed body line: the symbol holding the line kept before it
        return _dans(spans, nouv - 1) or _dans(spans, nouv)
    d = _DEF.match(corps)
    return d.group(1) if d and d.group(1) in noms else None


def symboles_du_diff(diff, spans):
    """Top-level symbols changed by the unified diff of ONE .py module, `spans` being the
    portees() of its post-change source. None = doubt (every citing suite is kept): no hunk,
    no spans, a code line changed outside any def/class (module level), a removed decorator,
    a def/class removed or renamed. Blank and comment-only lines are ignored."""
    if not diff or not spans:
        return None
    noms = {nom for nom, _, _ in spans}
    changes, nouv, vu = set(), None, False
    for brut in diff.splitlines():
        m = _HUNK.match(brut)
        if m:
            nouv, vu = int(m.group(1)) + (1 if m.group(2) == "0" else 0), True
            continue
        if nouv is None or brut.startswith(("+++", "---", "\\")):
            continue
        signe, corps = brut[:1], brut[1:]
        if signe in (" ", ""):  # context line (an empty one when the trailing space was stripped)
            nouv += 1
            continue
        if signe not in ("+", "-"):
            continue
        nom = _symbole_touche(signe, corps, nouv, spans, noms)
        if signe == "+":
            nouv += 1
        if nom is None:
            return None
        if nom is not _NEUTRE:
            changes.add(nom)
    return changes if vu and changes else None


def _lie_import_from(n, stem, symboles, alias):
    """`from [pkg.]stem import ...` names the module; `from pkg import stem [as m]` and
    `from . import stem` bind it (added to `alias`). (named, reason): reason is set when a changed
    symbol or `*` is imported from the module."""
    lie = False
    if n.module and n.module.split(".")[-1] == stem:
        lie = True
        if any(a.name == "*" or a.name in symboles for a in n.names):
            return lie, "from-import of a changed symbol or *"
    for a in n.names:
        if a.name == stem:  # from pkg import stem [as m], from . import stem
            alias.add(a.asname or a.name)
            lie = True
    return lie, None


def _liaisons(noeuds, stem, symboles):
    """(aliases bound to module `stem`, whether an import names it, reason) read from the import
    statements, in walk order; the reason stops the reading at the first from-import of a changed
    symbol or `*`."""
    alias, lie = set(), False
    for n in noeuds:
        if isinstance(n, ast.Import):
            for a in n.names:
                if stem in a.name.split("."):
                    alias.add((a.asname or a.name).split(".")[0])
                    lie = True
        elif isinstance(n, ast.ImportFrom):
            nomme_le, raison = _lie_import_from(n, stem, symboles, alias)
            if raison is not None:
                return alias, True, raison
            lie = nomme_le or lie
    return alias, lie, None


def _nomme(expr, cite, alias, stem):
    """True when `expr` names the module: a string citing `stem`, an alias, or `<expr>.stem`."""
    return any((isinstance(m, ast.Constant) and isinstance(m.value, str) and cite.search(m.value))
               or (isinstance(m, ast.Name) and m.id in alias)
               or (isinstance(m, ast.Attribute) and m.attr == stem) for m in ast.walk(expr))


def _designe(expr, cite, alias, stem):
    """The module itself: alias, pkg.stem, sys.modules["pkg.stem"], import_module("pkg.stem")."""
    return ((isinstance(expr, ast.Name) and expr.id in alias)
            or (isinstance(expr, ast.Attribute) and expr.attr == stem)
            or (isinstance(expr, (ast.Subscript, ast.Call)) and _nomme(expr, cite, alias, stem)))


def _etendre_alias(noeuds, cite, alias, stem):
    """Grow `alias` in place: a name assigned an expression that names the module, or a function
    returning one, is an alias too (6 rounds at most)."""
    for _ in range(6):  # fixed point: spec = spec_from_file_location("stem", ...); mod = module_from_spec(spec)
        avant = len(alias)
        for n in noeuds:
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _nomme(n.value, cite, alias, stem):
                cibles = n.targets if isinstance(n, ast.Assign) else [n.target]
                for c in cibles:
                    alias.update(m.id for m in ast.walk(c) if isinstance(m, ast.Name))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name not in alias:
                if any(isinstance(r, ast.Return) and r.value is not None and _nomme(r.value, cite, alias, stem)
                       for r in ast.walk(n)):
                    alias.add(n.name)
        if len(alias) == avant:
            break


def _raison_appel(n, cite, alias, stem, symboles):
    """Reason carried by one call node, or None."""
    f = n.func
    nom = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
    args = n.args + [k.value for k in n.keywords]
    if (len(args) >= 2 and _nomme(args[0], cite, alias, stem) and isinstance(args[1], ast.Constant)
            and args[1].value in symboles):
        return f"string literal {args[1].value!r} on the module"  # getattr/setattr/monkeypatch
    if nom in ("getattr", "vars", "dir") and args and _nomme(args[0], cite, alias, stem) and (
            nom != "getattr" or len(args) < 2 or not isinstance(args[1], ast.Constant)):
        return f"dynamic {nom}() on the module"
    if nom in ("import_module", "__import__") and args and not isinstance(args[0], ast.Constant):
        return f"computed {nom}()"
    if nom.lstrip("_").endswith(_ENFANT) and any(_nomme(a, cite, alias, stem) for a in args):
        return f"module handed to {nom}()"
    return None


def _raison_noeud(n, cite, alias, stem, symboles):
    """Reason carried by one AST node of a suite (attribute, dotted string, bare name, call), or None."""
    if isinstance(n, ast.Attribute):
        if (n.attr in symboles or n.attr == "__dict__") and _designe(n.value, cite, alias, stem):
            return f"attribute {ast.unparse(n.value)}.{n.attr}"
    elif isinstance(n, ast.Constant) and isinstance(n.value, str) and cite.search(n.value) and any(
            n.value.endswith("." + s) for s in symboles):
        return f"dotted string {n.value!r}"  # monkeypatch.setattr("stem.S", ...)
    elif isinstance(n, ast.Name) and n.id in symboles:
        return f"bare name {n.id}"
    elif isinstance(n, ast.Call):
        return _raison_appel(n, cite, alias, stem, symboles)
    return None


def raison_symboles(texte, stem, symboles):
    """Why a suite may use one of the changed `symboles` of module `stem` (AC24.14.1), or None.

    A use is visible as `from stem import S`, `<alias>.S` where the alias is bound to the
    module (import, `from pkg import stem [as m]`, `from . import stem`, or an assignment / a
    function whose expression names it in a string or through another alias), `pkg.stem.S`,
    `sys.modules["pkg.stem"].S`, a string literal equal to S (getattr, monkeypatch) or a bare name
    S. A doubt keeps the suite: unparseable source, `import *`, getattr/vars/dir on an alias,
    `__dict__`, a computed import_module/__import__, the module handed to a child process,
    or no visible binding at all next to a child-process / dynamic-import marker."""
    try:
        arbre = ast.parse(texte)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return "unparseable source"
    cite = re.compile(r"(?<!\w)" + re.escape(stem) + r"(?!\w)")
    noeuds = list(ast.walk(arbre))
    alias, lie, raison = _liaisons(noeuds, stem, symboles)
    if raison is not None:
        return raison
    _etendre_alias(noeuds, cite, alias, stem)
    for n in noeuds:
        raison = _raison_noeud(n, cite, alias, stem, symboles)
        if raison is not None:
            return raison
    if not alias and not lie:
        m = re.search(r"\b(?:subprocess|Popen|sys\.executable|runpy|os\.system|import_module|__import__)\b",
                      texte)
        return f"no visible binding, marker {m.group(0)}" if m else None
    return None


def utilise_symboles(texte, stem, symboles):
    """True when raison_symboles() finds a possible use (a doubt keeps the suite)."""
    return raison_symboles(texte, stem, symboles) is not None


def _garde_main(test):
    """True for the test of `if __name__ == "__main__":` (its body does not run on import)."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    cotes = [test.left, test.comparators[0]]
    return ({c.id for c in cotes if isinstance(c, ast.Name)} == {"__name__"}
            and {c.value for c in cotes if isinstance(c, ast.Constant)} == {"__main__"})


def noms_au_niveau_module(arbre):
    """Names evaluated when the module is imported: every module-level statement (table entry,
    assignment right-hand side, call...) except the def/class bodies and the body of
    `if __name__ == "__main__":`, plus the decorators and argument defaults of the top-level
    def/class. A suite reaching such a reference (`mod.TABLE["x"]()`, a registry filled by a
    decorator) is invisible to raison_symboles()."""
    exprs = []
    for n in arbre.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            exprs += n.decorator_list + n.args.defaults + [d for d in n.args.kw_defaults if d is not None]
        elif isinstance(n, ast.ClassDef):
            exprs += n.decorator_list
        elif isinstance(n, ast.If) and _garde_main(n.test):
            exprs += n.orelse
        else:
            exprs.append(n)
    return {m.id for e in exprs for m in ast.walk(e) if isinstance(m, ast.Name)}


def appelants(source, symboles):
    """`symboles` plus every top-level def/class of the module that names one of them,
    transitively (a suite calling `g` reaches a changed helper `_f` through `g`); None (doubt)
    when the source does not parse or when one of them is referenced at module level
    (noms_au_niveau_module)."""
    try:
        arbre = ast.parse(source)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    refs = {n.name: {m.id if isinstance(m, ast.Name) else m.attr for m in ast.walk(n)
                     if isinstance(m, (ast.Name, ast.Attribute))}
            for n in arbre.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    tous, encore = set(symboles), True
    while encore:
        encore = False
        for nom, r in refs.items():
            if nom not in tous and r & tous:
                tous.add(nom)
                encore = True
    if noms_au_niveau_module(arbre) & tous:  # a module-level reference = doubt (story 24.14)
        return None
    return tous


def filtrer_par_symboles(chemin, suites, diff, spans, racine, source=None):
    """The suites of a .py cited by more than SEUIL_SYMBOLES suites, reduced to those that use
    a changed symbol (utilise_symboles); every suite when the changed symbols are a doubt."""
    p = Path(chemin)
    if p.suffix != ".py" or len(suites) <= SEUIL_SYMBOLES:
        return suites
    symboles = symboles_du_diff(diff, spans)
    if symboles and source is not None:  # callers inside the module (doubt if unparseable)
        symboles = appelants(source, symboles)
    if not symboles:
        return suites
    gardees = []
    for rel in suites:
        try:
            texte = (Path(racine) / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            gardees.append(rel)  # unreadable = doubt
            continue
        if rel == p.as_posix() or utilise_symboles(texte, p.stem, symboles):
            gardees.append(rel)
    return gardees


def diff_du_chemin(base, chemin, racine):
    """`git diff <base> -- <path>` (bounded call), or None when git fails (doubt)."""
    try:
        r = subprocess.run(["git", "diff", base, "--", chemin], cwd=racine, capture_output=True, timeout=120,
                           text=True, encoding="utf-8", errors="replace", check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def impacts_complets(chemins, regles, racine, lire_diff=None):
    """{path: (table commands, EVERY impacted suite)} for the paths that need a replay, nothing
    bounded (`impacts` applies MAX_SUITES for the listing, `--executer` replays them all).
    A code path gets its suites by the file-name / import rule, a corpus path by its name
    (suites_corpus). `lire_diff(path)` -> (diff text, portees or None) enables the symbol
    selection of a .py cited by more than SEUIL_SYMBOLES suites; None (default) keeps the
    file-name rule only. The tests are read once for the whole call."""
    res = {}
    cache = {}
    for chemin in chemins:
        cmds = commandes_table(chemin, regles)
        suites = suites_par_nom_de_base(chemin, racine, cache)
        if chemin.startswith("tests/") and chemin.endswith(".py") and chemin not in suites:
            suites.insert(0, chemin)  # a changed helper or conftest: resolved (or unproven) below
        for extra in (suites_corpus(chemin, racine, cache), suites_balayeurs(chemin, racine, cache)):
            suites += [s for s in extra if s not in suites]
        if lire_diff is not None and chemin.endswith(".py") and len(suites) > SEUIL_SYMBOLES:
            lu = lire_diff(chemin) or (None, None)
            try:
                source = (Path(racine) / chemin).read_text(encoding="utf-8", errors="replace")
            except OSError:
                source = None
            spans = lu[1] if lu[1] is not None else (portees(source) if source is not None else None)
            suites = filtrer_par_symboles(chemin, suites, lu[0], spans, racine, source if lu[1] is None else None)
        suites = resoudre_non_suites(suites, racine, cache)
        if cmds or suites:
            res[chemin] = (cmds, suites)
    return res


def plafonner(complets):
    """{path: (commands, uncounted surplus of suites)}: the listing form of impacts_complets,
    at most MAX_SUITES suites per path (AC19.28.3)."""
    res = {}
    for chemin, (table, suites) in complets.items():
        cmds = list(table)
        runnable = [s for s in suites if _est_suite(s)]
        listees = runnable[:MAX_SUITES]
        reste = len(runnable) - len(listees)
        for rel in listees:
            cmd = _commande_suite(rel)
            if cmd not in cmds:
                cmds.append(cmd)
        # a helper or conftest no suite imports: nothing to run, said once
        cmds.extend(f"UNPROVEN: {rel} is not a test_*.py suite and no suite imports it "
                    "(a conftest applies to every test under its directory)"
                    for rel in suites if not _est_suite(rel))
        if cmds or reste:
            res[chemin] = (cmds, reste)
    return res


def impacts(chemins, regles, racine, lire_diff=None):
    """{path: (commands, uncounted surplus of suites)} for the paths that need a replay.
    `lire_diff(path)` -> (diff text, portees or None) enables the symbol selection of a .py
    cited by more than SEUIL_SYMBOLES suites; None (default) keeps the file-name rule only."""
    return plafonner(impacts_complets(chemins, regles, racine, lire_diff))


_SUITE_TABLE = re.compile(r"py -m pytest (tests/\S+\.py)(?: -q)?(?: --no-cov)?\Z")


def suites_a_rejouer(complets):
    """Every suite to replay, deduplicated, in the order of the paths: the table commands that
    are a plain `py -m pytest tests/x.py` first, then the suites citing the path."""
    vus, sortie = set(), []
    for cmds, suites in complets.values():
        tires = [m.group(1) for m in map(_SUITE_TABLE.match, cmds) if m]
        for s in tires + list(suites):
            if s not in vus:
                vus.add(s)
                sortie.append(s)
    return sortie


def formater(res):
    lignes = []
    for chemin, (cmds, reste) in res.items():
        lignes.extend(f"{chemin} -> {cmd}" for cmd in cmds)
        if reste:
            lignes.append(f"{chemin} -> (+{reste} suite(s) not listed, bound MAX_SUITES={MAX_SUITES})")
    return lignes


def chemins_du_diff(base, racine):
    """Paths changed against `base`: the tracked diff WITHOUT rename detection (`--no-renames`: a moved
    file gives its old AND its new name) plus the untracked files (`git ls-files -o --exclude-standard`,
    a new file is not in `git diff`). NUL-separated and never quoted (`core.quotepath=off` + `-z`), so a
    non-ASCII name (`caf\\303\\251.md` otherwise) or one with a space is the real name."""
    noms = []
    for argv in (["git", "-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", "-z", base, "--"],
                 ["git", "-c", "core.quotepath=off", "ls-files", "-o", "--exclude-standard", "-z"]):
        r = subprocess.run(argv, cwd=racine, capture_output=True, timeout=120, check=False, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or f"git {argv[3]} exit {r.returncode}")
        noms += [nom for nom in r.stdout.decode("utf-8", "replace").split("\0") if nom.strip() and nom not in noms]
    return noms


def graphe_imports(racine):
    """{module: modules of scripts/ it depends on} (story 24.20): an `import X` / `from X import`
    or a string literal naming `X.py` (a module loaded by path, e.g. spec_from_file_location).
    Static parse only (ast), never an import; an unreadable file has no edge."""
    dossier = Path(racine) / "scripts"
    modules = {p.stem: p for p in dossier.glob("*.py")}
    graphe = {}
    for nom, p in modules.items():
        deps = set()
        try:
            arbre = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError, ValueError, MemoryError, RecursionError):
            graphe[nom] = deps
            continue
        for n in ast.walk(arbre):
            if isinstance(n, ast.Import):
                deps.update(a.name.split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                deps.add(n.module.split(".")[0])
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.endswith(".py"):
                deps.add(n.value.replace("\\", "/").rsplit("/", 1)[-1][:-3])
        deps.discard(nom)
        graphe[nom] = deps & modules.keys()
    return graphe


def importeurs(chemins, racine, graphe=None):
    """Modules of scripts/ that depend, directly or transitively, on a changed scripts/*.py
    (reverse closure of graphe_imports), the changed modules themselves excluded."""
    graphe = graphe_imports(racine) if graphe is None else graphe
    inverse = {}
    for m, deps in graphe.items():
        for d in deps:
            inverse.setdefault(d, set()).add(m)
    depart = {c.replace("\\", "/").rsplit("/", 1)[-1][:-3] for c in chemins
              if c.replace("\\", "/").startswith("scripts/") and c.endswith(".py") and c.count("/") == 1}
    vus, pile = set(), list(depart)
    while pile:
        for m in inverse.get(pile.pop(), ()):
            if m not in vus:
                vus.add(m)
                pile.append(m)
    return vus - depart


def normaliser_chemins(chemins, racine):
    """(clean repo-relative posix paths, warnings): an empty or NUL-carrying entry, a path outside
    the repository (`..`, another drive, an absolute path elsewhere) and a duplicate are dropped
    (the duplicates silently); an absolute path inside the repository becomes relative. Nothing
    is resolved through the file system (a link keeps its own name), nothing is opened."""
    racine = str(racine)
    propres, vus, avert = [], set(), []
    for brut in chemins:
        if not isinstance(brut, str) or not brut.strip():
            avert.append("empty path ignored")
            continue
        if "\0" in brut:
            avert.append(f"path with a NUL character ignored: {brut!r}")
            continue
        dossier = brut.replace("\\", "/").endswith("/")
        if os.path.isabs(brut) or brut.replace("\\", "/").startswith("/") or re.match(r"[A-Za-z]:", brut):
            try:
                rel = os.path.relpath(os.path.abspath(brut), racine).replace(os.sep, "/")
            except ValueError:  # another drive
                rel = "../"
        else:
            rel = posixpath.normpath(brut.replace("\\", "/"))
        if rel == ".":
            avert.append(f"the repository root itself is not a path to replay, ignored: {brut}")
            continue
        if rel == ".." or rel.startswith("../"):
            avert.append(f"path outside the repository ignored: {brut}")
            continue
        rel = rel + "/" if dossier and not rel.endswith("/") else rel
        if rel not in vus:
            vus.add(rel)
            propres.append(rel)
    return propres, avert


def _est_suite(chemin):
    """A runnable suite: `tests/**/test_*.py` (a helper or a conftest cited by name is not one)."""
    nom = chemin.rsplit("/", 1)[-1]
    return chemin.startswith("tests/") and nom.startswith("test_") and nom.endswith(".py")


_FRERES: dict[str, object] = {}  # {file name: loaded module or None}, one process


def _charger_frere(nom):
    """A sibling script of scripts/ loaded by explicit path (never through sys.path / sys.modules),
    or None when absent or unloadable (kit copy)."""
    if nom in _FRERES:
        return _FRERES[nom]
    cible = SCRIPTS / nom
    mod = None
    if cible.is_file():
        try:
            spec = importlib.util.spec_from_file_location("_impact_chemins_" + cible.stem, cible)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:  # noqa: BLE001  unloadable sibling = no replay possible, said by the caller
            mod = None
    _FRERES[nom] = mod
    return mod


def _tuer_arbre(pid):
    """Kill the process tree rooted at `pid`, a child THIS script started (never another process):
    `taskkill /F /T /PID` on Windows (a timed-out `subprocess.run` kills the direct child only, the
    pytest it launched keeps running), a plain kill elsewhere."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(pid))], capture_output=True, timeout=30,
                           stdin=subprocess.DEVNULL, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.kill(int(pid), 9)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass


def _lancer_defaut(cmd, cwd, timeout):
    """(exit code, output) of a bounded child process; (None, '') when it cannot start or times out
    (then the whole tree of that child is killed, not only the child)."""
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, ""
    try:
        sortie, erreur = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _tuer_arbre(proc.pid)
        try:
            proc.communicate(timeout=30)
        except (subprocess.SubprocessError, OSError, ValueError):
            pass
        return None, ""
    except (OSError, subprocess.SubprocessError, ValueError):
        _tuer_arbre(proc.pid)
        return None, ""
    return proc.returncode, (sortie + b"\n" + erreur).decode("utf-8", "replace")


def _queue_des_lentes(suites, racine, racine_lots):
    """(suites to replay now, suites for the queue): the queue list NONREG_QUEUE_FILES of
    tests/conftest.py and a suite measured above COUPURE_VOIE (durees_suites.json) go to the queue,
    the same two rules as `rejouer_suites.py --depuis-diff`. None when the reader is unavailable."""
    rs = _charger_frere("rejouer_suites.py")
    if rs is None:
        return None
    try:
        lents = rs.lire_liste_lente(os.path.join(racine, *rs.CONFTEST_REL.split("/")))
        durees = rs.lire_durees(os.path.join(racine_lots, rs.DUREES_NOM))
        rapides = [s for s in suites if s.rsplit("/", 1)[-1] not in lents]
        rapides, voie2 = rs.partager_par_duree(rapides, {s: "depot" for s in rapides}, durees)
    except Exception:  # noqa: BLE001  an unreadable list is not a green: the caller blocks
        return None
    lentes = sorted((set(suites) - set(rapides)) | set(voie2))
    return rapides, lentes


def _tete_de_sortie(texte):
    lignes = [ligne for ligne in texte.splitlines() if ligne.strip()]
    return "\n".join("    " + ligne for ligne in lignes[-LIGNES_ECHEC:])


def _rejouer_une(suite, lot, racine, racine_lots, delai, lancer, sortie, bilan):
    """Replay ONE test file through rejouer_suites; returns False when the lot is refused."""
    cmd = [sys.executable, str(SCRIPTS / "rejouer_suites.py"), lot, "-j", "1", "--delai", str(delai),
           "--cwd-depot", racine, "--racine", racine_lots, suite]
    rc, texte = lancer(cmd, racine, delai + MARGE_PROCESSUS_S)
    if rc == 0:
        bilan["vertes"].append(suite)
        print(f"{suite} : vert", file=sortie)
    elif rc == CODE_NON_PROUVE:  # rejouer_suites deposited it itself (known duration above --delai)
        bilan["deposees"].append(suite)
        print(f"{suite} : DEPOSEE (pas executee)", file=sortie)
    elif rc == 2:
        bilan["refusees"].append(suite)
        print(f"{suite} : REFUSEE par rejouer_suites\n{_tete_de_sortie(texte)}", file=sortie)
        return False
    else:
        bilan["rouges"].append(suite)
        etat = "delai ou lancement impossible" if rc is None else f"code {rc}"
        print(f"{suite} : ROUGE ({etat})\n{_tete_de_sortie(texte)}", file=sortie)
    return True


def _deposer(lentes, lot, racine, racine_lots, lancer, sortie, bilan):
    """The slow suites go to ONE queue job per LOT_FILE suites; they are NOT run here."""
    for k in range(0, len(lentes), LOT_FILE):
        morceau = lentes[k:k + LOT_FILE]
        cmd = [sys.executable, str(SCRIPTS / "file_nonreg.py"), "ajouter", "--lot", lot, "--worktree", racine,
               "--racine", racine_lots, "--suites", *morceau]
        rc, texte = lancer(cmd, racine, DELAI_DEPOT_S)
        if rc in (0, CODE_DOUBLON):  # an identical pending job is still a pending job
            bilan["deposees"] += morceau
            print(f"{len(morceau)} suite(s) lente(s) DEPOSEE(S) dans la file (pas executees) : "
                  f"{' '.join(morceau)}", file=sortie)
        else:
            bilan["refusees"] += morceau
            print(f"depot dans la file REFUSE (code {rc}) : {' '.join(morceau)}\n{_tete_de_sortie(texte)}", file=sortie)


def rejouer_impacts(suites, lot, racine, racine_lots=None, delai=DELAI_SUITE, lancer=None, sortie=None):
    """Replay the impacted suites: ONE `rejouer_suites.py <lot> -j 1 <suite>` command per test file,
    the slow ones deposited in the file_nonreg queue (never run here). `lancer(cmd, cwd, timeout)` ->
    (exit code or None, output) replaces the process launcher (tests). Returns the bilan: the lists
    vertes / rouges / refusees / deposees / ignorees (not a test file) / non_lancees and `code`:
    CODE_ROUGE when a suite is red, timed out, refused or not launched; CODE_NON_PROUVE when the
    rest is only deposited (pending is never green); 0 otherwise."""
    lancer = lancer or _lancer_defaut
    sortie = sortie or sys.stdout
    racine, racine_lots = str(racine), str(racine_lots or RACINE_LOTS_DEFAUT)
    bilan = {k: [] for k in ("vertes", "rouges", "refusees", "deposees", "ignorees", "non_lancees")}
    bilan["ignorees"] = [s for s in suites if not _est_suite(s)]
    a_rejouer = [s for s in suites if _est_suite(s)]
    if bilan["ignorees"]:
        print(f"non rejouee(s), pas une suite test_*.py : {' '.join(bilan['ignorees'])}", file=sortie)
    partage = _queue_des_lentes(a_rejouer, racine, racine_lots) if a_rejouer else ([], [])
    if partage is None or not (SCRIPTS / "rejouer_suites.py").is_file():
        bilan["non_lancees"] = a_rejouer
        print("rejeu impossible : rejouer_suites.py absent ou illisible, aucune suite lancee", file=sortie)
    else:
        rapides, lentes = partage
        for i, suite in enumerate(rapides):
            if not _rejouer_une(suite, lot, racine, racine_lots, delai, lancer, sortie, bilan):
                bilan["non_lancees"] = rapides[i + 1:] + lentes  # the lot is refused: the rest would be too
                lentes = []
                break
        if lentes:
            _deposer(lentes, lot, racine, racine_lots, lancer, sortie, bilan)
    if bilan["rouges"] or bilan["refusees"] or bilan["non_lancees"]:
        bilan["code"] = CODE_ROUGE
    else:  # pending (queued) or never replayable (a helper nobody imports): not proven, never green
        bilan["code"] = CODE_NON_PROUVE if (bilan["deposees"] or bilan["ignorees"]) else 0
    return bilan


def code_bloquant(suites, bilan):
    """`--bloquant` exit code: 0 when nothing is impacted or the replay is green, CODE_NON_PROUVE when
    something is impacted and nothing was replayed (`bilan` None: also a helper or a conftest that no
    suite imports, which is in `suites` but is not a suite), else the replay's own code. A table
    command that is not a test file is advisory and never counts."""
    if not suites:
        return 0
    return CODE_NON_PROUVE if bilan is None else bilan["code"]


def _sortie_robuste():
    """A name outside the console code page (cp1252 on a Windows pipe) is printed escaped, never raised."""
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def _bilan_final(bilan):
    return ("REJEU : " + ", ".join(f"{len(bilan[k])} {k}" for k in
                                   ("vertes", "rouges", "refusees", "deposees", "non_lancees", "ignorees")))


def _parser():
    """The argument parser of main(), kept apart so main stays under the complexity ceiling."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--base", help="commit to diff the working tree against")
    src.add_argument("--chemins", nargs="+", help="explicit changed paths (no git)")
    ap.add_argument("--table", default=str(TABLE_DEFAUT))
    ap.add_argument("--racine", default=".", help="repo root holding tests/ (default: cwd)")
    ap.add_argument("--bloquant", action="store_true",
                    help=f"exit {CODE_ROUGE} when an impacted suite is red or not launched, {CODE_NON_PROUVE} when it "
                         "is not replayed or only deposited, 0 when nothing is impacted or all is green")
    ap.add_argument("--executer", metavar="LOT", default=None,
                    help="replay the impacted suites (one rejouer_suites.py command per file, slow ones deposited "
                         "in the file_nonreg queue); the exit code changes only with --bloquant")
    ap.add_argument("--racine-lots", default=None,
                    help=f"parent of the lot folders handed to rejouer_suites (default {RACINE_LOTS_DEFAUT})")
    ap.add_argument("--delai", type=float, default=DELAI_SUITE, help="per-suite cap of --executer, in seconds")
    ap.add_argument("--max-suites", type=int, default=MAX_SUITES_GLOBAL,
                    help=f"global budget of distinct suites (default {MAX_SUITES_GLOBAL}): beyond it nothing is "
                         f"replayed and the verdict is unproven (exit {CODE_NON_PROUVE} with --bloquant)")
    return ap


def _valider_args(ap, args):
    """Reject the argument values the parser cannot (a revision never starts with '-', positive caps)."""
    if args.base is not None and args.base.startswith("-"):
        ap.error("--base: a revision never starts with '-'")
    if not args.delai > 0:
        ap.error("--delai must be > 0")
    if args.max_suites < 1:
        ap.error("--max-suites must be >= 1")


def _chemins_demandes(args, racine):
    """The changed paths asked for (diff against --base, or --chemins); None when the diff cannot be read."""
    if not args.base:
        return args.chemins
    try:
        return chemins_du_diff(args.base, racine)
    except (RuntimeError, subprocess.SubprocessError) as exc:
        print(f"impact_chemins: cannot read the diff: {exc}", file=sys.stderr)
        return None


def _executer_dans_le_budget(args, suites, racine):
    """Replay the impacted suites when asked and within --max-suites; returns (bilan or None, over budget)."""
    bilan = None
    # the budget only matters when something is replayed or blocked on: the default (advisory) output is unchanged
    trop = (args.bloquant or args.executer is not None) and sum(_est_suite(s) for s in suites) > args.max_suites
    if trop:
        print(f"BUDGET : {sum(_est_suite(s) for s in suites)} suites > --max-suites {args.max_suites}: nothing is "
              "replayed, the impact is too wide to be proven here (use the full gate or raise --max-suites)")
    elif args.executer is not None and any(_est_suite(s) for s in suites):
        bilan = rejouer_impacts(suites, args.executer, racine, args.racine_lots, args.delai)
        print(_bilan_final(bilan))
    return bilan, trop


def _dire_le_blocage(code, bilan, trop, suites):
    """Explain a non-zero --bloquant exit code."""
    if code and bilan is None:
        n = sum(_est_suite(s) for s in suites)
        if trop:
            print(f"BLOQUANT : {n} suites over the budget, none replayed; exit {code}")
        else:
            print(f"BLOQUANT : {n} suite(s) to replay, {len(suites) - n} helper(s) or conftest no suite imports, "
                  f"none replayed: relaunch with --executer <lot> (or replay them one file at a time with "
                  f"rejouer_suites.py); exit {code}")
    elif code:
        print(f"BLOQUANT : the replay is not green; exit {code}")


def main(argv=None):
    _sortie_robuste()
    ap = _parser()
    args = ap.parse_args(argv)
    _valider_args(ap, args)
    racine = Path(args.racine).resolve()
    if not (racine / "tests").is_dir():  # cwd outside the repository: no suite can be found, so nothing is proven
        print(f"impact_chemins: no tests/ folder under {racine}: no suite can be selected "
              "(run from the repository root or pass --racine)", file=sys.stderr)
        if args.bloquant:
            return CODE_ROUGE
    chemins = _chemins_demandes(args, racine)
    if chemins is None:
        return 1
    chemins, avertissements = normaliser_chemins(chemins, racine)
    for a in avertissements:
        print(f"impact_chemins: {a}", file=sys.stderr)
    generes = [c for c in chemins if est_genere(c)]
    if generes:
        print(f"impact_chemins: {len(generes)} generated data path(s) not selected by name: {' '.join(generes)}",
              file=sys.stderr)
    lire = (lambda c: (diff_du_chemin(args.base, c, racine), None)) if args.base else None
    complets = impacts_complets(chemins, charger_table(args.table), racine, lire)
    res = plafonner(complets)
    for ligne in formater(res):
        print(ligne)
    if res:
        total = sum(len(c) for c, _ in res.values())
        regime = "blocking (--bloquant)" if args.bloquant else "warning only, exit 0"
        print(f"AVERTISSEMENT : {total} check(s) to replay before pushing "
              f"({len(res)} path(s)); {regime}{'' if args.bloquant else '.'}")
    suites = suites_a_rejouer(complets)
    bilan, trop = _executer_dans_le_budget(args, suites, racine)
    if not args.bloquant:
        return 0
    code = code_bloquant(suites, bilan)
    _dire_le_blocage(code, bilan, trop, suites)
    return code


if __name__ == "__main__":
    sys.exit(main())
