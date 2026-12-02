"""Story 2.3 (AC2.3.1) -- la MESURE de niveau de `rec_audio_source.js`, exécutée sous node.

Contrat (§2) : crochet OPTIONNEL `i2dAudioSource.on({ niveau: function (dbfs, tMs) {} })` enregistré
AVANT `acquire`. `acquire(remote)` reste un BOOLÉEN POSITIONNEL (un objet serait truthy = mode
distant). Sans crochet : 0 `AudioContext` créé par la mesure, 0 `createAnalyser`, flux rendu en micro
seul === flux micro brut. Avec crochet : UN contexte de mesure DISTINCT de celui du mélange, créé après
`acquireMic()`, `createMediaStreamSource(micStream)` -> `createAnalyser()` (`fftSize` 2048), JAMAIS relié
à `dest`, à un enregistreur ni à `ctx.destination` ; chaque tick émet `10*log10(mean(x²))`
(`-Infinity` si nulle) SEULEMENT quand `state === 'running'` (suspendu = zéros = faux « plat » : aucun
tick, échec OUVERT, aucun signal `resume`) ; `release()` ferme (try/catch) et arrête l'horloge.

Horloge (contrat § 9 point B, revue § B) : un worker dédié `/static/rec_horloge_mesure.js` poste un message
par période (`recNiveau.TICK_MS`, sinon 250) ; repli sur `setInterval(lecture, période)` si `Worker` est
absent, si son constructeur lève ou sur son événement `error` ; jamais deux horloges à la fois. Les huit
premiers tests tournent SANS `Worker` dans le bac : ils exercent le REPLI, avec les mêmes assertions
qu'avant le worker. Les suivants ajoutent un faux `Worker` (`_audio(..., worker=True)`).

Le faux `AudioContext` compte tout : contextes, analyseurs, branchements (`connect`), `resume`, `close`.
Le faux `Worker` compte les constructions, garde les messages reçus de la page (`recus`), l'état
`termine`, et livre à la demande un message (`tic()`, même après `terminate()` : message déjà en file)
ou une erreur (`erreur()`). Les fausses pistes gardent leurs écouteurs ; `emettre(piste, 'mute')` les
appelle (re-revue RR-3).

Re-revue du 2026-12-02 : RR-1, un message du worker arrivé moins d'une demi-période après le précédent
ACCEPTÉ est ignoré (rafale regroupée, repli inchangé) ; RR-3, crochet optionnel `tabEtat` appelé quand la
piste de l'onglet passe `muted` ou revient.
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
function piste(nom) { const p = { nom: nom, readyState: 'live', muted: false, stop: function () {}, ecoute: {},
  addEventListener: function (ev, fn) { (p.ecoute[ev] = p.ecoute[ev] || []).push(fn); } }; return p; }
function emettre(p, ev) { (p.ecoute[ev] || []).forEach(function (fn) { fn({ type: ev }); }); }   // événement de piste
function flux(nom, audio) { const p = [piste(nom + '-a'), piste(nom + '-v')];
  return { getAudioTracks: function () { return audio ? [p[0]] : []; }, getTracks: function () { return p; } }; }
const mic = flux('mic', true), onglet = flux('tab', true);
function MediaStream(p) { this.pistes = p; }
const navigator = { mediaDevices: {
  getUserMedia: function () { evenements.push('getUserMedia'); return Promise.resolve(mic); },
  getDisplayMedia: function () { return Promise.resolve(onglet); } } };
function setInterval(fn, ms) { intervalles.push({ fn: fn, ms: ms, efface: false }); return intervalles.length; }
function clearInterval(id) { if (intervalles[id - 1]) intervalles[id - 1].efface = true; }
const workers = [];
let workerMode = 'ok';                                            // 'ok' : le worker marche ; 'leve' : son constructeur lève
function Worker(url) {
  workers.push(this); this.url = url; this.recus = []; this.termine = false; this.onmessage = null; this.onerror = null;
  if (workerMode === 'leve') { this.leve = true; throw new Error('Worker refusé'); }
}
Worker.prototype = {
  postMessage: function (d) { this.recus.push(d); },
  terminate: function () { this.termine = true; },
  tic: function () { if (this.onmessage) this.onmessage({ data: 0 }); },             // livré même après terminate()
  erreur: function () { if (this.onerror) this.onerror({ message: '404 ou refus CSP' }); }
};
const win = { AudioContext: AudioContext };
const sandbox = { window: win, document: { addEventListener: function () {} }, navigator: navigator,
  setInterval: setInterval, clearInterval: clearInterval, setTimeout: function () { return 1; }, clearTimeout: function () {},
  console: console, Promise: Promise, MediaStream: MediaStream, performance: { now: function () { return horloge; } } };
if (%(worker)s) sandbox.Worker = Worker;
vm.runInNewContext(fs.readFileSync(%(chemin)s, 'utf-8'), sandbox);
const src = win.i2dAudioSource;
function battre(n, ms) {                                          // n tours de l'intervalle de mesure (250 ms par défaut)
  ms = ms || 250;
  for (let i = 0; i < n; i++) { horloge += ms; intervalles.filter(function (x) { return x.ms === ms && !x.efface; }).forEach(function (x) { x.fn(); }); }
}
function tics(w, n) { for (let i = 0; i < n; i++) { horloge += 250; w.tic(); } }   // n messages du worker w
const vivants = (ms) => intervalles.filter(function (x) { return x.ms === (ms || 250) && !x.efface; }).length;
const nAnalyseurs = () => ctxs.reduce(function (s, c) { return s + c.noeuds.filter(function (n) { return n.type === 'analyser'; }).length; }, 0);
const enreg = (liste) => (db, t) => liste.push({ db: db === -Infinity ? '-Infinity' : db, fini: Number.isFinite(db), t: t });
(async () => {
  const out = {};
  %(corps)s
  console.log(JSON.stringify(out));
})();
"""


