"""Story 2.3 (§ 3 et P-i du contrat) -- remise à zéro du niveau et de la plage de silence, échec ouvert.

Le script inline ENTIER de `record_libre.html` est exécuté par `_harnais_ordre_js.jouer_ecran` avec le VRAI
`rec_draft.js` et le VRAI `rec_niveau.js` (substitué au stand-in neutre du harnais). Les crochets que l'écran
enregistre auprès de `i2dAudioSource.on({...})` sont CAPTURÉS par un stub : les ticks de niveau sont envoyés au
VRAI callback `niveau` de l'écran, `recordingActive` est atteint par le VRAI flux de démarrage (clic sur
`rec-start`, `acquire` résolu avec un faux flux). Jamais un handler recopié.

Chemins réalistes : le bouton « Recommencer » (`rec-reset`) est CACHÉ pendant l'enregistrement
(`resetBtn.hidden = true` au démarrage, rouvert par « Arrêter ») ; l'interface ne l'expose donc qu'APRÈS l'arrêt,
où le niveau est déjà remis à zéro par l'arrêt. Pour prouver SA remise à zéro, `test_recommencer_remet_le_niveau_a_zero`
appelle directement son handler pendant l'enregistrement (`recordingActive` reste vrai : seul le reset peut vider
la fenêtre), puis vérifie aussi le chemin réaliste arrêt -> « Recommencer » -> démarrage.
"""
from __future__ import annotations

import json
from pathlib import Path

try:
    from _harnais_ordre_js import jouer_ecran
except ImportError:  # pragma: no cover
    from tests._harnais_ordre_js import jouer_ecran

RACINE = Path(__file__).resolve().parent.parent
LIBRE = RACINE / "app" / "templates" / "interviews" / "record_libre.html"
REC_RETRY = RACINE / "app" / "static" / "rec_retry.js"
REC_NIVEAU = RACINE / "app" / "static" / "rec_niveau.js"
TITRE = "Entretien libre — Interview-to-Deck"
PREFIXE = "⚠ Micro muet — "

_AVANT = r"""
global.window = global.window || {};
const NIVEAU = __NIVEAU__;
jouer(fs.readFileSync(__RETRY__, 'utf-8'));       // le VRAI rec_retry.js : `window.recRetryPlan` (lu par l'ecran au chargement)
const hooks = {}; const appels = []; const posts = [];
g.document.title = __TITRE__;
bac.i2dAudioSource = {
  on: function (o) { Object.assign(hooks, o); }, supported: function () { return true; },
  tabActive: function () { return false; }, release: function () {},
  acquire: function (a) { appels.push(['acquire', a]); return Promise.resolve({ getTracks: function () { return []; } }); },
  preflightMic: function () { return Promise.resolve(); }, shareTab: function () { return new Promise(function () {}); } };
el('rec-remote-mode').checked = false;
// Enregistreurs factices : `stop()` livre la tranche (evenement `stop`) comme le vrai MediaRecorder.
bac.MediaRecorder = function () {
  const ecouteurs = {}; const r = { state: 'inactive', mimeType: 'audio/webm',
    addEventListener: function (ev, fn) { ecouteurs[ev] = fn; },
    start: function () { r.state = 'recording'; },
    stop: function () { r.state = 'inactive'; if (ecouteurs.stop) ecouteurs.stop(); } };
  return r;
};
bac.Blob = function () { this.size = 1; };
const rotations = []; const intervalles = [];
bac.setInterval = function (fn, ms) { intervalles.push([fn, ms]); return intervalles.length; };
bac.recFetch = function (url) {
  if (String(url).indexOf('/audio/transcribe-segment') === 0) return new Promise(function (ok) { posts.push(ok); });
  return Promise.resolve({ ok: true, status: 200, text: function () { return Promise.resolve('{}'); },
                           json: function () { return Promise.resolve({}); } });
};
"""

_APRES = r"""
async function tick() { for (let i = 0; i < 40; i++) await Promise.resolve(); }
const alerte = () => ({ cache: el('rec-nospeech-banner').hidden, titre: g.document.title,
                        texte: el('rec-nospeech-text').textContent, duree: el('rec-nospeech-duration').textContent });
let k = 0;
const tick250 = (db) => { hooks.niveau(db, 1000 + 250 * (k++)); };
const demarrer = async () => { el('rec-start')._on.click(); await tick(); };
const arreter = async () => { el('rec-stop')._on.click(); await tick(); };
const MUET = { ok: false, status: 422, text: function () { return Promise.resolve(JSON.stringify({ code: 'no_speech', detail: 'Aucune parole' })); } };
const rotation = () => { const r = intervallesDe(60000); r[r.length - 1][0](); };
function intervallesDe(ms) { return intervalles.filter(i => i[1] === ms); }
const segmentMuet = async () => { rotation(); await tick(); posts[posts.length - 1](MUET); await tick(); };
(async () => {
  const out = { erreur: erreur };
  __SCENARIO__
  console.log(JSON.stringify(out));
})();
"""


