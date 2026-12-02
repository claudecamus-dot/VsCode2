"""Story 2.3 (AC2.3.3) -- un MARQUEUR par plage de silence, mis à jour en place, jamais dans `lostSegments`.

Le VRAI `uploadSegment` de `record_libre.html` (donc le VRAI callback du producteur, branche `no_speech`) est
EXÉCUTÉ avec ses voisins réels (`keepLostSegment`, `appendTranscript`, `replaceLostMarker`,
`markLostSegmentAbandoned`, les fonctions d'alerte) et le VRAI `rec_retry.js` : le harnais est celui de
`test_navigateur_s33._upload` (réutilisé par import), jamais un handler recopié. `marquerSilence` est extrait
du template PAR SON NOM dès qu'il existe : un test qui recopie le producteur ne rougit sous aucun mutant.

Contrat (§3) : première plage `‖ [1 min sans parole détectée]`, chaque segment muet consécutif `N+1 min` ;
recherche par `lastIndexOf` du texte exact du marqueur courant (+ génération) ; la plage se clôt sur toute
issue non muette (parole, échec bloquant) mais PAS sur la relance d'un vieux segment ; marqueur introuvable :
on clôt la plage et on ne colle RIEN en fin de texte ; recalage de `flightSliceEnd` et `coveredLen` seulement
quand le marqueur les précède ; jamais `postRecoveredJob` (il enverrait un marqueur à l'extraction comme du
verbatim) ; blob jeté, aucune entrée dans `lostSegments`, aucun bouton de relance.
"""
from __future__ import annotations

import re

from app.services.ai_common import strip_segment_markers

try:
    from test_navigateur_file_segments import LIBRE
    from test_navigateur_s33 import _MUET, _upload
    from test_repartition_live import _fonction, _sans_commentaires
except ImportError:  # pragma: no cover
    from tests.test_navigateur_file_segments import LIBRE
    from tests.test_navigateur_s33 import _MUET, _upload
    from tests.test_repartition_live import _fonction, _sans_commentaires


def _src() -> str:
    return _sans_commentaires(LIBRE.read_text(encoding="utf-8"))


def _reelles() -> str:
    """Fonctions RÉELLES injectées APRÈS les stubs du harnais (la dernière déclaration l'emporte)."""
    src = _src()
    # CR-1/CR-2 : les helpers de `marquerSilence` et `markLostSegmentAbandoned`, extraits avec eux.
    noms = ["appendTranscript", "replaceLostMarker", "markLostSegmentAbandoned", "substituerMarqueur", "minutesDe"]
    if re.search(r"function\s+marquerSilence\s*\(", src):
        noms.append("marquerSilence")
    return "\n".join(_fonction(src, n) for n in noms)


_PRELUDE = r"""
__REELLES__
let flightSliceEnd = -1; let recuperesEnAttente = [];
const transcriptEl = { value: '', scrollTop: 0, scrollHeight: 0 }, transcriptHidden = { value: '' };
let persistances = 0; function persistDraft() { persistances++; } function refreshSegmentTail() {}
const postes = []; function postRecoveredJob(t) { postes.push(t); }   // espion : doit rester a 0 pour un marqueur de silence
const M = (n) => '‖ [' + n + ' min sans parole détectée]';
const MUET_REP = __MUET__;
const ECHEC = { ok: false, status: 422, data: { error: 'Échec de la transcription : worker tué' } };
let n = 0;                                                         // indice du prochain POST (file séquentielle)
const envoyer = async (rep) => { enqueueSegment({ type: 'audio/webm' }); await tick(); await repondre(n++, rep); };
const muet = () => envoyer(MUET_REP);
const parole = (t) => envoyer(OK(t));
// Relance d'un vieux segment : retryLostSegments retire l'entree en tete avant de rejouer, on reproduit ce geste.
const relancer = async (rep) => {
  const id = lostSegments[0].id; lostSegments.splice(0, lostSegments.length);
  uploadSegment({ type: 'audio/webm' }, 0, id, backupGeneration, function () {}, 0, {});
  await tick(); await repondre(n++, rep); return id;
};
"""


def _run(corps: str) -> dict:
    scenario = _PRELUDE.replace("__REELLES__", _reelles()).replace("__MUET__", _MUET) + """
(async () => {
  const out = {}; recordingActive = true;
%s
  console.log(JSON.stringify(out));
})();
""" % corps
    return _upload(scenario)


def M(n: int) -> str:
    return "‖ [%d min sans parole détectée]" % n


