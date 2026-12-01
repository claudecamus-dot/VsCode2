"""Extraction IA d'un entretien en mode libre (incr.9), en DEUX étapes
séparées (US9.16, 2026-07-16) — décision antérieure (US9.5 : un seul appel,
un seul écran de revue sur toutes les sorties à la fois) explicitement
révisée à la demande du consultant, qui veut valider la matière factuelle
avant de laisser l'IA en tirer une synthèse interprétative :

1. `extract_turns_from_text` : depuis la transcription brute, structure la
   conversation en tours de parole (interlocuteur/question/remarque)
   groupés en sections thématiques (section_title), pour l'écran Analyse
   (rendu façon transcription structurée/éditée) et l'export Markdown
   (US9.7) ; relève aussi l'identité de l'interviewé·e si elle ressort de
   la transcription (auto-présentation en début d'entretien, typiquement).
   Revue/correction humaine de ces tours avant l'étape 2 (écran
   `libre_turns_review.html`).
2. `generate_repartition_from_turns` : à partir des tours de parole déjà
   validés (pas de la transcription brute — pour que toute correction faite
   à l'étape 1 se répercute dans la synthèse), répartit le contenu dans les
   5 catégories de `GlobalSynthesis` (même forme que
   `synthese_ai.GLOBAL_SCHEMA`) + un résumé court.

Map-reduce (US9.17, 2026-07-16) : un entretien de 1h30-3h transcrit fait
plusieurs dizaines de milliers de mots — largement au-delà de ce qu'un seul
appel peut traiter sans dépasser la fenêtre de contexte du modèle
(`ai_common.ollama_num_ctx()`, 8192 tokens par défaut ; au-delà, Ollama
tronque silencieusement le prompt, sans erreur — piège réel identifié lors
du cadrage perf du 2026-07-16). Les deux étapes découpent donc leur entrée
en tronçons (map), traitent chaque tronçon séparément, puis fusionnent
(reduce) : concaténation simple pour les tours de parole (l'ordre
chronologique EST le bon assemblage, pas besoin d'un appel IA de plus) et
premier résultat non vide pour l'identité (l'auto-présentation arrive
presque toujours au début) ; pour la répartition/résumé, un appel de
réduction dédié fusionne les synthèses partielles en une seule cohérente
(la concaténation brute donnerait un résumé répété N fois plutôt qu'un vrai
résumé unique). Un texte qui tient dans un seul tronçon ne fait qu'un appel
— le chemin court reste inchangé.

Même plomberie que `interview_extract_ai.py`/`synthese_ai.py`
(`ai_common.call_ai_json`).
"""
from __future__ import annotations

from .ai_common import (
    AIError,
    call_ai_json,
    call_par_troncons_degressifs,
    chunk_text_by_paragraph,
    ollama_chunk_max_words,
    strip_segment_markers,
)

MAX_TOKENS = 4000

REPARTITION_KEYS = (
    "contexte", "culture_adn", "forces_succes", "points_amelioration", "aspirations",
)
# Nombre de tours de parole par tronçon à l'étape 2 — un tour est bien plus
# court qu'un paragraphe de transcription brute, la limite est donc en
# nombre de tours plutôt qu'en mots.
_CHUNK_MAX_TURNS = 40


class InterviewLibreExtractAIError(AIError):
    """Erreur fonctionnelle d'extraction IA (mode libre) — message UI."""


def _safe_str(value) -> str:
    """Coerce une valeur JSON en chaîne, sans jamais planter : Ollama (`format:
    "json"` garantit du JSON valide, pas la forme exacte du schéma demandé) a
    déjà renvoyé un objet imbriqué là où une simple chaîne était attendue pour
    une catégorie de répartition (crash 500 réel observé le 2026-07-17 sur une
    transcription réelle, `.strip()` sur un dict). Une valeur du mauvais type
    est traitée comme absente plutôt que remontée telle quelle (un repr de
    dict Python affiché à l'écran serait pire qu'un champ vide)."""
    return value.strip() if isinstance(value, str) else ""


