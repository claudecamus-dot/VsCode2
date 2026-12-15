"""guard_service — un SOUS-AGENT ne lance, ne redémarre ni ne purge un service.

Finding `flotte:mandat-sous-agent-ne-tient-pas-sans-hook-serveur` (2026-09-08, arbitré
le jour même). Le matin, le hub avait inscrit au canon du brief autoportant la clause
« n'utiliser qu'un serveur déjà en écoute qu'on n'a pas démarré, sinon écrire "non
vérifié au rendu" » (agent-orchestrator § 2 ter, commit 3b9feba). L'après-midi, la
session VSCode2 rapportait qu'un de SES sous-agents de lecture, mandat explicite « ne
lance pas de serveur », avait démarré un uvicorn sur le port 8040 pointé sur la vraie
`data/app.db`. Une consigne s'adresse au modèle ; ce hook s'adresse à l'outil — même
mécanique que `guard_destructive_git`.

CE QU'IL REFUSE, en contexte sous-agent (PreToolUse Bash + PowerShell), quand la
commande EST le lanceur (position de commande dans un segment, pas une simple mention :
`grep -rn uvicorn app/` passe, `uvicorn app:app` non) :
- lancer : uvicorn, gunicorn, flask run, `py|python -m uvicorn|gunicorn|http.server`,
  npm|yarn|pnpm start|dev|serve, serve_wiki.py, serveur-dev.ps1 sans `-StopOnly` ;
- purger : Stop-Process, taskkill, Get-ProcessusServeur, pkill, kill <pid>.
  EXCEPTION (2026-11-02, "corrige le garde-fou") : un sous-agent peut arreter le
  navigateur de TEST qu'il a lance (Chrome headless, profil C:/tmp/vep1/prof, port 9333,
  reste vivant jusqu'au faucheur SessionStart). Permis seulement si le segment vise UN
  PID explicite (`taskkill [/F] [/T] /PID <n>`, `Stop-Process -Id <n> [-Force]`,
  `kill [-9] <n>`) ET que ce PID, resolu a l'execution du hook (Get-CimInstance, delai
  5 s ; mesure 2026-11-02 sous charge : 4.2-4.6 s, 3 s echouait 2 fois sur 3), est chrome/msedge avec `--user-data-dir` sous C:/tmp. Tout le reste reste
  refuse : /IM, -Name, pkill, plusieurs PID, PID non resolu (FAIL-CLOSED pour la purge),
  navigateur hors C:/tmp, PID d'un serveur. Un sous-agent ne purge jamais un SERVEUR.
`serveur-dev.ps1 -StopOnly` reste permis : c'est l'arrêt scopé au port, le geste qui a
justement servi à réparer l'incident.

CONTEXTE SOUS-AGENT — deux signaux, le premier documenté, le second mesuré :
1. `agent_id` / `agent_type` dans le JSON d'entrée, « présents uniquement lors de
   l'exécution dans un sous-agent » (doc Claude Code, hooks reference, lue le 2026-09-08) ;
2. `transcript_path` sous `<session>/subagents/agent-<id>.jsonl` (mesuré sur ce poste :
   `~/.claude/projects/<projet>/<session>/subagents/agent-a90054a75a8bd6021.jsonl`, qui
   porte les 34 appels Bash du sous-agent et pas le transcript principal).
Session principale : INACTIF par défaut (proposition (C) du finding, décision par projet) ;
`GUARD_SERVICE_PRINCIPALE=1` dans l'environnement (section `env` de settings.json) l'y
étend.

Payload illisible (vide, non-JSON, non-objet) : REFUS prudent, exit 2 (revue n4,
Vex : un payload tronque passait en silence). FAIL-OPEN : commande vide, outil inattendu, contexte non identifié ou
toute exception -> le hook ne dit rien. Un garde-fou qui bloque tout au premier cas non
prévu est retiré dans l'heure (leçon hook-chemin-relatif-casse-toute-commande).
Texte de refus en ASCII : lisible quel que soit l'encodage de la console (leçon
tester-un-hook-comme-la-production).
"""

from __future__ import annotations

import json
import os
import re
import sys

HEREDOC = re.compile(r"<<-?\s*'?\"?(\w+)'?\"?([^\n]*)\n.*?\n\1(?=\r?\n|$)", re.S)
# A lone `&` (bash background / PowerShell call operator) also starts a command; `&&`,
# `2>&1`, `>&2`, `&>` do not (HO-1).
SEPARATEURS = re.compile(r"\s*(?:&&|\|\||;|\||(?<![>&<])&(?![&>])|\r?\n)\s*")
AFFECTATION = re.compile(r"^[A-Za-z_]\w*=")
PYTHONS = {"py", "python", "python3", "python.exe", "py.exe"}
LANCEURS_PS = {"pwsh", "pwsh.exe", "powershell", "powershell.exe", "&", ".", "-file"}
PURGES = {"stop-process", "taskkill", "pkill", "get-processusserveur"}