def _audio(corps: str, worker: bool = False) -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : la mesure de niveau est du JS qui doit être EXÉCUTÉ.")
    script = _AUDIO % {"chemin": json.dumps(str(REC_AUDIO)), "corps": corps,
                       "worker": "true" if worker else "false"}
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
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


# --- Horloge worker (contrat § 9 point B) : bac AVEC un faux `Worker` ------------------------------------------
# Le vrai `close()` d'un AudioContext est asynchrone : l'état reste `running` jusqu'au règlement de la promesse.
# Les tests de message tardif le reproduisent, sinon la garde `running` masquerait l'absence de garde d'identité.
_CLOSE_ASYNCHRONE = """
mesure.close = function () { mesure.closes++; return Promise.resolve(); };
"""
# Repère le worker de l'horloge (le premier construit) ; sans lui, le test s'arrête sur une assertion lisible.
_WORKER = """
const w = workers[0];
out.worker = !!(w && !w.leve);
if (!out.worker) { console.log(JSON.stringify(out)); return; }
"""
_SANS_WORKER = "aucun Worker construit : l'horloge de la mesure est restée celle de la page"


def test_horloge_worker_un_tick_par_message_et_aucun_setinterval() -> None:
    """Avec `Worker` : UN worker `/static/rec_horloge_mesure.js` reçoit la période (250 sans `recNiveau`) ;
    chaque message déclenche la MÊME lecture (dBFS, `performance.now()`) ; aucune horloge de page ne tourne,
    donc des tours d'intervalle n'ajoutent aucun tick."""
    # P1: chemin worker retiré (toujours le repli) ; repli démarré alors que le worker marche (double horloge)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
