# +-- GÉNÉRÉ — NE PAS ÉDITER LOCALEMENT ---------------------------------------
# | Source de vérité : hub de supervision VScode5, .claude/dispositif/canon/log_run_candidats.py
# | Une correction faite ICI sera ÉCRASÉE à la prochaine propagation. Pour la
# | garder : la signaler au hub, qui corrige le canon et re-synchronise.
# | (Depuis le hub : « py .claude/dispositif/sync_dispositif.py » — ce script
# |  n'est pas déployé, il n'existe pas dans ce dépôt.)
# | Provenance canon : df3a4e46 du 2026-12-16 — permet, au prochain sync, de dire si
# | une différence vient d'une édition locale ou d'une avance du canon (voir
# | `determiner_cause` dans sync_dispositif.py au hub).
# +---------------------------------------------------------------------------

"""Validators of the optional GMAH fields of a run: `--candidats-json`/`--choix`
and `--trace-decision` (split out of `log_run.py`, story 26.6, zero behaviour change).

Pure functions (stdlib `json` only). `log_run.py` loads this sibling file by path
and re-exports every name, so `log_run.<name>` keeps working for callers and tests.
"""
import json

# --- Candidats et choix (GMAH, comparateur fantome) ---------------------------
# Deux champs OPTIONNELS du run, poses par flags : `--candidats-json '<liste>'` et
# `--choix NOM`. Tout-ou-rien ; invalide = refus, RIEN n'est ecrit ; absents =
# comportement strictement inchange. Validation STRUCTURELLE : le canon ne peut pas
# importer `gravite.py` (absent de certains projets) ; les noms de champs copient
# `gravite.score` (un test les egalise avec la source quand elle est presente).
FLAG_CANDIDATS = "--candidats-json"
FLAG_CHOIX = "--choix"
CANDIDATS_MAX = 20
CANDIDATS_OCTETS_MAX = 4096
_CHAMPS_SCORE = ("priorite", "fit", "preuve", "reuse", "distance",
                 "cout", "tokens", "latence", "charge", "risque", "contexte")
_CHAMPS_TEXTE = ("modele", "perimetre")


def verifier_candidats_choix(brut, choix):
    """(liste_validee, None) ou (None, message de refus)."""
    if brut is None or choix is None:
        return None, (f"log_run REFUS : {FLAG_CANDIDATS} et {FLAG_CHOIX} vont ensemble "
                      "(les deux ou aucun).")
    if len(brut.encode("utf-8", "replace")) > CANDIDATS_OCTETS_MAX:
        return None, f"log_run REFUS : candidats > {CANDIDATS_OCTETS_MAX} octets."
    try:
        cands = json.loads(brut)
    except ValueError as exc:
        return None, f"log_run REFUS : candidats : JSON invalide ({exc})."
    if not isinstance(cands, list) or not cands:
        return None, "log_run REFUS : candidats : une liste non vide est attendue."
    if len(cands) > CANDIDATS_MAX:
        return None, f"log_run REFUS : candidats : {CANDIDATS_MAX} au maximum."
    noms = []
    permis = ("nom", "requiert_arbitrage") + _CHAMPS_TEXTE + _CHAMPS_SCORE
    for i, c in enumerate(cands):
        if not isinstance(c, dict):
            return None, f"log_run REFUS : candidats[{i}] : un objet est attendu."
        inconnus = sorted(set(c) - set(permis))
        if inconnus:
            return None, (f"log_run REFUS : candidats[{i}] : champ(s) inconnu(s) "
                          f"{inconnus} (permis : {', '.join(permis)}).")
        nom = c.get("nom")
        if not isinstance(nom, str) or not nom.strip() or len(nom) > 64:
            return None, f"log_run REFUS : candidats[{i}] : 'nom' = chaine non vide de 64 car. max."
        if not nom.isprintable():
            return None, f"log_run REFUS : candidats[{i}].nom : caractere non imprimable interdit."
        if nom in noms:
            return None, f"log_run REFUS : candidats : nom en double {nom!r}."
        noms.append(nom)
        for k in _CHAMPS_SCORE:
            if k not in c:
                continue
            v = c[k]
            # int d'abord : un entier JSON geant fait lever OverflowError a isfinite/float
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                bon = False
            elif isinstance(v, int):
                bon = 0 <= v <= 1
            else:
                bon = 0 <= v <= 1   # NaN/Inf: comparaisons fausses, donc refuses
            if not bon:
                return None, (f"log_run REFUS : candidats[{i}].{k} : nombre fini "
                              f"dans [0, 1] attendu, recu {repr(v)[:40]}.")
        for k in _CHAMPS_TEXTE:
            if k in c and (not isinstance(c[k], str) or len(c[k]) > 200):
                return None, f"log_run REFUS : candidats[{i}].{k} : chaine de 200 car. max."
            if k in c and not c[k].isprintable():
                return None, f"log_run REFUS : candidats[{i}].{k} : caractere non imprimable interdit."
        if "requiert_arbitrage" in c and not isinstance(c["requiert_arbitrage"], bool):
            return None, f"log_run REFUS : candidats[{i}].requiert_arbitrage : booleen attendu."
    if choix not in noms:
        return None, (f"log_run REFUS : choix {choix!r} ne nomme aucun candidat "
                      f"({', '.join(map(repr, noms))}).")
    return cands, None