def test_marquerSilence_existe_et_est_extractible() -> None:
    # P1: `marquerSilence` renommée ou retirée (le producteur modèle sur markLostSegmentAbandoned n'existe plus)
    declaree = bool(re.search(r"function\s+marquerSilence\s*\(", _src()))
    assert declaree, "record_libre.html ne déclare pas `marquerSilence`"
    _fonction(_src(), "marquerSilence")


def test_un_marqueur_par_plage() -> None:
    """Trois segments muets consécutifs : UN seul marqueur, mis à jour en place (1 -> 2 -> 3 min)."""
    # P1: un marqueur par segment (appendTranscript à chaque no_speech) ; `no_speech` qui rentre dans lostSegments
    r = _run("""
  await muet(); out.apres_1 = transcriptSoFar;
  await muet(); await muet();
  out.texte = transcriptSoFar; out.postes = postes.length;
""")
    assert r["apres_1"] == M(1)
    assert r["texte"] == M(3), "une plage de 3 segments muets doit porter UN marqueur « 3 min »"
    assert r["postes"] == 0


def test_bandeau_ne_compte_pas_no_speech() -> None:
    """Blob jeté : un segment muet n'entre PAS dans `lostSegments` (donc pas de bandeau rouge, pas de ligne ni de
    bouton de relance, pas de confirmation de sortie)."""
    # P1: `no_speech` qui rentre dans lostSegments (keepLostSegment conservé pour le muet)
    r = _run("""
  await muet(); await muet(); await muet();
  out.perdus = lostSegments.length; out.banniere_cachee = lostBannerEl.hidden;
  out.lignes = lostListEl.ch.length; out.texte_bandeau = lostTextEl.textContent;
""")
    assert r["perdus"] == 0, "un segment muet ne doit plus entrer dans lostSegments (blob jeté)"
    assert r["banniere_cachee"] is True and r["lignes"] == 0 and r["texte_bandeau"] == ""


def test_vrai_echec_garde_marqueur_bloquant() -> None:
    """Profil réel : plage muette, un VRAI échec (422 sans code), puis une nouvelle plage. L'échec garde son marqueur
    bloquant « ⚠ [segment N non transcrit … relance possible] » ET son entrée bloquante ; il CLÔT la plage : le
    segment muet suivant ouvre un NOUVEAU marqueur (1 min)."""
    # P1: `no_speech` dans lostSegments ; l'échec bloquant ne clôt pas la plage ; échec classé muet
    r = _run("""
  await muet(); await muet();
  await envoyer(ECHEC);
  await muet();
  out.texte = transcriptSoFar;
  out.perdus = lostSegments.map(s => ({ id: s.id, blocking: s.blocking }));
""")
    texte = r["texte"]
    assert len(r["perdus"]) == 1 and r["perdus"][0]["blocking"] is True, r["perdus"]
    assert texte.count("‖ [") == 2 and M(2) in texte and M(1) in texte, texte
    assert texte.count("⚠ [segment ") == 1 and "relance possible" in texte
    assert texte.index(M(2)) < texte.index("⚠ [segment ") < texte.index(M(1)), "ordre : 2 min, échec, 1 min"


def test_ancien_marqueur_restaure_relu() -> None:
    """Brouillon restauré : un ancien marqueur « ⚠ [segment N non transcrit … » reste dans le texte, inchangé, et
    reste retiré par le nettoyeur ; une nouvelle plage repart sans le toucher."""
    # P1: la mise à jour en place cherche « ⚠ [segment » / réécrit un ancien marqueur
    ancien = "⚠ [segment 3 non transcrit (aucune parole détectée) — relance possible]"
    r = _run("""
  transcriptSoFar = 'Bonjour.\\n\\n' + %r + '\\n\\nMerci.';
  await muet(); await muet();
  out.texte = transcriptSoFar; out.perdus = lostSegments.length;
""" % ancien)
    assert r["texte"] == "Bonjour.\n\n" + ancien + "\n\nMerci.\n\n" + M(2)
    assert r["perdus"] == 0
    assert strip_segment_markers(r["texte"]) == "Bonjour.\n\nMerci."


