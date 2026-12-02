"""Tests de l'incrément « silence capté sans alerte » (2026-07-30, mission 16).

Cas réel déclencheur : un entretien Google Meet enregistré via le micro
physique — qui n'entend pas le son du casque — a produit 90 segments
consécutifs « Aucune parole détectée » (422) sans aucune alerte visible, et
les marqueurs « ⚠ [segment perdu…] » insérés dans la transcription ont été
transformés par l'extraction IA en FAUX tours de parole (« Intervenant :
Aucune parole détectée dans l'enregistrement. » répété 5 fois sur
l'entretien 13 réel).

Trois correctifs testés ici :
1. `/audio/transcribe-segment` distingue `no_speech` (code structuré dans le
   422) d'un échec technique — contrat serveur de la bannière d'alerte.
2. `ai_common.strip_segment_markers` retire les marqueurs de segment avant
   toute extraction IA (libre ET structurée) — régression R1 : avant le
   correctif, les marqueurs atteignaient le prompt du modèle.
3. Les deux écrans d'enregistrement portent la bannière `rec-nospeech-banner`
   et son JS (assertion de présence dans le HTML rendu — même limite assumée
   que le gate `lostSegments` du 2026-07-29 : pas de harnais Node dans ce
   projet pour exécuter le JS de `record*.html`).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import DB_PATH, engine, init_db
from app.main import app
from app.services import interview_extract_ai, interview_libre_extract_ai
from app.services.ai_common import strip_segment_markers
from app.services import audio_transcribe


def setup_module() -> None:
    # Le pool de `engine` est PARTAGE par toute la suite : sans ce dispose,
    # le fichier de test precedent tient encore la base et l'unlink leve
    # WinError 32 sur Windows (vert en isolation, rouge en ordre de
    # collecte). Motif canonique de la suite, cf. test_deck_qualite.py.
    try:
        engine.dispose()
    except Exception:
        pass
    if DB_PATH.exists():
        DB_PATH.unlink()
    init_db()


def teardown_module() -> None:
    try:
        engine.dispose()
    except Exception:
        pass
    if DB_PATH.exists():
        DB_PATH.unlink()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _mission_id(client: TestClient) -> int:
    response = client.post("/missions", data={"name": "Mission no-speech"}, follow_redirects=False)
    assert response.status_code in (200, 303)
    location = response.headers.get("location", "")
    return int(location.rstrip("/").split("/")[-1])


# --------------------------------------------------------------------------- #
# 1. Contrat serveur : 422 + code no_speech vs 422 technique sans code
# --------------------------------------------------------------------------- #
def test_transcribe_segment_no_speech_porte_le_code_structure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_speech(content: bytes, **_kw) -> str:
        raise audio_transcribe.NoSpeechError("Aucune parole détectée dans l'enregistrement.")

    monkeypatch.setattr(audio_transcribe, "transcribe_audio", _no_speech)
    response = client.post(
        "/audio/transcribe-segment",
        files={"file": ("segment.webm", b"fake", "audio/webm")},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "no_speech"
    assert "Aucune parole" in body["error"]


def test_transcribe_segment_echec_technique_sans_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un échec technique (fichier illisible…) reste un 422 SANS `code` : la
    bannière « vérifiez la source audio » ne doit pas se déclencher sur un
    flux corrompu, dont le remède est différent."""

    def _technique(content: bytes, **_kw) -> str:
        raise audio_transcribe.TranscriptionError("Fichier audio illisible : bidon")

    monkeypatch.setattr(audio_transcribe, "transcribe_audio", _technique)
    response = client.post(
        "/audio/transcribe-segment",
        files={"file": ("segment.webm", b"fake", "audio/webm")},
    )
    assert response.status_code == 422
    body = response.json()
    assert "code" not in body
    assert "error" in body


def test_no_speech_error_reste_une_transcription_error() -> None:
    """Tous les `except TranscriptionError` existants (import fichier, jobs de
    tranche…) doivent continuer d'attraper le cas no-speech — la sous-classe
    ne doit jamais leur échapper."""
    assert issubclass(audio_transcribe.NoSpeechError, audio_transcribe.TranscriptionError)


