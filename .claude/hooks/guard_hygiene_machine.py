"""guard_hygiene_machine - le sous-agent `hygiene-machine` n'applique pas ses interdits (story 7.17, 32.5).

Le mandat `.claude/agents/hygiene-machine.md` interdit a l'agent : arreter un processus,
supprimer, git add/commit/push, redemarrer, toucher a Defender, lancer une commande d'entretien
ou de purge avec `--appliquer`. Mais `Bash` et `PowerShell` lui sont accordes : le texte seul ne
s'applique pas. Ce hook (PreToolUse Bash|PowerShell, appele par le dispatcher) refuse ces gestes.
C'est un GARDE-FOU syntaxique, pas une frontiere de securite. Il vit dans le dispatcher
PreToolUse de `settings.json` du projet ; un projet qui ne l'y cable pas n'a aucune garde.

CIBLE : UNIQUEMENT cet agent. Signal : `agent_type == "hygiene-machine"` dans le JSON d'entree
(champ `agent_type` present uniquement en sous-agent ; meme forme que lit guard_service.py).
Une session principale, un autre sous-agent, ou un payload sans `agent_type` ne sont JAMAIS
bloques.

RAISON TYPEE : `guard_hygiene_machine[<famille>]` avec famille parmi processus, suppression,
git, redemarrage, defender, entretien-appliquer, obfuscation, consentement.

`--appliquer` (fix pass of lot 32.5) : REFUSE sur toute commande de l'agent, quel que soit le
nom du script (un mot `--appliquer` ou un prefixe argparse sans ambiguite : `--a`, `--appl`,
`-Appl` PowerShell ; `--appliquer=1` aussi). Le test ne regarde plus le nom du script : la simulation
et la lecture (`Get-Content` d'un chemin contenant purge ou entretien, `git log --grep=purge`)
restent permises, il n'y a pas de faux positif par sous-chaine.

FAMILLE `consentement` : toute commande qui CITE le fichier de consentement (nom, concatenation
de chaines, joker, commande encodee en base64) est refusee, MEME avec un consentement du jour :
ce fichier est le levier de l'utilisateur, l'agent ne le lit ni ne l'ecrit. Citer le fichier dans
un commentaire ou une chaine est refuse aussi (faux positif assume). Le garde ne voit que Bash et
PowerShell : l'agent n'a aucun outil fichier (champ `tools` de son mandat) et le matcher des outils
fichier de `settings.json` ne le liste pas. La branche qui visait Write, Edit, MultiEdit et
NotebookEdit etait donc inatteignable : elle est retiree (lot 32.5b, decision utilisateur
2026-12-13) et un test epingle cette precondition ; si l'agent recoit un outil fichier un jour, la
branche est a ecrire de nouveau.

CONSENTEMENT LOCAL (story 32.5) : le fichier `.claude/consentement_hygiene_machine.json` du
projet, ecrit par l'utilisateur, leve le refus le jour de sa date. Forme :
`{"consentements": [{"date": "AAAA-MM-JJ", "decision": "ACCEPTE : ...",
"familles": ["processus"]}]}`. Une entree de la date du jour (ISO exacte, espaces autour retires)
dont la decision commence par le MOT ACCEPTE (ou ACCEPT\u00c9 ; `ACCEPTER`, `ACCEPTEE` ne
comptent pas) leve le refus, mais SEULEMENT pour les familles que son champ `familles` nomme.
`familles` est OBLIGATOIRE (lot 32.5b, decision utilisateur 2026-12-13, qui remplace la levee de
toutes les familles du lot 32.5) : absent, `[]`, ou une valeur qui n'est pas une liste de noms :
rien n'est leve, un oubli refuse et n'ouvre rien. La famille `consentement` n'est jamais levable.
Les noms sont EXACTS (casse et espaces compris : `["Processus"]`, `[" git"]` ou `["foo"]` ne
levent rien). Une commande ENCHAINEE (`git reset --hard; Stop-Process -Name x`, `&&`, `$(...)`,
`bash -c "..."`) touche plusieurs familles : CHACUNE doit etre levee, un consentement pour la
premiere seule ne leve pas les autres (lot 32.5b, relecture a trois voix). Le refus nomme la
premiere famille non levee et liste toutes celles que la commande touche.
Fichier absent, illisible ou mal forme : refus, AUCUN repli par variable d'environnement (un BOM
UTF-8 est tolere). L'ancien levier par une entree de registre d'arbitrages n'existe plus.

DECISIONS D'ECHEC (ecrites ici, testees ; critere AC32.5.4 amende le 2026-12-13) :
- entree illisible (vide, non-JSON, non-objet), ou rien recu dans la borne de lecture : FERME,
  exit 2. Raison : garde de commande du regime D31, une entree qu'elle ne sait pas lire peut etre
  celle de l'agent qu'elle doit tenir, la laisser passer ouvrirait le geste interdit. Le cadrage
  de la 32.5 ecrivait l'inverse ; l'utilisateur a tranche FERME le 2026-12-13 ;
- `agent_type` absent ou autre : OUVERT, aucune sortie - ce n'est pas l'agent, et une session
  non visee ne doit jamais etre bloquee ;
- exception interne dans l'analyse : OUVERT (comme guard_service) ; le dispatcher la journalise.

LIMITES RESIDUELLES (connues, non poursuivies) : indirection, alias, concatenation de chaines,
backticks ; enveloppes de prefixe (env, nohup, timeout, xargs, find -delete) ; WMI/CIM
Terminate ; commandes git hors de la liste du mandat ; ECRITURE INDIRECTE du fichier de
consentement, voir LIMITE CONNUE plus bas ; `--appliquer` epele sans tiret ou compose a
l'execution ; `agent_type` compare au nom exact `hygiene-machine` ou a `<espace>:hygiene-machine` : un autre
nom prefixe par le moteur desactiverait le garde. Faux positifs assumes : `git add --help`, un
mot `--appliquer` donne a grep ou a Select-String (le mot est refuse partout, meme cite), un guillemet jamais ferme (refus).

LIMITE CONNUE (decision utilisateur 2026-12-13) : l'ECRITURE INDIRECTE du consentement n'est PAS
detectee et aucun code ne la poursuit. Une commande qui ne CITE pas le nom du fichier (un script du
projet qui l'ecrit, une variable, un chemin construit, la copie d'un autre fichier, une copie du
dossier parent, un joker qui n'epelle pas le nom) passe : ce garde lit le texte de la commande, il
ne suit ni les processus lances ni leurs effets. Le fichier reste le levier de l'utilisateur par
convention (mandat, refus de toute citation) et non par une frontiere ; des tests epinglent cette
limite pour qu'elle ne soit jamais changee sans decision.

Portee honnete : analyse syntaxique des segments (separateurs ; && || | { } ( ) et saut de
ligne HORS guillemets ; corps de `pwsh|powershell|cmd|bash|sh -c|-Command`, -EncodedCommand
decode, iex refuse, Start-Process, .Kill()). Un geste obfusque (variable, concatenation,
WMI/CIM Terminate) peut passer. Texte de refus en ASCII.
"""
from __future__ import annotations