def test_deux_plages_de_meme_texte_lastIndexOf_et_recalage_des_bornes() -> None:
    """a + M + b + M : deux plages au texte IDENTIQUE (9 min). Le 10e segment muet de la 2e plage ne change que le
    SECOND marqueur (`lastIndexOf`) ; `coveredLen` entre les deux plages ne bouge pas, `flightSliceEnd` après les
    deux avance du delta (+1 : « 9 » -> « 10 ») ; `coveredLen` placé APRÈS les deux avance du même delta ; aucun
    `postRecoveredJob` (la branche « déjà couvert » de replaceLostMarker enverrait le marqueur en extraction)."""
    # P1: `indexOf` au lieu de `lastIndexOf` ; recalage sans condition de position ; marquerSilence qui appelle postRecoveredJob
    prefixe = """
  transcriptSoFar = 'a';
  for (let i = 0; i < 9; i++) await muet();
  await parole('b');
  for (let i = 0; i < 9; i++) await muet();
  out.deux_plages = transcriptSoFar;
"""
    r = _run(prefixe + """
  coveredLen = transcriptSoFar.indexOf('b'); flightSliceEnd = transcriptSoFar.length;
  const c0 = coveredLen, v0 = flightSliceEnd;
  await muet();
  out.apres = { texte: transcriptSoFar, couvert: coveredLen - c0, vol: flightSliceEnd - v0, postes: postes.length };
""")
    assert r["deux_plages"] == "a\n\n" + M(9) + "\n\nb\n\n" + M(9)
    assert r["apres"]["texte"] == "a\n\n" + M(9) + "\n\nb\n\n" + M(10), "seul le SECOND marqueur doit passer à 10 min"
    assert r["apres"]["couvert"] == 0, "coveredLen est AVANT le marqueur modifié : il ne bouge pas"
    assert r["apres"]["vol"] == 1, "flightSliceEnd est APRÈS le marqueur modifié : il avance du delta"
    assert r["apres"]["postes"] == 0
    r = _run(prefixe + """
  coveredLen = transcriptSoFar.length; flightSliceEnd = -1;
  const c1 = coveredLen;
  await muet();
  out.apres = { texte: transcriptSoFar, couvert: coveredLen - c1, vol: flightSliceEnd, postes: postes.length };
""")
    assert r["apres"]["texte"] == "a\n\n" + M(9) + "\n\nb\n\n" + M(10)
    assert r["apres"]["couvert"] == 1, "coveredLen est APRÈS le marqueur modifié : il avance du delta"
    assert r["apres"]["vol"] == -1 and r["apres"]["postes"] == 0


def test_marqueur_introuvable_clot_la_plage_et_ne_colle_rien_en_fin() -> None:
    """Marqueur édité à la main (introuvable) : la plage est CLOSE et RIEN n'est ajouté en fin de transcription ;
    le segment muet suivant ouvre un NOUVEAU marqueur."""
    # P1: marqueur introuvable -> appendTranscript en fin de texte (copie du repli de markLostSegmentAbandoned)
    r = _run("""
  await muet(); await muet();
  transcriptSoFar = 'Texte édité à la main.';
  await muet();
  out.introuvable = { texte: transcriptSoFar, plage_close: plageSilence === null, postes: postes.length };
  await muet();
  out.nouveau = transcriptSoFar;
""")
    assert r["introuvable"]["texte"] == "Texte édité à la main.", "rien ne doit être collé en fin de transcription"
    assert r["introuvable"]["plage_close"] is True and r["introuvable"]["postes"] == 0
    assert re.fullmatch("Texte édité à la main\\.\n\n‖ \\[\\d+ min sans parole détectée\\]", r["nouveau"]), r["nouveau"]


def test_relance_vieux_segment_ne_cloture_pas_la_plage() -> None:
    """La RELANCE réussie d'un vieux segment ne clôt pas la plage et ne l'avance pas : le segment muet suivant
    continue le MÊME marqueur (3 min), il n'en ouvre pas un second."""
    # P1: la relance (lostId) remet la plage à zéro / l'avance ; resetNoSpeech sans la garde lostIdOrigine
    r = _run("""
  await envoyer(ECHEC);
  await muet(); await muet();
  out.avant = transcriptSoFar;
  await relancer(OK('vieux'));
  out.apres_relance = transcriptSoFar;
  await muet();
  out.fin = transcriptSoFar; out.postes = postes.length;
""")
    assert r["avant"].count("‖ [") == 1 and M(2) in r["avant"]
    assert "vieux" in r["apres_relance"] and r["apres_relance"].count("‖ [") == 1
    assert M(2) in r["apres_relance"], "la relance ne doit pas avancer la plage"
    assert r["fin"].count("‖ [") == 1 and M(3) in r["fin"] and M(2) not in r["fin"], r["fin"]