def _ecran(scenario: str, niveau_reel: bool = True) -> dict:
    niveau = "(function () { const m = require(%s); g.recNiveau = g.window.recNiveau = m; return m; })()" % json.dumps(str(REC_NIVEAU))
    absent = "(function () { delete g.recNiveau; delete g.window.recNiveau; return null; })()"
    avant = _AVANT.replace("__RETRY__", json.dumps(str(REC_RETRY))).replace("__NIVEAU__", niveau if niveau_reel else absent).replace("__TITRE__", json.dumps(TITRE))
    return jouer_ecran(LIBRE, avant=avant, apres=_APRES.replace("__SCENARIO__", scenario))


def _crochet(r: dict) -> None:
    assert r["erreur"] is None, r["erreur"]
    assert r["crochet"], "le crochet `niveau` n'est pas câblé dans i2dAudioSource.on({...}) de record_libre.html"


def test_arret_remet_le_niveau_a_zero() -> None:
    """360 ticks à -61 dBFS pendant l'enregistrement -> alerte (préfixe d'onglet) ; Arrêter -> alerte masquée,
    titre intact ; redémarrage : 359 ticks -> toujours masquée (fenêtre vidée), le 360e -> visible."""
    # P1: arrêt qui ne remet pas le veilleur à zéro (la fenêtre garde ses ticks d'avant l'arrêt)
    r = _ecran("""
  await demarrer();
  out.crochet = typeof hooks.niveau === 'function';
  if (!out.crochet) { console.log(JSON.stringify(out)); return; }
  for (let i = 0; i < 360; i++) tick250(-61);
  out.plat = alerte();
  await arreter();
  out.arrete = alerte();
  await demarrer();
  for (let i = 0; i < 359; i++) tick250(-61);
  out.avant = alerte();
  tick250(-61);
  out.apres = alerte();
""")
    _crochet(r)
    assert r["plat"]["cache"] is False and r["plat"]["titre"] == PREFIXE + TITRE, r["plat"]
    assert "Vérifie le micro" in r["plat"]["texte"]
    # CR-14 : durée attendue EXPLICITE (vide), et non plus la valeur comparée à elle-même.
    assert r["arrete"] == {"cache": True, "titre": TITRE, "texte": "", "duree": ""}, r["arrete"]
    assert r["avant"]["cache"] is True and r["avant"]["titre"] == TITRE, \
        "la fenêtre n'a pas été vidée par l'arrêt : l'alerte revient avant 360 ticks neufs"
    assert r["apres"]["cache"] is False and r["apres"]["titre"] == PREFIXE + TITRE, r["apres"]


def test_recommencer_remet_le_niveau_a_zero() -> None:
    """« Recommencer » (`rec-reset`, confirm accepté) pendant l'enregistrement : `recordingActive` reste vrai, donc
    seul le reset vide la fenêtre. 360 ticks -> alerte ; Recommencer -> masquée ; 359 ticks -> masquée ; le 360e -> visible.
    Chemin réaliste (bouton exposé seulement après l'arrêt) : arrêt -> Recommencer -> démarrage -> 359 ticks masquée."""
    # P1: handler de « Recommencer » qui ne remet pas le veilleur / niveauPlat / niveauMinutes à zéro
    r = _ecran("""
  await demarrer();
  out.crochet = typeof hooks.niveau === 'function';
  if (!out.crochet) { console.log(JSON.stringify(out)); return; }
  for (let i = 0; i < 360; i++) tick250(-61);
  out.plat = alerte();
  el('rec-reset')._on.click(); await tick();
  out.reinit = alerte();
  for (let i = 0; i < 359; i++) tick250(-61);
  out.avant = alerte();
  tick250(-61);
  out.apres = alerte();
  // chemin realiste : le bouton n'est visible qu'apres l'arret
  await arreter();
  el('rec-reset')._on.click(); await tick();
  await demarrer();
  for (let i = 0; i < 359; i++) tick250(-61);
  out.realiste_avant = alerte();
  tick250(-61);
  out.realiste_apres = alerte();
""")
    _crochet(r)
    assert r["plat"]["cache"] is False, r["plat"]
    assert r["reinit"]["cache"] is True and r["reinit"]["titre"] == TITRE, \
        "« Recommencer » n'a pas masqué l'alerte de niveau : %s" % r["reinit"]
    assert r["avant"]["cache"] is True, "fenêtre non vidée par « Recommencer » : l'alerte revient avant 360 ticks neufs"
    assert r["apres"]["cache"] is False and r["apres"]["titre"] == PREFIXE + TITRE, r["apres"]
    assert r["realiste_avant"]["cache"] is True and r["realiste_apres"]["cache"] is False