import functools
import json
import os
import re
import sys

AGENT = "hygiene-machine"
CONSENTEMENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "consentement_hygiene_machine.json")
LEVIER = "consentement_hygiene_machine"  # stem of the consent file the agent must never cite
FAMILLE_LEVIER = "consentement"
ACCEPTE = re.compile(r"\s*ACCEPT[E\u00c9](?!\w)")  # the WORD: ACCEPTER / ACCEPTEE do not count

AFFECTATION = re.compile(r"^[A-Za-z_]\w*=")
# group 1 = opening line (kept: it holds real commands), 2 = quote of the delimiter, 4 = body
HEREDOC = re.compile(r"(<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*\n)(.*?)\n[ \t]*\3[ \t]*(?=\r?\n|$)", re.S)
SOUS_CMD = re.compile(r"\$\(([^()]*)\)")
SEPS = (";", "&&", "||", "|", "&", "\n", "\r", "{", "}", "(", ")")
POSIX_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
PS_SHELLS = {"pwsh", "powershell"}
# HO-3: pwsh/powershell flags that CONSUME the next word (it is their value, not the command)
PS_OPTS_AVEC_VALEUR = {"-executionpolicy", "-ep", "-windowstyle", "-w", "-inputformat", "-if",
                       "-outputformat", "-of", "-workingdirectory", "-wd", "-configurationname",
                       "-config", "-settingsfile", "-custompipename", "-version", "-v"}