def test_relance_bloquant_no_speech_sans_marqueur_orphelin() -> None:
    """Un segment BLOQUANT relancé qui répond maintenant `no_speech` : son marqueur « relance possible » ne reste pas
    orphelin dans la transcription (il n'a plus de bouton), et il ne rentre pas dans lostSegments."""
    # P1: la relance d'un bloquant qui répond no_speech garde son marqueur « relance possible » / rentre dans lostSegments
    r = _run("""
  await envoyer(ECHEC);
  out.avant = transcriptSoFar;
  const id = await relancer(MUET_REP);
  out.apres = { texte: transcriptSoFar, perdus: lostSegments.map(s => s.id), id: id };
""")
    assert "relance possible" in r["avant"], "précondition : le marqueur bloquant est posé"
    assert "relance possible" not in r["apres"]["texte"], "marqueur « relance possible » orphelin dans la transcription"
    assert r["apres"]["id"] not in r["apres"]["perdus"], "le segment muet relancé ne doit pas rester dans lostSegments"


def _arret() -> str:
    """`arreter()` exécute le corps du VRAI gestionnaire d'« Arrêter », extrait du template. Seules ses doublures
    inertes (minuteurs, enregistreurs, flux, boutons, `release`), absentes du harnais s33, sont fournies ici ;
    `resetNiveau` (CR-7), qu'il appelle, est extraite du template avec lui."""
    try:
        from test_repartition_live import _corps_du_gestionnaire
    except ImportError:  # pragma: no cover
        from tests.test_repartition_live import _corps_du_gestionnaire
    return _fonction(_src(), "resetNiveau") + r"""
  var rotationTimer = 0, backupRotationTimer = 0, jobSubmitTimer = 0, jobRetryTimer = 0, timerId = 0;
  var segmentRecorder = null, backupRecorder = null, stream = { getTracks: function () { return []; } };
  var stopBtn = { hidden: false }, startBtn = { hidden: true }, resetBtn = { hidden: true };
  i2dAudioSource.release = function () {};
  const arreter = function () { %s };
""" % _corps_du_gestionnaire(_src(), "stopBtn.addEventListener('click'")


def test_arret_reel_puis_verdict_tardif_prolonge_la_meme_plage() -> None:
    """Décision orchestrateur (2026-12-02) : l'ARRÊT ne clôt pas la plage. Segments muets, puis le VRAI
    gestionnaire d'arrêt, puis le verdict `no_speech` TARDIF de la dernière tranche (même génération) : il
    prolonge le MÊME marqueur (k -> k+1) au lieu d'en ouvrir un second « 1 min »."""
    # P1: `plageSilence = null;` dans le gestionnaire d'arrêt
    r = _run(_arret() + """
  await muet(); await muet();
  enqueueSegment({ type: 'audio/webm' }); await tick();     // dernière tranche, encore en vol
  arreter();
  out.actif = recordingActive; out.avant = transcriptSoFar;
  await repondre(n++, MUET_REP);                            // verdict tardif, même génération
  out.texte = transcriptSoFar; out.postes = postes.length;
""")
    assert r["actif"] is False and r["avant"] == M(2), "précondition : le vrai arrêt a tourné après 2 segments muets"
    assert r["texte"].count("‖ [") == 1 and r["texte"] == M(3), r["texte"]
    assert M(1) not in r["texte"] and r["postes"] == 0


def test_segment_neuf_mis_en_attente_clot_la_plage() -> None:
    """Décision orchestrateur (2026-12-02) : un marqueur ⚠ posé APRÈS la plage la clôt, même non bloquant. Après
    l'arrêt, copie serveur acquittée, un segment « occupé » jusqu'au bout passe « en attente » (non bloquant) : le
    segment muet suivant ouvre un NOUVEAU marqueur « 1 min » au lieu de prolonger le premier par-dessus le ⚠."""
    # P1: `plageSilence = null;` retiré de keepLostSegment (clôture réservée aux bloquants : même rouge)
    r = _run(_arret() + """
  await muet();
  arreter();
  backupConfirmes = 1; backupSegments = [{ path: 'b1' }];  // copie serveur acquittée (hors enregistrement)
  enqueueSegment({ type: 'audio/webm' }); await tick();
  clock += TRANSCRIBE_TIMEOUT_MS + 1;                       // patience « occupé » épuisée
  await repondre(n++, BUSY);
  out.attente = lostSegments.map(s => ({ attente: s.attente, blocking: s.blocking }));
  await muet();
  out.texte = transcriptSoFar;
""")
    assert r["attente"] == [{"attente": True, "blocking": False}], r["attente"]
    texte = r["texte"]
    assert texte.count(M(1)) == 2 and texte.count("‖ [") == 2, texte
    assert texte.index(M(1)) < texte.index("⚠ [segment ") < texte.rindex(M(1)), "ordre : 1 min, en attente, 1 min"
