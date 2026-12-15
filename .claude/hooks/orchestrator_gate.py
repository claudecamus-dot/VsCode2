"""Hook UserPromptSubmit — grille de qualification de l'orchestrateur (étage O-A).

Injecte à chaque demande de travail un rappel court (~50 tokens) : qualifier
silencieusement, orchestrer si multi-étapes/multi-agents, sinon exécution directe.
Silencieux sur les commandes slash (l'utilisateur invoque déjà explicitement une skill)
et sur les notifications en file (`<task-notification>`, `<agent-message>`) : elles n'ont
aucune demande à qualifier (lot s-grille, 2026-12-13).
Ne bloque jamais : toute erreur est avalée, exit 0.
Conception : `.claude/skills/agent-orchestrator/SKILL.md` (étape 1, qualification).

LE DÉNOMINATEUR QUI MANQUAIT (finding `VScode5:seuil-qualification-non-mesurable`,
option A, 2026-09-02). Le seuil « à partir de quand une demande mérite orchestration »
promettait depuis juillet une calibration sur données. Mesure du 2026-09-02 :
**106 runs, 106 `orchestre`, 0 `direct-signale`** — non par excès de zèle, mais par
construction, la méthode disant « les exécutions directes ne se journalisent pas ».
Le numérateur (`runs.jsonl`) existait, le dénominateur nulle part.

Ce hook voit CHAQUE prompt, orchestré ou non : il est le seul endroit du dispositif
où le dénominateur passe. Il en écrit une ligne par prompt dans un journal à part
(`.claude/orchestration/prompts.jsonl`), et **rien du texte du prompt** — un
horodatage, un booléen « commande slash », et la longueur en caractères. Deux raisons
de s'en tenir là : le contenu d'un prompt est du contenu client (règle de tokens du
hub, « ne jamais ouvrir en entier »), et la longueur suffit à situer une micro-tâche
face à un chantier. Le ratio se lit ensuite : lignes du journal (hors slash) contre
runs de `runs.jsonl` sur la même fenêtre.

Ce que ce journal NE fait pas : deviner à la place de l'humain. Il ne classe pas un
prompt en « aurait dû être orchestré » — c'est précisément ce qu'il faut instruire, pas
présumer. Il compte, et la règle « une exécution directe ne fait pas un run » reste
intacte.

Chemin dérivé de `__file__`, jamais du `cwd` (leçon `warn_verif_before_commit`, 2026-09-02 :
un hook qui résout ses fichiers depuis le répertoire courant surveille celui d'un autre).
Le journal est machine-local : append-only, une ligne courte, un `open` en ajout par
prompt. « Non versionné » n'est pas une intention mais une règle posée à deux endroits,
parce que la revue du 2026-09-02 a montré que le fichier n'était ignoré nulle part et
partait donc se faire committer dans les 5 dépôts : `.gitignore` du hub, et
`orchestration/prompts.jsonl` dans `_GITIGNORE_LIGNES` de l'installateur du kit. Le scan
l'ignore aussi dans `arbre_sale()`, sans quoi il serait signalé « reliquat de la séance
précédente » à chaque démarrage, pour toujours.
"""
import contextlib
import datetime as dt
import json
import os
import re
import sys
import threading

GRID = (
    "[orchestrateur] Qualifier en silence : demande de travail multi-etapes ou "
    "multi-agents, ou verifications obligatoires en jeu -> suivre la skill "
    "agent-orchestrator (plan modes+modeles, journal log_run.py). Sinon executer "
    "directement sans mentionner cette grille. Catalogue : "
    ".claude/orchestration/catalogue.md"
)

# A queued notification fires UserPromptSubmit too, and the payload `prompt` is then the
# raw notification text: `<task-notification>...` (background task) or
# `<agent-message from="ID">\n<body>\n</agent-message>` (sub-agent hand-back). Measured on
# two real sessions (2026-12-13, lot s-grille): 65.6 % (223/340) and 55.1 % (156/283) of the
# grid emissions followed one. The grid qualifies a HUMAN request; a notification has none,
# so it gets no grid and its journal line is marked `notif` (left out of the qualification
# ratio). Anchored at the start of the text: a prompt that merely MENTIONS the tag, or a
# sibling tag (`<task-notification-parser>`, `<agent-messages>`), is still a request.
_NOTIFICATION = re.compile(r"\s*<(?:task-notification|agent-message)[\s>]")

_HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
JOURNAL = os.environ.get("AGENT_ORCHESTRATION_PROMPTS") or os.path.join(
    os.path.dirname(_HOOKS_DIR), "orchestration", "prompts.jsonl")


def est_notification(prompt: str) -> bool:
    """True when `prompt` is a queued notification, not something the user typed.

    Known limit: an `<agent-message>` that carries a REAL instruction (a sub-agent asking
    the user to decide, or relaying a request) is treated like any notification and no
    longer receives the grid. Accepted: the tag cannot tell the two apart without reading
    the body, and a wrong grid on 55-66 % of emissions cost more than a missed one.
    """
    return _NOTIFICATION.match(prompt) is not None


def journaliser(prompt: str, slash: bool, session_id=None, notif: bool = False) -> None:
    """Une ligne par prompt vu. Fail-open intégral : un journal qui ne peut pas
    s'écrire ne doit jamais coûter une demande à l'utilisateur."""
    try:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
        ligne = {
            "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "slash": slash,
            "n_car": len(prompt),
        }
        # Phase 0 (2026-10-11) : la session relie le prompt au cout (usage.jsonl) que
        # `log_run.py` rejoint tout seul. Un identifiant, jamais le texte du prompt.
        if isinstance(session_id, str) and session_id.strip():
            ligne["session_id"] = session_id.strip()
        # Only written when true: a line of a real prompt keeps its three/four keys.
        if notif:
            ligne["notif"] = True
        with open(JOURNAL, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    except OSError as exc:
        # Fail-open pour la demande (jamais bloquer un prompt), mais pas fail-
        # SILENCIEUX pour la mesure (chasse aux cas limites, 2026-09-02) :
        # `except: pass` rendait un journal perdu indiscernable d'un journal a
        # jour, dans 6 depots, pour toujours. Meme geste que log_usage.py
        # (corrige le 2026-09-01 pour le defaut symetrique).
        print(f"orchestrator_gate : journal illisible ({exc}) - ligne non "
              "ecrite, le ratio de qualification sous-comptera d'autant.",
              file=sys.stderr)



# --- bounded stdin read (anthropics/claude-code#87289) -------------------------
# Single source: _stdin_borne.lier_stdin (imported via a path relative to __file__).
try:
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - exported without the helper: still bounded
    def _lsb(delai=15.0, flux=None):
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


def _stdin_ou_fail_open(delai=15.0):
    """Non-PreToolUse hook: no stdin within the bound lets the turn through
    (fail-open, arbitration 2026-09-28: a rejected prompt / an end-of-turn loop
    costs more than it protects), with one visible stderr line. ``os._exit``
    skips interpreter shutdown while the reader thread is still blocked."""
    v = _stdin_borne(delai)
    delai = globals().get("_DELAI_S", delai)
    if v is None:
        _os = __import__("os")
        nom = _os.path.splitext(_os.path.basename(__file__))[0]
        try:
            _os.write(2, f"{nom}: stdin non recu en {delai:g} s — fail-open\n".encode())
        finally:
            _os._exit(0)
    return v


def _armer_chien_de_garde():
    """Bounded lifetime (< the 30 s hook timeout); no-op when the helper is absent."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from _stdin_borne import armer_chien_de_garde  # noqa: PLC0415 - fail-open, optional
        armer_chien_de_garde(25.0, 0)


def main() -> int:
    try:
        data = json.loads(_stdin_ou_fail_open())
    except (ValueError, OSError):
        return 0
    brut = data.get("prompt") or ""
    slash = brut.lstrip().startswith("/")
    # `n_car` mesure le prompt BRUT, pas la version lstrip()ée qui servait à détecter
    # « /» : un espace de tête n'est pas une micro-tâche plus petite (revue 2026-09-02).
    notif = est_notification(brut)
    journaliser(brut, slash, data.get("session_id"), notif)
    if slash or notif:
        return 0
    print(GRID)
    return 0


if __name__ == "__main__":
    _armer_chien_de_garde()
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
