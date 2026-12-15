"""Hook UserPromptSubmit - rappel de rotation de session (compact/clear).

Mesure du 2026-10-22 (scan_projets.cadence_sessions) : sur les 10 dernieres sessions du
hub, 69,4 % des appels de session principale depassaient 250k tokens de contexte, et la
regle « /compact vers 40 % » n'etait suivie par aucune. Indicateur fixe avant : part des
appels > 250k sur 10 sessions (base 69,4 %, cible < 40 %).

Ce hook lit la taille COURANTE du contexte dans la DERNIERE entree `usage` assistant du
transcript (input + cache_read + cache_creation), en ne lisant que la QUEUE du fichier
(_TAIL octets, jamais le transcript entier, jamais de contenu imprime) ; un `compact_boundary`
ecrit apres cette entree la rend perimee (taille = compactMetadata.postTokens, sinon None :
sans cela, juste apres un /compact, la ligne affirmait a tort que l'auto-compaction n'avait
pas eu lieu, revue T2 s-autocompact 2026-11-27). Au-dela de 250k il
imprime UNE ligne francaise, au plus une fois par 25 prompts ou quand la taille a cru de
50k depuis la derniere emission (etat : supervision/rotation_state.json, ecriture atomique).
Fail-open integral : toute erreur -> rien d'imprime, exit 0. Ne bloque jamais.

Depuis la demande utilisateur du 2026-11-27 (« compact automatique des que necessaire »),
la compaction a 250k doit etre AUTOMATIQUE : `autoCompactWindow` = SEUIL dans
.claude/settings.json (egalite verrouillee par un test), MAIS cette cle projet seule n'a
jamais declenche en session VS Code (mesure du hub du 2026-11-28 : 0 compaction automatique
sur ~100) ; le reglage qui declenche est celui de l'utilisateur,
`modelSettings.<modele>.autoCompactWindow` dans ~/.claude/settings.json (forme de
`/autocompact 250k`). Claude Code compacte quand la conversation atteint cette fenetre (doc
hooks, PreCompact `auto`) ; un contexte mesure au-dela signifie donc que l'auto-compaction
n'a pas eu lieu (desactivee, bloquee, surchargee, reglage utilisateur absent) : la ligne le
dit et demande alors /compact ou /clear. Ce hook est le filet de securite, plus le mecanisme.
"""
import contextlib
import json
import os
import sys
import time

SEUIL = 250_000
CROISSANCE = 50_000
CADENCE = 25
_TAIL = 1_048_576  # octets lus en fin de transcript

_HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
ETAT = os.environ.get("ROTATION_STATE_PATH") or os.path.join(
    os.path.dirname(_HOOKS_DIR), "supervision", "rotation_state.json")


def _post_compaction(meta):
    """compactMetadata.postTokens si entier >= 0, sinon None."""
    v = meta.get("postTokens") if isinstance(meta, dict) else None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