# --------------------------------------------------------------------------- #
# 2. strip_segment_markers — unités puis intégration extraction
# --------------------------------------------------------------------------- #
def test_strip_segment_markers_retire_les_deux_formes() -> None:
    text = (
        "Bonjour à tous, on démarre la session.\r\n\r\n"
        "⚠ [segment perdu : Aucune parole détectée dans l'enregistrement.]\r\n\r\n"
        "⚠ [segment 3 non transcrit — relance possible]\r\n\r\n"
        "Merci Feriel pour ce partage."
    )
    cleaned = strip_segment_markers(text)
    assert "segment perdu" not in cleaned
    assert "non transcrit" not in cleaned
    assert "⚠" not in cleaned
    assert "Bonjour à tous, on démarre la session." in cleaned
    assert "Merci Feriel pour ce partage." in cleaned


def test_strip_segment_markers_retire_le_marqueur_d_abandon() -> None:
    """Le marqueur posé par « Abandonner le segment » (porte de sortie du
    2026-08-31) doit être assaini comme les deux formes historiques : passé au
    modèle, il deviendrait un faux tour de parole dans le tour de table (revue
    R3-m6 — constat SUPPOSE de la revue, réfuté ici par exécution)."""
    text = (
        "Début de l'échange.\n\n"
        "⚠ [segment 7 abandonné — audio perdu]\n\n"
        "Suite de l'échange."
    )
    cleaned = strip_segment_markers(text)
    assert "abandonné" not in cleaned
    assert "⚠" not in cleaned
    assert "Début de l'échange." in cleaned
    assert "Suite de l'échange." in cleaned


def test_strip_segment_markers_preserve_les_paragraphes() -> None:
    """Le retrait ne doit pas fusionner tout le texte en un seul paragraphe :
    `chunk_text_by_paragraph` découpe sur les lignes vides, les frontières
    doivent survivre à l'assainissement."""
    text = "Premier paragraphe.\n\n⚠ [segment perdu : silence]\n\nSecond paragraphe."
    cleaned = strip_segment_markers(text)
    assert "Premier paragraphe." in cleaned
    assert "Second paragraphe." in cleaned
    assert "\n\n" in cleaned  # au moins une frontière de paragraphe subsiste


def test_strip_segment_markers_texte_sans_marqueur_inchange() -> None:
    text = "Un texte normal.\r\n\r\nAvec deux paragraphes [et des crochets légitimes]."
    assert strip_segment_markers(text) == text


def test_strip_segment_markers_marqueurs_seuls_donne_vide() -> None:
    text = "⚠ [segment perdu : silence]\n\n⚠ [segment perdu : silence]"
    assert strip_segment_markers(text).strip() == ""


# --- Story 2.3 (AC2.3.3) : marqueur de plage de silence « ‖ [N min sans parole détectée] » ---
# Le glyphe est TOUJOURS écrit en échappement dans le code (jamais littéral, CR-10) : U+2016, présent dans DejaVu,
# Arial et Segoe UI (⏸ ne l'est pas). Grammaire pinnée des deux côtés : glyphe, une espace, `[`,
# libellé sans `]`/CR/LF, `]`. Ces textes ne contiennent AUCUN `⚠` : la garde historique
# `"⚠" not in text` (ai_common.py:202) sortait avant le motif.
GLYPHE_SILENCE = "\u2016"


def _marqueur_silence(libelle: str = "3 min sans parole détectée") -> str:
    return GLYPHE_SILENCE + " [" + libelle + "]"


def test_strip_retire_marqueur_silence() -> None:
    # P1: garde `"⚠" not in text` conservée dans strip_segment_markers (le marqueur sans ⚠ n'est jamais retiré)
    text = "Bonjour.\n\n" + _marqueur_silence() + "\n\nMerci."
    assert strip_segment_markers(text) == "Bonjour.\n\nMerci."   # frontière de paragraphe gardée


def test_strip_retire_marqueur_silence_crlf() -> None:
    # P1: garde `"⚠" not in text` conservée dans strip_segment_markers
    text = "Bonjour.\r\n\r\n" + _marqueur_silence() + "\r\n\r\nMerci."
    assert strip_segment_markers(text) == "Bonjour.\n\nMerci."