out.workers = workers.map(function (w) { return { url: w.url, recus: w.recus.slice(), termine: w.termine }; });
out.intervalles = vivants();
if (workers[0]) tics(workers[0], 3);
out.ticks = recus.slice();
battre(4);
out.apres_battre = recus.length;
""", worker=True)
    assert r["workers"] == [{"url": "/static/rec_horloge_mesure.js", "recus": [250], "termine": False}], r["workers"]
    assert r["intervalles"] == 0, "aucune horloge de page ne doit tourner quand le worker marche"
    assert [x["t"] for x in r["ticks"]] == [5250, 5500, 5750], "un tick par message, tMs = performance.now()"
    assert all(x["fini"] and abs(x["db"] + 40) < 0.01 for x in r["ticks"]), r["ticks"]
    assert r["apres_battre"] == 3, "un tour d'intervalle a produit un tick : deux horloges tournent"


def test_periode_tick_ms_de_rec_niveau_sinon_250_sur_les_deux_horloges() -> None:
    """Période = `recNiveau.TICK_MS` quand le module est chargé (lu au démarrage de la mesure : rec_niveau.js se
    charge APRÈS rec_audio_source.js, base.html:33 et :56), sinon 250 ; la même période sert au repli."""
    # P1: période figée à 250 (TICK_MS de recNiveau ignoré)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
out.sans_module = workers[0] ? workers[0].recus.slice() : null;
src.release();
win.recNiveau = { TICK_MS: 100 };
await src.acquire(false);
out.avec_module = workers[1] ? workers[1].recus.slice() : null;
src.release();
workerMode = 'leve';
await src.acquire(false);
out.repli_100 = vivants(100); out.repli_250 = vivants(250);
""", worker=True)
    assert r == {"sans_module": [250], "avec_module": [100], "repli_100": 1, "repli_250": 0}


def test_constructeur_qui_leve_repli_unique_sur_setinterval() -> None:
    """Constructeur `Worker` qui lève : échec OUVERT, repli sur UN `setInterval(lecture, période)` ; les ticks
    viennent de cet intervalle ; `release()` l'efface."""
    # P1: aucun repli quand le constructeur lève
    r = _audio("""
const recus = [];
workerMode = 'leve';
src.on({ niveau: enreg(recus) });
await src.acquire(false);
out.essais = workers.length;
out.intervalles = vivants();
battre(3);
out.ticks = recus.map(function (x) { return x.t; });
src.release();
out.apres_release = vivants();
""", worker=True)
    assert r["essais"] == 1
    assert r["intervalles"] == 1, "un constructeur qui lève doit laisser place au setInterval de repli"
    assert r["ticks"] == [5250, 5500, 5750]
    assert r["apres_release"] == 0


def test_erreur_du_worker_apres_des_ticks_repli_une_seule_fois_sans_double_tick() -> None:
    """Événement `error` (asynchrone : 404, refus CSP, exception du worker) après 3 ticks : le worker est TERMINÉ,
    le repli démarre UNE fois (une 2e erreur n'en ajoute pas), un message tardif du worker en erreur n'est plus
    lu ; les ticks continuent par le seul intervalle."""
    # P1: aucun repli sur `error` ; message d'un worker remplacé encore lu (double tick)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _WORKER + """
