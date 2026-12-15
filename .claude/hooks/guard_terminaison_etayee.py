"""Evidence-Carrying Termination — gate `SubagentStop` sur le slot « sha de commit ».

Trouvaille de veille arXiv:2608.23623 (576 trajectoires, 48 taches, 8 fautes injectees,
3 graines, IC 95 %) : une terminaison n'est valide que si chaque slot requis du contrat
de sortie CITE une preuve rejouable. Mesure des auteurs : 0 terminaison prematuree non
etayee sur 66, contre 40/66 pour le controleur, a completion equivalente.

Motif local (hub) : six salles ont cale en tenant un travail fini sans jamais le rendre,
et DEUX ont annonce un travail commite qui ne l'etait pas. Le slot qu'on outille ici est
donc le sha de commit, et lui seul.

Regle appliquee :
  - aucune pretention de commit dans le rendu  -> exit 0 (une etude, un diagnostic ne
    commitent rien : le gate ne juge pas ce qu'il n'a pas a juger) ;
  - pretention de commit SANS sha              -> exit 2, en nommant le slot ;
  - sha cite mais absent du depot              -> exit 2, en nommant le slot. L'oracle
    est `git cat-file -e <sha>^{commit}`, jamais une regex de forme : c'est toute la
    difference entre CITER et PROUVER.

Volet D (2026-09-20) — l'existence ne suffit pas. `git cat-file -e` prouve qu'un objet
EXISTE, pas qu'il est POSTERIEUR au lancement de la salle ni qu'il porte du travail :
une salle qui recopiait `git rev-parse HEAD` AVANT de commencer passait le gate. Deux
exigences s'ajoutent donc quand le slot COMMIT porte un sha existant :
  - `git log -1 --format=%cI <sha>` > heure de lancement de la salle, avec une
    TOLERANCE D'HORLOGE nommee (`TOLERANCE_HORLOGE_S` = 60 s : le journal est ecrit par
    un autre processus, l'horodatage git et celui du hook n'ont pas la meme source) ;
  - `git show --stat --format= <sha>` doit lister au moins un fichier (refus « commit
    vide » sinon : un `--allow-empty` passe l'oracle d'existence sans porter de travail).
L'heure de lancement vient de `.claude/supervision/usage.jsonl` (surchargeable par
`ECT_JOURNAL_USAGE`, pour les tests uniquement), lu PAR LA FIN : la ligne `tool: "Agent"`
de meme `agent_id` que le payload porte le `ts` du lancement. Quand cette jointure est
impossible (salle de premier plan, journal absent/illisible, `agent_id` absent du payload
ou du journal, date git non parsable), le gate FAIL-OPEN et ecrit sur stderr une ligne
disant CE QUI n'a pas pu etre verifie — jamais un refus non fonde.

Ce que ce gate ne fermera TOUJOURS pas : il ne juge pas le CONTENU du commit. Un commit
reel, posterieur au lancement, touchant un fichier sans aucun rapport avec la mission
(voire un fichier d'un autre chantier) passe. Le gate prouve qu'un travail a ete commite
PENDANT la salle, pas que c'est LE travail demande — cet arbitrage reste humain.

Surete (trois salles peuvent tourner en meme temps) :
  - `stop_hook_active` vrai -> exit 0 TOUJOURS, sinon le hook boucle sur lui-meme ;
  - echappatoire nommee `ECT_TERMINAISON_DESARMEE`, qui EXIGE un motif redige (>= 10
    caracteres et au moins une espace) : un « 1 », un « true » ou une valeur vide ne
    desarment rien. Elle n'est jamais posee par defaut — aucun settings.json du depot
    ne l'exporte, et le hook ne l'ecrit nulle part ;
  - fail-open sur toute anomalie interne (payload illisible, transcript absent, git
    indisponible) : un bug de ce hook ne doit jamais retenir un sous-agent.
"""
import collections
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

for _flux, _enc in ((sys.stdin, "utf-8-sig"), (sys.stdout, "utf-8"), (sys.stderr, "utf-8")):
    if hasattr(_flux, "reconfigure"):
        _flux.reconfigure(encoding=_enc)

ECHAPPATOIRE = "ECT_TERMINAISON_DESARMEE"

# Volet D. Surcharge du journal de lancement — POUR LES TESTS UNIQUEMENT : aucun test
# n'ecrit dans le journal reel du hub (lecon « verifier un script sans toucher le
# fichier reel », 2026-09-04).
ENV_JOURNAL = "ECT_JOURNAL_USAGE"
JOURNAL_RELATIF = os.path.join(".claude", "supervision", "usage.jsonl")
# Tolerance d'horloge : le journal est ecrit par un autre processus que git, et le
# lancement est journalise APRES l'appel de l'outil. 60 s absorbe cette derive sans
# ouvrir la porte a un HEAD recopie (les cas reels observes sont a plusieurs minutes).
TOLERANCE_HORLOGE_S = 60
# `usage.jsonl` est append-only (~700 lignes au 2026-09-20) : on ne le lit que par la
# FIN, fenetre bornee, jamais le fichier entier en memoire.
LIGNES_LUES_EN_FIN = 4000

# Notes de fail-open accumulees pendant l'evaluation, ecrites sur stderr par main().
_NOTES = []

# Marqueurs de PRETENTION de commit, enumeres et non devines. Le simple mot « commit »
# ne suffit pas : un rendu qui explique qu'il n'a rien commite, ou qui cite un chemin
# `.git/COMMIT_EDITMSG`, ne doit pas etre juge (exigence 3).
_MARQUEURS = re.compile(
    r"(?:sha\s+du\s+commit|commit\s+sha|commit[ée]s?\b|committ[ée]s?\b"
    r"|commit\s+(?:effectu[ée]|r[ée]alis[ée]|cr[ée][ée]|pouss[ée])"
    r"|j'ai\s+commit|travail\s+commit|^\s*commit\s*:)",
    re.IGNORECASE | re.MULTILINE,
)
# Une negation explicite desamorce la pretention : « aucun commit », « rien commite ».
_NEGATION = re.compile(
    r"(?:aucun\s+commit|pas\s+de\s+commit|rien\s+(?:n'est\s+)?commit|non\s+commit"
    r"|commit\s*:\s*(?:aucun|n[ée]ant|sans\s+objet))",
    re.IGNORECASE,
)
_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")

SLOT = "sha de commit"