def taille_contexte(chemin):
    """Taille du contexte d'apres la derniere entree usage (queue du fichier), ou None.

    Un `compact_boundary` rencontre AVANT toute entree usage (parcours arriere) rend ces
    entrees perimees : la taille est alors son compactMetadata.postTokens (None si absent).
    Structure reelle : la ligne isCompactSummary n'a pas d'usage et les prompts suivants
    precedent le premier usage neuf.
    """
    with open(chemin, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        fin = fh.tell()
        debut = max(0, fin - _TAIL)
        fh.seek(debut)
        blob = fh.read(_TAIL)
    lignes = blob.split(b"\n")
    if debut > 0:
        lignes = lignes[1:]  # premiere ligne possiblement tronquee
    for brut in reversed(lignes):
        borne = b'"compact_boundary"' in brut
        if not borne and b'"usage"' not in brut:
            continue
        try:
            e = json.loads(brut)
            if e.get("isSidechain"):
                continue
            if borne and e.get("subtype") == "compact_boundary":
                return _post_compaction(e.get("compactMetadata"))
            u = (e.get("message") or {}).get("usage")
            if not isinstance(u, dict):
                continue
            return sum(int(u.get(k) or 0) for k in (
                "input_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens"))
        except (ValueError, AttributeError, TypeError):
            continue
    return None


PURGE_S = 24 * 3600


def _entier(v):
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError(v)
    return v


def _lire_etat():
    """{session: {"n", "last", "ts"}}; toute valeur invalide = entree neuve."""
    try:
        with open(ETAT, encoding="utf-8") as fh:
            brut = json.load(fh).get("sessions")
        out = {}
        for sid, e in brut.items():
            with contextlib.suppress(Exception):  # noqa: BLE001 - invalid entry dropped
                out[str(sid)] = {"n": _entier(e["n"]), "last": _entier(e["last"]),
                                 "ts": float(e["ts"])}
        return out
    except Exception:  # noqa: BLE001
        return {}


def _ecrire_etat(etat):
    with contextlib.suppress(Exception):  # noqa: BLE001
        os.makedirs(os.path.dirname(ETAT), exist_ok=True)
        tmp = ETAT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(etat, fh)
        os.replace(tmp, ETAT)


def decider(taille, session):
    """Retourne True s'il faut emettre ; met a jour l'etat."""
    maintenant = time.time()
    sessions = {k: v for k, v in _lire_etat().items()
                if maintenant - v["ts"] < PURGE_S}
    if taille <= SEUIL:
        if session in sessions:  # contexte redescendu (compact/clear) : zero
            del sessions[session]
            _ecrire_etat({"sessions": sessions})
        return False
    e = sessions.get(session)
    n = e["n"] + 1 if e else 0
    dernier = e["last"] if e else 0
    if dernier > taille:  # etat futur : remise a zero
        dernier = 0
    if dernier and n < CADENCE and taille - dernier < CROISSANCE:
        sessions[session] = {"n": n, "last": dernier, "ts": maintenant}
        _ecrire_etat({"sessions": sessions})
        return False
    sessions[session] = {"n": 0, "last": taille, "ts": maintenant}
    _ecrire_etat({"sessions": sessions})
    return True


# --- bounded stdin read (anthropics/claude-code#87289), shared module ----------
try:
    sys.path.insert(0, _HOOKS_DIR)
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001 - helper absent: no stdin, hook stays silent
    _stdin_borne = None


def _stdin():
    try:
        return _stdin_borne(10.0) if _stdin_borne else _lsb(10.0)
    except Exception:  # noqa: BLE001
        return None


def main():
    with contextlib.suppress(Exception):  # noqa: BLE001 - fail-open
        brut = _stdin()
        if not brut:
            return 0
        data = json.loads(brut)
        chemin = data.get("transcript_path")
        if not isinstance(chemin, str) or not chemin:
            return 0
        taille = taille_contexte(chemin)
        if taille is None:
            return 0
        session = str(data.get("session_id") or "")
        if decider(taille, session):
            k = SEUIL // 1000
            print(f"Contexte de session: {taille // 1000}k tokens (seuil {k}k) : "
                  f"l'auto-compaction (autoCompactWindow {k}k) n'a pas eu lieu, "
                  "/compact ou /clear avant la prochaine tache.")
    return 0


def _armer_chien_de_garde():
    """Bounded lifetime (< the 20 s hook timeout); no-op when the helper is absent."""
    with contextlib.suppress(Exception):  # noqa: BLE001
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from _stdin_borne import armer_chien_de_garde  # noqa: PLC0415 - fail-open, optional
        armer_chien_de_garde(18.0, 0)


if __name__ == "__main__":
    _armer_chien_de_garde()
    try:
        code = main()
        sys.stdout.flush()
    except Exception:  # noqa: BLE001
        code = 0
    os._exit(code)  # evite un crash d'arret si le lecteur stdin reste bloque