def _safe_dict(value) -> dict:
    """Coerce une valeur JSON en dict, sinon `{}` — même esprit que `_safe_str`.
    Ollama garantit du JSON *valide* (format json), pas la *forme* du schéma :
    il a déjà renvoyé un tableau nu là où l'objet racine `{"turns": ...}` était
    attendu (crash réel `'list' object has no attribute 'get'` observé le
    2026-07-17 sur `split_03.weba`), et un dict imbriqué là où une chaîne était
    attendue (cf. `_safe_str`). On coerce plutôt que de planter : un champ mal
    typé est traité comme absent."""
    return value if isinstance(value, dict) else {}


# --------------------------------------------------------------------------- #
# Étape 1 — tours de parole (questions/réponses) + identité
# --------------------------------------------------------------------------- #
_TURNS_SYSTEM = (
    "Tu es consultant·e senior. On te donne la transcription brute d'un "
    "entretien libre (pas de questionnaire prédéfini) — un texte continu, "
    "SANS aucune étiquette de locuteur (la transcription audio ne distingue "
    "pas qui parle). Fais deux choses à partir de ce seul texte, fidèlement, "
    "sans rien inventer :\n"
    "1. turns : découpe la conversation en tours de parole successifs. Pour "
    "chaque tour, indique l'interlocuteur (qui parle — nom, rôle ou "
    "« Consultant·e » UNIQUEMENT si une question ou relance du consultant "
    "est EXPLICITEMENT présente dans le texte ; sinon une étiquette "
    "générique), et selon la nature du propos, question (une question "
    "posée) et/ou remarque (une déclaration, un constat, une réponse). Un "
    "tour peut n'avoir qu'un des deux. N'invente JAMAIS une question du "
    "consultant qui n'apparaît pas mot pour mot dans le texte — si le "
    "texte est un monologue continu sans réplique du consultant, ne crée "
    "AUCUN tour « Consultant·e » : restitue tout le propos en tour(s) de "
    "type remarque attribués à la personne qui parle réellement. Chaque "
    "mot du texte source doit se retrouver dans le contenu (question ou "
    "remarque) d'un tour — ne résume jamais, ne raccourcis jamais, ne "
    "laisse aucun passage de côté. Regroupe aussi la conversation en "
    "sections thématiques : quand un tour ouvre un nouveau sujet, donne-lui "
    "un section_title court (ex. « Recueillir et transcrire "
    "l'information ») ; les tours suivants qui continuent le même sujet "
    "laissent section_title vide (ils héritent de la dernière section "
    "ouverte).\n"
    "2. identite : si la personne interviewée donne son nom/prénom, son "
    "rôle/fonction, et/ou son équipe ou département (typiquement en se "
    "présentant en début d'entretien), relève-les. Laisse un champ vide "
    "s'il n'est pas mentionné explicitement — ne devine jamais un nom à "
    "partir du style de parole."
)

_TURNS_SCHEMA = {
    "type": "object",
    "properties": {
        "turns": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "interlocuteur": {"type": "string"},
                    "question": {"type": "string"},
                    "remarque": {"type": "string"},
                    "section_title": {"type": "string"},
                },
                "required": ["interlocuteur"],
                "additionalProperties": False,
            },
        },
        "identite": {
            "type": "object",
            "properties": {
                "interviewee_name": {"type": "string"},
                "interviewee_role": {"type": "string"},
                "interviewee_entity": {"type": "string"},
            },
            "required": ["interviewee_name", "interviewee_role", "interviewee_entity"],
            "additionalProperties": False,
        },
    },
    "required": ["turns", "identite"],
    "additionalProperties": False,
}

_TURNS_JSON_HINT = (
    '\nRéponds UNIQUEMENT par un objet JSON aux clés "turns" (liste de '
    '{"interlocuteur", "question"?, "remarque"?, "section_title"?}) et '
    '"identite" (objet aux clés interviewee_name/interviewee_role/'
    'interviewee_entity, chaîne vide si non mentionné).'
)