def test_recommencer_remet_la_plage_a_zero() -> None:
    """Deux segments muets (422 `no_speech`) -> `‖ [2 min sans parole détectée]` ; arrêt, « Recommencer »,
    nouvelle session ; un segment muet -> `‖ [1 min sans parole détectée]` (la plage repart de zéro)."""
    # P1: « Recommencer » qui oublie plageSilence (le marqueur de la session jetée serait réutilisé / recherché)
    r = _ecran("""
  await demarrer();
  await segmentMuet(); await segmentMuet();
  out.deux = el('rec-transcript').value;
  await arreter();
  el('rec-reset')._on.click(); await tick();
  out.vide = el('rec-transcript').value;
  await demarrer();
  await segmentMuet();
  out.un = el('rec-transcript').value;
""")
    assert r["erreur"] is None, r["erreur"]
    assert "‖ [2 min sans parole détectée]" in r["deux"], \
        "aucun marqueur de plage « 2 min » dans la transcription après deux segments muets : %r" % r["deux"]
    assert r["vide"] == ""
    assert r["un"].count("‖ [") == 1 and "‖ [1 min sans parole détectée]" in r["un"], r["un"]


def test_arreter_puis_demarrer_ouvre_une_plage_neuve() -> None:
    """Revue du 2026-12-02, constat E : « Démarrer » ouvre une génération neuve et vide la transcription SANS
    remettre `plageSilence` à null ; c'est le seul chemin où la garde de génération de `marquerSilence` protège
    seule. Deux segments muets -> `‖ [2 min …]` ; Arrêter ; Démarrer (sans « Recommencer ») ; un segment muet ->
    exactement UN marqueur, `‖ [1 min sans parole détectée]` : la plage de la séance jetée n'est ni cherchée ni
    prolongée, et la première minute muette de la nouvelle séance est bien marquée."""
    # P1: garde de génération retirée (`} else if (plageSilence) {`) : le marqueur de la séance jetée est introuvable,
    # la plage est close sans rien poser et la 1re minute muette de la nouvelle séance n'est pas marquée
    r = _ecran("""
  await demarrer();
  await segmentMuet(); await segmentMuet();
  out.deux = el('rec-transcript').value;
  await arreter();
  await demarrer();
  out.vide = el('rec-transcript').value;
  await segmentMuet();
  out.un = el('rec-transcript').value;
""")
    assert r["erreur"] is None, r["erreur"]
    assert "‖ [2 min sans parole détectée]" in r["deux"], "précondition : la plage de 2 min est posée : %r" % r["deux"]
    assert r["vide"] == "", "précondition : « Démarrer » vide la transcription"
    assert r["un"] == "‖ [1 min sans parole détectée]", \
        "Arrêter -> Démarrer -> un segment muet doit poser UN marqueur « 1 min » : %r" % r["un"]


def test_module_niveau_absent_l_ecran_charge_sans_erreur() -> None:
    """P-i (échec ouvert) : `recNiveau` absent (JS périmé en cache) -> le script inline se charge SANS erreur et
    le démarrage appelle quand même `acquire`. L'écran lit le module par `window.recNiveau ? … : null`. Limite
    mesurée à la revue du 2026-12-02 (CR-15) : dans ce harnais, une lecture NUE de `recNiveau` ne lève pas (le
    global du bac rend `undefined` pour un nom hors liste blanche) ; ce test ne la détecte donc pas."""
    # P1: garde retirée (`window.recNiveau.creer()` sans test) : TypeError au chargement quand le module est absent
    r = _ecran("""
  out.recNiveau_visible = typeof recNiveau;
  el('rec-start')._on.click(); await tick();
  out.acquis = appels.filter(a => a[0] === 'acquire').length;
""", niveau_reel=False)
    assert r["recNiveau_visible"] == "undefined", "le scénario ne retire pas recNiveau : il ne prouve rien"
    assert r["erreur"] is None, "le chargement sans recNiveau lève : %s" % r["erreur"]
    assert r["acquis"] == 1, "le démarrage n'appelle pas acquire sans le module de niveau"
