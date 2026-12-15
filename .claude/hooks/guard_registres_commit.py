r"""Refuse un `git commit` qui reecrit a posteriori une entree DEJA existante d'un
registre de gouvernance, sans empecher les ecritures legitimes.

CONTEXTE (constat ASI06 de l'audit agent-securite, VScode5 2026-09-23) : `arbitrages.json`,
`diagnostic.json` et `veille.json` ne sont proteges cote EDITION (Write/Edit/MultiEdit)
que par `guard_registres.py` (voisin, lecture seule ici). Rien ne protegeait le COMMIT :
un registre modifie par un moyen que ce hook voisin ne voit pas (Bash `sed`/`py -c`,
edition directe du fichier hors outil Claude, script tiers) pouvait etre committe en
lot, sans relecture — le git diff etait la SEULE trace, et personne ne le relit
systematiquement avant `git commit`. Ce hook compare la version STAGEE (`git show :<f>`)
a la version HEAD (`git show HEAD:<f>`) de chaque registre stage et bloque la reecriture
d'une entree existante, tout en resumant les ajouts pour relecture humaine.

REGLES PAR REGISTRE (asymetrie voulue — chacun a un contrat d'ecriture different) :
- `arbitrages.json` : journal APPEND-ONLY (aucun script de ce depot ne modifie une
  entree existante — verifie : `log_arbitrage.py`/`refuser_arbitrage.py` ne font que
  `data["arbitrages"].append(...)`). La nouvelle liste doit donc etre l'ancienne,
  INCHANGEE, plus des entrees ajoutees a la fin. Toute autre difference (entree
  modifiee, supprimee, reordonnee) = REFUS nommant l'index et la cible/titre de
  l'entree, et le script legitime (log_arbitrage.py / refuser_arbitrage.py).
- `veille.json` : entrees identifiees par `url` (ou `titre` a defaut). Un ajout est
  resume. Sur une entree existante, SEULS `statut` et `pertinence` peuvent changer
  (c'est exactement ce que `adopter_trouvaille.py`/`ecarter_trouvaille.py` font) —
  resume. Toute autre champ change, ou une entree existante disparait = REFUS nommant
  le script legitime. Une entree encore non couverte par un script d'ajout (constat 5
  de l'audit : "veille.json peut etre ecrit sans validation") est quand meme comparee
  ici champ a champ ; ce hook ne fait qu'ajouter le filet du COMMIT, il ne remplace pas
  le script d'ajout qui reste a ecrire.
- `diagnostic.json` : registre a etat (write_diagnostic.py reecrit tout le fichier,
  reporte les constats non arbitres). JAMAIS de refus ici : seulement un resume des
  constats ajoutes/retires (identifies par `_identite` si present, sinon cible+titre).

ECHAPPATOIRE (correction voulue d'un registre) — deux formes equivalentes :
1. variable d'environnement `AGENT_SUPERVISION_REGISTRES_REECRITURE=1` ;
2. un marqueur litteral `[registre-reecrit: <motif>]` dans un MESSAGE de commit
   (`-m`/`--message`, ou contenu du fichier `-F`/`--file`) — et nulle part ailleurs
   dans la commande (un `echo "[registre-reecrit: x]" && git commit` passait).
Dans les deux cas, le hook laisse passer mais le dit dans le message (pas de silence).

CONTOURNEMENTS FERMES (finding VScode5:guard_registres_commit-contournable) :
- `git commit -a/--all/-am` et `git commit ... -- <chemin>` indexent APRES ce hook :
  pour ces formes, la version comparee est celle de l'ARBRE DE TRAVAIL (registres
  differents de HEAD selon `git diff HEAD`), pas l'index ;
- `git commit -m --dry-run` : les options sont tokenisees, `--dry-run` y est le message ;
- `git rm` / `git mv` d'un registre, et un registre supprime par le commit : refus ;
- JSON illisible dans la version committee : REFUS motive (auparavant fail-open —
  ecraser un registre par du non-JSON effacait tout le journal sans controle).
  Seule la version HEAD illisible reste en fail-open (le commit la repare).
2e vague (revue adversariale de 208b800) :
- toute sous-commande qui deplace HEAD/une branche (merge, rebase, cherry-pick,
  revert, reset, checkout/switch -B|-C, update-ref, pull, am) est controlee sur
  son EFFET calcule avant execution ; non calculable -> refus prudent (voir le
  bloc « CHOIX » au-dessus de `_paires_effet`) ;
- `git` reconnu apres les lanceurs (command/env/exec/nice/xargs/&/...) et sous
  les formes `\\git`, `"git"`, `git.exe`, chemin absolu ;
- alias resolus (`-c alias.x=` de la ligne, puis `git config alias.x`) ; alias
  shell `!...` = refus prudent ;
- `git -C <dir>` : <dir> est le depot controle ; cwd MSYS `/c/...` converti.
3e vague (revue adversariale de 16e1176) :
- corps des lanceurs a chaine reanalyse recursivement (sh/bash/zsh/dash -c,
  pwsh/powershell -Command, cmd /c, eval, Invoke-Expression/iex) ;
- `--git-dir`/`--work-tree`, `GIT_DIR=`/`GIT_WORK_TREE=` (prefixe, export,
  `$env:`), `cd <dir>` : appliques au depot controle ;
- forme NON ANALYSABLE (substitution/variable en position de commande, `| sh`,
  `| iex`, -EncodedCommand, `py -c` citant git) dans une commande qui cite `git`
  (ou suivie d'une sous-commande d'ecriture) sur un depot a registre : refus
  prudent, echappatoire env. L'analyse textuelle ne converge pas : le filet
  independant du shell est le hook git `.claude/hooks/git/registres_git_hook.py`.

FAIL-OPEN sur toute erreur interne (git indisponible, chemin introuvable) : ce hook
ne doit jamais bloquer un commit sans rapport avec les registres.

Sortie : ASCII pur evite (accents), mais aucune dependance a PYTHONIOENCODING —
teste tel que la production l'invoque (cf. feedback-tester-un-hook-comme-la-production).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

HOOKS = os.path.dirname(os.path.abspath(__file__))
HUB = os.path.dirname(os.path.dirname(HOOKS))

sys.path.insert(0, HOOKS)
try:  # tokenizer partage, meme motif que warn_verif_before_commit.py
    from guard_destructive_git import _segments, _segments_delims, _strip_heredocs
except Exception:  # pragma: no cover - fail-open
    _segments = None
    _segments_delims = None
    _strip_heredocs = None

REG_ARBITRAGES = os.path.join(".claude", "supervision", "arbitrages.json")
REG_DIAGNOSTIC = os.path.join(".claude", "supervision", "diagnostic.json")
REG_VEILLE = os.path.join(".claude", "veille", "veille.json")

SCRIPT_ARBITRAGES = ("py .claude/supervision/log_arbitrage.py (accepter) ou "
                     "py .claude/supervision/refuser_arbitrage.py (refuser)")
SCRIPT_VEILLE = ("py .claude/supervision/adopter_trouvaille.py / "
                 "ecarter_trouvaille.py")

_MARQUEUR = re.compile(r"\[registre-reecrit:\s*[^\]]+\]", re.IGNORECASE)

_GIT_OPTS_WITH_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")


# Lanceurs qui precedent l'executable sans changer ce qu'il fait (revue
# adversariale de 208b800 : `command git commit` / `env git commit` passaient).
_LANCEURS = {"command", "exec", "env", "nice", "xargs", "nohup", "time",
             "sudo", "&", "builtin", "stdbuf", "ionice", "timeout"}
_LANCEUR_OPT_VAL = {"-n", "-u", "-s", "-I", "-L", "-P", "-d", "-E", "-c", "-t"}


def _est_git(tok: str) -> bool:
    """`git`, `\\git`, `"git"`, `git.exe`, `/usr/bin/git`, `C:\\...\\git.exe`."""
    base = re.split(r"[\\/]", tok.strip().lstrip("\\"))[-1].lower()
    if base.endswith(".exe"):
        base = base[:-4]
    return base == "git"


def _chemin_natif(p: str) -> str:
    """`/c/tmp/x` (MSYS/Git Bash) -> `C:/tmp/x` sous Windows ; sinon inchange."""
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p or "")
    if m and os.name == "nt":
        return m.group(1).upper() + ":" + (m.group(2) or "/")
    return p


# 3e vague (revue adversariale de 16e1176) : lanceurs dont l'argument est une
# CHAINE de commande -> le corps est reanalyse recursivement.
_SHELLS_C = {"sh", "bash", "zsh", "dash", "ksh", "ash", "busybox"}
_PWSH = {"pwsh", "powershell"}
_EVAL = {"eval", "invoke-expression", "iex"}
_INTERPRETES = {"py", "python", "python3", "node", "perl", "ruby"}
_PROFONDEUR_MAX = 5


def _base_exe(tok: str) -> str:
    base = re.split(r"[\\/]", tok.strip().lstrip("\\"))[-1].lower()
    return base[:-4] if base.endswith(".exe") else base


def _opaque(raison):
    return {"sub": None, "opaque": raison}


# C2 (2026-12-12): « the command cites git » is a statement about WORDS found in the shlex tokens
# (quotes removed), never about raw text: `\.git`, `a/.git/x`, `guard_destructive_git.py`,
# `git-lfs`, `--git-dir`, `github` are not the word git (70 refusals since 2026-12-01, read-only
# PowerShell like `$p -match '\.git'` among them). Kept as a mention: git / git.exe / a path
# ending in it, alone or inside a larger string (`'git commit' | iex`, `$(echo git)`, `g=git`).
_RE_MOT_GIT = re.compile(r"(?<![\w.\-])git(?:\.exe)?(?![\w\-]|\.\w)", re.I)


def _mot_git(token: str) -> bool:
    return bool(_RE_MOT_GIT.search(token))


def _corps_lanceur(nom, rest):
    """-> ("corps", texte) | ("opaque", raison) | None (pas un lanceur a chaine)."""
    if nom in _SHELLS_C:
        for i, t in enumerate(rest):
            if t == "--":
                break
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", t):  # -c, -lc, -ec
                return ("corps", rest[i + 1]) if i + 1 < len(rest) else \
                    ("opaque", f"`{nom} -c` sans corps")
            if not t.startswith("-"):
                return None  # `bash script.sh` : fichier, hors perimetre
        return ("opaque", f"`{nom}` lit ses commandes sur l'entree standard")
    if nom in _PWSH:
        for i, t in enumerate(rest):
            tl = t.lower()
            if re.match(r"^-(e|ec|enc|encodedcommand)$", tl):
                return ("opaque", f"`{nom} -EncodedCommand`")
            if re.match(r"^-(c|com|comm|comma|comman|command)$", tl):
                return ("corps", " ".join(rest[i + 1:]))
            if not t.startswith("-"):
                return ("corps", " ".join(rest[i:]))  # pwsh "cmd" == -Command
        return ("opaque", f"`{nom}` lit ses commandes sur l'entree standard")
    if nom == "cmd":
        for i, t in enumerate(rest):
            if t.lower() in ("/c", "/k", "/r"):
                return ("corps", " ".join(rest[i + 1:]))
        return ("opaque", "`cmd` sans /c")
    if nom in _EVAL:
        corps = [t for t in rest if t.lower() != "-command"]
        if not corps:
            return ("opaque", f"`{nom}` lit la commande sur un tube")
        return ("corps", " ".join(corps))
    if nom in _INTERPRETES:
        for i, t in enumerate(rest):
            if t in ("-c", "-e") and i + 1 < len(rest):
                return ("opaque", f"`{nom} {t}` : code interprete") \
                    if re.search(r"\bgit\b", rest[i + 1], re.I) else None
        return None
    return None


def _position_opaque(tokens, start):
    """Commande produite par substitution ou variable : `$(..)`, backticks,
    `$g`, `${g}`. Les affectations PowerShell (`$x = ...`) sont exemptees."""
    if start >= len(tokens):
        return None
    t = tokens[start]
    if t.startswith("`") or "$(" in t or t == "$":
        return "substitution en position de commande"
    if t.startswith("$"):
        suivant = tokens[start + 1] if start + 1 < len(tokens) else ""
        if "=" in t or re.match(r"^[-+*/]?=", suivant):
            return None
        if start + 1 >= len(tokens):
            return None  # `$var` seul : affiche une valeur
        return "variable en position de commande"
    return None


# C2 (2026-12-12, coordinator): 38 of the 57 measured refusals targeted READ commands. A variable
# or a substitution in command position is refused as « non analysable » because it MAY hold a
# write; but when the very next word is a read-only git subcommand (or the whole segment is a
# `$(Get-...)` / `$(git <read> ...)` substitution that ends right there) the segment is a read.
# The evidence is segment-local on purpose: a command-wide « only reads » rule would let
# `$s = 'com'+'mit'; $g $s` through. `$g $sub`, `$g commit`, `$g branch -D`, `$g worktree remove`,
# `$g stash`, `$g -C x log` (option before the subcommand) all stay refused.
_LECTURE_GIT = {"rev-parse", "log", "for-each-ref", "status", "diff", "show"}
_BRANCHE_ECRIT = re.compile(
    r"^(-[A-Za-z]*[dDmMcCfuU]|--(delete|move|copy|force|set-upstream-to|unset-upstream|"
    r"edit-description)\b)")
_SORTIE_FICHIER = re.compile(r"^--output(=|$)", re.I)  # `git log --output=f` writes a file
# A read-only substitution (`$(Get-Date)`, `$(git rev-parse HEAD)`): _segments cuts the text at
# `$(`, so the head never reaches _lecture_seule as one token; it is neutralised in the SOURCE,
# before the split, unless `&` / `.` runs its result or the body can write or chain (quote, pipe,
# `;`, `&`, redirection, nested substitution or `--output`).
_RE_SUBST_LECTURE = re.compile(
    r"\$\(\s*(?:Get-[A-Za-z]+|git(?:\.exe)?\s+(?:rev-parse|log|for-each-ref|status|diff|show|"
    r"worktree\s+list))\b[^()`$;&|<>\"']*\)", re.I)


def _neutraliser_lectures(source):
    def _remplacer(m):
        # Only a substitution that STARTS a statement is neutralised (the `$` segment problem is
        # there). In argument position (`git rm $(Get-Location)/x`) it stays as written: the path
        # is then still unresolvable for the register checks, never a plain relative name.
        avant = m.string[:m.start()].rstrip(" \t")
        debut = not avant or avant[-1] in ";\n|" or avant.endswith(("&&", "||"))
        if not debut or "--output" in m.group(0).lower():
            return m.group(0)
        return "LECTURE"
    return _RE_SUBST_LECTURE.sub(_remplacer, source)


# Review 2026-12-13 (B4): the evidence « next word is a read subcommand » is about the HEAD of the
# segment; whatever follows can still run something. A token carrying `$(`, a backtick, `{` or `|`,
# or a call operator `&`, defeats the relief; so does a segment ENDED by `|` (the tail of the pipeline
# is another segment, not analysed here: `$g log -1 | ForEach-Object { & $g commit }`). An unquoted
# `$(` is cut by _segments, which leaves a token ending in `$` (`$g log $(foo)`): same verdict. A cut
# at `%(` (`--format=%(refname)`, a git format atom) is NOT a substitution and stays a read.
_RESTE_QUI_EXECUTE = re.compile(r"\$\(|`|\{|\||^&|\$$")
_DELIMS_QUI_ENCHAINENT = ("|",)


def _variable_hors_git(tete, source):
    """True when the command itself assigns the variable `tete` a value that does not name git
    (`$g='sh'; $g status`). No assignment in the command: origin unknown, as before."""
    nom = tete.lstrip("$").strip("{}")
    if not nom:
        return False
    motif = re.compile(r"(?<![\w$:.\-])\$?\{?" + re.escape(nom) + r"\}?\s*=(?!=)\s*([^;\n&|]*)", re.I)
    return any(not _mot_git(m.group(1)) for m in motif.finditer(source))


def _lecture_seule(tokens, start, enchaine=False, source=""):
    """True when the variable at tokens[start] is followed by a read-only git subcommand and
    nothing else in the segment (or what its delimiter opens) can run a command."""
    tete, brut = tokens[start], tokens[start + 1:]
    suite = [t.lower() for t in brut]
    if enchaine or any(_SORTIE_FICHIER.match(t) or _RESTE_QUI_EXECUTE.search(t) for t in suite):
        return False
    if not tete.startswith("$") or not suite or _variable_hors_git(tete, source):
        return False
    if suite[0] in _LECTURE_GIT:
        return True
    if suite[0] == "worktree":
        return len(suite) > 1 and suite[1] == "list"
    if suite[0] == "branch":
        return "--list" in suite and not any(_BRANCHE_ECRIT.match(t) for t in suite[1:])
    return False


# Review 2026-12-13 (B5): an opaque form followed by a git-looking word (a subcommand, an option, a
# bare variable; NOT a PowerShell operator such as `-match`) is « git-shaped »; next to a REAL git invocation in the same command it is refused,
# like before the C2 relief. `$PYEXE "x/guard.py"; git status` is not git-shaped: still allowed.
_SOUS_COMMANDES_GIT = frozenset({
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "checkout", "cherry-pick",
    "clean", "clone", "commit", "config", "describe", "diff", "fetch", "filter-branch", "gc", "grep",
    "init", "log", "maintenance", "merge", "mv", "notes", "pull", "push", "rebase", "reflog", "remote",
    "repack", "replace", "reset", "restore", "revert", "rm", "show", "shortlog", "stash", "status",
    "submodule", "subtree", "switch", "symbolic-ref", "tag", "update-ref", "update-index", "worktree",
    "prune", "rev-parse", "for-each-ref", "read-tree", "write-tree", "commit-tree", "hash-object"})


def _forme_git(suite):
    """True when `suite` (the word after the opaque head) looks like a git argument."""
    return (suite in _SOUS_COMMANDES_GIT
            or bool(re.fullmatch(r"-[A-Za-z]|--[A-Za-z][\w-]*(=.*)?|\$\{?\w+\}?", suite)))


def _opaques_refusables(invocations, ctx):
    """The opaque forms main() refuses: a loose mention of the WORD git (see _mot_git), a git write
    subcommand right after the head, or a git-shaped form beside a real git invocation."""
    cite_git = ctx["mots_git"][0] > 0
    reel = any(inv.get("sub") is not None for inv in invocations)
    return [inv["opaque"] for inv in invocations if inv.get("sub") is None
            and (cite_git or inv.get("sous_commande") or (reel and inv.get("forme_git")))]


def _maj_contexte(tokens, ctx):
    """cd / export / set / `$env:X=` : effets collants sur les segments suivants.
    -> True si le segment est consomme."""
    if not tokens:
        return False
    t0 = tokens[0].lower()
    if t0 in ("cd", "set-location", "sl", "pushd", "chdir") and len(tokens) > 1:
        ctx["dirs"] = ctx["dirs"] + [tokens[-1]]
        return True
    if t0 in ("export", "set"):
        for t in tokens[1:]:
            k, egal, v = t.partition("=")
            if egal and k.upper() in ("GIT_DIR", "GIT_WORK_TREE"):
                ctx["env"][k.upper()] = v
        return True
    m = re.match(r"^\$env:(GIT_DIR|GIT_WORK_TREE)(=(.*))?$", tokens[0], re.I)
    if m:
        v = m.group(3)
        if v is None and len(tokens) >= 3 and tokens[1] == "=":
            v = tokens[2]
        ctx["env"][m.group(1).upper()] = v or ""
        return True
    return False


def _git_invocations(cmd_source: str, ctx=None, profondeur=0):
    """-> liste de dict(sub, args, dirs, alias, git_dir, work_tree) pour chaque
    segment `git ...` reel (prefixes de lancement sautes, `-C`, `--git-dir`,
    `--work-tree`, GIT_DIR/GIT_WORK_TREE, `cd` releves, corps des lanceurs a
    chaine reanalyses), ou dict(sub=None, opaque=raison) pour une forme non
    analysable."""
    if ctx is None:
        ctx = {"dirs": [], "env": {}}
    # C2: ctx["mots_git"][0] counts the mentions of the word git that NO real git invocation
    # accounts for (one counter shared with the re-analysed launcher bodies).
    ctx.setdefault("mots_git", [0])
    if profondeur > _PROFONDEUR_MAX:
        return [_opaque("imbrication de lanceurs trop profonde")]
    cmd_source = _neutraliser_lectures(cmd_source)
    strip = _strip_heredocs or (lambda s: s)
    if _segments_delims:
        segs = _segments_delims(strip(cmd_source))
    else:
        segs = [(s_, "") for s_ in (_segments(strip(cmd_source)) if _segments else [cmd_source])]
    res = []
    for seg, delim in segs:
        try:
            tokens = shlex.split(seg, posix=True)
        except ValueError:
            ctx["mots_git"][0] += 1 if _mot_git(seg) else 0  # unbalanced quote: raw words
            continue
        ctx["mots_git"][0] += sum(1 for t in tokens if _mot_git(t))
        if _maj_contexte(tokens, ctx):
            continue
        env_seg = {}
        start = 0
        apres_lanceur = False
        while start < len(tokens):
            t = tokens[start]
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
                k, _, v = t.partition("=")
                if k.upper() in ("GIT_DIR", "GIT_WORK_TREE"):
                    env_seg[k.upper()] = v
                start += 1
            elif t.lower() in _LANCEURS:
                apres_lanceur = True
                start += 1
            elif apres_lanceur and t.startswith("-"):
                start += 2 if t in _LANCEUR_OPT_VAL else 1
            elif apres_lanceur and re.match(r"^\d+[smhd]?$", t):
                start += 1  # `timeout 10 git`
            else:
                break
        if start >= len(tokens):
            if tokens and tokens[-1] in ("&", "."):
                res.append(_opaque("appel `&` d'une commande calculee"))
            continue
        raison = _position_opaque(tokens, start)
        if raison and _lecture_seule(tokens, start, delim in _DELIMS_QUI_ENCHAINENT, cmd_source):
            continue
        if raison:
            o = _opaque(raison)
            # `$g commit` : la variable a pu etre posee par une commande
            # anterieure, le mot `git` n'apparait alors pas -> une sous-commande
            # git qui ecrit l'historique en 2e position suffit.
            suite = tokens[start + 1].lower() if start + 1 < len(tokens) else ""
            o["sous_commande"] = suite in (_DEPLACE_HEAD | {"commit", "rm", "mv"})
            o["forme_git"] = _forme_git(suite) if suite else False
            res.append(o)
            continue
        nom = _base_exe(tokens[start])
        corps = _corps_lanceur(nom, tokens[start + 1:])
        if corps:
            if corps[0] == "opaque":
                res.append(_opaque(corps[1]))
            else:
                sous_ctx = {"dirs": list(ctx["dirs"]),
                            "env": dict(ctx["env"], **env_seg),
                            "mots_git": ctx["mots_git"]}
                res.extend(_git_invocations(corps[1], sous_ctx, profondeur + 1))
            continue
        if not _est_git(tokens[start]):
            continue
        if _mot_git(tokens[start]):  # a real invocation is analysed below: not a loose mention
            ctx["mots_git"][0] -= 1
        env = dict(ctx["env"], **env_seg)
        rest = tokens[start + 1:]
        dirs, alias = list(ctx["dirs"]), {}
        git_dir, work_tree = env.get("GIT_DIR"), env.get("GIT_WORK_TREE")
        i = 0
        sub = None
        while i < len(rest):
            t = rest[i]
            if t.startswith("-"):
                nom_opt, egal, val_opt = t.partition("=")
                if egal and nom_opt in ("--git-dir", "--work-tree"):
                    if nom_opt == "--git-dir":
                        git_dir = val_opt
                    else:
                        work_tree = val_opt
                    i += 1
                elif t in _GIT_OPTS_WITH_VALUE and i + 1 < len(rest):
                    v = rest[i + 1]
                    if t == "-C":
                        dirs.append(v)
                    elif t == "-c":
                        k, _, val = v.partition("=")
                        if k.lower().startswith("alias."):
                            alias[k[6:].lower()] = val
                    elif t == "--git-dir":
                        git_dir = v
                    elif t == "--work-tree":
                        work_tree = v
                    i += 2
                else:
                    i += 1
                continue
            sub = t
            break
        if sub:
            res.append({"sub": sub.lower(), "args": rest[i + 1:],
                        "dirs": dirs, "alias": alias,
                        "git_dir": git_dir, "work_tree": work_tree})
    return res


def _resoudre_alias(inv, cwd):
    """Resout la sous-commande via `-c alias.x=` puis `git config alias.x`
    (5 niveaux max). -> (sub, args) ; sub = "!shell" pour un alias shell."""
    sub, args = inv["sub"], list(inv["args"])
    for _ in range(5):
        if sub in _SOUS_COMMANDES_CONNUES:
            return sub, args
        val = inv["alias"].get(sub)
        if val is None:
            val = _run_git(["config", "--get", f"alias.{sub}"], cwd)
        if not val or not val.strip():
            return sub, args
        val = val.strip()
        if val.startswith("!"):
            return "!shell", args
        try:
            parts = shlex.split(val, posix=True)
        except ValueError:
            return "!shell", args
        sub, args = parts[0].lower(), parts[1:] + args
    return sub, args


_SOUS_COMMANDES_CONNUES = {
    "commit", "merge", "pull", "rebase", "cherry-pick", "revert", "am",
    "reset", "checkout", "switch", "update-ref", "commit-tree", "rm", "mv",
    "status", "log", "diff", "show", "add", "fetch", "push", "stash", "branch",
    "config", "restore", "tag", "worktree", "init", "clone", "grep",
    "rev-parse", "ls-files", "blame", "remote",
}


# Options de `git commit` qui consomment une valeur (forme separee ou collee).
_COMMIT_SHORT_VAL = set("mFCctS")  # -S : valeur collee seulement (voir plus bas)
_COMMIT_LONG_VAL = ("--message", "--file", "--reuse-message", "--reedit-message",
                    "--author", "--date", "--template", "--fixup", "--squash",
                    "--cleanup", "--trailer", "--pathspec-from-file")


def _parse_commit(args):
    """-> dict(messages, fichiers_msg, all, dry_run, pathspecs, pathspec_file).
    Tokenisation option par option : `-m --dry-run` fait de `--dry-run` le
    MESSAGE, pas une option (contournement du finding)."""
    p = {"messages": [], "fichiers_msg": [], "all": False, "dry_run": False,
         "pathspecs": [], "pathspec_file": False}
    i = 0
    fin_options = False
    while i < len(args):
        t = args[i]
        if fin_options or not t.startswith("-") or t == "-":
            p["pathspecs"].append(t)
            i += 1
            continue
        if t == "--":
            fin_options = True
            i += 1
            continue
        if t.startswith("--"):
            nom, egal, val = t.partition("=")
            if nom in ("--all",):
                p["all"] = True
            elif nom == "--dry-run":
                p["dry_run"] = True
            elif nom in _COMMIT_LONG_VAL:
                if not egal:
                    i += 1
                    val = args[i] if i < len(args) else ""
                if nom == "--message":
                    p["messages"].append(val)
                elif nom == "--file":
                    p["fichiers_msg"].append(val)
                elif nom == "--pathspec-from-file":
                    p["pathspec_file"] = True
            i += 1
            continue
        # grappe d'options courtes : -am, -avm "msg", -mMSG
        j = 1
        while j < len(t):
            c = t[j]
            if c == "a":
                p["all"] = True
            elif c in _COMMIT_SHORT_VAL:
                val = t[j + 1:]
                if not val and c != "S":
                    i += 1
                    val = args[i] if i < len(args) else ""
                if c == "m":
                    p["messages"].append(val)
                elif c == "F":
                    p["fichiers_msg"].append(val)
                break
            j += 1
        i += 1
    return p


def _pathspec_couvre(rel, specs):
    import fnmatch
    for s in specs:
        s = s.replace("\\", "/")
        while s.startswith("./"):
            s = s[2:]
        s = s.rstrip("/")
        if s in ("", ".", "*") or rel == s or rel.startswith(s + "/") \
                or fnmatch.fnmatch(rel, s):
            return True
    return False


# GIT_DIR/GIT_WORK_TREE de l'invocation controlee (`--git-dir`, `GIT_DIR=`...).
_GIT_ENV: dict = {}


def _lancement_borne():
    """Shared bounded launcher (_lancement_borne.py next to this hook), or None:
    subprocess.run(capture_output, timeout) is not bounded on Windows when a
    descendant keeps the pipes open. Absent helper -> the previous call."""
    try:
        ici = os.path.dirname(os.path.abspath(__file__))
        if ici not in sys.path:
            sys.path.insert(0, ici)
        import _lancement_borne as lancement_borne
        return lancement_borne
    except Exception:  # noqa: BLE001
        return None


def _run_git(args, cwd):
    lb = _lancement_borne()
    try:
        env = dict(os.environ, **_GIT_ENV) if _GIT_ENV else None
        if lb is not None:
            r = lb.lancer_texte(["git"] + args, delai=10, cwd=cwd or None, env=env,
                                errors="replace")
        else:  # no unbounded fallback: caught below -> None (fail-open)
            raise OSError("_lancement_borne indisponible: pas de lancement non borne")  # fail-open via les except existants
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def _staged_paths(cwd):
    out = _run_git(["diff", "--cached", "--name-only"], cwd)
    if out is None:
        return None
    return [ln.strip().replace("\\", "/") for ln in out.splitlines() if ln.strip()]


def _show(cwd, rev_path):
    """`git show <rev>:<path>` -> texte, ou None si absent/erreur (ex. fichier
    nouvellement cree : pas de version HEAD)."""
    return _run_git(["show", rev_path], cwd)


def _load_json(text):
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _tronque(s, n=100):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


# --------------------------------------------------------------------------- #
# arbitrages.json — append-only
# --------------------------------------------------------------------------- #
def _check_arbitrages(old, new):
    """-> (refus:str|None, resumes:list[str])"""
    old_list = old.get("arbitrages") if isinstance(old, dict) else None
    new_list = new.get("arbitrages") if isinstance(new, dict) else None
    if not isinstance(old_list, list) or not isinstance(new_list, list):
        return (None, ["arbitrages.json : structure non reconnue, comparaison "
                       "ignoree (fail-open)."])
    if len(new_list) < len(old_list):
        return (
            f"arbitrages.json : {len(old_list) - len(new_list)} entree(s) "
            f"supprimee(s) (journal append-only). Utiliser {SCRIPT_ARBITRAGES} — "
            "jamais de suppression directe. Echappatoire si voulu : "
            "AGENT_SUPERVISION_REGISTRES_REECRITURE=1 ou "
            "[registre-reecrit: <motif>] dans le message de commit.",
            [],
        )
    for i, ancien in enumerate(old_list):
        if i >= len(new_list) or new_list[i] != ancien:
            cible = ancien.get("cible") if isinstance(ancien, dict) else "?"
            titre = ancien.get("titre") if isinstance(ancien, dict) else ""
            return (
                f"arbitrages.json : entree #{i} modifiee a posteriori (cible "
                f"« {cible} », titre « {_tronque(titre, 60)} »). Journal "
                f"append-only : une entree existante ne se modifie jamais. "
                f"Utiliser {SCRIPT_ARBITRAGES}. Echappatoire si voulu : "
                "AGENT_SUPERVISION_REGISTRES_REECRITURE=1 ou "
                "[registre-reecrit: <motif>] dans le message de commit.",
                [],
            )
    ajouts = new_list[len(old_list):]
    resumes = [
        f"arbitrages.json : +1 « {a.get('cible', '?')} » -> "
        f"{_tronque(a.get('decision', ''), 80)}"
        for a in ajouts if isinstance(a, dict)
    ]
    return (None, resumes)


# --------------------------------------------------------------------------- #
# veille.json — statut/pertinence modifiables, le reste non
# --------------------------------------------------------------------------- #
_VEILLE_CHAMPS_LIBRES = ("statut", "pertinence")


def _veille_id(entree):
    if not isinstance(entree, dict):
        return None
    u = (entree.get("url") or "").strip()
    if u:
        return ("url", u)
    t = (entree.get("titre") or "").strip()
    return ("titre", t) if t else None


def _check_veille(old, new):
    old_list = old.get("entrees") if isinstance(old, dict) else None
    new_list = new.get("entrees") if isinstance(new, dict) else None
    if not isinstance(old_list, list) or not isinstance(new_list, list):
        return (None, ["veille.json : structure non reconnue, comparaison "
                       "ignoree (fail-open)."])
    old_by_id = {}
    for e in old_list:
        cle = _veille_id(e)
        if cle:
            old_by_id[cle] = e
    new_by_id = {}
    for e in new_list:
        cle = _veille_id(e)
        if cle:
            new_by_id[cle] = e

    resumes = []
    for cle, ancien in old_by_id.items():
        if cle not in new_by_id:
            return (
                f"veille.json : entree supprimee (« {cle[0]} » = "
                f"« {_tronque(cle[1], 60)} »). Une trouvaille existante ne "
                f"disparait jamais du journal. Utiliser {SCRIPT_VEILLE} pour "
                "changer son statut. Echappatoire si voulu : "
                "AGENT_SUPERVISION_REGISTRES_REECRITURE=1 ou "
                "[registre-reecrit: <motif>] dans le message de commit.",
                [],
            )
        nouveau = new_by_id[cle]
        if ancien == nouveau:
            continue
        champs_changes = {
            k for k in set(ancien) | set(nouveau)
            if ancien.get(k) != nouveau.get(k)
        }
        hors_libres = champs_changes - set(_VEILLE_CHAMPS_LIBRES)
        if hors_libres:
            return (
                f"veille.json : entree (« {cle[0]} » = « {_tronque(cle[1], 60)} ») "
                f"modifiee sur des champs autres que statut/pertinence "
                f"({sorted(hors_libres)}). Seuls {SCRIPT_VEILLE} peuvent changer "
                "une entree existante (statut + pertinence). Echappatoire si "
                "voulu : AGENT_SUPERVISION_REGISTRES_REECRITURE=1 ou "
                "[registre-reecrit: <motif>] dans le message de commit.",
                [],
            )
        resumes.append(
            f"veille.json : « {_tronque(cle[1], 50)} » -> statut="
            f"{nouveau.get('statut')!r}"
        )
    for cle, nouveau in new_by_id.items():
        if cle not in old_by_id:
            resumes.append(
                f"veille.json : +1 « {_tronque(cle[1], 60)} » "
                f"(statut={nouveau.get('statut')!r})"
            )
    return (None, resumes)


# --------------------------------------------------------------------------- #
# diagnostic.json — registre a etat, jamais de refus
# --------------------------------------------------------------------------- #
def _diag_id(f):
    if not isinstance(f, dict):
        return None
    ident = f.get("_identite")
    if ident:
        return ("_identite", str(ident))
    return ("cible+titre", f"{f.get('cible', '?')}::{f.get('titre', '?')}")


def _check_diagnostic(old, new):
    old_list = old.get("findings") if isinstance(old, dict) else None
    new_list = new.get("findings") if isinstance(new, dict) else None
    if not isinstance(old_list, list) or not isinstance(new_list, list):
        return (None, ["diagnostic.json : structure non reconnue, comparaison "
                       "ignoree (fail-open)."])
    old_ids = {_diag_id(f) for f in old_list if _diag_id(f)}
    new_ids = {_diag_id(f) for f in new_list if _diag_id(f)}
    ajoutes = new_ids - old_ids
    retires = old_ids - new_ids
    resumes = []
    if ajoutes:
        resumes.append(f"diagnostic.json : {len(ajoutes)} constat(s) ajoute(s) "
                       f"(ex. {_tronque(next(iter(ajoutes))[1], 70)})")
    if retires:
        resumes.append(f"diagnostic.json : {len(retires)} constat(s) retire(s) "
                       f"(ex. {_tronque(next(iter(retires))[1], 70)})")
    return (None, resumes)


_CHECKS = {
    REG_ARBITRAGES.replace(os.sep, "/"): _check_arbitrages,
    REG_VEILLE.replace(os.sep, "/"): _check_veille,
    REG_DIAGNOSTIC.replace(os.sep, "/"): _check_diagnostic,
}


def _echappatoire(parse, cwd) -> str | None:
    """Marqueur cherche UNIQUEMENT dans les messages -m/--message et le contenu
    des fichiers -F/--file (jamais ailleurs dans la commande : un `echo` du
    marqueur hors message etait un contournement)."""
    if os.environ.get("AGENT_SUPERVISION_REGISTRES_REECRITURE"):
        return "variable AGENT_SUPERVISION_REGISTRES_REECRITURE"
    textes = list(parse["messages"])
    for f in parse["fichiers_msg"]:
        if not f or f == "-":
            continue
        try:
            with open(os.path.join(cwd, f), encoding="utf-8", errors="replace") as fh:
                textes.append(fh.read(100_000))
        except OSError:
            continue
    for t in textes:
        m = _MARQUEUR.search(t or "")
        if m:
            return m.group(0)
    return None


_REFUS_JSON = ("JSON illisible dans la version committee — un registre de "
               "gouvernance corrompu serait committe (refus depuis le finding "
               "guard_registres_commit-contournable : le fail-open laissait "
               "passer un ecrasement par du non-JSON).")


def _deny(raison):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": raison,
        }
    }))


def _rm_mv_registre(sub, args):
    """`git rm` / `git mv` visant un registre -> chemin vise, sinon None."""
    if sub not in ("rm", "mv"):
        return None
    specs = [a for a in args if not a.startswith("-")]
    for rel in _CHECKS:
        if _pathspec_couvre(rel, specs) and (sub == "mv" or specs):
            return rel
    return None


def _lire_arbre(cwd, rel):
    """Contenu de l'arbre de travail, ou None si le fichier n'existe pas."""
    try:
        with open(os.path.join(cwd, rel), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None




def _evaluer(rel, old_txt, new_txt, echappe, refus, resumes, quoi="ce commit"):
    """Compare deux versions texte d'un registre ; alimente refus/resumes."""
    def _refuser(r):
        if echappe:
            resumes.append(f"autorise par echappatoire ({echappe}) — {r}")
        else:
            refus.append(r)

    if new_txt is None:
        if old_txt is not None:
            _refuser(f"{rel} : registre SUPPRIME par {quoi} — un registre de "
                     "gouvernance ne disparait jamais. Echappatoire si voulu : "
                     "AGENT_SUPERVISION_REGISTRES_REECRITURE=1 ou "
                     "[registre-reecrit: <motif>] dans le message de commit.")
        return
    new_obj = _load_json(new_txt)
    if new_obj is None:
        _refuser(f"{rel} : {_REFUS_JSON}")
        return
    if old_txt is None:
        resumes.append(f"{rel} : fichier nouveau (pas de version anterieure) — "
                       "a relire integralement.")
        return
    old_obj = _load_json(old_txt)
    if old_obj is None:
        resumes.append(f"{rel} : version anterieure illisible, comparaison "
                       "ignoree (fail-open).")
        return
    r, s = _CHECKS[rel](old_obj, new_obj)
    if r:
        _refuser(r)
    resumes.extend(s)


