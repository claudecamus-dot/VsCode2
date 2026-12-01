"""Story 2.3 (AC2.3.1) -- la MESURE de niveau de `rec_audio_source.js`, exécutée sous node.

Contrat (§2) : crochet OPTIONNEL `i2dAudioSource.on({ niveau: function (dbfs, tMs) {} })` enregistré
AVANT `acquire`. `acquire(remote)` reste un BOOLÉEN POSITIONNEL (un objet serait truthy = mode
distant). Sans crochet : 0 `AudioContext` créé par la mesure, 0 `createAnalyser`, flux rendu en micro
seul === flux micro brut. Avec crochet : UN contexte de mesure DISTINCT de celui du mélange, créé après
`acquireMic()`, `createMediaStreamSource(micStream)` -> `createAnalyser()` (`fftSize` 2048), JAMAIS relié
à `dest`, à un enregistreur ni à `ctx.destination` ; un `setInterval(250)` émet `10*log10(mean(x²))`
(`-Infinity` si nulle) SEULEMENT quand `state === 'running'` (suspendu = zéros = faux « plat » : aucun
tick, échec OUVERT, aucun signal `resume`) ; `release()` ferme (try/catch) et efface l'intervalle.

Le faux `AudioContext` compte tout : contextes, analyseurs, branchements (`connect`), `resume`, `close`.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
REC_AUDIO = RACINE / "app" / "static" / "rec_audio_source.js"

_AUDIO = r"""
const fs = require('fs'), vm = require('vm');
const evenements = [], ctxs = [], intervalles = [];
let horloge = 5000, amplitude = 0.01, nNoeud = 0;                 // dBFS du micro = 20 log10(amplitude)
function noeud(type, ctx) {
  const n = { type: type, ctx: ctx.id, label: type + '#' + (nNoeud++), connexions: [],
              connect: function (t) { n.connexions.push(t && t.label ? t.label : String(t)); },
              disconnect: function () { n.deconnecte = true; } };
  ctx.noeuds.push(n); return n;
}
function AudioContext() {
  this.id = ctxs.length; this.state = 'running'; this.noeuds = []; this.resumes = 0; this.closes = 0; this.aDest = false;
  this.destination = { label: 'ctx.destination#' + this.id };
  ctxs.push(this); evenements.push('ctx#' + this.id);
}
AudioContext.prototype = {
  addEventListener: function () {},
  close: function () { this.closes++; this.state = 'closed'; return Promise.resolve(); },
  resume: function () { this.resumes++; this.state = 'running'; return Promise.resolve(); },
  createMediaStreamDestination: function () { this.aDest = true; const d = noeud('dest', this); d.stream = { mix: true }; return d; },
  createMediaStreamSource: function (s) { const n = noeud('source', this); n.flux = s; return n; },
  createAnalyser: function () {
    const a = noeud('analyser', this); a.fftSize = 0;
    a.getByteTimeDomainData = function (buf) { buf.fill(128); };
    a.getFloatTimeDomainData = function (buf) { buf.fill(amplitude); };
    return a;
  }
};
function piste(nom) { return { nom: nom, readyState: 'live', muted: false, stop: function () {}, addEventListener: function () {} }; }
function flux(nom, audio) { const p = [piste(nom + '-a'), piste(nom + '-v')];
  return { getAudioTracks: function () { return audio ? [p[0]] : []; }, getTracks: function () { return p; } }; }
const mic = flux('mic', true), onglet = flux('tab', true);
function MediaStream(p) { this.pistes = p; }
const navigator = { mediaDevices: {
  getUserMedia: function () { evenements.push('getUserMedia'); return Promise.resolve(mic); },
  getDisplayMedia: function () { return Promise.resolve(onglet); } } };
function setInterval(fn, ms) { intervalles.push({ fn: fn, ms: ms, efface: false }); return intervalles.length; }
function clearInterval(id) { if (intervalles[id - 1]) intervalles[id - 1].efface = true; }
const win = { AudioContext: AudioContext };
const sandbox = { window: win, document: { addEventListener: function () {} }, navigator: navigator,
  setInterval: setInterval, clearInterval: clearInterval, setTimeout: function () { return 1; }, clearTimeout: function () {},
  console: console, Promise: Promise, MediaStream: MediaStream, performance: { now: function () { return horloge; } } };