def test_strip_marqueur_silence_seul_donne_vide() -> None:
    # P1: motif élargi SANS élargir la garde (ou l'inverse) : le marqueur seul survit
    assert strip_segment_markers(_marqueur_silence()) == ""
    assert strip_segment_markers(_marqueur_silence("12 min sans parole détectée") + "\n\n"
                                 + _marqueur_silence("13 min sans parole détectée")) == ""


@pytest.mark.parametrize("libelle", [
    "silence : 12 min", "1 min sans parole détectée", "125 min sans parole détectée", "pause",
])
def test_strip_marqueur_silence_libelle_variable(libelle: str) -> None:
    """Le libellé n'est PAS ancré : l'utilisateur peut le changer sans toucher au serveur."""
    # P1: motif ancré sur « sans parole détectée » (libellé figé dans l'expression régulière)
    text = "Avant.\n\n" + _marqueur_silence(libelle) + "\n\nAprès."
    assert strip_segment_markers(text) == "Avant.\n\nAprès."


def test_strip_marqueur_silence_et_ancien_marqueur_melanges() -> None:
    """Nouveau ET ancien marqueur dans le même texte : les deux familles sont retirées."""
    # P1: motif réduit à la seule famille `⚠ [segment` (ou à la seule famille `‖`)
    text = ("A.\n\n⚠ [segment 3 non transcrit — relance possible]\n\n"
            + _marqueur_silence("5 min sans parole détectée") + "\n\nB.\n\n"
            "⚠ [segment 7 abandonné — audio perdu]\n\n" + _marqueur_silence("1 min sans parole détectée"))
    assert strip_segment_markers(text) == "A.\n\nB."


def test_strip_ancien_marqueur_toujours_retire_sans_nouveau() -> None:
    """Jumeau (vert sur HEAD) : l'élargissement du motif ne régresse pas les anciens marqueurs."""
    # P1: motif remplacé au lieu d'être élargi (les `⚠ [segment …` ne sont plus retirés)
    text = "A.\n\n⚠ [segment 3 non transcrit (aucune parole détectée) — relance possible]\n\nB."
    assert strip_segment_markers(text) == "A.\n\nB."


@pytest.mark.parametrize("text", [
    "On a fait une pause " + GLYPHE_SILENCE + " puis on a repris.",                       # glyphe sans crochets
    "Il y a eu un silence de trois minutes, puis [silence] et un [blanc] dans le débit.",  # mot et crochets seuls
    "Parole " + GLYPHE_SILENCE + " [début\nfin] suite.",                                  # libellé sur deux lignes
    "Parole " + GLYPHE_SILENCE + " [début\r\nfin] suite.",
    "Du texte avec des crochets légitimes [et leur contenu] et le mot silence.",
])
def test_strip_preserve_ce_qui_n_est_pas_un_marqueur(text: str) -> None:
    """Négatifs (verts sur HEAD, ils bornent le sur-nettoyage) : sans glyphe + crochets sur UNE
    ligne, ce n'est pas un marqueur, et le texte revient STRICTEMENT inchangé."""
    # P1: motif trop large (glyphe seul, ou « silence » entre crochets, ou libellé multi-lignes)
    assert strip_segment_markers(text) == text


def test_strip_marqueur_en_milieu_de_ligne_garde_les_deux_espaces() -> None:
    """CR-11 (revue du 2026-12-02 : motif GARDÉ tel quel) : comportement mesuré, figé. En milieu de ligne, le
    marqueur est retiré et les espaces qui l'entourent restent : DEUX espaces, rien n'est recollé."""
    # P1: motif qui absorbe l'espace qui précède le glyphe (« Il a dit puis part. », une seule espace)
    assert strip_segment_markers("Il a dit " + GLYPHE_SILENCE + " [x] puis part.") == "Il a dit  puis part."


def test_strip_deux_espaces_apres_le_glyphe_n_est_pas_un_marqueur() -> None:
    """CR-11 : la grammaire veut UNE espace entre le glyphe et `[` ; avec deux espaces, le texte revient
    STRICTEMENT inchangé (aucune tolérance `[ \\t\\u00a0]*`, jamais `\\s*` qui traverserait un paragraphe)."""
    # P1: tolérance `[ \t\u00a0]*` entre le glyphe et `[` (le texte à deux espaces serait nettoyé)
    texte = "Oui. " + GLYPHE_SILENCE + "  [2 min sans parole détectée] Non."
    assert strip_segment_markers(texte) == texte