# --------------------------------------------------------------------------- #
# Sous-commandes qui deplacent HEAD / une branche (revue adversariale 208b800)
# --------------------------------------------------------------------------- #
# CHOIX (documente) : on raisonne sur l'EFFET, pas sur une liste noire de noms.
# Pour chaque sous-commande qui peut ecrire un commit ou deplacer une branche, on
# calcule AVANT execution la ou les paires (version_avant, version_apres) de
# l'historique que l'operation va introduire, et on leur applique les memes
# regles qu'au commit :
#   merge <r>        : merge-base(HEAD, r) -> r  (ce que la branche apporte ;
#                      une branche simplement EN RETARD ne declenche rien)
#   rebase <r>       : idem (upstream rejoue sous nos commits) ; -i = non calculable
#   cherry-pick <c>  : c^ -> c   (a..b : a -> b)
#   revert <c>       : c -> c^
#   reset <r>        : HEAD -> r  (reculer sur un registre = suppression)
#   checkout/switch -B|-C <br> <r> : <br> -> r si <br> existe deja (sinon
#                      simple creation de branche : aucun registre reecrit)
#   update-ref <ref> <new> : <ref> -> <new> (ref nouvelle : rien a comparer)
# NON calculables avant execution -> REFUS PRUDENT (si le depot suit un registre),
# echappatoire AGENT_SUPERVISION_REGISTRES_REECRITURE=1 :
#   pull (le fetch arrive pendant la commande : faire `git fetch` puis
#   `git merge @{u}`, qui lui est calculable), rebase -i/--onto, am (sauf patchs
#   lisibles ne citant aucun registre), update-ref --stdin, alias shell (`!...`),
#   cible non resoluble.
# SANS effet sur l'historique -> ignores : checkout/switch simples, stash,
#   commit-tree (cree un objet, ne deplace aucune ref : c'est update-ref qui
#   est garde), --abort/--quit/--skip/--continue (le depart a ete garde).
_OPTS_VAL_GENERIQUES = {"-m", "-F", "-s", "-X", "--strategy", "--strategy-option",
                        "--onto", "--exec", "-x", "--message", "--file",
                        "--mainline", "--into-name", "-S", "--gpg-sign"}
