"""Story 2.3 (AC2.3.1, AC2.3.3) -- e2e : un micro dont le niveau reste PLAT déclenche l'alerte « voix manquante »
dans un VRAI navigateur, avant que le verdict serveur ne puisse la produire.

Vrai uvicorn (port propre, base jetable : jamais le 8020), vrai Whisper `tiny`, faux micro Chromium qui rejoue un
WAV GÉNÉRÉ À L'EXÉCUTION (graine fixe) : un plancher de bruit blanc à -61 dBFS nominal et quatre courtes rafales.
Le chemin « verdict serveur » (`NOSPEECH_ALERT_AFTER = 2` x `SEGMENT_MS = 60 s`, record_libre.html:296 et :893) ne
peut pas aboutir avant ~121 s ; l'alerte de niveau demande une fenêtre pleine de 90 s (360 ticks x 250 ms). Donc
« alerte visible <= 110 s depuis le clic » DISCRIMINE le chemin niveau, et le texte de durée `Silence depuis ~1 min.`
(sans « (N segments) ») le distingue du texte du chemin serveur.

Calibrage (mesuré le 2026-12-02 sur Edge headless, `getUserMedia({ audio: true })` : traitement par défaut du
navigateur, gain automatique compris) : le plancher nominal -61 dBFS est lu vers -64,7 dBFS ; une rafale nominale
-40 dBFS de 150 ms est lue jusqu'à -27 dBFS (moyenne linéaire des 360 derniers ticks : -47,2 puis -51,2 dBFS, donc
trop haut, sous le seuil -50 de plat par endroits) ; avec des rafales nominales -48 dBFS de 60 ms : -61,9 dBFS.
Le verdict serveur de Whisper sur ce WAV est un 422 `no_speech`.
"""
from __future__ import annotations

import os
import random
import shutil
import struct
import tempfile
import time
import wave
from pathlib import Path

import pytest

_OBLIGATOIRE = bool(os.environ.get("E2E_OBLIGATOIRE"))
try:
    import websockets  # noqa: F401 — fourni par uvicorn[standard]
except ModuleNotFoundError:
    if _OBLIGATOIRE:
        raise RuntimeError("E2E_OBLIGATOIRE est posé mais `websockets` (uvicorn[standard]) est absent") from None
    pytest.skip("websockets (uvicorn[standard]) requis", allow_module_level=True)

import navigateur_cdp  # noqa: E402
from e2e_serveur import serveur_uvicorn  # noqa: E402
from navigateur_cdp import Navigateur, trouver_navigateur  # noqa: E402

from app.services import audio_transcribe  # noqa: E402

_NAVIGATEUR = trouver_navigateur()
if _NAVIGATEUR is None and _OBLIGATOIRE:
    raise RuntimeError("E2E_OBLIGATOIRE est posé mais aucun navigateur Chromium (Edge/Chrome) n'est trouvé")

pytestmark = [
    pytest.mark.skipif(_NAVIGATEUR is None, reason="aucun navigateur Chromium (Edge/Chrome) trouvé"),
    pytest.mark.skipif(not audio_transcribe.is_available(), reason="faster-whisper non installé"),
]

_PLANCHER_DBFS = -61.0
_RAFALE_DBFS = -48.0
_RAFALE_S = 0.06
_DEBUTS_RAFALES_S = (20, 47, 83, 111)
_DUREE_WAV_S = 140
_TAUX = 16000
_LIMITE_S = 110.0          # alerte de niveau visible au plus 110 s après le clic (le chemin serveur : >= ~121 s)
_PREFIXE_ONGLET = "⚠ Micro muet — "
_MARQUEUR = "‖ [1 min sans parole détectée]"


def _ecrire_wav(chemin: Path) -> None:
    """Plancher gaussien à -61 dBFS + quatre rafales ; graine fixe, 16 bits mono, durée > au test (pas de boucle)."""
    hasard = random.Random(2312)
    sigma = 10 ** (_PLANCHER_DBFS / 20) * 32768
    sigma_rafale = 10 ** (_RAFALE_DBFS / 20) * 32768
    longueur = int(_RAFALE_S * _TAUX)
    debuts = [int(t * _TAUX) for t in _DEBUTS_RAFALES_S]
    echantillons = []
    for i in range(_DUREE_WAV_S * _TAUX):
        v = hasard.gauss(0, sigma)
        if any(d <= i < d + longueur for d in debuts):
            v += hasard.gauss(0, sigma_rafale)
        echantillons.append(max(-32768, min(32767, int(v))))
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_TAUX)
        w.writeframes(struct.pack("<%dh" % len(echantillons), *echantillons))