def _extract_turns_chunk(chunk: str) -> dict:
    data = call_ai_json(
        _TURNS_SYSTEM,
        f"TRANSCRIPTION :\n{chunk}",
        _TURNS_SCHEMA,
        _TURNS_JSON_HINT,
        max_tokens=MAX_TOKENS,
        error_cls=InterviewLibreExtractAIError,
    )

    # Ollama peut renvoyer soit `{"turns": [...], "identite": {...}}` (schéma
    # demandé), soit — observé sur du réel (`split_03.weba`) — un tableau nu
    # qui EST directement la liste des tours. On récupère les deux formes
    # plutôt que de planter sur `data.get(...)` quand `data` est une liste.
    if isinstance(data, list):
        rows, identite_raw = data, {}
    else:
        data = _safe_dict(data)
        rows = data.get("turns")
        rows = rows if isinstance(rows, list) else []
        identite_raw = _safe_dict(data.get("identite"))

    turns = []
    for row in rows:
        row = _safe_dict(row)
        interlocuteur = _safe_str(row.get("interlocuteur"))
        question = _safe_str(row.get("question")) or None
        remarque = _safe_str(row.get("remarque")) or None
        section_title = _safe_str(row.get("section_title")) or None
        # Un tour sans AUCUN contenu (ni question ni remarque) n'a rien à restituer.
        if question is None and remarque is None:
            continue
        # Contenu présent mais interlocuteur non identifié par le modèle (arrive en
        # réel, surtout sur un tronçon sans reprise de nom) : NE PAS perdre le tour —
        # étiquette générique, l'humain corrige à l'écran de revue. Avant ce correctif
        # (2026-07-22), ces tours étaient droppés et pouvaient vider tout un tronçon.
        if not interlocuteur:
            interlocuteur = "Intervenant"
        turns.append({
            "interlocuteur": interlocuteur,
            "question": question,
            "remarque": remarque,
            "section_title": section_title,
        })

    identity = {
        key: _safe_str(identite_raw.get(key))
        for key in ("interviewee_name", "interviewee_role", "interviewee_entity")
    }

    return {"turns": turns, "identity": identity}


# Sous ce ratio (contenu capté / longueur du tronçon source), on considère que
# le modèle a perdu ou substitué l'essentiel du propos réel (cf. garde-fou
# ci-dessous) plutôt que simplement reformulé légèrement.
_MIN_COVERAGE_RATIO = 0.35
# En dessous de cette taille de tronçon, le ratio est trop bruité (un tour très
# court peut légitimement être condensé en quelques mots) pour être un signal fiable.
_MIN_CHUNK_LEN_FOR_COVERAGE_CHECK = 60


def _captured_chars(turns: list[dict]) -> int:
    return sum(len(t.get("question") or "") + len(t.get("remarque") or "") for t in turns)


def _is_low_coverage(chunk: str, turns: list[dict]) -> bool:
    """Détecte un tronçon dont le contenu capté (question+remarque de tous les
    tours) est très inférieur au texte source — signe que le modèle a
    substitué le propos réel par une question de consultant inventée (le
    contenu réel dit par l'interviewé·e disparaît alors du résultat), plutôt
    que de simplement reformuler. Trouvé en réel le 2026-07-28 : sur un
    monologue de présentation sans réplique du consultant, `qwen2.5:3b`
    invente une question absente du texte et rend `remarque=null` — 2 essais
    réels sur 3 perdaient ainsi tout le propos. Même retry ciblé que le cas
    « 0 tour » ci-dessous : un ré-échantillonnage suffit presque toujours."""
    chunk = chunk.strip()
    if len(chunk) < _MIN_CHUNK_LEN_FOR_COVERAGE_CHECK:
        return False
    return _captured_chars(turns) < _MIN_COVERAGE_RATIO * len(chunk)