_DEPLACE_HEAD = {"merge", "pull", "rebase", "cherry-pick", "revert", "am",
                 "reset", "checkout", "switch", "update-ref"}


class _NonCalculable(Exception):
    pass


def _rev(cwd, t):
    out = _run_git(["rev-parse", "--verify", "-q", f"{t}^{{commit}}"], cwd)
    return out.strip() if out and out.strip() else None


def _positionnels(args):
    pos, i = [], 0
    while i < len(args):
        t = args[i]
        if t == "--":
            break
        if t.startswith("-"):
            i += 2 if (t in _OPTS_VAL_GENERIQUES and t not in ("-x",)) else 1
            continue
        pos.append(t)
        i += 1
    return pos


def _paires_effet(sub, args, cwd):
    """-> liste de (rev_avant, rev_apres) ; leve _NonCalculable."""
    if any(a in ("--abort", "--quit", "--skip", "--continue") for a in args):
        return []
    pos = _positionnels(args)

    def rev(t):
        r = _rev(cwd, t)
        if r is None:
            raise _NonCalculable(f"cible « {t} » non resoluble")
        return r

    if sub == "pull":
        raise _NonCalculable("le fetch de `git pull` arrive pendant la commande "
                             "(faire `git fetch` puis `git merge @{u}`)")
    if sub in ("merge", "rebase"):
        if sub == "rebase" and any(a in ("-i", "--interactive", "--onto", "-r",
                                         "--rebase-merges", "--root")
                                   for a in args):
            raise _NonCalculable("rebase interactif/--onto")
        cibles = pos[:1] if sub == "rebase" else pos
        paires = []
        for t in (cibles or ["@{u}"]):
            r = rev(t)
            base = _run_git(["merge-base", "HEAD", r], cwd)
            if not base or not base.strip():
                raise _NonCalculable(f"pas de base commune avec « {t} »")
            paires.append((base.strip(), r))
        return paires
    if sub == "cherry-pick":
        paires = []
        for t in pos:
            if ".." in t:
                a, _, b = t.partition("..")
                paires.append((rev(a.rstrip(".") or "HEAD"), rev(b.lstrip(".") or "HEAD")))
            else:
                c = rev(t)
                paires.append((rev(c + "^"), c))
        return paires
    if sub == "revert":
        paires = []
        for t in pos:
            c = rev(t)
            paires.append((c, rev(c + "^")))
        return paires
    if sub == "reset":
        if pos:
            r = _rev(cwd, pos[0])
            if r is not None:
                return [("HEAD", r)]
        return []  # reset de chemins : index seulement, le commit sera garde
    if sub in ("checkout", "switch"):
        for i, a in enumerate(args):
            if a in ("-B", "-C", "--force-create") and i + 1 < len(args):
                br = args[i + 1]
                reste = [x for x in args[i + 2:] if not x.startswith("-")]
                old = _rev(cwd, f"refs/heads/{br}")
                if old is None:
                    return []  # nouvelle branche
                return [(old, rev(reste[0] if reste else "HEAD"))]
        return []
    if sub == "update-ref":
        if "--stdin" in args:
            raise _NonCalculable("update-ref --stdin")
        if "-d" in args or len(pos) < 2:
            return []
        old = _rev(cwd, pos[0])
        if old is None:
            return []
        return [(old, rev(pos[1]))]
    if sub == "am":
        if not pos:
            raise _NonCalculable("patchs lus sur l'entree standard")
        for f in pos:
            try:
                with open(os.path.join(cwd, f), encoding="utf-8",
                          errors="replace") as fh:
                    contenu = fh.read()
            except OSError:
                raise _NonCalculable(f"patch « {f} » illisible") from None
            if any(rel in contenu for rel in _CHECKS):
                raise _NonCalculable(f"le patch « {f} » touche un registre")
        return []
    return []