PS_OPTS_SANS_COMMANDE = {"-file", "-f"}  # the rest are script ARGUMENTS: behaviour unchanged
SHELLS = POSIX_SHELLS | PS_SHELLS | {"cmd"}
MOTS_CLES = {"if", "elseif", "else", "while", "foreach", "for", "do", "try", "catch", "finally",
             "then", "&", ".", "sudo", "command", "exec", "call", "!"}
DEMARREURS = {"start-process", "start", "saps"}
EVALUATION = {"iex", "invoke-expression"}
DEFENDER = re.compile(r"^[a-z]+-mp[a-z]+$")

FAMILLES = {
    "processus": {"stop-process", "spps", "sps", "kill", "taskkill", "pkill", "killall",
                  "stop-service"},
    "suppression": {"remove-item", "ri", "rm", "del", "erase", "rd", "rmdir"},
    "redemarrage": {"shutdown", "restart-computer", "stop-computer"},
    "defender": {"mpcmdrun"},
}
# The names an entry of the consent file can lift (exact, case and blanks included): `consentement`
# is never liftable, an unknown name lifts nothing (lot 32.5b, voice 3 of the review).
FAMILLES_LEVABLES = frozenset(FAMILLES) | {"git", "entretien-appliquer", "obfuscation"}
GIT_INTERDITS = {"add", "commit", "push", "reset", "rm", "clean"}
GIT_WORKTREE_INTERDITS = {"remove", "prune", "move"}
GIT_OPTS_AVEC_VALEUR = {"-c", "-C", "--git-dir", "--work-tree", "--namespace"}


def _mot(token: str) -> str:
    t = token.strip("\"'`").replace("\\", "/").rsplit("/", 1)[-1].lower()
    return t[:-4] if t.endswith(".exe") else t