def _extract_turns_chunk_fiable(chunk: str) -> dict:
    """Extraction d'UN tronçon, avec ses relances de qualité (jusqu'à 2 relances,
    3 tentatives au total) : un modèle local rend PAR INTERMITTENCE 0 tour sur un
    tronçon qui en contient (non-déterminisme observé le 2026-07-22, attrapé par
    tests/test_ollama_integration.py), OU rend un contenu capté très inférieur au
    texte source (2026-07-28, cf. `_is_low_coverage` — le modèle invente une
    question de consultant absente du texte et perd le propos réel). Une seule
    relance ne suffisait PAS toujours en conditions réelles (mesuré : encore
    ~1 échec sur 3 après une seule relance sur un vrai monologue non étiqueté).
    Sans elles, un tronçon malchanceux faisait soit remonter « aucun tour
    détecté » sur tout l'entretien, soit perdre silencieusement le contenu réel
    de l'interviewé·e.

    Ces relances-là ne traitent QUE des réponses abouties mais pauvres : un
    timeout remonte tel quel à `call_par_troncons_degressifs`, seul à savoir
    redécouper."""
    result = _extract_turns_chunk(chunk)
    attempts = 1
    best = result
    while (
        chunk.strip()
        and (not result["turns"] or _is_low_coverage(chunk, result["turns"]))
        and attempts < 3
    ):
        result = _extract_turns_chunk(chunk)
        attempts += 1
        # Garder la MEILLEURE tentative (contenu capté), pas la dernière :
        # une relance peut rendre 0 tour après une 1re tentative partielle —
        # sans ce garde, on finirait avec MOINS que ce qu'on avait déjà.
        if _captured_chars(result["turns"]) > _captured_chars(best["turns"]):
            best = result
    return best


def extract_turns_from_text(text: str) -> dict:
    """Retourne `{"turns": [{"interlocuteur", "question", "remarque",
    "section_title"}, ...], "identity": {interviewee_name, interviewee_role,
    interviewee_entity}}` (chaînes vides si non détecté, jamais `None`).
    Découpe `text` en tronçons (map) si nécessaire — les tours de chaque
    tronçon se concatènent dans l'ordre (la conversation est déjà
    chronologique, pas besoin d'un appel de fusion) ; la première identité
    non vide rencontrée l'emporte (l'auto-présentation arrive presque
    toujours en tout début d'entretien). Lève `InterviewLibreExtractAIError`."""
    if not text.strip():
        raise InterviewLibreExtractAIError("Aucun texte transcrit.")

    # Les marqueurs « ⚠ [segment perdu…] » ne sont pas de la matière : passés
    # au modèle, ils deviennent de faux tours (constaté en réel, mission 16).
    cleaned = strip_segment_markers(text)
    if not cleaned.strip():
        raise InterviewLibreExtractAIError(
            "La transcription ne contient que des marqueurs (segments en échec « ⚠ [segment …] » "
            "ou silences « \u2016 [… sans parole détectée] ») — aucun contenu exploitable."
        )
    text = cleaned

    chunks = chunk_text_by_paragraph(text, ollama_chunk_max_words())

    all_turns: list[dict] = []
    identity = {"interviewee_name": "", "interviewee_role": "", "interviewee_entity": ""}

    for chunk in chunks:
        # Un tronçon qui dépasse le délai est redécoupé en deux et retenté
        # plutôt que de faire échouer toute la tranche (`ai_common`) : le
        # chemin nominal rend une seule liste de tours, un tronçon trop lourd
        # pour ce poste en rend une par moitié traitée.
        for result in call_par_troncons_degressifs(chunk, _extract_turns_chunk_fiable):
            all_turns.extend(result["turns"])
            if not any(identity.values()) and any(result["identity"].values()):
                identity = result["identity"]

    if not all_turns:
        raise InterviewLibreExtractAIError(
            "Aucun tour de parole détecté dans la transcription."
        )

    return {"turns": all_turns, "identity": identity}


# --------------------------------------------------------------------------- #
# Étape 2 — répartition dans les 5 catégories + résumé, depuis les tours
# de parole déjà validés (pas la transcription brute).
# --------------------------------------------------------------------------- #
_SYNTHESE_SYSTEM = (
    "Tu es consultant·e senior. On te donne les tours de parole déjà "
    "structurés et relus (questions/réponses) d'un entretien libre. Fais "
    "deux choses à partir de cette seule matière, fidèlement, sans rien "
    "inventer :\n"
    "1. repartition : répartis la matière de l'entretien dans les 5 "
    "catégories contexte / culture_adn / forces_succes / "
    "points_amelioration / aspirations (mêmes définitions qu'une synthèse "
    "de mission classique). Si une catégorie manque de matière dans cet "
    "entretien, indique-le brièvement plutôt que de combler artificiellement.\n"
    "2. resume : un résumé de 1 à 3 phrases de l'entretien dans son "
    "ensemble — le message central à retenir, pas un simple sommaire des "
    "sujets abordés."
)