def _strip_heredocs(cmd: str) -> str:
    """Le corps d'un heredoc est une DONNÉE (script, message de commit) : y lire
    « uvicorn » n'est pas lancer uvicorn."""
    # Only the BODY is data: the rest of the opening line (`<<EOF && cmd`) is kept (HO-2).
    return HEREDOC.sub(lambda m: "<<HEREDOC" + m.group(2), cmd)


def _mot(token: str) -> str:
    """Nom de commande normalisé : sans guillemets ni chemin, en minuscules."""
    t = token.strip("\"'`")
    t = t.replace("\\", "/").rsplit("/", 1)[-1]
    return t.lower()


_ESPERLUETTE_SEULE = re.compile(r"(?<![>&<])&(?![&>])")
_MASQUE = "\x00"


def _masquer_esperluettes(cmd: str) -> str:
    """Hide a lone `&` inside a CLOSED quoted string (`git commit -m "fix & npm start"`):
    it is text, not a separator. An unclosed quote masks nothing (fail-closed)."""
    sortie, i = [], 0
    while i < len(cmd):
        c = cmd[i]
        fin = cmd.find(c, i + 1) if c in "\"'" else -1
        if fin == -1:
            sortie.append(c)
            i += 1
            continue
        sortie.append(_ESPERLUETTE_SEULE.sub(_MASQUE, cmd[i:fin + 1]))
        i = fin + 1
    return "".join(sortie)


def _segments(cmd: str):
    for seg in SEPARATEURS.split(_masquer_esperluettes(cmd)):
        seg = seg.replace(_MASQUE, "&").strip().lstrip("(").strip()
        if not seg:
            continue
        mots = seg.split()
        while mots and AFFECTATION.match(mots[0]):
            mots.pop(0)
        if mots:
            yield seg, mots


NAVIGATEURS = {"chrome.exe", "msedge.exe", "chrome", "msedge"}
PROFIL_TEST = re.compile(r"--user-data-dir=?\s*\"?c:[\\/]+tmp[\\/]", re.I)


DELAI_RESOLVEUR_S = 5


def _lancer(cmd, *, delai):
    """Shared bounded launcher (outputs to temp files, process tree killed on expiry).
    Absent helper -> ImportError -> unresolved -> refused by the caller (fail-closed)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _lancement_borne as lb
    return lb.lancer_borne(cmd, delai=delai)


def _resoudre_pid(pid: int):
    """(image, ligne de commande) du PID, ou None si non resolu. Windows seulement."""
    try:
        r = _lancer(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={pid:d}';"
             "if($p){$p.Name;$p.CommandLine}"],
            delai=DELAI_RESOLVEUR_S)
        lignes = r.stdout.decode("utf-8", "replace").splitlines()
        if r.returncode != 0 or len(lignes) < 2:
            return None
        return lignes[0].strip(), " ".join(lignes[1:])
    except Exception:  # noqa: BLE001 - unresolved = refused by the caller
        return None


def navigateur_de_test(pid: int) -> bool:
    info = _resoudre_pid(pid)
    if not info:
        return False
    image, cmdline = info
    if image.lower() not in NAVIGATEURS or ".." in cmdline:
        return False
    return bool(PROFIL_TEST.search(cmdline))


_ENTIER = re.compile(r"[0-9]+")  # ASCII only: isdigit() accepts superscripts


def _pid_unique(w0: str, m: list) -> int | None:
    """Le PID si le segment de purge vise UN PID explicite et rien d'autre."""
    reste = m[1:]
    if w0 == "taskkill":
        autres = [t for t in reste if t not in ("/f", "/t")]
        if len(autres) == 2 and autres[0] == "/pid" and _ENTIER.fullmatch(autres[1]):
            return int(autres[1])
        return None
    if w0 == "stop-process":
        autres = [t for t in reste if t != "-force"]
        if len(autres) == 2 and autres[0] == "-id" and _ENTIER.fullmatch(autres[1]):
            return int(autres[1])
        return None
    if w0 == "kill":
        autres = [t for t in reste if t not in ("-9", "-15", "-kill", "-term")]
        if len(autres) == 1 and _ENTIER.fullmatch(autres[0]):
            return int(autres[0])
    return None


OPTIONS_PS_AVEC_VALEUR = {"-executionpolicy", "-ep", "-windowstyle", "-w", "-workingdirectory",
                          "-wd", "-version", "-v", "-configurationname", "-configurationfile",
                          "-inputformat", "-if", "-outputformat", "-of", "-settingsfile",
                          "-custompipename"}
OPTIONS_PY_AVEC_VALEUR = {"-x", "-w"}