vm.runInNewContext(fs.readFileSync(%(chemin)s, 'utf-8'), sandbox);
const src = win.i2dAudioSource;
function battre(n) {                                              // n tours de l'intervalle de mesure (250 ms)
  for (let i = 0; i < n; i++) { horloge += 250; intervalles.filter(function (x) { return x.ms === 250 && !x.efface; }).forEach(function (x) { x.fn(); }); }
}
const nAnalyseurs = () => ctxs.reduce(function (s, c) { return s + c.noeuds.filter(function (n) { return n.type === 'analyser'; }).length; }, 0);
const enreg = (liste) => (db, t) => liste.push({ db: db === -Infinity ? '-Infinity' : db, fini: Number.isFinite(db), t: t });
(async () => {
  const out = {};
  %(corps)s
  console.log(JSON.stringify(out));
})();
"""


def _audio(corps: str) -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : la mesure de niveau est du JS qui doit être EXÉCUTÉ.")
    res = subprocess.run(["node", "-e", _AUDIO % {"chemin": json.dumps(str(REC_AUDIO)), "corps": corps}],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[:3000]
    return json.loads(res.stdout.strip().splitlines()[-1])


# Repère le contexte de MESURE : celui qui n'a jamais créé de destination (le mélange en a une).
_MESURE = """
const mesure = ctxs.find(function (c) { return !c.aDest; });
out.mesure = !!mesure;
if (!mesure) { console.log(JSON.stringify(out)); return; }
const analyseur = mesure.noeuds.find(function (n) { return n.type === 'analyser'; });
"""


def test_mesure_optionnelle() -> None:
    """Sans crochet `niveau` : AUCUN AudioContext créé par la mesure, aucun analyseur, aucun intervalle de
    250 ms, et le flux rendu en micro seul est EXACTEMENT le flux micro brut (comportement actuel, épinglé)."""
    # P1: contexte de mesure créé même sans crochet `niveau`
    r = _audio("""
const f = await src.acquire(false);
out.contextes = ctxs.length; out.analyseurs = nAnalyseurs();
out.intervalles = intervalles.filter(function (x) { return x.ms === 250; }).length;
out.brut = f === mic;
""")
    assert r == {"contextes": 0, "analyseurs": 0, "intervalles": 0, "brut": True}


def test_acquire_booleen_positionnel_inchange_et_un_objet_n_est_pas_le_mode_distant() -> None:
    """`acquire(true)` rend le mélange quand l'onglet est capté, `acquire(false)` le micro brut ; un objet
    n'est PAS un moyen de demander la mesure (il serait truthy = mode distant)."""
    # P1: signature d'acquire changée en objet d'options (acquire(false) rend alors le mélange ou lève)
    r = _audio("""
const recus = [];
await src.shareTab();
const distant = await src.acquire(true);
const local = await src.acquire(false);
out.distant_est_melange = !!(distant && distant.mix === true);
out.local_est_brut = local === mic;
const avec_objet = await src.acquire({ niveau: enreg(recus) });          // l'objet ne branche aucun crochet
battre(3);
out.objet_sans_effet = recus.length;
""")
    assert r == {"distant_est_melange": True, "local_est_brut": True, "objet_sans_effet": 0}


def test_micro_seul_flux_enregistre_reste_brut() -> None:
    """AVEC crochet, en micro seul : le flux enregistré reste le flux micro BRUT (la mesure n'est jamais sur
    le chemin d'enregistrement) ET un contexte de mesure existe bel et bien (un seul)."""
    # P1: le flux micro seul passe par le mélange (dest.stream) pour être mesuré
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
const f = await src.acquire(false);
out.contextes = ctxs.length; out.brut = f === mic; out.aDest = ctxs.some(function (c) { return c.aDest; });
""")
    assert r["contextes"] == 1, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["brut"] is True, "le flux enregistré en micro seul n'est plus le flux brut"
    assert r["aDest"] is False, "aucun mélange (destination) ne doit exister en micro seul"


def test_un_seul_contexte_de_mesure_distinct_du_melange_cree_apres_le_micro() -> None:
    # P1: la mesure réutilise le contexte du mélange (ensureCtx) ; un contexte de mesure par appel d'acquire
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
await src.acquire(false);                                  // idempotent : toujours UN contexte de mesure
out.apres_deux_acquire = ctxs.length;
out.ordre = evenements.slice();
src.release();
const recus2 = [];
src.on({ niveau: enreg(recus2) });
await src.shareTab();                                       // mode distant : mélange + mesure
const f = await src.acquire(true);
const mix = ctxs.filter(function (c) { return c.aDest; });
const mes = ctxs.filter(function (c) { return !c.aDest && c.state !== 'closed'; });
out.distant = { melanges: mix.length, mesures: mes.length, distincts: mix.length === 1 && mes.length === 1 && mix[0].id !== mes[0].id,
                est_melange: !!(f && f.mix === true) };
""")
    assert r["apres_deux_acquire"] == 1, "un seul contexte de mesure attendu (idempotent)"
    assert r["ordre"][:2] == ["getUserMedia", "ctx#0"], "le contexte de mesure doit être créé APRÈS acquireMic()"
    assert r["distant"] == {"melanges": 1, "mesures": 1, "distincts": True, "est_melange": True}


def test_analyseur_jamais_relie_a_dest() -> None:
    """Mode distant (mélange + onglet) AVEC mesure : l'analyseur de mesure (fftSize 2048) n'est relié à RIEN,
    sa source ne se branche que sur lui, et aucun nœud ne se connecte à `ctx.destination` ni à `dest`."""
    # P1: analyseur de mesure relié à `dest` (ou à ctx.destination)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.shareTab();