# --- Trace de decision rejouable (story 8.10) ------------------------------------
# Champ OPTIONNEL `trace_decision`, pose par `--trace-decision '<json>'` : exige
# `--candidats-json` ET `--choix`. Validation STRUCTURELLE (le canon n'importe pas
# `gravite.py`) ; la verification arithmetique est le travail de
# `scripts/rejouer_decisions.py`. Invalide = refus, RIEN n'est ecrit ; flag absent =
# ligne de journal strictement inchangee.
FLAG_TRACE = "--trace-decision"
TRACE_OCTETS_MAX = 8192
TRACE_PROFONDEUR_MAX = 6
TRACE_VERSION = 1
TRACE_TOTAL_MAX = 1000.0
_TRACE_POIDS = ("w_attr", "kappa", "eps", "rho", "cout", "tokens", "latence", "charge",
                "risque", "contexte")
_TRACE_CLES = ("version", "poids", "contexte", "decisions", "plancher", "classement_ombre")
_TRACE_DECISION_CLES = ("nom", "eligible", "raison", "total")


def _profondeur(x) -> int:
    """Nesting depth of a parsed JSON value, iterative (no recursion on hostile input)."""
    maxi, pile = 0, [(x, 1)]
    while pile:
        v, d = pile.pop()
        if isinstance(v, (dict, list)):
            maxi = max(maxi, d)
            if maxi > TRACE_PROFONDEUR_MAX:
                return maxi
            pile.extend((e, d + 1) for e in (v.values() if isinstance(v, dict) else v))
    return maxi


def _refus_constante(nom):
    raise ValueError(f"constante {nom} interdite")


def _sans_doublon(paires):
    d = {}
    for k, v in paires:
        if k in d:
            raise ValueError(f"cle en double {k!r}")
        d[k] = v
    return d


def _nombre_fini(v) -> bool:
    return (not isinstance(v, bool) and isinstance(v, (int, float))
            and (isinstance(v, int) or v - v == 0))


def _contenu_sain(x) -> bool:
    """No non-finite number, no non-printable string anywhere in the value."""
    pile = [x]
    while pile:
        v = pile.pop()
        if isinstance(v, dict):
            for k, e in v.items():
                if not isinstance(k, str) or not k.isprintable():
                    return False
                pile.append(e)
        elif isinstance(v, list):
            pile.extend(v)
        elif isinstance(v, str):
            if not v.isprintable():
                return False
        elif isinstance(v, float):
            if v - v != 0:
                return False
    return True