tics(w, 3);
w.erreur();
out.termine = w.termine;
out.intervalles = vivants();
w.erreur();
out.intervalles_apres_2e_erreur = vivants();
tics(w, 2);
out.ticks_apres_message_tardif = recus.length;
battre(4);
out.t = recus.map(function (x) { return x.t; });
""", worker=True)
    assert r["worker"] is True, _SANS_WORKER
    assert r["termine"] is True, "le worker en erreur doit être terminé"
    assert r["intervalles"] == 1, "l'événement `error` doit démarrer le setInterval de repli"
    assert r["intervalles_apres_2e_erreur"] == 1, "une 2e erreur ne doit pas démarrer un 2e repli"
    assert r["ticks_apres_message_tardif"] == 3, "un message du worker en erreur ne doit plus être lu"
    assert r["t"] == [5250, 5500, 5750, 6500, 6750, 7000, 7250]


def test_message_et_erreur_tardifs_apres_arret_ignores() -> None:
    """Après `release()` le worker est TERMINÉ ; un message déjà en file, livré après coup, n'appelle pas le
    crochet alors que le contexte n'est pas encore `closed` ; une erreur tardive ne démarre aucun repli."""
    # P1: pas de terminate() dans arreterMesure ; message tardif après l'arrêt transmis au crochet
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _MESURE + _CLOSE_ASYNCHRONE + _WORKER + """
tics(w, 1);
src.release();
out.termine = w.termine;
out.closes = mesure.closes;
out.etat = mesure.state;
tics(w, 2);
w.erreur();
out.ticks = recus.length;
out.intervalles = vivants();
battre(3);
out.ticks_final = recus.length;
""", worker=True)
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["worker"] is True, _SANS_WORKER
    assert r["termine"] is True, "release() doit terminer le worker de l'horloge"
    assert r["closes"] == 1 and r["etat"] == "running"
    assert r["ticks"] == 1, "un message tardif du worker arrêté ne doit pas appeler le crochet"
    assert r["intervalles"] == 0, "une erreur tardive ne doit démarrer aucun repli après l'arrêt"
    assert r["ticks_final"] == 1


def test_arret_puis_nouvel_enregistrement_une_seule_horloge_vivante() -> None:
    """Arrêter puis Démarrer : exactement UNE horloge vivante (le nouveau worker) ; un message tardif de
    l'ancien worker ne produit aucun tick, même son contexte encore `running`."""
    # P1: message tardif de l'ancien worker lu ; repli démarré en plus du worker
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _MESURE + _CLOSE_ASYNCHRONE + _WORKER + """
src.release();
await src.acquire(false);
const w2 = workers[1];
out.workers = workers.length;
out.termines = workers.map(function (x) { return x.termine; });
out.intervalles = vivants();
tics(w, 2);
out.ticks_ancien = recus.length;
if (w2) tics(w2, 2);
out.ticks = recus.length;
""", worker=True)
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["worker"] is True, _SANS_WORKER
    assert r["workers"] == 2
    assert r["termines"] == [True, False]
    assert r["intervalles"] == 0
    assert r["ticks_ancien"] == 0, "un message tardif de l'ancien worker ne doit produire aucun tick"
    assert r["ticks"] == 2


def test_contexte_suspendu_aucun_tick_sur_le_chemin_worker() -> None:
    """Chemin worker, contexte de mesure SUSPENDU : un message ne produit AUCUN tick (même garde `running`
    qu'avant le worker), aucun `resume()`, aucun signal `issue` ; les ticks reprennent dès `running`."""
    # P1: garde `running` retirée de la lecture
    r = _audio("""
const recus = [], issues = [];
src.on({ niveau: enreg(recus), issue: function (k) { issues.push(k); } });
await src.acquire(false);
""" + _MESURE + _WORKER + """
mesure.state = 'suspended';
amplitude = 0; tics(w, 4);
out.ticks_suspendu = recus.length;
out.resumes = mesure.resumes;
out.issues = issues.slice();
mesure.state = 'running'; tics(w, 2);
out.ticks_apres = recus.length;
""", worker=True)
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["worker"] is True, _SANS_WORKER
    assert r["ticks_suspendu"] == 0, "un contexte suspendu ne doit émettre AUCUN tick (échec ouvert)"
    assert r["resumes"] == 0
    assert r["issues"] == []
    assert r["ticks_apres"] == 2