def test_extract_turns_najoute_jamais_les_marqueurs_de_silence_au_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # P1: garde `"⚠" not in text` conservée : le marqueur de silence atteint le prompt du modèle
    prompts: list[str] = []

    def fake_call_ai_json(system, prompt, schema, json_hint, **kwargs):
        prompts.append(prompt)
        return {
            "turns": [{"interlocuteur": "Consultant·e", "question": "", "remarque": "Vraie matière."}],
            "identite": {"interviewee_name": "", "interviewee_role": "", "interviewee_entity": ""},
        }

    monkeypatch.setattr(interview_libre_extract_ai, "call_ai_json", fake_call_ai_json)
    interview_libre_extract_ai.extract_turns_from_text(
        "Bonjour, on démarre.\n\n" + _marqueur_silence("95 min sans parole détectée")
        + "\n\nMerci pour ce partage."
    )
    assert prompts, "l'extraction n'a fait aucun appel IA"
    for prompt in prompts:
        assert GLYPHE_SILENCE not in prompt
        assert "sans parole détectée" not in prompt


def test_extract_turns_transcription_100_pourcent_marqueurs_de_silence_erreur_explicite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # P1: garde `"⚠" not in text` conservée : un texte réduit à des marqueurs de silence part à l'IA
    monkeypatch.setattr(
        interview_libre_extract_ai, "call_ai_json",
        lambda *a, **k: pytest.fail("aucun appel IA attendu sur un texte sans contenu"),
    )
    with pytest.raises(interview_libre_extract_ai.InterviewLibreExtractAIError) as exc_info:
        interview_libre_extract_ai.extract_turns_from_text(
            _marqueur_silence("30 min sans parole détectée") + "\n\n"
            + _marqueur_silence("31 min sans parole détectée")
        )
    assert "marqueurs" in str(exc_info.value)


def test_extract_answers_transcription_100_pourcent_marqueurs_de_silence_erreur_explicite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # P1: garde `"⚠" not in text` conservée (même défaut côté mode structuré)
    monkeypatch.setattr(
        interview_extract_ai, "call_ai_json",
        lambda *a, **k: pytest.fail("aucun appel IA attendu sur un texte sans contenu"),
    )
    questions = [SimpleNamespace(id=1, label="Quelles frictions ?")]
    with pytest.raises(interview_extract_ai.InterviewExtractAIError) as exc_info:
        interview_extract_ai.extract_answers_from_text(questions, _marqueur_silence("2 min sans parole détectée"))
    assert "marqueurs" in str(exc_info.value)