# Volet C (2026-09-20, gabarit agent-orchestrator SKILL.md § 2 ter) : les salles de
# TRAVAIL (general-purpose) doivent desormais rendre un bloc structure dont
# `COMMIT : <sha> | aucun` est une ligne. Le gate n'exige ce bloc QUE pour ce type,
# decide par `agent_type` du payload -- jamais devine sur le texte. Les porteurs de
# lecture (Explore, claude-code-guide, utilisateur-produit, etc.) restent juges par
# l'ancienne regle (marqueurs de PRETENTION), inchangee.
AGENT_TYPES_SALLE_TRAVAIL = frozenset({"general-purpose"})

# HO-7: tolerate markdown list markers / emphasis around the slot (`- COMMIT : x`,
# `**COMMIT :** x`, `**COMMIT** : x`, `1. COMMIT : x`).
_LIGNE_COMMIT = re.compile(
    r"^[ \t>*_+-]*(?:\d+[.)][ \t]+)?COMMIT[ \t*_]*:[ \t*_]*(.+?)\s*$",
    re.IGNORECASE | re.MULTILINE)
_COMMIT_ABSENT = re.compile(r"^(?:aucun|neant|n[ée]ant|sans objet|rien)$", re.IGNORECASE)


def _motif_de_desarmement():
    """Valeur de l'echappatoire SI elle porte un motif redige, sinon None."""
    brut = os.environ.get(ECHAPPATOIRE)
    if not brut:
        return None
    motif = brut.strip()
    if len(motif) < 10 or " " not in motif:
        return None
    return motif


def _texte_final(data):
    """Dernier message assistant du transcript designe par le payload du hook.

    Deux sources, dans cet ordre : `last_assistant_message` quand le harnais le fournit
    dans le payload (observe sur la trace reelle, cf. .claude/veille/), sinon la lecture
    du `transcript_path`. Le repli n'est pas decoratif : log_usage.py, branche sur le
    meme evenement, ne disposait que de `session_id` et devait apparier lui-meme — la
    forme du payload a deja bouge. Rend None si rien n'est lisible : fail-open.
    """
    direct = data.get("last_assistant_message")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    # `agent_transcript_path` (le transcript DU SOUS-AGENT) d'abord : `transcript_path`
    # designe la session PARENTE, dont le dernier message assistant n'est pas le rendu
    # qu'on juge. Les deux champs coexistent dans le payload reel (releve 2026-09-20).
    chemin = data.get("agent_transcript_path") or data.get("transcript_path")
    if not chemin or not os.path.isfile(chemin):
        return None
    dernier = None
    with open(chemin, encoding="utf-8", errors="strict") as fh:
        for ligne in fh:
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                evt = json.loads(ligne)
            except ValueError:
                continue
            if not isinstance(evt, dict) or evt.get("type") != "assistant":
                continue
            contenu = (evt.get("message") or {}).get("content")
            morceaux = []
            if isinstance(contenu, str):
                morceaux.append(contenu)
            elif isinstance(contenu, list):
                for bloc in contenu:
                    if isinstance(bloc, dict) and bloc.get("type") == "text":
                        morceaux.append(bloc.get("text") or "")
            texte = "\n".join(m for m in morceaux if m).strip()
            if texte:
                dernier = texte
    return dernier


def _secours_sans_pipe(cmd, delai, cwd=None):
    """Security guard, bounded launcher absent: the guard must NOT go inert, so keep a
    launch that is bounded WITHOUT pipes (output -> temporary file, stdin/stderr ->
    DEVNULL). With no pipe there is no communicate() to wait on a grandchild, so
    run(timeout) is honoured. stdout is BYTES, like lancer_borne.
    KNOWN LIMITS: this function is duplicated, identical, in guard_export_genere.py and
    guard_terminaison_etayee.py (it must exist when _lancement_borne.py itself is absent,
    so it cannot live there); on timeout only the DIRECT child is killed, a grandchild
    may stay orphaned (accepted: the alternative was an inert security guard)."""
    with tempfile.TemporaryFile() as sortie:
        r = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=sortie,
                           stderr=subprocess.DEVNULL, timeout=delai)
        sortie.seek(0)
        donnees = sortie.read()
    return subprocess.CompletedProcess(cmd, r.returncode, donnees, b"")


def _sha_prouve(sha, depot):
    """Oracle git : le sha designe-t-il un commit REEL de ce depot ?"""
    try:
        acheve = _git_texte(["git", "-C", depot, "cat-file", "-e", sha + "^{commit}"], 10)
        if acheve.returncode == 0:
            return True
        # HO-6: `cat-file -e` exits 128 both for a missing object AND for "not a git
        # repository": only a reachable repository can say the sha does not exist.
        if not _est_un_depot(depot):
            return None  # oracle injoignable : on ne sait pas, on ne bloque pas
    except (OSError, subprocess.SubprocessError):
        return None  # git indisponible : on ne sait pas, on ne bloque pas
    return False