# Le schéma et le hint de l'étape « synthèse » n'ont PAS de forme statique : ils
# se construisent sur les axes de la mission (`_synthese_schema` / `_synthese_json_hint`
# plus bas). Les deux constantes figées qui vivaient ici — copies des 5 rubriques
# historiques — ont été retirées le 2026-08-31 : le *reduce* les utilisait encore et
# demandait donc les anciennes clés pendant qu'on relisait sa réponse sur les axes,
# ce qui vidait toute la répartition en silence. Ne pas les réintroduire : sur des
# axes personnalisés, une constante figée est FAUSSE par construction.


def repartition_keys(axes=None) -> tuple:
    """Clés de répartition à demander au modèle : les AXES de la mission
    (2026-07-27). Sans axes fournis, les 5 historiques.

    La répartition d'un entretien alimente la synthèse globale de la mission
    (`synthese._libre_material`) : si elle vise d'autres rubriques que les axes
    d'étude, la matière d'un axe ajouté ne serait jamais collectée sur les
    entretiens libres."""
    return tuple(axe.key for axe in axes) if axes else REPARTITION_KEYS


def _synthese_system(axes=None) -> str:
    keys = repartition_keys(axes)
    if keys == REPARTITION_KEYS:
        return _SYNTHESE_SYSTEM  # texte historique, mot pour mot
    return _SYNTHESE_SYSTEM.replace(
        "les 5 catégories contexte / culture_adn / forces_succes / "
        "points_amelioration / aspirations",
        f"les {len(keys)} catégories " + " / ".join(keys),
    )


def _synthese_schema(axes=None) -> dict:
    keys = list(repartition_keys(axes))
    return {
        "type": "object",
        "properties": {
            "repartition": {
                "type": "object",
                "properties": {k: {"type": "string"} for k in keys},
                "required": keys,
                "additionalProperties": False,
            },
            "resume": {"type": "string"},
        },
        "required": ["repartition", "resume"],
        "additionalProperties": False,
    }


def _synthese_json_hint(axes=None) -> str:
    keys = repartition_keys(axes)
    return (
        '\nRéponds UNIQUEMENT par un objet JSON aux clés "repartition" (objet '
        f"aux {len(keys)} clés " + "/".join(keys) +
        ') et "resume" (chaîne, 1-3 phrases).'
    )


def _turns_to_text(turns: list[dict]) -> str:
    """Reconstruit un texte lisible depuis les tours de parole validés, pour
    servir de matière à l'étape 2 — plutôt que de repasser sur la
    transcription brute, qui ignorerait les corrections faites en revue."""
    lines = []
    for turn in turns:
        section_title = turn.get("section_title")
        if section_title:
            lines.append(f"[{section_title}]")
        # Story 3.4 (B-13) : question ET remarque — `question or remarque`
        # perdait la remarque d'un tour qui porte les deux.
        propos = " ".join(
            p for p in ((turn.get("question") or "").strip(),
                        (turn.get("remarque") or "").strip()) if p
        )
        lines.append(f"{turn.get('interlocuteur', '')} : {propos}")
    return "\n".join(lines)


def _chunk_turns(turns: list[dict], max_turns: int) -> list[list[dict]]:
    return [turns[i:i + max_turns] for i in range(0, len(turns), max_turns)] or [[]]


def _call_synthese(turns_text: str, extrait_hint: str = "", axes=None) -> dict:
    data = call_ai_json(
        _synthese_system(axes),
        f"TOURS DE PAROLE{extrait_hint} :\n{turns_text}",
        _synthese_schema(axes),
        _synthese_json_hint(axes),
        max_tokens=MAX_TOKENS,
        error_cls=InterviewLibreExtractAIError,
    )
    data = _safe_dict(data)
    repartition_raw = _safe_dict(data.get("repartition"))
    repartition = {
        key: _safe_str(repartition_raw.get(key))
        for key in repartition_keys(axes)
    }
    resume = _safe_str(data.get("resume"))
    return {"repartition": repartition, "resume": resume}