def _a_registres(cwd):
    out = _run_git(["ls-files", "--"] + list(_CHECKS), cwd)
    return bool(out and out.strip())


def _controler_commit(args, cwd, refus, resumes):
    parse = _parse_commit(args)
    if parse["dry_run"]:
        return
    # Version committee de chaque registre : l'index par defaut ; l'ARBRE
    # DE TRAVAIL pour -a/--all (fichiers suivis) ou un registre couvert
    # par un pathspec (`git commit -- <chemin>` indexe APRES ce hook).
    staged = _staged_paths(cwd)
    if staged is None:
        return  # git indeterminable : fail-open
    depuis_arbre = set()
    if parse["all"] or parse["pathspecs"] or parse["pathspec_file"]:
        modifies = _run_git(["diff", "HEAD", "--name-only"], cwd) or ""
        modifies = {ln.strip().replace("\\", "/")
                    for ln in modifies.splitlines() if ln.strip()}
        for rel in _CHECKS:
            if rel not in modifies:
                continue
            if parse["all"] or parse["pathspec_file"] or \
                    _pathspec_couvre(rel, parse["pathspecs"]):
                depuis_arbre.add(rel)
    vises = [p for p in _CHECKS if p in staged or p in depuis_arbre]
    if not vises:
        return
    echappe = _echappatoire(parse, cwd)
    for rel in vises:
        old_txt = _show(cwd, f"HEAD:{rel}")
        new_txt = _lire_arbre(cwd, rel) if rel in depuis_arbre \
            else _show(cwd, f":{rel}")
        _evaluer(rel, old_txt, new_txt, echappe, refus, resumes)