def test_extract_turns_najoute_jamais_les_marqueurs_au_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Régression R1 (cas réel entretien 13, mission 16) : les marqueurs
    « ⚠ [segment perdu…] » passés au modèle devenaient de faux tours
    (« Intervenant : Aucune parole détectée dans l'enregistrement. »). Ce test
    échoue sur le code d'avant : le prompt contenait le texte du marqueur."""
    prompts: list[str] = []

    def fake_call_ai_json(system, prompt, schema, json_hint, **kwargs):
        prompts.append(prompt)
        return {
            "turns": [{"interlocuteur": "Consultant·e", "question": "", "remarque": "Vraie matière."}],
            "identite": {"interviewee_name": "", "interviewee_role": "", "interviewee_entity": ""},
        }

    monkeypatch.setattr(interview_libre_extract_ai, "call_ai_json", fake_call_ai_json)
    result = interview_libre_extract_ai.extract_turns_from_text(
        "Bonjour, on démarre.\r\n\r\n"
        "⚠ [segment perdu : Aucune parole détectée dans l'enregistrement.]\r\n\r\n"
        "⚠ [segment perdu : Aucune parole détectée dans l'enregistrement.]\r\n\r\n"
        "Merci pour ce partage."
    )
    assert prompts, "l'extraction n'a fait aucun appel IA"
    for prompt in prompts:
        assert "segment perdu" not in prompt
        assert "Aucune parole détectée" not in prompt
    assert result["turns"]


def test_extract_turns_transcription_100_pourcent_marqueurs_erreur_explicite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Une transcription réduite à des marqueurs n'a AUCUN contenu : erreur
    explicite (sans appel IA) plutôt qu'un entretien vide ou halluciné."""
    monkeypatch.setattr(
        interview_libre_extract_ai, "call_ai_json",
        lambda *a, **k: pytest.fail("aucun appel IA attendu sur un texte sans contenu"),
    )
    with pytest.raises(interview_libre_extract_ai.InterviewLibreExtractAIError) as exc_info:
        interview_libre_extract_ai.extract_turns_from_text(
            "⚠ [segment perdu : Aucune parole détectée dans l'enregistrement.]\r\n\r\n"
            "⚠ [segment perdu : Aucune parole détectée dans l'enregistrement.]"
        )
    assert "marqueurs" in str(exc_info.value)


def test_extract_answers_najoute_jamais_les_marqueurs_au_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Même assainissement côté mode structuré (`extract_answers_from_text`),
    qui reçoit la même transcription au fil de l'eau que le mode libre."""
    prompts: list[str] = []

    def fake_call_ai_json(system, prompt, schema, json_hint, **kwargs):
        prompts.append(prompt)
        return {"answers": [{"question_id": 1, "text": "Réponse.", "verbatims": []}]}

    monkeypatch.setattr(interview_extract_ai, "call_ai_json", fake_call_ai_json)
    questions = [SimpleNamespace(id=1, label="Quelles frictions ?")]
    result = interview_extract_ai.extract_answers_from_text(
        questions,
        "Du vrai contenu de réponse.\r\n\r\n⚠ [segment perdu : silence]",
    )
    assert prompts
    for prompt in prompts:
        assert "segment perdu" not in prompt
    assert result[1]["text"] == "Réponse."


def test_extract_answers_transcription_100_pourcent_marqueurs_erreur_explicite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        interview_extract_ai, "call_ai_json",
        lambda *a, **k: pytest.fail("aucun appel IA attendu sur un texte sans contenu"),
    )
    questions = [SimpleNamespace(id=1, label="Quelles frictions ?")]
    with pytest.raises(interview_extract_ai.InterviewExtractAIError) as exc_info:
        interview_extract_ai.extract_answers_from_text(
            questions, "⚠ [segment 2 non transcrit — relance possible]"
        )
    assert "marqueurs" in str(exc_info.value)


# --------------------------------------------------------------------------- #
# 3. Bannière no-speech présente sur les deux écrans d'enregistrement
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("path_suffix", ["record", "record-libre"])
def test_ecran_enregistrement_porte_la_banniere_no_speech(
    client: TestClient, path_suffix: str
) -> None:
    """Assertion de présence dans le HTML rendu (bannière + JS qui la pilote) —
    plus faible qu'une exécution réelle du JS, documenté comme tel (pas de
    harnais Node pour `record*.html` dans ce projet, même limite que le gate
    `lostSegments` du 2026-07-29)."""
    mission_id = _mission_id(client)
    response = client.get(f"/missions/{mission_id}/interviews/{path_suffix}")
    assert response.status_code == 200
    html = response.text
    assert 'id="rec-nospeech-banner"' in html
    assert "noteNoSpeech" in html
    assert "resetNoSpeech" in html
    assert "no_speech" in html