def _est_un_depot(depot):
    """True si `git -C depot rev-parse --git-dir` reussit (depot git joignable)."""
    try:
        return _git_texte(["git", "-C", depot, "rev-parse", "--git-dir"], 10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# HO-6: hub root = parent of `.claude/` that holds this hook (last-resort repository).
_HUB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _depot_resolu(depot):
    """Payload cwd when it is a git repository, else CLAUDE_PROJECT_DIR, else the hub;
    the original value when none is reachable (the oracle then answers None)."""
    for candidat in (depot, os.environ.get("CLAUDE_PROJECT_DIR"), _HUB):
        if candidat and os.path.isdir(candidat) and _est_un_depot(candidat):
            return candidat
    return depot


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


def _git_texte(cmd, delai):
    """Text CompletedProcess of `cmd` (utf-8, errors=replace), bounded when possible."""
    lb = _lancement_borne()
    if lb is not None:
        return lb.lancer_texte(cmd, delai=delai, errors="replace")
    # Security guard: never inert without the helper -> pipe-free bounded launch.
    brut = _secours_sans_pipe(cmd, delai)
    return subprocess.CompletedProcess(brut.args, brut.returncode,
                                       brut.stdout.decode("utf-8", "replace"), "")


def _date_commit(sha, depot):
    """Date de commit (`%cI`) en datetime aware, ou None si indeterminable."""
    try:
        acheve = _git_texte(["git", "-C", depot, "log", "-1", "--format=%cI", sha], 10)
    except (OSError, subprocess.SubprocessError):
        return None
    if acheve.returncode != 0:
        return None
    try:
        quand = datetime.datetime.fromisoformat(acheve.stdout.strip())
    except ValueError:
        return None
    return quand if quand.tzinfo is not None else None


def _fichiers_touches(sha, depot):
    """Fichiers modifies par le commit, via `git show --stat --format=`.

    Rend [] quand le commit ne touche rien (`--allow-empty`) ou quand le sha ne
    designe pas un commit ; None si git est muet (fail-open a l'appelant).
    Commit de fusion : sans `-m --first-parent`, `git show` n'affiche rien (diff
    combine vide) et une fusion reelle passait pour vide (CI rouge, 2026-10-01) ;
    on compare donc au premier parent. Un commit vraiment vide reste [].
    """
    try:
        acheve = _git_texte(
            ["git", "-C", depot, "show", "-m", "--first-parent", "--stat",
             "--format=", "--name-only", sha + "^{commit}"], 10)
    except (OSError, subprocess.SubprocessError):
        return None
    if acheve.returncode != 0:
        return []
    return [l.strip() for l in acheve.stdout.splitlines() if l.strip()]


def _heure_lancement(data, depot):
    """(datetime aware du lancement de la salle, raison du non-verifiable).

    Jointure : la ligne `tool: "Agent"` de `usage.jsonl` portant le meme `agent_id`
    que le payload SubagentStop — le payload, lui, ne porte PAS l'heure de lancement
    (releve du 2026-09-20 : agent_id, agent_type, cwd, last_assistant_message,
    stop_hook_active, agent_transcript_path). Lecture PAR LA FIN.
    """
    agent_id = data.get("agent_id")
    if not isinstance(agent_id, str) or not agent_id.strip():
        return None, "le payload ne porte pas d'agent_id (salle de premier plan ?)"
    chemin = os.environ.get(ENV_JOURNAL) or os.path.join(depot, JOURNAL_RELATIF)
    if not os.path.isfile(chemin):
        return None, "journal de lancement introuvable (" + chemin + ")"
    try:
        with open(chemin, encoding="utf-8", errors="strict") as fh:
            fin = collections.deque(fh, maxlen=LIGNES_LUES_EN_FIN)
    except (OSError, UnicodeDecodeError) as exc:
        return None, "journal de lancement illisible (" + repr(exc) + ")"
    for ligne in reversed(fin):
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            evt = json.loads(ligne)
        except ValueError:
            continue
        if not isinstance(evt, dict) or evt.get("tool") != "Agent":
            continue
        if evt.get("agent_id") != agent_id:
            continue
        try:
            quand = datetime.datetime.fromisoformat(str(evt.get("ts")))
        except (ValueError, TypeError):
            return None, "ts illisible pour agent_id " + agent_id
        if quand.tzinfo is None:
            return None, "ts sans fuseau pour agent_id " + agent_id
        return quand, None
    return None, "aucune ligne `tool: Agent` pour agent_id " + agent_id


def _evaluer_slot_commit(sha_declare, depot, lancement):
    """Sha explicitement rendu dans le slot COMMIT : (deja isole, jamais devine)."""
    verdict = _sha_prouve(sha_declare, depot)
    if verdict is None:
        return 0, None  # git muet : fail-open
    if verdict:
        touches = _fichiers_touches(sha_declare, depot)
        if touches is not None and not touches:
            return 2, (
                "Evidence-Carrying Termination — terminaison refusee.\n"
                "Slot requis NON ETAYE : " + SLOT + " — commit vide.\n"
                "Le commit " + sha_declare[:12] + " existe mais ne touche aucun "
                "fichier (`git show --stat --format=` vide) : il ne porte aucun "
                "travail. Commite reellement une modification, puis rends son sha."
            )
        if lancement is not None:
            quand = _date_commit(sha_declare, depot)
            if quand is None:
                _NOTES.append("date du commit " + sha_declare[:12] + " non verifiee "
                              "(git muet ou date non parsable) — anteriorite au "
                              "lancement de la salle NON VERIFIEE.")
            else:
                marge = datetime.timedelta(seconds=TOLERANCE_HORLOGE_S)
                if quand + marge < lancement:
                    return 2, (
                        "Evidence-Carrying Termination — terminaison refusee.\n"
                        "Slot requis NON PROUVE : " + SLOT + " — sha ANTERIEUR au "
                        "lancement de la salle.\n"
                        "Le commit " + sha_declare[:12] + " date du "
                        + quand.isoformat() + ", salle lancee le "
                        + lancement.isoformat() + " (tolerance d'horloge "
                        + str(TOLERANCE_HORLOGE_S) + " s). Ce sha existait AVANT que "
                        "tu commences : c'est un `git rev-parse HEAD` recopie, pas "
                        "une preuve de ton travail. Commite, puis rends le sha rendu "
                        "par git."
                    )
        return 0, None
    return 2, (
        "Evidence-Carrying Termination — terminaison refusee.\n"
        "Slot requis NON PROUVE : " + SLOT + ".\n"
        "Le sha declare dans le bloc COMMIT (" + sha_declare + ") n'existe pas dans "
        + depot + " : `git cat-file -e <sha>^{commit}` echoue. Citer n'est pas prouver."
    )


# --- Volet E (2026-09-22) — mode « progres-d-agent », evenement `Stop` -------
# Cas reel : la session principale a annonce le progres d'une salle en citant un
# commit de 11:17 pour un agent lance a 20:44 — un sha recopie de l'historique,
# jamais produit par la salle. Le volet D ne pouvait pas l'attraper : il ne tourne
# que sur `SubagentStop`, et sa jointure exige un `agent_id` que le payload `Stop`
# ne porte pas.
#
# CE QUI CHANGE, et rien d'autre : sur `Stop`, l'heure de reference n'est plus
# celle de LA salle (inconnue) mais celle de la PLUS ANCIENNE salle lancee dans
# CETTE session (2026-10-02 : comparer a la derniere fabriquait des faux positifs)
# (`tool: "Agent"` + meme `session_id` dans usage.jsonl). Le comportement
# `SubagentStop` existant n'est pas touche — `evaluer` bifurque sur
# `hook_event_name`, jamais sur une devinette de forme du payload.
#
# POURQUOI LA SESSION PRINCIPALE N'EST PAS BLOQUEE ABUSIVEMENT : le mode ne juge
# QUE les tours qui reunissent les trois conditions a la fois — pretention de
# commit, sha cite, ET attribution a une salle/un sous-agent. Un tour de
# conversation, une analyse, un rendu sans commit, un commit fait par la session
# elle-meme (sans attribution a un agent) : fail-open, exit 0. Toute jointure
# impossible (journal absent, aucune salle lancee, git muet) : fail-open documente.
_ATTRIBUTION_AGENT = re.compile(
    r"(?:\bsalle\b|\bsous-agents?\b|\bsubagents?\b|\bl'agent\b|\bles agents\b"
    r"|\bgeneral-purpose\b|\bla salle\b)",
    re.IGNORECASE,
)


def _heure_premiere_salle(data, depot):
    """(datetime du PLUS ANCIEN lancement d'Agent de CETTE session, raison si None).

    Correctif du 2026-10-02 (faux positif du 2026-10-01 : un commit de 16:01 refuse
    parce que la DERNIERE salle datait de 16:16, alors qu'une salle plus ancienne
    pouvait l'avoir produit). Le payload `Stop` ne dit pas QUELLE salle est citee :
    on ne refuse que si le sha precede TOUTES les salles de la session. Jamais de
    repli sur « la derniere salle ».
    """
    session = data.get("session_id")
    if not isinstance(session, str) or not session.strip():
        return None, "le payload Stop ne porte pas de session_id"
    chemin = os.environ.get(ENV_JOURNAL) or os.path.join(depot, JOURNAL_RELATIF)
    if not os.path.isfile(chemin):
        return None, "journal de lancement introuvable (" + chemin + ")"
    try:
        with open(chemin, encoding="utf-8", errors="strict") as fh:
            fin = collections.deque(fh, maxlen=LIGNES_LUES_EN_FIN)
    except (OSError, UnicodeDecodeError) as exc:
        return None, "journal de lancement illisible (" + repr(exc) + ")"
    plus_ancienne = None
    for ligne in fin:
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            evt = json.loads(ligne)
        except ValueError:
            continue
        if not isinstance(evt, dict) or evt.get("tool") != "Agent":
            continue
        if evt.get("session_id") != session:
            continue
        try:
            quand = datetime.datetime.fromisoformat(str(evt.get("ts")))
        except (ValueError, TypeError):
            return None, "ts illisible pour une salle de " + session
        if quand.tzinfo is None:
            return None, "ts sans fuseau pour une salle de " + session
        if plus_ancienne is None or quand < plus_ancienne:
            plus_ancienne = quand
    if plus_ancienne is None:
        return None, "aucune salle lancee dans la session " + session
    return plus_ancienne, None


def evaluer_progres_agent(data, depot):
    """(code, message) — session principale annoncant le progres d'une salle."""
    texte = _texte_final(data)
    if not texte:
        return 0, None
    if _NEGATION.search(texte) or not _MARQUEURS.search(texte):
        return 0, None
    if not _ATTRIBUTION_AGENT.search(texte):
        return 0, None  # commit de la session elle-meme : hors de ce mode
    candidats = _SHA.findall(texte)
    if not candidats:
        return 0, None
    lancement, raison = _heure_premiere_salle(data, depot)
    if lancement is None:
        _NOTES.append("progres-d-agent : heure de lancement NON VERIFIEE (" + raison
                      + ") — l'anteriorite du sha n'a pas pu etre controlee.")
        return 0, None
    marge = datetime.timedelta(seconds=TOLERANCE_HORLOGE_S)
    anterieurs = []
    for sha in candidats:
        if _sha_prouve(sha, depot) is not True:
            continue  # inexistant ou git muet : ce mode ne juge que l'anteriorite
        quand = _date_commit(sha, depot)
        if quand is None:
            return 0, None  # date indeterminable : fail-open
        if quand + marge < lancement:
            anterieurs.append((sha, quand))
        else:
            return 0, None  # au moins un sha posterieur : le progres est etaye
    if not anterieurs:
        return 0, None
    sha, quand = anterieurs[0]
    return 2, (
        "Evidence-Carrying Termination (progres-d-agent) — rendu refuse.\n"
        "Slot requis NON PROUVE : " + SLOT + " — sha ANTERIEUR au lancement de la "
        "salle.\n"
        "Tu attribues a une salle le commit " + sha[:12] + " date du "
        + quand.isoformat() + ", alors que la PREMIERE salle de cette session a ete "
        "lancee le " + lancement.isoformat() + " (tolerance d'horloge "
        + str(TOLERANCE_HORLOGE_S) + " s). Ce commit existait AVANT toutes les "
        "salles :c'est un sha de l'historique, pas une preuve de son travail. "
        "Va lire la source primaire (`git log -1 --format=%H` dans le depot cible, "
        "ou le rendu de la salle), puis reformule."
    )


# Specific comment form, case-insensitive (review 4, Vex): a bare word blocked
# legit lines (assert on the word) and missed a lowercase marker.
_MARQUEUR_MUTANT = re.compile(r"#\s*mutant\s*:", re.I)
_MARQUEUR_AFFICHE = "# " + "MUT" + "ANT:"  # built: never trips this guard
# Allow-list, not deny-list (2026-09-28): excluding only Markdown let a registry
# QUOTING the marker (arbitrages.json, diagnostic.json, then the regenerated
# wiki.html) block every SubagentStop of the hub. A mutant lives in code only.
_EXTENSIONS_CODE = (".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
                    ".sh", ".bash", ".ps1", ".psm1", ".bat", ".cmd", ".toml",
                    ".yml", ".yaml", ".ini", ".cfg")


def mutants_poses(depot, delai=5.0):
    """Tracked files whose diff vs HEAD (staged + unstaged) ADDS a line carrying
    the marker. Only added lines count: the word may legitimately live in HEAD
    (docs, this very guard). Only code files count (_EXTENSIONS_CODE): the rule
    that names the marker lives in prose and data (SKILL.md, registries, the
    generated wiki) and must not block the agent that writes it. Any git error -> []
    (fail-open)."""
    cmd = ["git", "-C", depot, "diff", "HEAD", "-U0", "--no-color", "--no-ext-diff"]
    lb = _lancement_borne()
    try:
        if lb is not None:  # bytes, decoded below as before
            acheve = lb.lancer_borne(cmd, delai=delai)
        else:
            acheve = _secours_sans_pipe(cmd, delai)  # pipe-free bounded launch, bytes
    except (OSError, subprocess.SubprocessError):
        return []
    if acheve.returncode != 0:
        return []
    fichiers, courant = [], None
    for ligne in acheve.stdout.decode("utf-8", "replace").splitlines():
        if ligne.startswith("+++ "):
            courant = ligne[6:] if ligne.startswith("+++ b/") else None
            if courant and not courant.lower().endswith(_EXTENSIONS_CODE):
                courant = None
        elif (ligne.startswith("+") and courant and courant not in fichiers
              and _MARQUEUR_MUTANT.search(ligne[1:])):
            fichiers.append(courant)
    return fichiers


def evaluer_mutants(data, depot):
    """SubagentStop only: never hand back a repo with a mutant still in place."""
    if data.get("hook_event_name") != "SubagentStop":
        return 0, None
    fichiers = mutants_poses(depot)
    if not fichiers:
        return 0, None
    return 2, (
        "Terminaison refusee : mutant encore pose (ligne ajoutee portant le "
        "marqueur `" + _MARQUEUR_AFFICHE + "`) dans " + ", ".join(fichiers) + ". Restaurer le mutant "
        "avant de rendre (`git diff HEAD -U0` pour le retrouver)."
    )


# --- Volet B (2026-10-02) — voix de salle rendue sans un seul outil ------------
# Une voix de salle (general-purpose) qui rend sans avoir lu quoi que ce soit a
# delibere de memoire. AVERTISSEMENT seulement (stderr, exit 0) : jamais de blocage.
# La voix est reconnue sur la `description` de sa ligne de lancement (usage.jsonl,
# jointure par agent_id), motif explicite tire des descriptions reelles :
# « Charpentier tour 1 », « Atelier d'idees — Splinter », « Salle … », « Conseil : »…
_DESCRIPTION_VOIX = re.compile(
    r"(?:^\s*(?:salle\b|conseil\s*:|observatoire\s*:|inspection\s*:"
    r"|anti-consensus\s*:|atelier\s+d'id[ée]es\b|lot\b.*\bouverture\s*:)"
    r"|\btour\s+\d+\b|\bvoix\b|\bvoice\b)",
    re.IGNORECASE,
)


def _ligne_lancement(agent_id, depot):
    """Ligne `tool: Agent` de cet agent_id (dict) ou None ; lecture par la fin."""
    chemin = os.environ.get(ENV_JOURNAL) or os.path.join(depot, JOURNAL_RELATIF)
    if not os.path.isfile(chemin):
        return None
    try:
        with open(chemin, encoding="utf-8", errors="strict") as fh:
            fin = collections.deque(fh, maxlen=LIGNES_LUES_EN_FIN)
    except (OSError, UnicodeDecodeError):
        return None
    for ligne in reversed(fin):
        try:
            evt = json.loads(ligne)
        except ValueError:
            continue
        if (isinstance(evt, dict) and evt.get("tool") == "Agent"
                and evt.get("agent_id") == agent_id):
            return evt
    return None


def _compter_outils(chemin):
    """Nombre de blocs `tool_use` des messages assistant, ou None si illisible."""
    if not isinstance(chemin, str) or not os.path.isfile(chemin):
        return None
    n = 0
    try:
        with open(chemin, encoding="utf-8", errors="strict") as fh:
            for ligne in fh:
                ligne = ligne.strip()
                if not ligne:
                    continue
                evt = json.loads(ligne)  # JSONL tronque -> ValueError -> None
                if not isinstance(evt, dict) or evt.get("type") != "assistant":
                    continue
                message = evt.get("message")
                contenu = message.get("content") if isinstance(message, dict) else None
                if isinstance(contenu, list):
                    n += sum(1 for b in contenu
                             if isinstance(b, dict) and b.get("type") == "tool_use")
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return n


def avertir_voix_sans_outil(data, depot):
    """SubagentStop : ajoute une note d'avertissement, ne bloque JAMAIS."""
    if data.get("hook_event_name") != "SubagentStop":
        return
    agent_id = data.get("agent_id")
    if not isinstance(agent_id, str) or not agent_id.strip():
        return
    lancement = _ligne_lancement(agent_id, depot)
    if not lancement or lancement.get("subagent_type") != "general-purpose":
        return
    if not _DESCRIPTION_VOIX.search(str(lancement.get("description") or "")):
        return
    # agent_transcript_path SEUL : transcript_path est celui du parent.
    n = _compter_outils(data.get("agent_transcript_path"))
    if n is None:
        _NOTES.append("voix de salle « " + str(lancement.get("description"))
                      + " » : usage d'outils non verifie (transcript du sous-agent "
                      "absent ou illisible).")
    elif n == 0:
        _NOTES.append("AVERTISSEMENT voix de salle « " + str(lancement.get("description"))
                      + " » rendue sans aucun appel d'outil : elle a delibere sans "
                      "rien lire.")


# --- Volet F (2026-10-03) — commande laissee en arriere-plan, sortie jamais lue -----
# Mesure (test comite a 20 agents) : 4 agents dont le brief interdisait
# run_in_background/Monitor ont laisse des commandes tourner (Bash/PowerShell mis en
# arriere-plan par le delai ou par run_in_background:true), parfois sans lire la sortie.
# AVERTISSEMENT seulement (jamais de blocage : cela echouerait des agents), fail-open.
ENV_JOURNAL_ARRIERE_PLAN = "GUARD_ARRIERE_PLAN_LOG"
_OUTILS_LECTURE_SORTIE = frozenset({"BashOutput", "TaskOutput"})
_ARRIERE_PLAN = re.compile(
    r"(?:running in background with ID|moved to the background \(ID)\s*:?\s*([A-Za-z0-9_-]+)")


def _texte_resultat(contenu):
    if isinstance(contenu, str):
        return contenu
    if isinstance(contenu, list):
        return " ".join(str(b.get("text", "")) for b in contenu if isinstance(b, dict))
    return ""


def taches_arriere_plan_non_lues(chemin):
    """IDs de taches en arriere-plan jamais relues, ou None si transcript illisible.

    Une tache est « lue » si un appel d'outil POSTERIEUR cite son ID (TaskOutput, Read
    du fichier de sortie, cat...) ou est un BashOutput/TaskOutput. Les libelles
    reconnus sont ceux des tool_result reels : « Command running in background with
    ID: X » (run_in_background:true) et « ... was moved to the background (ID: X) »
    (delai depasse).
    """
    if not isinstance(chemin, str) or not os.path.isfile(chemin):
        return None
    taches = {}       # ID de tache -> rang de l'evenement qui l'a creee
    lectures = []     # (rang, nom d'outil, entree serialisee)
    try:
        with open(chemin, encoding="utf-8", errors="strict") as fh:
            for rang, ligne in enumerate(fh):
                ligne = ligne.strip()
                if not ligne:
                    continue
                evt = json.loads(ligne)  # JSONL tronque -> ValueError -> None
                message = evt.get("message") if isinstance(evt, dict) else None
                contenu = message.get("content") if isinstance(message, dict) else None
                if not isinstance(contenu, list):
                    continue
                for b in contenu:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        entree = b.get("input") if isinstance(b.get("input"), dict) else {}
                        lectures.append((rang, b.get("name"),
                                         json.dumps(entree, ensure_ascii=False)))
                    elif b.get("type") == "tool_result":
                        m = _ARRIERE_PLAN.search(_texte_resultat(b.get("content")))
                        if m:
                            taches.setdefault(m.group(1), rang)
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        return None
    return [tid for tid, rang in taches.items()
            if not any(r > rang and (nom in _OUTILS_LECTURE_SORTIE or tid in entree)
                       for r, nom, entree in lectures)]


def _journal_arriere_plan(data, non_lues):
    chemin = os.environ.get(ENV_JOURNAL_ARRIERE_PLAN) or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "supervision",
        "guard_arriere_plan.jsonl")
    try:
        with open(chemin, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "ts": datetime.datetime.now().isoformat(timespec="seconds"),
                "agent_id": data.get("agent_id"), "taches": non_lues,
            }, ensure_ascii=False) + "\n")
    except OSError:
        pass