def test_sans_crochet_niveau_aucun_worker_ni_intervalle_comme_record_html() -> None:
    """`record.html` n'enregistre que `levels` et `tabLost` (record.html:705-719) : aucun Worker construit, aucun
    intervalle de mesure, aucun contexte de mesure, en micro seul comme en mode distant."""
    # P1: worker de l'horloge créé sans crochet `niveau`
    r = _audio("""
src.on({ levels: function () {}, tabLost: function () {} });
await src.acquire(false);
out.local = { workers: workers.length, intervalles: vivants(), contextes: ctxs.length };
await src.shareTab();
await src.acquire(true);
out.distant = { workers: workers.length, intervalles: vivants(),
                mesures: ctxs.filter(function (c) { return !c.aDest; }).length };
""", worker=True)
    assert r == {"local": {"workers": 0, "intervalles": 0, "contextes": 0},
                 "distant": {"workers": 0, "intervalles": 0, "mesures": 0}}


# --- Re-revue RR-1 (arbitrage du 2026-12-02) : regroupement des messages du worker -------------------------------
def test_rafale_du_worker_regroupee_en_une_lecture_repli_jamais_regroupe() -> None:
    """Chemin worker : des messages à la période exacte sont TOUS lus ; une rafale de 20 messages en moins de 5 ms
    (file vidée après un blocage du fil principal) donne UNE lecture, et le message suivant, à l'heure, est lu.
    Le repli `setInterval` (même `repli()` que sans `Worker`) n'est jamais regroupé : deux tours au même instant
    donnent deux lectures, comme avant."""
    # P1: garde de regroupement retirée de w.onmessage (20 lectures pour la rafale) ; regroupement posé dans
    # `lecture`, donc aussi sur le repli
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _WORKER + """
tics(w, 5);                                                       // période exacte : toutes lues
out.periode = recus.length;
horloge += 250;
for (let i = 0; i < 20; i++) { w.tic(); horloge += 0.25; }        // 20 messages en 5 ms
out.rafale = recus.length - out.periode;
tics(w, 1);                                                       // à l'heure après la rafale
out.apres = recus.length;
src.release();
workerMode = 'leve';                                              // constructeur qui lève : repli setInterval
await src.acquire(false);
const tour = intervalles.filter(function (x) { return x.ms === 250 && !x.efface; })[0];
const avant = recus.length;
if (tour) { tour.fn(); tour.fn(); }                               // deux tours au MÊME instant
out.repli = recus.length - avant;
""", worker=True)
    assert r["worker"] is True, _SANS_WORKER
    assert r["periode"] == 5, "à la période exacte, chaque message doit être lu"
    assert r["rafale"] == 1, "une rafale de 20 messages en 5 ms doit donner UNE lecture, pas %s" % r["rafale"]
    assert r["apres"] == 7, "le message à l'heure après la rafale doit être lu"
    assert r["repli"] == 2, "le repli setInterval ne doit jamais être regroupé"


def test_flux_du_worker_toutes_les_100_ms_une_lecture_sur_deux_sans_famine() -> None:
    """Un message toutes les 100 ms (moins d'une demi-période de 250 ms d'écart) : une lecture sur deux, à 200 ms
    d'intervalle. La référence ne bouge QUE sur un message accepté ; sinon chaque message ignoré repousserait le
    suivant et plus rien ne serait lu (famine)."""
    # P1: référence « dernier accepté » déplacée aussi par un message ignoré (famine : une seule lecture)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _WORKER + """
for (let i = 0; i < 20; i++) { horloge += 100; w.tic(); }        // 5100, 5200, ..., 7000
out.t = recus.map(function (x) { return x.t; });
""", worker=True)
    assert r["worker"] is True, _SANS_WORKER
    assert r["t"] == [5100 + 200 * k for k in range(10)], "une lecture sur deux attendue : %s" % r["t"]


def test_horloge_redemarree_repart_a_neuf_message_de_l_ancien_worker_ignore() -> None:
    """La référence du regroupement est propre à CHAQUE horloge démarrée. Arrêter puis Démarrer moins de 125 ms
    après le dernier message accepté : le premier message du nouveau worker est lu. Un message tardif de l'ancien
    worker n'est pas lu et n'entame pas la nouvelle horloge ; le nouveau worker regroupe à son tour."""
    # P1: référence « dernier accepté » partagée entre deux horloges (premier message du nouveau worker ignoré)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _MESURE + _CLOSE_ASYNCHRONE + _WORKER + """