@pytest.mark.parametrize("path_suffix", ["record", "record-libre"])
def test_un_segment_refuse_en_422_garde_son_audio_et_son_bouton_de_relance(
    client: TestClient, path_suffix: str
) -> None:
    """R1 (2026-07-30) — avant ce correctif, la branche 422 de `uploadSegment`
    JETAIT le blob et posait un marqueur définitif « ⚠ [segment perdu : … ] » :
    aucun rejeu possible, même après avoir corrigé une source audio muette (cas
    réel mission 16). Elle doit désormais conserver l'audio comme la branche
    transitoire.

    MISE À JOUR (revue adversariale du même jour) : la première version posait
    `blocking:false` pour TOUT 422. Or `/audio/transcribe-segment` répond 422
    pour tout `TranscriptionError` — donc aussi « Aucun enregistrement reçu. »
    ou un worker Whisper tué par la pression mémoire, où l'audio est INTACT et
    la relance a de vraies chances d'aboutir. Ces segments-là doivent rester
    bloquants (leur blob est la seule copie de cette minute de parole) ; seul
    `code === 'no_speech'` est non bloquant. La distinction se fait sur le champ
    `code`, pas sur le statut HTTP.

    Même limite que ci-dessus : présence dans le HTML rendu, faute de harnais JS
    dans ce projet. Les marqueurs choisis sont ceux dont la disparition
    signalerait un retour au comportement d'avant.

    MISE À JOUR (Story 2.3, 2026-12-01) : sur record-libre, un 422 `no_speech`
    ne garde PLUS son blob (option A du contrat) : la plage de silence est notée
    dans la transcription par `marquerSilence`, prouvé à l'exécution par
    tests/test_silence_marqueur_execution.py. L'appel `keepLostSegment(...)`
    épinglé ci-dessous reste celui des AUTRES 422 (bloquants, `!muet` vrai)."""
    mission_id = _mission_id(client)
    html = client.get(f"/missions/{mission_id}/interviews/{path_suffix}").text

    # 1. la branche 422 conserve l'audio (et ne fabrique plus un marqueur figé) ;
    # record-libre: 5e argument `segId` (dédup serveur, 2026-10-19) ; même contrat `!muet`.
    # record-libre (2026-10-28) : + `attente`=false et `cause` (libellé FIXE, jamais `detail`).
    # record-libre (CR-3, 2026-12-02) : le muet part dans `marquerSilence` juste avant (`if (muet)`), donc
    # `!muet` valait toujours vrai dans ce `else` : `true` littéral, même contrat.
    attendu = ("keepLostSegment(blob, detail, lostId, true, segId, false, ctx.cause)" if path_suffix == "record-libre"
               else "keepLostSegment(blob, detail, lostId, !muet)")
    assert attendu in html
    assert "appendTranscript('⚠ [segment perdu : '" not in html
    # 1 bis. …et le caractère bloquant se décide sur `code`, PAS sur le statut :
    #        `false` en dur ici serait le retour exact du défaut corrigé.
    assert "keepLostSegment(blob, detail, lostId, false)" not in html
    # Depuis la fusion de transcription-fiable, la nature du refus est décidée par le plan
    # partagé (`RETRY_PLAN.classer`, rec_retry.js) ; `muet` n'en est que le reflet. Le
    # classement 422 `no_speech` → non rejoué, non bloquant est figé À L'EXÉCUTION par
    # tests/test_navigateur_enregistrer_handlers.py (plan de relance partagé).
    assert "RETRY_PLAN.classer(" in html
    assert "var muet = nature === 'no_speech';" in html
    # 2. un segment non abouti a son propre bouton de relance « en bout de ligne » ;
    assert 'id="rec-lost-list"' in html
    assert "retryLostSegments([seg.id])" in html
    # 3. seuls les segments bloquants gèlent la soumission et l'alerte de sortie ;
    # record-libre: 5e argument `segId` ; l'abandon reste BLOQUANT (`true`) dans les deux écrans.
    # record-libre (2026-10-28) : + `attente` et `cause` (raison portée par le marqueur).
    assert ("keepLostSegment(blob, reason, lostId, true, segId, false, ctx.cause)" if path_suffix == "record-libre"
            else "keepLostSegment(blob, reason, lostId, true)") in html
    assert html.count("lostSegments.some(function (s) { return s.blocking; })") >= 2
    # 4. une RELANCE ne compte pas dans la série de segments muets consécutifs
    #    (sinon relancer N vieux segments annonce « aucune parole depuis ~N min »).
    assert "if (muet && !lostId) noteNoSpeech();" in html
    # 5. le compteur de relance est remis à zéro par « Recommencer », pas
    #    seulement la file (état incohérent si une relance était en vol au moment
    #    du reset). COMPTEUR depuis le 2026-07-30 (`lostRetryBlocking`), pas
    #    booléen (`lostSegmentsRetrying`) : deux drains peuvent coexister (une
    #    relance ciblée en vol, puis un clic sur « Relancer tous »), et une
    #    affectation booléenne laissait le second ÉCRASER l'état du premier — le
    #    drapeau retombait à false alors que le blob d'un segment bloquant était
    #    encore en vol. `>= 3` : la déclaration (`= 0`) et les deux points de reset
    #    (« Recommencer », nouvelle session) partagent la même forme littérale.
    assert html.count("lostRetryBlocking = 0;") >= 3
    # 6. R1 (relecture du 2026-07-30, après la revue adversariale) — l'alerte de
    #    sortie doit couvrir la relance EN VOL, pas seulement la file en attente :
    #    `retryLostSegments` vide `lostSegments` en tête, donc pendant toute la
    #    relance d'un segment bloquant la file est vide alors que le blob n'existe
    #    qu'en mémoire de l'onglet — la version d'avant se taisait exactement dans
    #    la fenêtre où fermer l'onglet détruit l'audio. Le gate de soumission,
    #    lui, tenait déjà compte du compteur : c'était l'incohérence.
    assert (
        "if (!lostSegments.some(function (s) { return s.blocking; }) && !lostRetryBlocking"
        in html
    )


