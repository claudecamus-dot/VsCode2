"""Story 2.3 (revue § B, contrat § 9 point B) -- e2e : onglet CACHÉ, l'alerte de niveau arrive à l'heure du premier
plan, parce que l'horloge de la mesure est un worker dédié (`app/static/rec_horloge_mesure.js`).

Même montage que tests/test_e2e_alerte_voix_manquante.py (vrai uvicorn sur un port propre, vrai Whisper `tiny`, faux
micro Chromium qui rejoue le même WAV plat généré à l'exécution) ; une fois la capture démarrée, un 2e onglet est
ouvert puis ACTIVÉ (CDP `Target.createTarget`, `Target.activateTarget`) : l'onglet d'enregistrement passe `hidden`,
ce que le test revérifie à chaque relevé. Onglet caché, un `setInterval` de PAGE tombe à 1 tick/s et l'alerte R5
(360 ticks x 250 ms) viendrait vers 358 s ; le worker garde ses 4 ticks/s (mesure du 2026-12-02,
`C:/tmp/s23_lot/mesure_b/mesure_540.log`). Le chemin « verdict serveur » ne peut pas aboutir avant ~121 s : une
alerte visible <= 110 s après le clic, avec le texte `Silence depuis ~1 min.`, vient du chemin niveau.

Une sonde posée AVANT le clic horodate chaque lecture de la mesure (`AnalyserNode.getFloatTimeDomainData`, que seule
la mesure de niveau appelle) : le test imprime le délai de l'alerte et la cadence des lectures onglet caché, et, si
l'alerte n'est pas venue, la PROJECTION de l'heure R5 à cette cadence (projection, pas une mesure).
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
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
# Même WAV calibré et mêmes critères d'alerte que l'e2e au premier plan : une seule recette.
from test_e2e_alerte_voix_manquante import (  # noqa: E402
    _LIMITE_S,
    _PREFIXE_ONGLET,
    _ecrire_wav,
    _etat_alerte,
    _visible,
)

from app.services import audio_transcribe  # noqa: E402

_NAVIGATEUR = trouver_navigateur()
if _NAVIGATEUR is None and _OBLIGATOIRE:
    raise RuntimeError("E2E_OBLIGATOIRE est posé mais aucun navigateur Chromium (Edge/Chrome) n'est trouvé")

pytestmark = [
    pytest.mark.skipif(_NAVIGATEUR is None, reason="aucun navigateur Chromium (Edge/Chrome) trouvé"),
    pytest.mark.skipif(not audio_transcribe.is_available(), reason="faster-whisper non installé"),
]

_TICKS_R5 = 360            # fenêtre R5 : 90 s / TICK_MS 250 (app/static/rec_niveau.js)
_CADENCE_MIN = 3.0         # lectures/s onglet caché : le worker en tient 4, une horloge de page 1

_SONDE = """(function(){
  window.__lectures = []; window.__cache = null;
  var lire = AnalyserNode.prototype.getFloatTimeDomainData;
  AnalyserNode.prototype.getFloatTimeDomainData = function (b) {
    window.__lectures.push(performance.now()); return lire.call(this, b);
  };
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden' && window.__cache === null) window.__cache = performance.now();
  });
  return true;
})()"""

_CADENCE = """(function(){
  var l = window.__lectures || [], h = window.__cache;
  var apres = h === null ? [] : l.filter(function (t) { return t >= h; });
  var ecart = 0;
  for (var i = 1; i < apres.length; i++) ecart = Math.max(ecart, apres[i] - apres[i - 1]);
  return { total: l.length, avant: l.length - apres.length, apres: apres.length,
           duree_ms: h === null ? 0 : performance.now() - h, ecart_max_ms: ecart };
})()"""


@pytest.fixture(scope="module")
def serveur(tmp_path_factory: pytest.TempPathFactory):
    with serveur_uvicorn(
        tmp_path_factory.mktemp("e2e-onglet-cache"),
        AI_PROVIDER="ollama", OLLAMA_TIMEOUT="30", WHISPER_MODEL="tiny",
    ) as base:
        yield base


@pytest.fixture
def nav(monkeypatch: pytest.MonkeyPatch):
    dossier = Path(tempfile.mkdtemp(prefix="e2e-onglet-"))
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


def _cacher_l_onglet(nav: Navigateur) -> None:
    """Ouvre et ACTIVE un 2e onglet : celui de l'enregistrement passe à l'arrière-plan."""
    cible = nav._run(nav._cmd_sur(nav._ws_navigateur, "Target.createTarget", url="about:blank"))["targetId"]
    nav._run(nav._cmd_sur(nav._ws_navigateur, "Target.activateTarget", targetId=cible))


def test_onglet_cache_alerte_a_l_heure(serveur: str, nav: Navigateur) -> None:
    nav.naviguer(serveur + "/")
    nav.cliquer_et_attendre("form[action='/mode/reel'] button[type=submit]")
    nav.cliquer_et_attendre("form[action='/entretiens/libre/nouveau'] button[type=submit]")
    time.sleep(3)
    assert nav.evaluer("typeof window.recNiveau === 'object'"), "module `window.recNiveau` absent de l'écran"
    assert nav.evaluer("document.getElementById('rec-remote-mode').checked") is False, "case à distance cochée"
    assert nav.evaluer(_SONDE) is True

    t0 = time.monotonic()
    nav.cliquer("#rec-start")
    capture = "!document.getElementById('rec-stop').hidden"
    for _ in range(40):
        if nav.evaluer(capture):
            break
        time.sleep(0.5)
    assert nav.evaluer(capture), "la capture n'a pas démarré (bouton Arrêter toujours caché)"
    _cacher_l_onglet(nav)
    time.sleep(1)
    assert nav.evaluer("document.visibilityState") == "hidden", "l'onglet d'enregistrement n'est pas passé caché"
    cache_s = time.monotonic() - t0

    etat: dict = {}
    while time.monotonic() - t0 < _LIMITE_S:
        etat = _etat_alerte(nav)
        visibilite = nav.evaluer("document.visibilityState")
        assert visibilite == "hidden", f"onglet revenu au premier plan ({visibilite}) : la mesure ne prouve plus rien"
        if _visible(etat):
            break
        time.sleep(1)
    ecoule = time.monotonic() - t0
    c = nav.evaluer(_CADENCE)
    cadence = c["apres"] / (c["duree_ms"] / 1000) if c["duree_ms"] else 0.0
    projection = ecoule + max(_TICKS_R5 - c["total"], 0) / cadence if cadence else float("inf")
    print(f"\nonglet caché à {cache_s:.1f} s du clic ; lectures onglet caché : {c['apres']} en "
          f"{c['duree_ms'] / 1000:.1f} s, soit {cadence:.2f}/s (écart max {c['ecart_max_ms']:.0f} ms) ; "
          f"{c['avant']} lectures avant", flush=True)
    if _visible(etat):
        print(f"alerte de niveau visible après {ecoule:.1f} s, onglet caché (limite {_LIMITE_S:.0f} s)", flush=True)
    else:
        print(f"alerte de niveau NON visible après {ecoule:.1f} s, onglet caché ; heure R5 à cette cadence : "
              f"~{projection:.0f} s après le clic (projection, non mesurée)", flush=True)
    # Message court en tête : scripts/preuve_p1.py n'affiche que les 160 premiers caractères de la ligne FAILED.
    assert _visible(etat), (
        f"pas d'alerte à {ecoule:.0f} s (caché, {cadence:.2f}/s, R5 projetée ~{projection:.0f} s) ; {etat}"
    )
    assert etat["titre"].startswith(_PREFIXE_ONGLET), etat["titre"]
    assert cadence >= _CADENCE_MIN, f"cadence onglet caché {cadence:.2f}/s : l'horloge n'est pas celle du worker"