await src.acquire(true);
""" + _MESURE + """
out.fft = analyseur && analyseur.fftSize;
out.analyseur_label = analyseur ? analyseur.label : null;
out.analyseur_connexions = analyseur ? analyseur.connexions : null;
out.sources = mesure.noeuds.filter(function (n) { return n.type === 'source'; }).map(function (n) { return n.connexions; });
const cibles = []; ctxs.forEach(function (c) { c.noeuds.forEach(function (n) { n.connexions.forEach(function (t) { cibles.push(t); }); }); });
out.vers_destination = cibles.filter(function (t) { return /^ctx\\.destination/.test(t); }).length;
const dest = ctxs.filter(function (c) { return c.aDest; })[0].noeuds.filter(function (n) { return n.type === 'dest'; })[0];
out.mesure_vers_dest = mesure.noeuds.filter(function (n) { return n.connexions.indexOf(dest.label) >= 0; }).length;
""")
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["fft"] == 2048
    assert r["analyseur_connexions"] == [], "l'analyseur de mesure ne doit être relié à rien"
    assert r["sources"] == [[r["analyseur_label"]]], "la source de mesure ne se branche que sur l'analyseur"
    assert r["vers_destination"] == 0
    assert r["mesure_vers_dest"] == 0


def test_ticks_dbfs_finis_ou_moins_infini_seulement_quand_le_contexte_tourne() -> None:
    """Un tick toutes les 250 ms (`performance.now()` en ms) : dBFS = 10*log10(mean(x²)). Amplitude 0,01 ->
    x² = 1e-4 -> -40 dBFS ; amplitude 0 -> puissance nulle -> -Infinity (accepté par rec_niveau.js)."""
    # P1: tick émis aussi quand le contexte n'est pas `running` ; dBFS calculé sur l'amplitude au lieu de la puissance
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _MESURE + """
out.intervalle = intervalles.filter(function (x) { return x.ms === 250; }).length;
amplitude = 0.01; battre(3);
out.fort = recus.slice();
amplitude = 0; battre(2);
out.nul = recus.slice(3);
""")
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["intervalle"] == 1
    assert [x["t"] for x in r["fort"]] == [5250, 5500, 5750], "tMs doit être performance.now() à chaque tick"
    assert all(x["fini"] and abs(x["db"] + 40) < 0.01 for x in r["fort"]), r["fort"]
    assert [x["db"] for x in r["nul"]] == ["-Infinity", "-Infinity"] and not any(x["fini"] for x in r["nul"])


def test_contexte_suspendu_echoue_ouvert() -> None:
    """Contexte de mesure SUSPENDU (zéros) : AUCUN tick (un faux « plat » serait une fausse alerte), aucun
    `resume()` sur ce contexte, aucun signal `issue` « resume » (faux en micro seul) ; il repart dès `running`."""
    # P1: `plat` rendu sur contexte suspendu (état non testé avant d'émettre) ; reprendre() appelé sur le contexte de mesure
    r = _audio("""
const recus = [], issues = [];
src.on({ niveau: enreg(recus), issue: function (k) { issues.push(k); } });
await src.acquire(false);
""" + _MESURE + """
mesure.state = 'suspended';
amplitude = 0; battre(6);
out.ticks_suspendu = recus.length;
out.resumes = mesure.resumes;
out.issues = issues.slice();
mesure.state = 'running'; battre(2);
out.ticks_apres = recus.length;
""")
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["ticks_suspendu"] == 0, "un contexte suspendu ne doit émettre AUCUN tick (échec ouvert)"
    assert r["resumes"] == 0, "le contexte de mesure ne doit jamais être repris (aucun signal « resume »)"
    assert r["issues"] == [], "aucun signal `issue` ne doit naître de la mesure"
    assert r["ticks_apres"] == 2


def test_release_ferme_le_contexte_de_mesure_efface_l_intervalle_sous_try_catch() -> None:
    # P1: release() oublie le clearInterval / le close() du contexte de mesure ; retrait du try/catch autour du close()
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _MESURE + """
mesure.close = function () { mesure.closes++; throw new Error('close refuse'); };   // un close() qui leve
let leve = null;
try { src.release(); } catch (e) { leve = e.message; }
out.leve = leve;
out.closes = mesure.closes;
out.efface = intervalles.filter(function (x) { return x.ms === 250; }).every(function (x) { return x.efface; });
const avant = recus.length; battre(3); out.ticks_apres_release = recus.length - avant;
src.release();                                                                       // un 2e release ne leve pas
""")
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["leve"] is None, "release() doit protéger la fermeture du contexte de mesure par un try/catch"
    assert r["closes"] == 1, "release() doit fermer le contexte de mesure"
    assert r["efface"] is True and r["ticks_apres_release"] == 0