@pytest.mark.parametrize("path_suffix", ["record", "record-libre"])
def test_les_relances_sont_gelees_pendant_l_enregistrement_et_la_liste_plafonnee(
    client: TestClient, path_suffix: str
) -> None:
    """R1 (2026-07-30) — deux constats de revue adversariale restés non traités
    par la première passe de correctifs.

    #20 : `/audio/transcribe-segment` sérialise tout derrière le verrou du modèle
    Whisper. Relancer d'anciens segments PENDANT l'entretien retardait donc la
    transcription des segments en cours — jusqu'à décrocher sur un entretien à
    distance qui en accumule un par minute (cas réel mission 16 : 90 échecs). Les
    boutons de relance (global et par segment) sont gelés tant que
    `recordingActive`, et rouverts par le handler d'arrêt — sans ce dernier
    appel, ils resteraient désactivés jusqu'au prochain échec de segment.

    #19 : la liste des segments non aboutis n'avait aucun plafond — 90 lignes
    reconstruites à chaque échec chassaient le reste de l'écran hors de vue.

    Même limite que les autres tests JS de ce fichier : présence dans le HTML
    rendu, faute de harnais JS dans ce projet."""
    mission_id = _mission_id(client)
    html = client.get(f"/missions/{mission_id}/interviews/{path_suffix}").text

    # #20 — gel pendant l'enregistrement, des deux niveaux de relance…
    if path_suffix == "record-libre":
        # Décision utilisateur 2026-10-19: relances ACCESSIBLES pendant l'enregistrement
        # (mises en file derrière le direct, prouvé par exécution dans
        # test_navigateur_file_segments.py); grisées seulement pendant une relance en cours.
        assert "lostRetryBtn.disabled = n === 0 || lostRetryActive > 0;" in html
        assert "btn.disabled = lostRetryActive > 0;" in html
    else:
        assert "lostRetryBtn.disabled = n === 0 || recordingActive;" in html
        assert "btn.disabled = recordingActive;" in html
    # …et réouverture à l'arrêt (sinon le gel ne se lève jamais).
    assert html.count("refreshLostBanner();") >= 2
    # Marqueur du seul appel qui rouvre les boutons à l'arrêt. Assertion sur le
    # commentaire seul, sans la ligne qui le précède : une assertion à cheval sur
    # un saut de ligne dépendrait de la fin de ligne du fichier (LF/CRLF), donc
    # de la plateforme — un vert local masquerait un rouge en CI.
    assert "// Rouvre les boutons de relance" in html

    # #19 — liste plafonnée, avec le compte des plus anciens repliés. La coupe a
    # évolué depuis la version initialement testée ici (revue adversariale
    # 2026-07-30) : garder simplement les 8 derniers masquait le seul segment
    # BLOQUANT d'un profil réel (un échec technique isolé en minute 7, puis 90
    # « aucune parole » ensuite) — les bloquants sont désormais TOUS gardés, le
    # plafond ne s'applique qu'aux muets.
    assert "var LOST_LIST_MAX = 8;" in html
    assert "var place = Math.max(0, LOST_LIST_MAX - bloquantsVisibles.length);" in html
    assert "muets.slice(-place)" in html
    if path_suffix == "record-libre":
        # Story 2.3 (contrat § 3) : un `no_speech` n'entre plus dans `lostSegments`,
        # les lignes repliées ne sont donc plus « sans parole détectée ».
        assert "autre(s) segment(s) non affiché(s) — " in html
        assert "segment(s) sans parole détectée non affiché(s)" not in html
    else:
        assert "segment(s) sans parole détectée non affiché(s)" in html