def avertir_arriere_plan_non_lu(data):
    """SubagentStop general-purpose : note d'avertissement, ne bloque JAMAIS."""
    if data.get("hook_event_name") != "SubagentStop":
        return
    if data.get("agent_type") not in AGENT_TYPES_SALLE_TRAVAIL:
        return
    non_lues = taches_arriere_plan_non_lues(data.get("agent_transcript_path"))
    if not non_lues:
        return
    _NOTES.append("AVERTISSEMENT commande(s) laissee(s) en arriere-plan sans lecture de "
                  "leur sortie (" + ", ".join(non_lues[:5]) + ") : travail possiblement "
                  "orphelin ou resultat ignore.")
    _journal_arriere_plan(data, non_lues)


# --- Story 19.5 - capture counter : one journal line per real refusal ------------
# Closed vocabulary only (transcripts hold client content: no free text is logged).
ENV_JOURNAL_CAPTURES = "GUARD_CAPTURES_LOG"
GARDE_CAPTURE = "terminaison_etayee"
_MOTIFS_CAPTURE = (  # (substring of the refusal message, motive) - first match wins
    ("(progres-d-agent)", "progres_agent_anterieur"),
    ("mutant encore pose", "mutant_pose"),
    ("bloc COMMIT absent", "bloc_commit_absent"),
    ("aucun sha exploitable", "sha_inexploitable"),
    ("commit vide", "commit_vide"),
    ("sha ANTERIEUR", "sha_anterieur"),
    ("ne cite aucun sha", "declare_sans_sha"),
    ("n'existe(nt) pas dans", "sha_inconnu"),
    ("n'existe pas dans", "sha_inconnu"),
)