# --- bounded stdin read (anthropics/claude-code#87289) -------------------------
# Single source: _stdin_borne.lier_stdin (imported via a path relative to __file__).
try:
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - exported without the helper: still bounded
    def _lsb(delai=15.0, flux=None):
        import threading
        f = flux if flux is not None else sys.stdin
        boite = {}

        def _c():
            try:
                boite["v"] = f.read()
            except BaseException:  # noqa: BLE001
                boite["v"] = None
        t = threading.Thread(target=_c, daemon=True)
        t.start()
        t.join(delai)
        return None if t.is_alive() else boite.get("v")

    def _ecrire_journal_stdin(champs, cap=1_000_000, suffixe="", rotation=True):
        pass  # journal unavailable without the helper; the refusal itself is unchanged

    def _journal_attente(attente, delai):
        pass

    def _stdin_borne(delai=15.0):
        globals()["_DELAI_S"] = delai
        globals()["_ATTENTE_S"] = None
        return _lsb(delai, globals().get("_FLUX_STDIN"))


def _stdin_ou_refus(delai=15.0):
    """Guard hook: no stdin within the bound is a prudent refusal (fail-closed).

    Exit 2 blocks the tool call and shows stderr to Claude. ``os._exit`` skips
    interpreter shutdown, which can crash (0xC0000005) while the reader thread
    is still blocked — a crash code other than 2 would be a silent fail-open.
    """
    v = _stdin_borne(delai)
    delai = globals().get("_DELAI_S", delai)
    if v is None:
        _refus_prudent(f"stdin non recu en {delai:g} s", "delai", delai)
    return v