def verifier_trace(brut, noms, ombre_permise=False):
    """(trace_validee, None) ou (None, message de refus). Jamais de pile.
    `classement_ombre` n'est accepte que si `ombre_permise` (chemin automatique seul)."""
    pre = "log_run REFUS : trace_decision"
    if len(brut.encode("utf-8", "replace")) > TRACE_OCTETS_MAX:
        return None, f"{pre} > {TRACE_OCTETS_MAX} octets."
    try:
        t = json.loads(brut, parse_constant=_refus_constante, object_pairs_hook=_sans_doublon)
    except (ValueError, RecursionError) as exc:
        return None, f"{pre} : JSON invalide ({str(exc)[:80]})."
    if not isinstance(t, dict):
        return None, f"{pre} : un objet est attendu."
    if _profondeur(t) > TRACE_PROFONDEUR_MAX:
        return None, f"{pre} : imbrication > {TRACE_PROFONDEUR_MAX}."
    inconnus = sorted(set(t) - set(_TRACE_CLES))
    if inconnus:
        return None, f"{pre} : cle(s) inconnue(s) {inconnus} (permis : {', '.join(_TRACE_CLES)})."
    for k in ("version", "poids", "decisions", "plancher"):
        if k not in t:
            return None, f"{pre} : '{k}' absent."
    if isinstance(t["version"], bool) or t["version"] != TRACE_VERSION \
            or not isinstance(t["version"], int):
        return None, f"{pre} : version {TRACE_VERSION} attendue."
    if not _contenu_sain(t):
        return None, f"{pre} : nombre non fini ou caractere non imprimable."
    p = t["poids"]
    if not isinstance(p, dict) or set(p) != set(_TRACE_POIDS):
        return None, f"{pre}.poids : exactement les cles {', '.join(_TRACE_POIDS)}."
    for k, v in p.items():
        if not _nombre_fini(v) or not 0 <= v <= 1e6:
            return None, f"{pre}.poids.{k} : nombre fini dans [0, 1e6] attendu."
    if not _nombre_fini(t["plancher"]) or abs(t["plancher"]) > TRACE_TOTAL_MAX:
        return None, f"{pre}.plancher : nombre fini dans [-{TRACE_TOTAL_MAX:g}, {TRACE_TOTAL_MAX:g}] attendu."
    if "contexte" in t and not isinstance(t["contexte"], dict):
        return None, f"{pre}.contexte : un objet est attendu."
    if "classement_ombre" in t and not ombre_permise:
        return None, f"{pre}.classement_ombre : reserve a la trace automatique."
    if "classement_ombre" in t:  # story 14.18 : classement GMAH en ombre, jamais decisif
        o = t["classement_ombre"]
        if not isinstance(o, list) or len(o) > CANDIDATS_MAX or len(set(map(str, o))) != len(o)                 or not all(isinstance(n, str) and n in noms for n in o):
            return None, f"{pre}.classement_ombre : liste de noms de candidats distincts attendue."
    d = t["decisions"]
    if not isinstance(d, list) or not d or len(d) > CANDIDATS_MAX:
        return None, f"{pre}.decisions : liste de 1 a {CANDIDATS_MAX} objets attendue."
    vus = []
    for i, e in enumerate(d):
        if not isinstance(e, dict) or set(e) != set(_TRACE_DECISION_CLES):
            return None, f"{pre}.decisions[{i}] : exactement les cles {', '.join(_TRACE_DECISION_CLES)}."
        if not isinstance(e["nom"], str) or e["nom"] not in noms or e["nom"] in vus:
            return None, f"{pre}.decisions[{i}].nom : nom de candidat inconnu ou en double."
        vus.append(e["nom"])
        if not isinstance(e["eligible"], bool):
            return None, f"{pre}.decisions[{i}].eligible : booleen attendu."
        if e["eligible"]:
            ok = _nombre_fini(e["total"]) and abs(e["total"]) <= TRACE_TOTAL_MAX \
                and e["raison"] is None
        else:
            ok = e["total"] is None and isinstance(e["raison"], str) and 0 < len(e["raison"]) <= 64
        if not ok:
            return None, (f"{pre}.decisions[{i}] : eligible = total fini dans "
                          f"[-{TRACE_TOTAL_MAX:g}, {TRACE_TOTAL_MAX:g}] sans raison ; "
                          "non eligible = raison texte sans total.")
    if set(vus) != set(noms):
        return None, f"{pre}.decisions : un candidat sans decision."
    return t, None