def _motif_capture(message):
    for fragment, motif in _MOTIFS_CAPTURE:
        if fragment in (message or ""):
            return motif
    return "autre"


def _journal_capture(data, message):
    """Append one line; NEVER blocks and never alters the refusal (any failure is swallowed)."""
    try:
        chemin = os.environ.get(ENV_JOURNAL_CAPTURES) or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "supervision",
            "captures_gardes.jsonl")
        sid = str(data.get("session_id") or "")[:200]
        ligne = json.dumps({
            "ts": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
            "garde": GARDE_CAPTURE, "motif": _motif_capture(message),
            "session_id": sid}) + chr(10)
        os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        with open(chemin, "a", encoding="utf-8") as fh:
            fh.write(ligne)
    except Exception:  # noqa: BLE001 - AC19.5.1: the journal must never block
        pass


# --- Story 21.11 (2026-11-20) — bloc de fin : contenu de FAITS INFIRMES -----------
# Voix D : `rendu_conforme` (scan_transcripts) ne juge que la FORME du bloc de fin,
# jamais le contenu de `FAITS INFIRMES` : « aucun » passe sur sa seule forme.
# Arbitrage story:21.11 du 2026-11-03, option B : SIGNALER SANS BLOQUER, jusqu'a la
# mesure de 21.10. Tout ce volet est donc AVERTISSEMENT seulement (note stderr, exit 0) :
# il n'ajoute aucun refus et ne modifie aucun refus existant (slot COMMIT inchange).
# Deux formats coexistent (AC21.11.2) :
#   - l'ancien bloc texte, ligne `FAITS INFIRMES : <lesquels, avec preuve> | aucun`
#     (ou `FAITS DU BRIEF INFIRMES`), toujours accepte ;
#   - le nouveau bloc JSON, cloture ```json, valide par BLOC_FIN_SCHEMA (stdlib) :
#       {"bloc_fin": "v1", "statut": "fini",
#        "faits_infirmes": [{"fait": "...", "preuve": "`git log -1` -> 1a2b3c4"}],
#        "preuve_aucun_infirme": "..."}   # exige quand faits_infirmes est vide
# La ligne `COMMIT : <sha> | aucun` reste le SEUL slot lu par le refus : le JSON ne la
# remplace pas tant que le nouveau format n'est pas arbitre.
# Une « preuve » est une commande citee entre backticks, un chemin de fichier ou un sha.
BLOC_FIN_VERSION = "v1"
BLOC_FIN_SCHEMA = {
    "bloc_fin": {"type": str, "requis": True, "enum": (BLOC_FIN_VERSION,)},
    "statut": {"type": str, "requis": True,
               "enum": ("fini", "partiel", "bloque", "succes", "echec")},
    "faits_infirmes": {"type": list, "requis": True,
                       "items": {"fait": str, "preuve": str}},
    "preuve_aucun_infirme": {"type": str, "requis": False},
}
_BLOC_JSON = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.DOTALL | re.IGNORECASE)
_LIGNE_FAITS_INFIRMES = re.compile(
    r"^[ \t>*#-]*FAITS\s+(?:DU\s+BRIEF\s+)?INFIRM[EÉ]S\b[ \t*]*:?[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE)
# Fin de la valeur multi-ligne : titre markdown ou autre slot en capitales.
_FIN_VALEUR = re.compile(r"^\s*#|^[ \t*]*[A-ZÉÈ][A-ZÉÈ ]{3,}\s*:")
_VALEUR_AUCUN = re.compile(r"^(?:aucun|aucune|n[ée]ant|rien|none|sans\s+objet|n/a)\b",
                           re.IGNORECASE)
# Revue T2 21.11 (M1) : chaque alternative est LINEAIRE — ancrage par lookbehind sur un
# debut de jeton et quantificateurs possessifs sur des classes disjointes du separateur,
# donc aucun retour arriere imbrique (l'ancien motif de chemin etait quadratique :
# ~63 s mesurees sur 60 000 caracteres, au-dela du timeout de 60 s du hook).
# Mineurs voix C : « n/a », « x/y », « vérifié/relu » ne sont plus une preuve (chemin =
# extension connue OU au moins deux separateurs) ; un sha exige 7-40 hex avec au moins
# un chiffre ET une lettre (« deadbeef », « 1234567 » ne sont pas des sha).
_PREUVE = re.compile(
    r"`[^`\n]{2,}`"                                                   # commande citee
    r"|\b(?=[0-9a-f]{0,39}[0-9])(?=[0-9a-f]{0,39}[a-f])[0-9a-f]{7,40}\b"  # sha
    r"|(?<![\w.-])[\w.-]++(?:[/\\][\w.-]++){2,}"                      # chemin, >= 2 separateurs
    r"|(?<![\w-])[\w-]++\.(?:py|md|json|jsonl|txt|html|ps1|sh|toml|ya?ml|csv|js|ts)\b")
# Le bloc de fin est en FIN de rendu : seule la queue est analysee (M1, borne dure).
BLOC_FIN_QUEUE = 4000


def valider_bloc_fin(objet):
    """Liste des ecarts au schema BLOC_FIN_SCHEMA (vide = conforme). Stdlib seule."""
    if not isinstance(objet, dict):
        return ["le bloc n'est pas un objet JSON"]
    ecarts = []
    for cle, regle in BLOC_FIN_SCHEMA.items():
        if cle not in objet:
            if regle["requis"]:
                ecarts.append("cle requise absente : " + cle)
            continue
        valeur = objet[cle]
        if not isinstance(valeur, regle["type"]):
            ecarts.append(cle + " : type " + regle["type"].__name__ + " attendu")
            continue
        if "enum" in regle and valeur not in regle["enum"]:
            ecarts.append(cle + " : valeur hors " + "|".join(regle["enum"]))
        for i, item in enumerate(valeur if "items" in regle else ()):
            if not isinstance(item, dict):
                ecarts.append(cle + "[" + str(i) + "] : objet attendu")
                continue
            for sous, typ in regle["items"].items():
                if not isinstance(item.get(sous), typ) or not item[sous].strip():
                    ecarts.append(cle + "[" + str(i) + "]." + sous + " : texte non vide requis")
    return ecarts


def _a_une_preuve(texte):
    return bool(texte) and _PREUVE.search(texte) is not None


def _valeur_texte_vide(valeur):
    """Vrai si la valeur se reduit a vide / « aucun » (et assimiles) SANS preuve citee."""
    nette = valeur.strip(" \t*_`«»\"'.:;,-—()[]")
    return (not nette or _VALEUR_AUCUN.match(nette) is not None) and not _a_une_preuve(valeur)


def avertir_bloc_fin(texte):
    """Salle de travail : note(s) d'AVERTISSEMENT sur le bloc de fin, JAMAIS de refus."""
    texte = texte[-BLOC_FIN_QUEUE:]
    blocs = [b for b in _BLOC_JSON.findall(texte) if '"bloc_fin"' in b]
    if blocs:
        try:
            objet = json.loads(blocs[-1])
        except ValueError as exc:
            _NOTES.append("AVERTISSEMENT bloc de fin JSON illisible (" + str(exc)[:120]
                          + ") : non conforme au schema bloc_fin/" + BLOC_FIN_VERSION
                          + " (signale, non bloquant — arbitrage story:21.11 option B).")
            return
        ecarts = valider_bloc_fin(objet)
        if ecarts:
            _NOTES.append("AVERTISSEMENT bloc de fin JSON non conforme au schema bloc_fin/"
                          + BLOC_FIN_VERSION + " : " + " ; ".join(ecarts[:5])
                          + " (signale, non bloquant — arbitrage story:21.11 option B).")
            return
        if not objet["faits_infirmes"] and not _a_une_preuve(objet.get("preuve_aucun_infirme")):
            _NOTES.append("AVERTISSEMENT FAITS INFIRMES vide sans preuve citee (commande, "
                          "chemin ou sha) dans preuve_aucun_infirme : « aucun » n'est pas "
                          "etaye (signale, non bloquant — arbitrage story:21.11 option B).")
        for i, item in enumerate(objet["faits_infirmes"]):
            if not _a_une_preuve(item["preuve"]):
                _NOTES.append("AVERTISSEMENT faits_infirmes[" + str(i) + "] : preuve sans "
                              "commande, chemin ni sha cite (signale, non bloquant).")
        return
    lignes = texte.splitlines()
    indices = [i for i, l in enumerate(lignes) if _LIGNE_FAITS_INFIRMES.match(l)]
    if not indices:
        return  # ancien format sans le slot : rien a juger ici (rendu_conforme s'en charge)
    i = indices[-1]
    morceaux = [_LIGNE_FAITS_INFIRMES.match(lignes[i]).group(1)]
    if not morceaux[0].strip():
        # Valeur sous un titre (`## FAITS DU BRIEF INFIRMES` puis paragraphe) : on saute
        # les lignes vides de tete, puis on lit jusqu'a la ligne vide, au titre ou au slot.
        for suite in lignes[i + 1:]:
            if not suite.strip():
                if any(m.strip() for m in morceaux):
                    break
                continue
            if _FIN_VALEUR.match(suite):
                break
            morceaux.append(suite)
    valeur = " ".join(m.strip() for m in morceaux).strip()
    if _valeur_texte_vide(valeur):
        _NOTES.append("AVERTISSEMENT FAITS INFIRMES « " + (valeur or "(vide)")[:60]
                      + " » sans preuve citee (commande entre backticks, chemin ou sha) : "
                      "le slot n'est pas etaye (signale, non bloquant — arbitrage "
                      "story:21.11 option B).")


def evaluer(data, depot):
    """(code_de_sortie, message_stderr). Le message NOMME le slot manquant."""
    code, message = evaluer_mutants(data, depot)
    if code:
        return code, message
    try:
        avertir_voix_sans_outil(data, depot)
    except Exception as exc:  # noqa: BLE001 - un avertissement ne masque jamais le gate
        _NOTES.append("voix de salle : usage d'outils non verifie (" + repr(exc) + ").")
    try:
        avertir_arriere_plan_non_lu(data)
    except Exception as exc:  # noqa: BLE001 - advisory, fail-open
        _NOTES.append("arriere-plan : controle non effectue (" + repr(exc) + ").")
    depot = _depot_resolu(depot)  # HO-6: after the mutants check, which keeps the cwd
    if data.get("hook_event_name") == "Stop":
        return evaluer_progres_agent(data, depot)

    texte = _texte_final(data)
    if not texte:
        return 0, None

    if data.get("agent_type") in AGENT_TYPES_SALLE_TRAVAIL:
        # Revue T2 21.11 (M1) : le verdict COMMIT est calcule AVANT l'avertissement du
        # bloc de fin, qui ne peut donc ni le retarder ni le perdre (exception, recursion).
        verdict = _verdict_salle_travail(data, depot, texte)
        try:
            avertir_bloc_fin(texte)  # story 21.11 : signale, ne refuse jamais
        except Exception as exc:  # noqa: BLE001 - advisory, fail-open
            _NOTES.append("bloc de fin : controle non effectue (" + repr(exc)[:200] + ").")
        return verdict

    return _verdict_hors_salle(texte, depot)


def _verdict_salle_travail(data, depot, texte):
    """Verdict du slot COMMIT d'une salle de travail (seule entree de refus, 21.11 B)."""
    m = _LIGNE_COMMIT.search(texte)
    if m is None:
        return 2, (
            "Evidence-Carrying Termination — terminaison refusee.\n"
            "Slot requis NON ETAYE : bloc COMMIT absent.\n"
            "Le gabarit exige une ligne `COMMIT : <sha> | aucun` en fin de rendu "
            "pour une salle de travail. Rends-la explicitement."
        )
    valeur = m.group(1).strip().strip("*_ \t")
    if _COMMIT_ABSENT.match(valeur):
        return 0, None
    sha = _SHA.search(valeur)
    if not sha:
        return 2, (
            "Evidence-Carrying Termination — terminaison refusee.\n"
            "Slot requis NON ETAYE : " + SLOT + ".\n"
            "Le bloc COMMIT ne cite aucun sha exploitable (« " + valeur + " »). "
            "Rends `git rev-parse HEAD`, ou ecris `COMMIT : aucun`."
        )
    lancement, raison = _heure_lancement(data, depot)
    if lancement is None:
        _NOTES.append(
            "heure de lancement de la salle NON VERIFIEE (" + raison + ") : "
            "l'anteriorite du sha au lancement n'a pas pu etre controlee, le gate "
            "ne refuse pas sur ce motif (fail-open documente).")
    return _evaluer_slot_commit(sha.group(0), depot, lancement)


def _verdict_hors_salle(texte, depot):
    """Verdict d'un rendu hors salle de travail (logique anterieure inchangee)."""
    if _NEGATION.search(texte):
        return 0, None
    if not _MARQUEURS.search(texte):
        return 0, None

    candidats = _SHA.findall(texte)
    if not candidats:
        return 2, (
            "Evidence-Carrying Termination — terminaison refusee.\n"
            "Slot requis NON ETAYE : " + SLOT + ".\n"
            "Ton rendu declare un commit mais ne cite aucun sha. Rends "
            "`git rev-parse HEAD` (ou `git log -1 --format=%H`) dans ton contrat de "
            "sortie, ou ecris explicitement « aucun commit » si tu n'as rien commite."
        )

    inconnu = True
    for sha in candidats:
        verdict = _sha_prouve(sha, depot)
        if verdict is None:
            return 0, None  # git muet : fail-open plutot qu'un refus non fonde
        if verdict:
            inconnu = False
            break
    if inconnu:
        return 2, (
            "Evidence-Carrying Termination — terminaison refusee.\n"
            "Slot requis NON PROUVE : " + SLOT + ".\n"
            "Le(s) sha cite(s) (" + ", ".join(candidats[:5]) + ") n'existe(nt) pas dans "
            + depot + " : `git cat-file -e <sha>^{commit}` echoue. Citer n'est pas "
            "prouver. Commite reellement, puis rends le sha rendu par git."
        )
    return 0, None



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


def main():
    try:
        data = json.loads(_stdin_ou_fail_open())
        if not isinstance(data, dict):
            return 0
    except (ValueError, OSError, UnicodeDecodeError):
        return 0  # fail-open : un payload illisible ne retient pas un sous-agent

    # Anti-boucle : quand le harnais a DEJA relance le sous-agent a cause d'un hook
    # d'arret, il repasse stop_hook_active=true. Sans cette sortie, le gate refuserait
    # a l'infini.
    if data.get("stop_hook_active"):
        return 0

    motif = _motif_de_desarmement()
    if motif:
        print("Evidence-Carrying Termination DESARME (" + ECHAPPATOIRE + ") — motif : "
              + motif, file=sys.stderr)
        return 0

    depot = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        code, message = evaluer(data, depot)
    except Exception as exc:  # noqa: BLE001 — fail-open assume et documente
        print("guard_terminaison_etayee : anomalie interne (" + repr(exc)
              + ") — terminaison NON jugee.", file=sys.stderr)
        return 0
    for note in _NOTES:
        print("guard_terminaison_etayee : " + note, file=sys.stderr)
    if code == 2:
        # ATTENTION — c'est ICI que la tentative du 2026-09-19 a echoue. Elle avait
        # prouve le CONTRAT d'un hook sortant en 2, et un hook `SubagentStop` en exit 2
        # ne bloque RIEN : mesure du 2026-09-20 sur claude 2.1.263, projet jetable
        # C:/tmp/ect_probe, le harnais journalise
        #   {"type":"hook_non_blocking_error","hookEvent":"SubagentStop",
        #    "stderr":"Failed with non-blocking status code: ...","exitCode":1}
        # et delivre quand meme le rendu du sous-agent au parent.
        # Le seul canal qui MORD est la sortie JSON structuree sur stdout, avec exit 0 :
        #   {"type":"hook_blocking_error",...} puis un tour "Stop hook feedback: <reason>"
        # renvoye au sous-agent, qui repart et corrige. Ne jamais « simplifier » ce bloc
        # en un `return 2` : ce serait re-fabriquer une garde verte par construction.
        print(json.dumps({
            "decision": "block",
            "reason": message,
            "systemMessage": "Evidence-Carrying Termination : terminaison refusee, "
                             "slot « " + SLOT + " » non etaye.",
        }, ensure_ascii=False))
        try:
            sys.stdout.flush()
        except Exception:  # noqa: BLE001
            pass
        _journal_capture(data, message)  # after the refusal output: it cannot alter it
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