def _sans_options_ps(mots: list) -> list:
    """Words of a powershell/pwsh invocation after its leading options (HO-1)."""
    i = 1
    while i < len(mots) and mots[i].startswith("-"):
        i += 2 if mots[i].lower() in OPTIONS_PS_AVEC_VALEUR else 1
    return mots[i:]


def _python_sans_options(m: list) -> list:
    """[w0, then] the interpreter args after its leading options, `-m` kept (HO-1:
    `py -3 -m uvicorn`)."""
    i = 1
    while i < len(m) and m[i].startswith("-") and m[i] != "-m":
        i += 2 if m[i] in OPTIONS_PY_AVEC_VALEUR else 1
    return [m[0]] + m[i:]


def _motif_segment(seg: str, mots: list) -> str | None:
    m = [_mot(t) for t in mots]
    w0 = m[0]
    if w0 in LANCEURS_PS and w0 != "-file":
        interne = mots[1:] if w0 in ("&", ".") else _sans_options_ps(mots)
        while interne and _mot(interne[0]) in LANCEURS_PS and _mot(interne[0]) != "-file":
            interne = (interne[1:] if _mot(interne[0]) in ("&", ".")
                       else _sans_options_ps(interne))  # nested launchers; each pass strips a word
        if interne and _mot(interne[0]) not in LANCEURS_PS:
            motif = _motif_segment(" ".join(interne), interne)
            if motif:
                return motif

    # serveur-dev.ps1 en position de commande (& x.ps1 | pwsh x.ps1 | powershell -File x.ps1 | ./x.ps1)
    for t in m[:4]:
        if t.endswith("serveur-dev.ps1"):
            if not re.search(r"-stoponly\b", seg, re.I):
                return "serveur-dev.ps1 sans -StopOnly"
            return None
        if t not in LANCEURS_PS and not t.endswith(".ps1"):
            break

    if w0 in PYTHONS:
        m = _python_sans_options(m)
        if len(m) >= 3 and m[1] == "-m":
            if m[2] in ("uvicorn", "gunicorn", "http.server"):
                return "python -m " + m[2]
            if m[2] == "flask" and len(m) >= 4 and m[3] == "run":
                return "flask run"
        if len(m) >= 2 and m[1].endswith("serve_wiki.py"):
            return "serve_wiki.py"
        return None
    if w0 in ("uvicorn", "gunicorn"):
        return w0
    if w0 == "flask" and len(m) >= 2 and m[1] == "run":
        return "flask run"
    if w0 in ("npm", "yarn", "pnpm"):
        args = m[1:3]
        if args and args[0] == "run":
            args = args[1:]
        if args and args[0] in ("start", "dev", "serve"):
            return w0 + " " + args[0]
        return None
    if w0.endswith("serve_wiki.py"):
        return "serve_wiki.py"

    if w0 in PURGES or (w0 == "kill" and any(re.fullmatch(r"\d+", t) for t in m[1:])):
        # raw tokens: _mot() strips paths, which would turn "/PID" into "pid"
        try:  # purge judgement is fail-CLOSED: any error refuses
            pid = _pid_unique(w0, [w0] + [t.strip("\"'`").lower() for t in mots[1:]])
            if pid is not None and navigateur_de_test(pid):
                return None
        except Exception:  # noqa: BLE001
            pass
        return w0 if w0 in PURGES else "kill <pid>"
    return None


def analyser(cmd: str) -> str | None:
    """Le motif refusé, ou None."""
    for seg, mots in _segments(_strip_heredocs(cmd)):
        motif = _motif_segment(seg, mots)
        if motif:
            return motif
    return None


def contexte_sous_agent(data: dict) -> bool:
    if data.get("agent_id") or data.get("agent_type"):
        return True
    tp = str(data.get("transcript_path") or "").replace("\\", "/")
    return "/subagents/" in tp


def actif(data: dict) -> bool:
    if contexte_sous_agent(data):
        return True
    return os.environ.get("GUARD_SERVICE_PRINCIPALE") == "1"


def raison(motif: str) -> str:
    return (
        "guard_service : un sous-agent ne lance, ne redemarre ni ne purge un service "
        "(" + motif + "). Regle du brief (agent-orchestrator 2 ter) : n'utiliser qu'un "
        "serveur deja en ecoute que tu n'as pas demarre ; sinon ecrire << non verifie au "
        "rendu >> dans ton resultat. Un service tiers tue coute plus cher qu'une "
        "verification manquante annoncee (incident VSCode2 du 2026-09-08 : serveur "
        "utilisateur tue en pleine session). Si ce service doit vraiment tourner, c'est a "
        "la session principale de le lancer."
    )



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
        return
    try:
        if data.get("tool_name") not in ("Bash", "PowerShell"):
            return
        cmd = (data.get("tool_input") or {}).get("command") or ""
        if not cmd or not actif(data):
            return
        motif = analyser(cmd)
        if not motif:
            return
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": raison(motif),
            }
        }))
    except Exception:
        return


if __name__ == "__main__":
    main()