@pytest.fixture(scope="module")
def serveur(tmp_path_factory: pytest.TempPathFactory):
    with serveur_uvicorn(
        tmp_path_factory.mktemp("e2e-voix-manquante"),
        AI_PROVIDER="ollama", OLLAMA_TIMEOUT="30", WHISPER_MODEL="tiny",
    ) as base:
        yield base


@pytest.fixture
def nav(monkeypatch: pytest.MonkeyPatch):
    dossier = Path(tempfile.mkdtemp(prefix="e2e-voix-"))
    wav = dossier / "plancher.wav"
    _ecrire_wav(wav)
    monkeypatch.setattr(navigateur_cdp, "_DRAPEAUX_LANCEMENT", [
        *navigateur_cdp._DRAPEAUX_LANCEMENT,
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-audio-capture={wav}",
    ])
    navigateur = None
    try:
        navigateur = Navigateur(_NAVIGATEUR, dossier / "profil")
        yield navigateur
    finally:
        if navigateur is not None:
            navigateur.fermer()
        shutil.rmtree(dossier, ignore_errors=True)


def _etat_alerte(nav: Navigateur) -> dict:
    return nav.evaluer(
        "(function(){var g=function(i){return document.getElementById(i)||{};};"
        " return {cache: !!g('rec-nospeech-banner').hidden, texte: g('rec-nospeech-text').textContent||'',"
        " duree: g('rec-nospeech-duration').textContent||'', titre: document.title,"
        " transcription: g('rec-transcript').value||'', perdu_cache: !!g('rec-lost-banner').hidden};})()"
    )


def _visible(etat: dict) -> bool:
    return (not etat["cache"] and "Vérifie le micro" in etat["texte"]
            and etat["duree"].strip() == "Silence depuis ~1 min.")


def test_micro_plat_alerte_avant_le_verdict_serveur(serveur: str, nav: Navigateur) -> None:
    nav.naviguer(serveur + "/")
    nav.cliquer_et_attendre("form[action='/mode/reel'] button[type=submit]")
    nav.cliquer_et_attendre("form[action='/entretiens/libre/nouveau'] button[type=submit]")
    time.sleep(3)
    assert nav.evaluer(
        "typeof window.recNiveau === 'object' && typeof window.recNiveau.creer === 'function'"
    ), "le module `window.recNiveau` n'est pas chargé par l'écran (rec_niveau.js absent de base.html ?)"
    assert nav.evaluer("document.getElementById('rec-remote-mode').checked") is False, "case à distance cochée"

    t0 = time.monotonic()
    nav.cliquer("#rec-start")
    etat: dict = {}
    while time.monotonic() - t0 < _LIMITE_S:
        etat = _etat_alerte(nav)
        if _visible(etat):
            break
        time.sleep(1)
    ecoule = time.monotonic() - t0
    print(f"\nalerte de niveau visible après {ecoule:.1f} s (limite {_LIMITE_S:.0f} s)")
    assert _visible(etat), (
        f"l'alerte de niveau n'est pas visible après {ecoule:.1f} s (limite {_LIMITE_S:.0f} s ; le chemin "
        f"serveur ne peut pas arriver avant ~121 s) : {etat}"
    )
    assert ecoule <= _LIMITE_S, f"alerte trop tardive : {ecoule:.1f} s"
    assert etat["titre"].startswith(_PREFIXE_ONGLET), etat["titre"]
    # Le vrai 422 `no_speech` du premier segment a produit le marqueur de plage ; aucun bandeau rouge de segment perdu.
    assert etat["transcription"].strip() == _MARQUEUR, repr(etat["transcription"])
    assert etat["perdu_cache"] is True, "le bandeau rouge de segment perdu est affiché pour un segment muet"
    nav.drainer()
    assert [r["status"] for r in nav.erreurs_http() if "transcribe-segment" in r["url"]] == [422]

    nav.cliquer("#rec-stop")
    fin: dict = {}
    for _ in range(10):
        fin = _etat_alerte(nav)
        if fin["cache"]:
            break
        time.sleep(0.5)
    assert fin["cache"] is True, f"l'alerte reste affichée après « Arrêter » : {fin}"
    assert not fin["titre"].startswith(_PREFIXE_ONGLET), fin["titre"]