def _journal_refus(motif, delai):
    """One JSON line per refusal (review 4, Dana: measure before tuning the
    bound), with the measured wait ``attente_s``; 1 MB then rotation."""
    _ecrire_journal_stdin({"motif": motif, "delai_s": float(delai),
                           "attente_s": globals().get("_ATTENTE_S")})

def _refus_prudent(cause, motif, delai=15.0):
    _os = __import__("os")
    nom = _os.path.splitext(_os.path.basename(__file__))[0]
    try:  # UTF-8 bytes on fd 2: the harness reads UTF-8, a cp1252 dash is mojibake
        _journal_refus(motif, delai)
        _os.write(2, f"{nom}: {cause} — refus prudent, relancer la commande\n".encode())
    finally:
        _os._exit(2)

def _json_ou_refus(delai=15.0):
    """Guard hook: an empty, non-JSON or non-object payload is refused too
    (review 4, Vex) — only a VALID payload reaches the guard's own fail-open."""
    brut = _stdin_ou_refus(delai)
    delai = globals().get("_DELAI_S", delai)
    try:
        if isinstance(brut, bytes):
            brut = brut.decode("utf-8", "replace")
        data = __import__("json").loads(brut)
    except Exception:  # noqa: BLE001
        data = None
    if not isinstance(data, dict):
        _refus_prudent("entree illisible", "illisible", delai)
    return data