def _decouper(cmd: str):
    """Segments de `cmd`, separes HORS guillemets (une chaine citee est une donnee)."""
    segs, cur, q, i = [], [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if not q and c == "#" and _debut_commentaire(cmd, i):
            # commentaire PowerShell/Bash : jusqu'a la fin de ligne (une apostrophe y est du texte)
            j = cmd.find("\n", i)
            i = len(cmd) if j < 0 else j
            continue
        if q:
            cur.append(c)
            q = None if c == q else q
            i += 1
            continue
        if c in "\"'":
            q = c
            cur.append(c)
            i += 1
            continue
        sep = next((x for x in SEPS if cmd.startswith(x, i)), None)
        if sep:
            segs.append("".join(cur))
            cur = []
            i += len(sep)
            continue
        cur.append(c)
        i += 1
    segs.append("".join(cur))
    return [x for x in segs if x.strip()], q is not None  # q ouvert = guillemet non ferme


def _mots(seg: str):
    """Mots d'un segment, guillemets respectes (un mot cite reste UN mot, sans guillemets)."""
    mots, cur, q, vide = [], [], None, True
    for c in seg:
        if q:
            if c == q:
                q = None
            else:
                cur.append(c)
        elif c in "\"'":
            q, vide = c, False
        elif c.isspace():
            if cur or not vide:
                mots.append("".join(cur))
            cur, vide = [], True
        else:
            cur.append(c)
            vide = False
    if cur or not vide:
        mots.append("".join(cur))
    return mots


def _masque(seg: str) -> str:
    """`seg` dont le contenu des chaines citees est remplace par des espaces."""
    out, q = [], None
    for c in seg:
        if q:
            out.append(c if c == q else " ")
            q = None if c == q else q
        else:
            out.append(c)
            q = c if c in "\"'" else None
    return "".join(out)


def _masque_simples(seg: str) -> str:
    """`seg` dont le contenu des chaines entre APOSTROPHES est masque (le shell n'y execute
    rien) ; les guillemets doubles restent lisibles : `$(...)` y est execute."""
    out, q = [], None  # q : None, "'" ou '"' (une apostrophe dans "..." n'ouvre rien)
    for c in seg:
        if q == "'":
            out.append("'" if c == "'" else " ")
            q = None if c == "'" else q
        else:
            out.append(c)
            if q is None and c in "\"'":
                q = c
            elif q == '"' and c == '"':
                q = None
    return "".join(out)


def _hors_texte(prefixe: str) -> bool:
    """Vrai si la fin de `prefixe` est ni dans une chaine citee ni dans un commentaire."""
    q, com = None, False
    for i, c in enumerate(prefixe):
        if com:
            com = c != "\n"
        elif q:
            q = None if c == q else q
        elif c in "\"'":
            q = c
        elif c == "#" and _debut_commentaire(prefixe, i):
            com = True
    return q is None and not com


def _debut_commentaire(cmd: str, i: int) -> bool:
    """`#` ouvre un commentaire en debut de mot ; pas dans `${#a}`, `$#`, `a#b`."""
    return i == 0 or cmd[i - 1].isspace() or cmd[i - 1] in ";|&()"


def _retirer_heredocs(cmd: str, corps_exec: list) -> str:
    """Retire les corps de heredoc (donnees), SEULEMENT pour un `<<MOT` hors chaine citee et
    hors commentaire : sinon le shell executerait les lignes suivantes, on les garde."""
    sortie, pos = [], 0
    while True:
        mt = HEREDOC.search(cmd, pos)
        if mt is None:
            break
        if not _hors_texte(cmd[:mt.start()]):
            sortie.append(cmd[pos:mt.start() + 2])
            pos = mt.start() + 2
            continue
        sortie.append(cmd[pos:mt.start()])
        if not mt.group(2):
            corps_exec.append(mt.group(4))
        sortie.append(mt.group(1) + "HEREDOC")
        pos = mt.end()
    sortie.append(cmd[pos:])
    return "".join(sortie)


def _decoder(b64: str) -> str | None:
    import base64
    try:
        return base64.b64decode(b64, validate=True).decode("utf-16-le")
    except Exception:  # noqa: BLE001
        return None


def _ajouter(liste: list, autres) -> list:
    """Append the families of `autres` that `liste` does not hold yet (order of discovery kept)."""
    for f in autres:
        if f and f not in liste:
            liste.append(f)
    return liste


def _familles_base(mots: list, depth: int = 0) -> list:
    """Every family one simple command (the words of ONE segment) touches, in discovery order."""
    mots = list(mots)
    while mots and (AFFECTATION.match(mots[0]) or mots[0].lower() in MOTS_CLES):
        mots.pop(0)
    if not mots:
        return []
    m = [_mot(t) for t in mots]
    w0 = m[0]
    if w0 in SHELLS:
        if depth >= 4:
            return ["obfuscation"]
        saute = False
        for i, brut in enumerate(mots[1:], 1):
            nom, sep, reste = brut.partition(":") if w0 in PS_SHELLS and brut.startswith("-") else (brut, "", "")
            t = nom.lower()
            if saute:  # value of the previous pwsh flag (-ExecutionPolicy Bypass)
                saute = False
                continue
            suite = ([reste] if sep and reste else []) + mots[i + 1:]  # -Command:corps
            # -EncodedCommand et ses abreviations (PowerShell seulement : `bash -e` est errexit)
            if w0 in PS_SHELLS and (t in ("-e", "-ec") or (len(t) >= 3
                                                            and "-encodedcommand".startswith(t))):
                if not suite:
                    return []
                corps = _decoder(suite[0])
                return toutes_familles(corps, depth + 1) if corps is not None else ["obfuscation"]
            ps_cmd = w0 in PS_SHELLS and len(t) >= 2 and "-command".startswith(t)
            sh_cmd = w0 in POSIX_SHELLS and re.fullmatch(r"-[a-z]*c", t) is not None
            cmd_cmd = w0 == "cmd" and t in ("/c", "/k", "/r")
            if (ps_cmd or sh_cmd or cmd_cmd) and suite:
                return toutes_familles(" ".join(suite), depth + 1)
            if w0 in PS_SHELLS and not sep:  # HO-3: no -Command, the rest IS the command
                if t in PS_OPTS_SANS_COMMANDE:
                    return []
                if t in PS_OPTS_AVEC_VALEUR:
                    saute = True
                elif not t.startswith("-"):
                    return toutes_familles(" ".join(mots[i:]), depth + 1)
        return []
    if w0 in EVALUATION:
        return ["obfuscation"]
    if w0 in DEMARREURS:
        if depth >= 4:
            return ["obfuscation"]
        plat = " ".join(mots[1:]).replace(",", " ").split()  # -ArgumentList '/c','del x'
        trouvees: list = []
        for i in range(len(plat)):  # EVERY suffix: the program may sit anywhere in the arguments
            _ajouter(trouvees, _familles_suffixe(tuple(plat[i:]), depth + 1))
        return trouvees
    if w0 == "sc" and len(m) >= 3 and m[1] in ("stop", "delete", "config"):
        return ["defender" if re.search(r"defend|windefend|sense", " ".join(m[2:])) else "processus"]
    if w0 == "stop-service" and re.search(r"defend|sense", " ".join(m[1:])):
        return ["defender"]
    for fam, noms in FAMILLES.items():
        if w0 in noms:
            return [fam]
    if DEFENDER.match(w0):
        return ["defender"]
    if w0 == "git":
        i = 1
        while i < len(mots):
            if mots[i] in GIT_OPTS_AVEC_VALEUR:
                i += 2
            elif mots[i].startswith("-"):
                i += 1
            else:
                break
        if i < len(m):
            if m[i] in GIT_INTERDITS:
                return ["git"]
            if m[i] == "worktree":
                reste = [x for x in m[i + 1:] if not x.startswith("-")]
                if reste and reste[0] in GIT_WORKTREE_INTERDITS:
                    return ["git"]
        return []
    return []


def _prefixe_appliquer(mot: str) -> bool:
    """`mot` est `--appliquer`, ou un prefixe que argparse lirait comme lui (`--a`, `--appl`,
    `--appliquer=1`), ou la forme PowerShell `-Appl...` (au moins 4 lettres : `-a` reste libre)."""
    t = re.split(r"[=:]", mot.lower(), maxsplit=1)[0]
    if t.startswith("--"):
        return len(t) >= 3 and "--appliquer".startswith(t)
    return t.startswith("-") and len(t) >= 5 and "-appliquer".startswith(t)


def _familles_mots(mots: list, depth: int = 0) -> list:
    fams = _familles_base(mots, depth)
    # ANY command that carries `--appliquer`, whatever the script name (a shell running a script
    # included): the lexical test on the script name let conhost_orphelins, tmp_lot... through.
    # It is a family of its own, ADDED to the one the command already has (`git reset --hard
    # --appliquer` touches both).
    if any(_prefixe_appliquer(t) for t in mots):
        _ajouter(fams, ["entretien-appliquer"])
    return fams


@functools.lru_cache(maxsize=4096)
def _familles_suffixe(mots: tuple, depth: int) -> tuple:
    """`_familles_mots` of a suffix of the arguments of a starter, memoised: scanning EVERY suffix
    (the union, no longer the first hit) would be quartic on `start start start ...` otherwise."""
    return tuple(_familles_mots(list(mots), depth))


def _decoder_jeton(jeton: str, codage: str) -> str | None:
    """`jeton` base64-decoded then decoded as `codage`, or None when it is not valid for it."""
    try:
        import base64
        return base64.b64decode(jeton + "=" * (-len(jeton) % 4)).decode(codage)
    except Exception:  # noqa: BLE001
        return None


def _cite_levier(texte: str, depth: int = 0) -> bool:
    """Vrai si `texte` cite le fichier de consentement : nom, quotes/backticks/`+` retires (une
    concatenation `'consentement_'+'hygiene_machine'`), joker sur le nom, ou jeton base64 qui
    decode (UTF-16 ou UTF-8) vers un texte qui le cite."""
    bas = texte.lower().replace("\\", "/")
    nu = re.sub(r"['\"`+]", "", bas)
    if (LEVIER in nu or re.search(r"consent\w*[*?\[]", nu)
            or re.search(r"[*?\[]\w*_hygiene_machine", nu)):
        return True
    if depth >= 2:
        return False
    for jeton in re.findall(r"[A-Za-z0-9+/]{16,}={0,2}", texte):
        for codage in ("utf-16-le", "utf-8"):
            clair = _decoder_jeton(jeton, codage)
            if clair is not None and _cite_levier(clair, depth + 1):
                return True
    return False


def toutes_familles(cmd: str, depth: int = 0) -> list:
    """EVERY family of forbidden gesture `cmd` touches, in discovery order (lot 32.5b, voice 1 of
    the review: a chained command `git reset --hard; Stop-Process x` touches two, and a consent
    for the first one must not lift the second). `consentement` comes alone and first: citing the
    lever is refused whatever else the command does."""
    if depth == 0 and _cite_levier(cmd):  # the raw text holds every nested string and heredoc
        return [FAMILLE_LEVIER]
    trouvees: list = []
    corps_exec = []  # corps de heredoc NON cite : seul `$(...)` y est execute

    cmd = _retirer_heredocs(cmd, corps_exec)
    # `$(...)` s'execute hors apostrophes (guillemets doubles, heredoc non cite) : l'analyser
    if depth < 4:
        texte = _masque_simples(cmd) + "\n" + "\n".join(corps_exec)
        for sub in SOUS_CMD.findall(texte):
            _ajouter(trouvees, toutes_familles(sub, depth + 1))
    if re.search(r"\.\s*kill\s*\(", _masque(cmd), re.I):  # avant la coupe sur ( )
        _ajouter(trouvees, ["processus"])
    segs, ouvert = _decouper(cmd)
    for seg in segs:
        _ajouter(trouvees, _familles_mots(_mots(seg), depth))
    if ouvert:  # FERME : un guillemet jamais ferme masque la fin de la commande
        _ajouter(trouvees, ["obfuscation"])
    return trouvees


def famille(cmd: str, depth: int = 0) -> str | None:
    """The FIRST family of forbidden gesture `cmd` touches (the one the refusal is typed with), or
    None. The lift decision uses `toutes_familles`: every family must be lifted."""
    fams = toutes_familles(cmd, depth)
    return fams[0] if fams else None


def _familles_levables(e: dict) -> list:
    """The family names an entry can lift. `familles` is MANDATORY (lot 32.5b, user decision
    2026-12-13): absent, not a list, or no liftable name in it: nothing. Names are exact and
    `consentement` is never liftable."""
    liste = e.get("familles")
    if not isinstance(liste, list):
        return []
    # exact names (case and blanks count): `["Processus"]` or `["foo"]` lifts nothing, fail-closed
    return [f for f in liste if isinstance(f, str) and f in FAMILLES_LEVABLES]


def _entree_leve(e, jour: str, fam) -> bool:
    """L'entree `e` du fichier de consentement leve-t-elle `fam` le jour `jour` ? `fam` None : la
    question est seulement 'a usable entry of the day exists' (it lifts at least one family)."""
    if not isinstance(e, dict):
        return False
    date, decision = e.get("date"), e.get("decision")
    if not (isinstance(date, str) and date.strip() == jour):
        return False
    if not (isinstance(decision, str) and ACCEPTE.match(decision)):
        return False
    levables = _familles_levables(e)
    return bool(levables) if fam is None else fam in levables


def consentement_du_jour(aujourdhui=None, fam=None) -> bool:
    """Un consentement utilisateur DATE leve le refus : entree du fichier de consentement local
    dont `date == AAAA-MM-JJ` d'AUJOURD'HUI (valable ce jour seulement), dont `decision` commence
    par le mot ACCEPTE et dont `familles` (OBLIGATOIRE) nomme `fam`. Fichier absent, illisible
    ou mal forme : False (refus, pas de repli). Un BOM UTF-8 est tolere."""
    import datetime
    jour = aujourdhui or datetime.date.today()
    if isinstance(jour, datetime.datetime):
        jour = jour.date()
    jour = jour.isoformat()
    try:
        with open(CONSENTEMENT, encoding="utf-8-sig") as f:
            liste = json.load(f)["consentements"]
        return any(_entree_leve(e, jour, fam) for e in liste)
    except Exception:  # noqa: BLE001
        return False


def est_agent(data: dict) -> bool:
    at = data.get("agent_type")
    # exact name, or a plugin-namespaced one (`plugin:hygiene-machine`); never a mere prefix
    return isinstance(at, str) and (at == AGENT or at.endswith(":" + AGENT))


def raison(fam: str, requises=None) -> str:
    """The refusal text, typed with `fam`. `requises`: every family of a chained command (the whole
    scope the `familles` field must name to lift it), default the one family."""
    if fam == FAMILLE_LEVIER:
        return ("guard_hygiene_machine[consentement] : le fichier "
                ".claude/consentement_hygiene_machine.json est le levier de l'utilisateur : tu ne "
                "le cites, ne le lis et ne l'ecris pas, meme avec un consentement du jour. Ecris "
                "la proposition dans ton contrat de sortie.")
    liste = json.dumps(list(requises) if requises else [fam])
    chaine = (" Cette commande touche plusieurs familles : CHACUNE doit etre levee."
              if requises and len(requises) > 1 else "")
    return (f"guard_hygiene_machine[{fam}] : l'agent hygiene-machine ne lance pas ce geste "
            f"(famille {fam}) : son mandat l'interdit, il PROPOSE et l'utilisateur arbitre. "
            "Consentement local : entree datee du jour dans "
            ".claude/consentement_hygiene_machine.json, posee par l'utilisateur, avec le champ "
            f"obligatoire \"familles\": {liste} (sans lui rien n'est leve).{chaine} Ecris la "
            "proposition dans ton contrat de sortie.")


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


def main() -> int:
    data = _json_ou_refus()  # FERME : no stdin within the bound / unreadable -> exit 2
    try:
        if not est_agent(data):
            return 0  # OUVERT : pas l'agent
        outil = data.get("tool_name")
        if not isinstance(outil, str) or outil.lower() not in ("bash", "powershell"):
            return 0  # the guard sees the shell tools only (see the docstring: no file-tool branch)
        entree = data.get("tool_input")
        cmd = entree.get("command") if isinstance(entree, dict) else None
        if not isinstance(cmd, str) or not cmd:
            return 0
        fams = toutes_familles(cmd)
        # EVERY family of the command must be lifted: the first one still refused types the refusal
        # (`consentement` is never lifted, and comes alone)
        refusee = next((f for f in fams
                        if f == FAMILLE_LEVIER or not consentement_du_jour(fam=f)), None)
        if refusee is None:
            return 0  # nothing forbidden, or no family of the command is left refused
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": raison(refusee, fams)}}))
    except Exception:  # noqa: BLE001 - OUVERT sur exception interne
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