tics(w, 1);                                                       // accepté à 5250
src.release();
await src.acquire(false);
const w2 = workers[1];
horloge += 20; w.tic();                                           // ancien worker, message tardif : ignoré
horloge += 30; if (w2) w2.tic();                                  // 50 ms après le dernier accepté : lu
out.premier = recus.map(function (x) { return x.t; });
horloge += 10; if (w2) w2.tic();                                  // 10 ms plus tard : regroupé
out.second = recus.length;
""", worker=True)
    assert r["mesure"] is True, "aucun contexte de mesure créé : le crochet `niveau` est ignoré"
    assert r["worker"] is True, _SANS_WORKER
    assert r["premier"] == [5250, 5300], "le premier message d'une horloge neuve doit être lu : %s" % r["premier"]
    assert r["second"] == 2, "le nouveau worker doit regrouper à son tour"


def test_regroupement_limite_124_125_126_ms_horloge_exacte_reference_sur_le_dernier_accepte() -> None:
    """LA LIMITE du regroupement (re-revue F3, M2) : `t - dernierAccepte < periode / 2`, soit 125 ms pour une période de
    250 ms. Horloge exacte (`performance.now()` posé à la main) : un message à 124 ms du dernier message ACCEPTÉ est
    ignoré ; à 125 ms (pas MOINS que la demi-période) et à 126 ms il est lu. Un message ignoré ne déplace pas la
    référence : accepté à T, ignoré à T + 124, le message à T + 125 est lu (125 ms après T, pas 1 ms après l'ignoré)."""
    # P1: `<` -> `<=` (le message à 125 ms est ignoré) ; `periode / 2` -> `periode / 1.6` (125 et 126 ms ignorés) ;
    # `periode / 2.5` (le message à 124 ms est lu) ; référence déplacée par un message ignoré (125 ms ignoré)
    r = _audio("""
const recus = [];
src.on({ niveau: enreg(recus) });
await src.acquire(false);
""" + _WORKER + """
horloge = 6000; w.tic();                                          // T = 6000 : premier message, accepté
out.t0 = recus.length;
horloge = 6000 + 124; w.tic();                                    // 124 ms après le dernier ACCEPTÉ : ignoré
out.a124 = recus.length;
horloge = 6000 + 125; w.tic();                                    // 125 ms : PAS moins que période / 2, lu
out.a125 = recus.length;
horloge = 6000 + 125 + 126; w.tic();                              // 126 ms après le dernier accepté (T + 125) : lu
out.a126 = recus.length;
out.t = recus.map(function (x) { return x.t; });
""", worker=True)
    assert r["worker"] is True, _SANS_WORKER
    assert r["t0"] == 1, "le premier message d'une horloge neuve doit être lu"
    assert r["a124"] == 1, "à 124 ms du dernier accepté (< période / 2 = 125) le message doit être ignoré : %s" % r["a124"]
    assert r["a125"] == 2, "à 125 ms (pas MOINS que période / 2) le message doit être lu : %s" % r["a125"]
    assert r["a126"] == 3, "à 126 ms le message doit être lu : %s" % r["a126"]
    assert r["t"] == [6000, 6125, 6251], "lectures aux horodatages exacts attendus : %s" % r["t"]


# --- Re-revue RR-3 (décision du 2026-12-02) : piste d'onglet `mute` / `unmute` -> crochet optionnel `tabEtat` -----
def test_piste_onglet_mute_unmute_crochet_optionnel_tab_etat() -> None:
    """La piste de l'onglet qui passe `muted` (puis revient) rend `tabActive()` faux (puis vrai) SANS `ended`.
    Sans crochet `tabEtat` (`record.html` n'enregistre que `levels` et `tabLost`), un `mute` ne lève pas ;
    enregistré par `on({ tabEtat })`, il est appelé à chaque bascule, `tabActive()` déjà à jour ; `ended`
    reste à `tabLost` seul."""
    # P1: écouteur `mute` de la piste d'onglet retiré (crochet jamais appelé à la coupure)
    r = _audio("""
const etats = [], perdus = [];
src.on({ levels: function () {}, tabLost: function () { perdus.push(src.tabActive()); } });
await src.shareTab();
const p = onglet.getAudioTracks()[0];
let leve = null;
try { p.muted = true; emettre(p, 'mute'); p.muted = false; emettre(p, 'unmute'); } catch (e) { leve = e.message; }
out.sans_crochet = { leve: leve, actif: src.tabActive() };
src.on({ tabEtat: function () { etats.push(src.tabActive()); } });
p.muted = true; emettre(p, 'mute');
out.coupe = { etats: etats.slice(), actif: src.tabActive() };
p.muted = false; emettre(p, 'unmute');
out.rendue = { etats: etats.slice(), actif: src.tabActive() };
p.readyState = 'ended'; emettre(p, 'ended');
out.fin = { etats: etats.slice(), perdus: perdus.slice() };
""")
    assert r["sans_crochet"] == {"leve": None, "actif": True}, "sans crochet `tabEtat`, un `mute` ne doit pas lever"
    assert r["coupe"] == {"etats": [False], "actif": False}, "piste coupée : `tabEtat` appelé, tabActive() faux"
    assert r["rendue"] == {"etats": [False, True], "actif": True}, "piste rendue : `tabEtat` appelé, tabActive() vrai"
    assert r["fin"] == {"etats": [False, True], "perdus": [False]}, "`ended` reste à `tabLost` : %s" % r["fin"]


def test_tab_etat_ignore_apres_release_ou_pour_un_flux_remplace() -> None:
    """Un `mute` d'une session close (`release()`) ou d'un flux remplacé (repartage) n'appelle pas `tabEtat` ;
    celui de la piste COURANTE, si. Le bac rend le MÊME objet flux à chaque partage : après `release()` puis un
    nouveau partage, un événement n'appelle le crochet qu'UNE fois (l'écouteur de la session close se tait)."""
    # P1: garde de génération et d'identité du flux retirée de l'écouteur `mute`/`unmute` de l'onglet
    r = _audio("""
const appels = [];
src.on({ tabEtat: function () { appels.push(src.tabActive()); } });
await src.shareTab();
const p = onglet.getAudioTracks()[0];
src.release();
p.muted = true; emettre(p, 'mute');
out.apres_release = appels.length;
p.muted = false;
await src.shareTab();                                             // nouvelle session, MÊME objet flux (bac)
p.muted = true; emettre(p, 'mute');
out.nouvelle_session = appels.slice();
p.muted = false;
const onglet2 = flux('tab2', true);
navigator.mediaDevices.getDisplayMedia = function () { return Promise.resolve(onglet2); };
await src.shareTab();                                             // repartage : onglet2 remplace onglet
const avant = appels.length;
p.muted = true; emettre(p, 'mute');                               // l'ANCIENNE piste
out.flux_remplace = appels.length - avant;
const p2 = onglet2.getAudioTracks()[0];
p2.muted = true; emettre(p2, 'mute');                             // la piste COURANTE
out.courant = appels.slice(avant);
""")
    assert r["apres_release"] == 0, "un événement d'une session close ne doit pas appeler `tabEtat`"
    assert r["nouvelle_session"] == [False], "un seul appel attendu (session close ignorée) : %s" % r["nouvelle_session"]
    assert r["flux_remplace"] == 0, "un événement d'un flux remplacé ne doit pas appeler `tabEtat`"
    assert r["courant"] == [False], "la piste courante qui se coupe doit appeler `tabEtat` : %s" % r["courant"]