_REDUCE_SYSTEM = (
    "Tu es consultant·e senior. On te donne plusieurs synthèses PARTIELLES "
    "d'un même entretien (chacune produite sur un extrait différent de la "
    "conversation, dans l'ordre chronologique). Fusionne-les en UNE seule "
    "synthèse cohérente, fidèlement, sans rien inventer ni répéter deux fois "
    "la même idée :\n"
    "1. repartition : pour chacune des 5 catégories, fusionne le contenu de "
    "toutes les synthèses partielles en un texte unique et cohérent (évite "
    "les doublons, garde tout ce qui est factuel).\n"
    "2. resume : un résumé final de 1 à 3 phrases pour l'entretien entier — "
    "pas un résumé des résumés, le message central à retenir sur "
    "l'ensemble de l'entretien."
)


def _reduce_system(axes=None) -> str:
    """Même adaptation aux axes que `_synthese_system` pour l'étape de fusion.

    Sans elle, le *reduce* demandait les 5 rubriques historiques pendant que
    `_reduce_partial_syntheses` relisait le résultat avec `repartition_keys(axes)` :
    sur une mission aux axes renommés, TOUTES les valeurs sortaient vides, sans
    erreur (revue du 2026-08-31, reproduit — 3 tronçons + axes personnalisés =
    0 clé remplie sur 2). La migration vers les axes du 2026-07-27 avait été
    posée sur le *map* seulement."""
    keys = repartition_keys(axes)
    if keys == REPARTITION_KEYS:
        return _REDUCE_SYSTEM  # texte historique, mot pour mot
    return _REDUCE_SYSTEM.replace(
        "pour chacune des 5 catégories",
        f"pour chacune des {len(keys)} catégories " + " / ".join(keys),
    )


def _reduce_partial_syntheses(partials: list[dict], axes=None) -> dict:
    """Fusionne plusieurs synthèses partielles (une par tronçon) en une
    seule — un appel IA dédié, pas une simple concaténation, pour que le
    résumé final reste un vrai résumé et non une suite de résumés
    partiels bout à bout."""
    lines = []
    for i, partial in enumerate(partials, start=1):
        lines.append(f"--- Synthèse partielle {i}/{len(partials)} ---")
        for key in repartition_keys(axes):
            value = partial["repartition"].get(key)
            if value:
                lines.append(f"{key} : {value}")
        if partial["resume"]:
            lines.append(f"résumé partiel : {partial['resume']}")
    text = "\n".join(lines)

    data = call_ai_json(
        _reduce_system(axes),
        f"SYNTHÈSES PARTIELLES :\n{text}",
        _synthese_schema(axes),
        _synthese_json_hint(axes),
        max_tokens=MAX_TOKENS,
        error_cls=InterviewLibreExtractAIError,
    )
    data = _safe_dict(data)
    repartition_raw = _safe_dict(data.get("repartition"))
    repartition = {
        key: _safe_str(repartition_raw.get(key))
        for key in repartition_keys(axes)
    }
    resume = _safe_str(data.get("resume"))
    return {"repartition": repartition, "resume": resume}


def generate_repartition_from_turns(turns: list[dict], axes=None) -> dict:
    """Retourne `{"repartition": {contexte, culture_adn, forces_succes,
    points_amelioration, aspirations}, "resume": str}` à partir des tours de
    parole déjà validés (étape 1). Découpe `turns` en tronçons (map) si
    nécessaire, synthétise chaque tronçon séparément, puis fusionne (reduce)
    en une synthèse unique via un appel IA dédié. Un seul tronçon = un seul
    appel, comportement inchangé. Lève `InterviewLibreExtractAIError`."""
    if not turns:
        raise InterviewLibreExtractAIError("Aucun tour de parole à synthétiser.")

    groups = _chunk_turns(turns, _CHUNK_MAX_TURNS)

    if len(groups) == 1:
        return _call_synthese(_turns_to_text(groups[0]), axes=axes)

    partials = [
        _call_synthese(_turns_to_text(group), extrait_hint=f" (extrait {i}/{len(groups)})", axes=axes)
        for i, group in enumerate(groups, start=1)
    ]
    return _reduce_partial_syntheses(partials, axes)