def main() -> None:
    try:
        data = _json_ou_refus()
    except Exception:
        return  # fail-open

    try:
        cmd = (data.get("tool_input") or {}).get("command") or ""
        if not cmd:
            return
        ctx = {"dirs": [], "env": {}, "mots_git": [0]}
        invocations = _git_invocations(cmd, ctx)
        if not invocations:
            return

        env_ok = bool(os.environ.get("AGENT_SUPERVISION_REGISTRES_REECRITURE"))
        echappe_env = "variable AGENT_SUPERVISION_REGISTRES_REECRITURE" if env_ok else None
        base_cwd = _chemin_natif(os.environ.get("CLAUDE_PROJECT_DIR")
                                 or data.get("cwd") or HUB)

        refus, resumes = [], []
        opaques = _opaques_refusables(invocations, ctx)  # C2 + B5: see that function
        if opaques and not env_ok and _a_registres(base_cwd):
            _deny("Commande refusee — integrite des registres (ASI06) : forme "
                  f"non analysable ({'; '.join(opaques)}) dans une commande qui "
                  "cite `git`, sur un depot qui suit un registre de gouvernance "
                  "— refus prudent. Ecrire la commande git en clair, ou "
                  "echappatoire si voulu : AGENT_SUPERVISION_REGISTRES_REECRITURE=1.")
            return
        for inv in invocations:
            if inv.get("sub") is None:
                continue
            cwd = base_cwd
            for d in inv["dirs"]:  # `git -C <dir>` / `cd` : relatif au precedent
                cwd = os.path.join(cwd, _chemin_natif(d))
            _GIT_ENV.clear()
            if inv.get("git_dir"):
                _GIT_ENV["GIT_DIR"] = os.path.abspath(
                    os.path.join(cwd, _chemin_natif(inv["git_dir"])))
            if inv.get("work_tree"):
                cwd = os.path.abspath(os.path.join(cwd, _chemin_natif(inv["work_tree"])))
                _GIT_ENV["GIT_WORK_TREE"] = cwd
            sub, args = _resoudre_alias(inv, cwd)

            vise = _rm_mv_registre(sub, args)
            if vise and not env_ok:
                _deny(f"Commande refusee — integrite des registres (ASI06) : "
                      f"`git {sub}` vise {vise}, un registre de gouvernance ne "
                      "se supprime ni ne se deplace. Echappatoire si voulu : "
                      "AGENT_SUPERVISION_REGISTRES_REECRITURE=1.")
                return

            if sub == "commit":
                _controler_commit(args, cwd, refus, resumes)
            elif sub == "!shell" or sub in _DEPLACE_HEAD:
                try:
                    if sub == "!shell":
                        raise _NonCalculable("alias shell (`!...`) : effet inconnu")
                    paires = _paires_effet(sub, args, cwd)
                except _NonCalculable as exc:
                    if not env_ok and _a_registres(cwd):
                        refus.append(
                            f"`git {inv['sub']}` : effet sur les registres non "
                            f"calculable avant execution ({exc}) — refus prudent. "
                            "Echappatoire si voulu : "
                            "AGENT_SUPERVISION_REGISTRES_REECRITURE=1.")
                    continue
                for avant, apres in paires:
                    for rel in _CHECKS:
                        old_txt = _show(cwd, f"{avant}:{rel}")
                        new_txt = _show(cwd, f"{apres}:{rel}")
                        if old_txt == new_txt:
                            continue
                        _evaluer(rel, old_txt, new_txt, echappe_env, refus,
                                 resumes, quoi=f"`git {inv['sub']}`")

        if refus:
            _deny("Commande refusee — integrite des registres (ASI06) : "
                  + " | ".join(refus))
            return

        if resumes:
            msg = "Registres touches par cette commande — a relire :\n- " + "\n- ".join(resumes)
            print(json.dumps({
                "systemMessage": msg,
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "additionalContext": msg,
                },
            }))
    except Exception:
        return  # fail-open : jamais de blocage sur une erreur interne du hook


if __name__ == "__main__":
    main()
