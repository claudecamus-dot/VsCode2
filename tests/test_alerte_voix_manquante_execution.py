"""Story 2.3 (AC2.3.1, AC2.3.4) -- l'alerte « voix manquante » née du NIVEAU mesuré dans le navigateur, et la
case « Entretien à distance » mémorisée. Tout est prouvé par EXÉCUTION du JS réel de `record_libre.html`
(jamais de recherche de texte dans le template).

Deux harnais, tous deux existants : le bac de `test_alerte_no_speech_s21` (fonctions `majTitre`,
`rendreAlerte`… extraites par leur NOM — réutilisé par import) et le script inline ENTIER de
`_harnais_ordre_js.jouer_ecran`. Le harnais s21 est PERMISSIF (un nom inconnu est une doublure TRUTHY, pas
une ReferenceError) : chaque état neuf y a donc des stubs explicites faux/null (commit 1), UN test négatif
(`test_S_faux_alerte_masquee`) et un test de gel des identifiants.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

try:
    from _harnais_ordre_js import jouer_ecran
    from test_alerte_no_speech_s21 import PARTAGE, PREFIXE, TITRE, _scenario
    from test_remise_a_zero_voix_manquante_execution import _ecran as _ecran_niveau
    from test_repartition_live import _bloc, _sans_commentaires
except ImportError:  # pragma: no cover
    from tests._harnais_ordre_js import jouer_ecran
    from tests.test_alerte_no_speech_s21 import PARTAGE, PREFIXE, TITRE, _scenario
    from tests.test_remise_a_zero_voix_manquante_execution import _ecran as _ecran_niveau
    from tests.test_repartition_live import _bloc, _sans_commentaires

RACINE = Path(__file__).resolve().parent.parent
LIBRE = RACINE / "app" / "templates" / "interviews" / "record_libre.html"
REC_NIVEAU = RACINE / "app" / "static" / "rec_niveau.js"
GELES = ("niveauPlat", "niveauMinutes", "plageSilence", "veilleurNiveau", "marquerSilence", "memoriserDistance",
         "melangeEnregistre", "remoteBypass")   # re-revue F3 (M1) : les deux derniers


# --------------------------------------------------------------------------- #
# Alerte de niveau : états, priorités, textes (harnais s21, `rendreAlerte` / `majTitre` RÉELLES)
# --------------------------------------------------------------------------- #
def test_alerte_niveau_sans_verdict_serveur() -> None:
    """`niveauPlat` vrai : l'alerte `muet` s'affiche SANS aucun verdict serveur (`noSpeechActive` reste faux),
    préfixe d'onglet compris, UNE seule écriture dans la région role=alert, durée en minutes mesurées."""
    # P1: alerte seulement sur verdict serveur (`niveauPlat` ignoré par rendreAlerte / majTitre)
    r = _scenario("""
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.alerte = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent,
               serie: jouer('noSpeechStreak'), actif: jouer('noSpeechActive'), ecritures };
jouer('niveauMinutes = 3; rendreAlerte();');                      // la duree avance, le noeud role=alert n'est pas reecrit
out.suite = { duree: el('d').textContent, ecritures };
jouer('niveauPlat = false; niveauMinutes = 0; rendreAlerte();');
out.fin = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent };
""")
    a = r["alerte"]
    assert a["cache"] is False, "niveauPlat vrai n'affiche pas l'alerte (bandeau resté caché)"
    assert a["titre"] == PREFIXE + TITRE                       # préfixe d'onglet « ⚠ Micro muet — »
    assert "Aucune parole détectée" in a["texte"] and "Vérifie le micro" in a["texte"]
    assert a["serie"] == 0 and a["actif"] is False, "aucun verdict serveur ne doit être nécessaire"
    assert a["duree"] == "Silence depuis ~2 min.", a["duree"]
    assert a["ecritures"] == 1
    assert r["suite"] == {"duree": "Silence depuis ~3 min.", "ecritures": 1}   # même clé : pas de 2e annonce
    assert r["fin"] == {"cache": True, "titre": TITRE, "texte": ""}


def test_S_faux_alerte_masquee() -> None:
    """Négatif (vert sur HEAD) : `niveauPlat` faux / `niveauMinutes` 0 EXPLICITES -> bandeau caché, titre
    intact. Sans lui, un stub oublié (doublure truthy du harnais permissif) passerait inaperçu."""
    # P1: initialisation de `niveauPlat` retirée ou inversée (alerte affichée sans aucun niveau plat)
    r = _scenario("""
jouer('niveauPlat = false; niveauMinutes = 0; rendreAlerte();');
out = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent,
        plat: jouer('niveauPlat'), minutes: jouer('niveauMinutes') };
""")
    assert r == {"cache": True, "titre": TITRE, "texte": "", "plat": False, "minutes": 0}
    r = _scenario("""
jouer('niveauPlat = false; niveauMinutes = 0;'); muet(2);
out = { cache: el('b').hidden, titre: titre() };
""")
    assert r == {"cache": False, "titre": PREFIXE + TITRE}      # le verdict serveur seul alerte toujours


def test_priorite_partage_puis_niveau_puis_serveur_une_seule_annonce() -> None:
    # P1: clé `niveau` distincte de `muet` (double annonce) ; partage perdu qui ne prime plus ; niveau ignoré une fois muet actif
    r = _scenario("""
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');   // le niveau d'abord, sans verdict serveur
out.niveau = { cache: el('b').hidden, titre: titre(), ecritures };
muet(2);                                                         // le verdict serveur arrive ENSUITE : meme cle, meme texte
out.serveur = { titre: titre(), duree: el('d').textContent, ecritures };
partage_perdu();                                                 // le partage perdu PRIME sur les deux
out.partage = { titre: titre(), texte: el('t').textContent, ecritures };
""")
    assert r["niveau"] == {"cache": False, "titre": PREFIXE + TITRE, "ecritures": 1}
    assert r["serveur"]["titre"] == PREFIXE + TITRE
    assert r["serveur"]["ecritures"] == 1, "même clé `muet` pour le niveau ET le verdict serveur : pas de double annonce"
    assert r["serveur"]["duree"] == "Silence depuis ~2 min (2 segments).", "les deux : le texte existant"
    assert r["partage"]["titre"] == PARTAGE + TITRE and "partage du son" in r["partage"]["texte"]
    assert r["partage"]["ecritures"] == 2


def test_source_avertie_garde_la_priorite_sur_le_niveau() -> None:
    """`sourceAvert` (« micro coupé ») reste la cause précise ; le niveau reprend la main quand elle disparaît."""
    # P1: garde `&& !sourceAvert` retirée de la clé `muet` (le niveau écrase la cause précise)
    r = _scenario("""
jouer("sourceAvert = 'SOURCE COUPEE'; alerteKind = null; niveauPlat = true; niveauMinutes = 3; rendreAlerte();");
out.source = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent };
jouer("sourceAvert = ''; alerteKind = null; rendreAlerte();");
out.niveau = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent };
""")
    assert r["source"] == {"cache": False, "titre": TITRE, "texte": "SOURCE COUPEE"}
    assert r["niveau"]["cache"] is False and r["niveau"]["titre"] == PREFIXE + TITRE
    assert "Aucune parole détectée" in r["niveau"]["texte"], "le niveau plat doit reprendre la main sans la source"


def test_textes_de_duree_niveau_serveur_ou_les_deux() -> None:
    # P1: texte de durée du niveau remplace celui du verdict serveur quand les deux sont vrais (ou l'inverse)
    r = _scenario("""
jouer('niveauPlat = true; niveauMinutes = 7; rendreAlerte();');
out.niveau_seul = el('d').textContent;
jouer('niveauPlat = false; niveauMinutes = 0; rendreAlerte();');
muet(2);
out.serveur_seul = el('d').textContent;
jouer('niveauPlat = true; niveauMinutes = 7; rendreAlerte();');
out.les_deux = el('d').textContent;
""")
    assert r["niveau_seul"] == "Silence depuis ~7 min."
    assert r["serveur_seul"] == "Silence depuis ~2 min (2 segments)."       # texte EXISTANT inchangé
    assert r["les_deux"] == "Silence depuis ~2 min (2 segments)."


def test_identifiants_geles_stubs_poses_a_l_execution_du_harnais_s21() -> None:
    """Gel (vert sur HEAD) : à l'EXÉCUTION du harnais s21 (permissif : un nom inconnu y serait une doublure
    truthy), chaque identifiant gelé du contrat est une propriété propre de `bac` et les états valent leur valeur
    neutre. Lu par `_scenario`, pas dans le source du harnais voisin (revue du 2026-12-02, CR-16)."""
    # P1: stub d'un état neuf retiré du harnais s21 (le nom redevient une doublure truthy)
    r = _scenario("""
out.poses = %s.filter(function (n) { return Object.prototype.hasOwnProperty.call(bac, n); });
out.neutres = [jouer('niveauPlat') === false, jouer('niveauMinutes') === 0, jouer('plageSilence') === null,
               jouer('melangeEnregistre') === false, jouer('remoteBypass') === false];
""" % json.dumps(list(GELES)))
    assert r["poses"] == list(GELES), "identifiants gelés sans stub dans le harnais s21 : %s" % r["poses"]
    assert r["neutres"] == [True, True, True, True, True], r["neutres"]


def _crochet_niveau() -> str:
    """Le VRAI callback `niveau: function (dbfs, tMs) {…}` de `i2dAudioSource.on({…})`, extrait du template."""
    src = _sans_commentaires(LIBRE.read_text(encoding="utf-8"))
    m = re.search(r"\bniveau\s*:\s*function\s*\(([^)]*)\)", src)
    assert m, "le crochet `niveau` n'est pas câblé dans i2dAudioSource.on({…}) de record_libre.html"
    return "(function (%s) %s)" % (m.group(1), _bloc(src, m.start()))


def test_niveau_reel_appele_par_le_vrai_code_inline() -> None:
    """Le VRAI `rec_niveau.js` (require) alimenté par le VRAI callback `niveau` extrait de l'écran : 360 ticks
    de plancher à -61 dBFS -> alerte visible, préfixe d'onglet, une seule écriture ; les ticks hors
    enregistrement sont ignorés ; de la parole forte lève l'alerte."""
    # P1: callback non câblé / ticks pris en compte hors enregistrement / rendreAlerte jamais appelée sur la bascule
    corps = """
global.window = global.window || {};
const NIVEAU = require(__MODULE__);
Object.assign(bac, { veilleurNiveau: NIVEAU.creer() });
const cb = jouer(__CROCHET__);
const pas = (db, k) => cb(db, 1000 + 250 * k);
jouer('recordingActive = false');
for (let k = 0; k < 400; k++) pas(-61, k);                        // hors enregistrement : ignores
out.hors_enregistrement = { cache: el('b').hidden, titre: titre() };
jouer('recordingActive = true');
for (let k = 0; k < 359; k++) pas(-61, 400 + k);
out.avant = { cache: el('b').hidden, titre: titre(), ecritures };
pas(-61, 759);                                                    // le 360e tick valide : la fenetre est pleine
out.plat = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent,
             ecritures, serie: jouer('noSpeechStreak'), plat: jouer('niveauPlat'), minutes: jouer('niveauMinutes') };
for (let k = 760; k < 885; k++) pas(-61, k);                      // jusqu'a la 2e minute de plat
out.minute2 = { duree: el('d').textContent, ecritures };
for (let k = 885; k < 895; k++) pas(-30, k);                      // 10 ticks de parole forte : fin du plat (>= -47 dBFS)
out.fin = { cache: el('b').hidden, titre: titre(), plat: jouer('niveauPlat') };
""".replace("__MODULE__", json.dumps(str(REC_NIVEAU))).replace("__CROCHET__", json.dumps(_crochet_niveau()))
    r = _scenario(corps)
    assert r["hors_enregistrement"] == {"cache": True, "titre": TITRE}, "un tick hors enregistrement est ignoré"
    assert r["avant"] == {"cache": True, "titre": TITRE, "ecritures": 0}, "pas d'alerte avant 360 ticks valides"
    p = r["plat"]
    assert p["cache"] is False and p["titre"] == PREFIXE + TITRE and p["ecritures"] == 1, p
    assert "Vérifie le micro" in p["texte"] and p["duree"] == "Silence depuis ~1 min."
    assert p["serie"] == 0 and p["plat"] is True and p["minutes"] == 1
    assert r["minute2"] == {"duree": "Silence depuis ~2 min.", "ecritures": 1}
    assert r["fin"] == {"cache": True, "titre": TITRE, "plat": False}


# --------------------------------------------------------------------------- #
# A (décision de l'utilisateur du 2026-12-02, contrat § 9) : onglet partagé, l'alerte de NIVEAU se tait.
# La mesure porte sur le micro SEUL : quand l'onglet est partagé, un micro plat ne prouve plus l'absence de voix
# (l'intervieweur écoute, la voix distante passe par l'onglet). Le verdict serveur ne change pas.
# --------------------------------------------------------------------------- #
def test_niveau_plat_puis_partage_reussi_alerte_tue() -> None:
    """Niveau plat AVANT le partage (à distance, onglet absent) -> alerte « muet » réparable, préfixe, durée. Le
    partage réussit (VRAI corps du succès de `demanderPartage`) -> au rendu qu'il déclenche : alerte masquée,
    préfixe retiré, aucune durée de niveau ; l'état mesuré, lui, reste plat."""
    # P1: porte `!i2dAudioSource.tabActive()` retirée de la clé de rendreAlerte, ou du préfixe de majTitre
    r = _scenario("""
let tabActif = false;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.avant = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent };
tabActif = true; repartage_ok();
out.apres = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent,
              plat: jouer('niveauPlat') };
""", remote=True)
    assert r["avant"]["cache"] is False, r["avant"]
    assert r["avant"]["titre"] == PREFIXE + TITRE
    assert "à distance" in r["avant"]["texte"] and r["avant"]["duree"] == "Silence depuis ~2 min.", r["avant"]
    assert r["apres"] == {"cache": True, "titre": TITRE, "texte": "", "duree": "", "plat": True}, \
        "onglet partagé : l'alerte de niveau doit se taire au rendu du partage réussi : %s" % r["apres"]


def test_partage_perdu_pendant_le_plat_la_cle_partage_prime() -> None:
    """Plat pendant que l'onglet est partagé -> rien. Partage perdu (onglet parti, `tabActive()` faux) -> la clé
    `partage` prime comme avant, et sa durée affiche les minutes du niveau (sans onglet, le niveau reparle). État
    transitoire « onglet repris, partage encore signalé perdu » -> aucune durée de niveau sous l'alerte de partage."""
    # P1: porte `!i2dAudioSource.tabActive()` retirée du texte de durée du niveau seul
    r = _scenario("""
let tabActif = true;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
jouer('niveauPlat = true; niveauMinutes = 4; rendreAlerte();');
out.partage_actif = { cache: el('b').hidden, titre: titre() };
tabActif = false; partage_perdu();
out.perdu = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent };
tabActif = true; jouer('rendreAlerte();');
out.onglet_repris = { titre: titre(), duree: el('d').textContent };
""", remote=True)
    assert r["partage_actif"] == {"cache": True, "titre": TITRE}, r["partage_actif"]
    assert r["perdu"]["cache"] is False and r["perdu"]["titre"] == PARTAGE + TITRE, r["perdu"]
    assert "partage du son" in r["perdu"]["texte"] and r["perdu"]["duree"] == "Silence depuis ~4 min.", r["perdu"]
    assert r["onglet_repris"] == {"titre": PARTAGE + TITRE, "duree": ""}, \
        "onglet partagé : aucune durée de niveau, même sous une autre clé : %s" % r["onglet_repris"]


def test_sans_onglet_alerte_de_niveau_inchangee() -> None:
    """Sans onglet partagé (présentiel ; à distance avec la dérogation « micro seul », donc sans onglet) : l'alerte
    de niveau est EXACTEMENT celle d'avant (visible, préfixe, une écriture, durée mesurée, texte du mode)."""
    # P1: porte inversée (`tabActive()` au lieu de `!tabActive()`) : l'alerte de niveau se tairait sans onglet
    lecture = """
jouer('niveauPlat = true; niveauMinutes = 5; rendreAlerte();');
out = { cache: el('b').hidden, titre: titre(), texte: el('t').textContent, duree: el('d').textContent, ecritures };
"""
    for remote, attendu in ((False, "Vérifie le micro"), (True, "à distance")):
        r = _scenario(lecture, remote=remote, tab_actif=False)
        assert r["cache"] is False and r["titre"] == PREFIXE + TITRE and r["ecritures"] == 1, (remote, r)
        assert r["duree"] == "Silence depuis ~5 min." and attendu in r["texte"], (remote, r)


def test_verdict_serveur_onglet_partage_alerte_muet_inchangee() -> None:
    """Le verdict serveur (`no_speech` x 2) ne change pas : onglet partagé, il alerte comme avant (clé `muet`,
    préfixe, texte de durée existant), que le niveau soit plat ou non."""
    # P1: porte de l'onglet posée aussi sur `noSpeechActive` (verdict serveur tu quand l'onglet est partagé)
    r = _scenario("""
muet(2);
out.serveur = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
jouer('niveauPlat = true; niveauMinutes = 6; rendreAlerte();');
out.les_deux = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
""", remote=True, tab_actif=True)
    assert r["serveur"] == {"cache": False, "titre": PREFIXE + TITRE, "duree": "Silence depuis ~2 min (2 segments)."}
    assert r["les_deux"] == r["serveur"]


def test_source_avertie_pendant_le_plat_aucune_duree_de_niveau() -> None:
    """Le terme du contrat § 9 vaut aussi au site de la durée (`!sourceAvert`) : sous « micro coupé », plus de
    « Silence depuis ~N min. » du niveau (avant A, elle s'affichait sous le texte de la source) ; elle revient avec
    la clé `muet` quand la cause précise disparaît."""
    # P1: `!sourceAvert` retiré du terme de la durée du niveau (la durée du niveau s'affiche sous « micro coupé »)
    r = _scenario("""
jouer("sourceAvert = 'SOURCE COUPEE'; alerteKind = null; niveauPlat = true; niveauMinutes = 3; rendreAlerte();");
out.source = { texte: el('t').textContent, duree: el('d').textContent };
jouer("sourceAvert = ''; alerteKind = null; rendreAlerte();");
out.niveau = el('d').textContent;
""")
    assert r["source"] == {"texte": "SOURCE COUPEE", "duree": ""}, \
        "sous « micro coupé », aucune durée de niveau : %s" % r["source"]
    assert r["niveau"] == "Silence depuis ~3 min.", "la durée du niveau revient avec la clé muet : %r" % r["niveau"]


# --------------------------------------------------------------------------- #
# AC2.3.4 :« Entretien à distance » mémorisée (script inline ENTIER, VRAI rec_draft.js, stockage simulé)
# --------------------------------------------------------------------------- #
_AVANT = r"""
const appels = []; let tabActif = false, resoudreShare = null;
bac.i2dAudioSource = { on: function () {}, supported: function () { return true; },
  tabActive: function () { return tabActif; }, release: function () {},
  acquire: function (a) { appels.push(['acquire', a]); return new Promise(function () {}); },
  preflightMic: function () { appels.push(['preflightMic']); return new Promise(function () {}); },
  shareTab: function () { appels.push(['shareTab']); return new Promise(function (ok) { resoudreShare = ok; }); } };
el('rec-remote-mode').checked = false;
bac.localStorage = g.window.localStorage;       // `localStorage` nu ET `window.localStorage` : le MEME magasin
__STOCKAGE__
"""
_APRES = r"""
async function tick() { for (let i = 0; i < 30; i++) await Promise.resolve(); }
(async () => {
  const out = { erreur: erreur };
  __SCENARIO__
  console.log(JSON.stringify(out));
})();
"""
_LECTURE = """
out.coche = el('rec-remote-mode').checked; out.panneau_cache = el('rec-remote-panel').hidden; out.appels = appels.slice();
"""


def _ecran(stockage: str, scenario: str) -> dict:
    return jouer_ecran(LIBRE, avant=_AVANT.replace("__STOCKAGE__", stockage),
                       apres=_APRES.replace("__SCENARIO__", scenario))


def test_case_distance_memorisee() -> None:
    """Clé `i2d:rec-a-distance` ('1' / '0') : relue AVANT `refreshSource()` (le panneau suit la case) et SANS
    rejouer `change` (qui demanderait le micro au chargement) ; écrite au `change` ET à l'assignation
    programmatique du partage réussi (qui ne déclenche pas `change`)."""
    # P1: relecture supprimée / jouée après refreshSource() / clé renommée d'un seul côté / écriture au change seulement
    coche = _ecran("store['i2d:rec-a-distance'] = '1';", _LECTURE)
    assert coche["erreur"] is None, coche["erreur"]
    assert coche["coche"] is True, "la case « à distance » n'est pas restaurée depuis i2d:rec-a-distance"
    assert coche["panneau_cache"] is False, "relue APRÈS refreshSource() : le panneau resterait replié"
    assert coche["appels"] == [], "la restauration ne doit pas rejouer `change` (micro demandé au chargement)"
    decoche = _ecran("store['i2d:rec-a-distance'] = '0';", _LECTURE)
    assert decoche["coche"] is False and decoche["panneau_cache"] is True and decoche["appels"] == []
    neuf = _ecran("", _LECTURE)
    assert neuf["coche"] is False and neuf["panneau_cache"] is True       # défaut : case décochée
    ecriture = _ecran("", r"""
const cb = el('rec-remote-mode');
cb.checked = true; cb._on.change(); out.apres_coche = store['i2d:rec-a-distance'];
cb.checked = false; cb._on.change(); out.apres_decoche = store['i2d:rec-a-distance'];
cb.checked = false; delete store['i2d:rec-a-distance'];
el('rec-share-tab')._on.click();                   // partage reussi : `remoteModeEl.checked = true` SANS evenement change
resoudreShare({}); await tick();
out.apres_partage = store['i2d:rec-a-distance']; out.coche_apres_partage = cb.checked;
""")
    assert ecriture["erreur"] is None, ecriture["erreur"]
    assert ecriture["apres_coche"] == "1" and ecriture["apres_decoche"] == "0"
    assert ecriture["coche_apres_partage"] is True and ecriture["apres_partage"] == "1", \
        "l'assignation programmatique du partage réussi n'est pas mémorisée"


def test_stockage_qui_leve_case_decochee() -> None:
    """Navigation privée / stockage indisponible : AUCUNE erreur, case décochée — mais l'écran a bien ESSAYÉ
    de lire la CLÉ `i2d:rec-a-distance` (au chargement) et de l'écrire (au changement) : la tolérance est un
    try/catch, pas une absence d'accès (le brouillon lit déjà d'autres clés : on ne compte que la bonne)."""
    # P1: retrait du try/catch autour de la lecture ou de l'écriture du stockage
    r = _ecran("""
const acces = { lues: [], ecrites: [] };
g.window.localStorage.getItem = function (k) { acces.lues.push(k); throw new Error('SecurityError'); };
g.window.localStorage.setItem = function (k) { acces.ecrites.push(k); throw new Error('QuotaExceededError'); };
""", """
out.coche = el('rec-remote-mode').checked; out.panneau_cache = el('rec-remote-panel').hidden;
out.lues = acces.lues.slice();
const cb = el('rec-remote-mode'); cb.checked = true;
try { cb._on.change(); out.change_leve = false; } catch (e) { out.change_leve = e.message; }
out.ecrites = acces.ecrites.slice();
""")
    assert r["erreur"] is None, "le stockage qui lève a fait échouer le chargement : %s" % r["erreur"]
    assert "i2d:rec-a-distance" in r["lues"], "l'écran ne consulte pas la clé i2d:rec-a-distance au chargement"
    assert r["coche"] is False and r["panneau_cache"] is True
    assert r["change_leve"] is False, "le `change` ne doit pas lever quand le stockage lève"
    assert "i2d:rec-a-distance" in r["ecrites"], "l'écran n'écrit pas la préférence au changement"


def test_cocher_garde_condition_de_demarrage() -> None:
    """Case restaurée cochée : le démarrage reste conditionné à la piste d'onglet (ou à la dérogation explicite)."""
    # P1: la restauration ou la mémorisation court-circuite sourceReady() (démarrage possible sans onglet capté)
    r = _ecran("store['i2d:rec-a-distance'] = '1';", r"""
const acquis = () => appels.filter(a => a[0] === 'acquire').map(a => a[1]);
const demarrer = async () => { el('rec-start')._on.click(); await tick(); };
out.coche = el('rec-remote-mode').checked;
await demarrer();                                            // aucun onglet capte : refuse
out.sans_onglet = { acquis: acquis(), statut: el('rec-status').textContent };
tabActif = true; await demarrer();                           // onglet capte : demarre en mode distant
out.avec_onglet = acquis();
tabActif = false; el('rec-remote-bypass')._on.click(); await demarrer();   // derogation explicite : micro seul
out.derogation = acquis();
""")
    assert r["erreur"] is None, r["erreur"]
    assert r["coche"] is True, "la case n'est pas restaurée cochée : le scénario ne teste rien"
    assert r["sans_onglet"]["acquis"] == [], "démarrage possible SANS piste d'onglet (condition de démarrage perdue)"
    assert "pas encore capté" in r["sans_onglet"]["statut"]
    assert r["avec_onglet"] == [True]
    assert r["derogation"] == [True, False]


# --------------------------------------------------------------------------- #
# Re-revue du 2026-12-02 : RR-3 (redessin sur `mute`/`unmute` de la piste d'onglet), RR-4 (`minutesDe` dans la
# bannière), RR-5 (`niveauAlerte()`, un seul terme aux trois sites)
# --------------------------------------------------------------------------- #
def _crochets() -> str:
    """L'objet RÉEL passé à `i2dAudioSource.on({…})`, extrait du template et évaluable dans le bac s21 : un crochet
    absent y vaut `undefined` (assertion lisible), jamais une doublure truthy."""
    src = _sans_commentaires(LIBRE.read_text(encoding="utf-8"))
    return "(%s)" % _bloc(src, src.index("i2dAudioSource.on("))


def test_piste_onglet_coupee_puis_rendue_alerte_redessinee_aussitot() -> None:
    """RR-3 : en enregistrement, niveau plat, onglet partagé (alerte tue). La piste de l'onglet passe `muted`
    (`tabActive()` faux, sans `ended`) : le VRAI crochet `tabEtat` redessine AUSSITÔT l'alerte `muet` et le
    préfixe, sans tick de niveau ni minute qui avance. Elle revient : alerte masquée, préfixe retiré, niveau
    toujours plat. Coupée de nouveau puis partage arrêté (`ended`) : clé `partage` et son préfixe."""
    # P1: `tabEtat` sans `rendreAlerte()` (titre, clé et durée périmés jusqu'à la minute suivante) ; crochet non câblé
    corps = """
let tabActif = true;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
const h = jouer(__CROCHETS__);
const etat = () => { if (typeof h.tabEtat === 'function') h.tabEtat(); };
out.crochet = typeof h.tabEtat;
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.partage = { cache: el('b').hidden, titre: titre() };
tabActif = false; etat();                                          // la piste de l'onglet se coupe
out.coupe = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent, minutes: jouer('niveauMinutes') };
tabActif = true; etat();                                           // elle revient
out.rendue = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent, plat: jouer('niveauPlat') };
tabActif = false; etat();                                          // coupée de nouveau...
h.tabLost();                                                       // ...puis le partage s'arrête (`ended`)
out.fin = { titre: titre(), cle: jouer('alerteKind'), texte: el('t').textContent };
""".replace("__CROCHETS__", json.dumps(_crochets()))
    r = _scenario(corps, remote=True)
    assert r["crochet"] == "function", "crochet `tabEtat` absent de i2dAudioSource.on({…}) de record_libre.html"
    assert r["partage"] == {"cache": True, "titre": TITRE}, r["partage"]
    assert r["coupe"] == {"cache": False, "titre": PREFIXE + TITRE, "duree": "Silence depuis ~2 min.", "minutes": 2}, \
        "piste coupée : alerte, préfixe et durée AUSSITÔT, sans minute qui avance : %s" % r["coupe"]
    assert r["rendue"] == {"cache": True, "titre": TITRE, "duree": "", "plat": True}, r["rendue"]
    assert r["fin"]["titre"] == PARTAGE + TITRE and r["fin"]["cle"] == "partage", r["fin"]
    assert "partage du son" in r["fin"]["texte"], r["fin"]


def test_tab_etat_hors_enregistrement_rafraichit_le_panneau_sans_rendre_l_alerte() -> None:
    """RR-3 : `tabEtat` a la forme de `tabLost` sans `partagePerdu`. Hors enregistrement : le panneau de source
    est rafraîchi (`refreshSource`), l'alerte n'est pas rendue. En enregistrement : les deux."""
    # P1: `tabEtat` sans `refreshSource()` ; `rendreAlerte()` appelée aussi hors enregistrement
    corps = """
const h = jouer(__CROCHETS__);
const etat = () => { if (typeof h.tabEtat === 'function') h.tabEtat(); };
out.crochet = typeof h.tabEtat;
let rafraichis = 0, rendus = 0;
bac.refreshSource = function () { rafraichis++; };
const vraie = bac.rendreAlerte;
bac.rendreAlerte = function () { rendus++; return vraie(); };
jouer('recordingActive = false'); etat();
out.hors = { rafraichis: rafraichis, rendus: rendus, partage: jouer('partagePerdu') };
jouer('recordingActive = true'); etat();
out.en_cours = { rafraichis: rafraichis, rendus: rendus, partage: jouer('partagePerdu') };
""".replace("__CROCHETS__", json.dumps(_crochets()))
    r = _scenario(corps)
    assert r["crochet"] == "function", "crochet `tabEtat` absent de i2dAudioSource.on({…}) de record_libre.html"
    assert r["hors"] == {"rafraichis": 1, "rendus": 0, "partage": False}, \
        "hors enregistrement : panneau rafraîchi, alerte NON rendue : %s" % r["hors"]
    assert r["en_cours"] == {"rafraichis": 2, "rendus": 1, "partage": False}, \
        "en enregistrement : panneau ET alerte, sans partage perdu : %s" % r["en_cours"]


def test_avant_enregistrement_demarrer_suit_la_piste_onglet_coupee() -> None:
    """RR-3, conséquence épinglée : AVANT l'enregistrement, le VRAI `tabEtat` (script inline ENTIER, VRAIS
    `refreshSource` et `sourceReady`) fait suivre « Démarrer » à la piste d'onglet : coupée -> désactivé avec son
    titre existant, panneau « ✗ non capté » ; rendue -> réactivé, « ✓ capté »."""
    # P1: `tabEtat` sans `refreshSource()` (« Démarrer » reste actif sur une piste coupée)
    r = _ecran("store['i2d:rec-a-distance'] = '1'; const crochets = [];\n"
               "bac.i2dAudioSource.on = function (o) { crochets.push(o); };", r"""
const h = crochets.length ? crochets[crochets.length - 1] : {};
const etat = () => { if (typeof h.tabEtat === 'function') h.tabEtat(); };
const lire = () => ({ desactive: el('rec-start').disabled, titre: String(el('rec-start').title),
                      onglet: el('rec-tab-state').textContent });
out.crochet = typeof h.tabEtat;
tabActif = true; etat(); out.capte = lire();
tabActif = false; etat(); out.coupe = lire();
tabActif = true; etat(); out.rendue = lire();
""")
    assert r["erreur"] is None, r["erreur"]
    assert r["crochet"] == "function", "crochet `tabEtat` absent de i2dAudioSource.on({…}) de record_libre.html"
    assert r["capte"] == {"desactive": False, "titre": "", "onglet": "✓ capté"}, r["capte"]
    assert r["coupe"]["desactive"] is True and "pas encore capté" in r["coupe"]["titre"], r["coupe"]
    assert r["coupe"]["onglet"] == "✗ non capté", r["coupe"]
    assert r["rendue"] == r["capte"], "piste rendue : « Démarrer » réactivé : %s" % r["rendue"]


def test_banniere_du_verdict_serveur_arrondit_comme_les_marqueurs() -> None:
    """RR-4 : la bannière du verdict serveur compte ses minutes par `minutesDe`, la fonction des marqueurs de
    silence. 2 segments de 75 s = 2,5 min -> « ~3 min ». Une doublure de `minutesDe` change la bannière : il ne
    reste aucune copie inline de la formule."""
    # P1: `minutesDe` en Math.floor (« ~2 min ») ; bannière revenue à sa formule inline (ne suit plus minutesDe)
    r = _scenario("""
muet(2);
out.banniere = el('d').textContent;
out.marqueur = jouer('minutesDe(2)');
const appels = [];
bac.minutesDe = function (n) { appels.push(n); return 9; };
muet(1);
out.doublure = { duree: el('d').textContent, appels: appels.slice() };
""", segment_ms=75000)
    assert r["banniere"] == "Silence depuis ~3 min (2 segments).", r["banniere"]
    assert r["marqueur"] == 3, "minutesDe(2) à 75 s : 2,5 min arrondies à 3, comme la bannière"
    assert r["doublure"] == {"duree": "Silence depuis ~9 min (3 segments).", "appels": [3]}, \
        "la bannière ne lit pas minutesDe : %s" % r["doublure"]


def test_les_trois_sites_lisent_le_meme_terme_niveau_alerte() -> None:
    """RR-5 : clé, préfixe d'onglet et ligne de durée lisent LE même terme, `niveauAlerte()`. Une doublure du terme
    pilote les trois sites ensemble : vrai sans niveau plat -> alerte, préfixe, durée ; faux avec niveau plat ->
    rien. Le corps réel du terme est épinglé par les tests de l'onglet et de `sourceAvert` ci-dessus."""
    # P1: un site revenu au terme inline (la clé, le préfixe ou la durée ne suit plus `niveauAlerte()`)
    r = _scenario("""
let terme = true;
bac.niveauAlerte = function () { return terme; };
jouer('niveauPlat = false; niveauMinutes = 4; rendreAlerte();');
out.vrai = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
terme = false;
jouer('niveauPlat = true; rendreAlerte();');
out.faux = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
""")
    assert r["vrai"] == {"cache": False, "titre": PREFIXE + TITRE, "duree": "Silence depuis ~4 min."}, r["vrai"]
    assert r["faux"] == {"cache": True, "titre": TITRE, "duree": ""}, r["faux"]


# --------------------------------------------------------------------------- #
# Re-revue F3, M1 (arbitrage du 2026-12-02 « Corriger dans ce lot ») : l'alerte de NIVEAU ne se tait que si l'onglet
# est RÉELLEMENT dans le mélange enregistré. `acquire(remote)` rend le micro BRUT quand la case est décochée ou que la
# dérogation « micro seul » est posée, même si la piste d'onglet est encore vivante (rien ne la détache, et seul
# `release()` à l'arrêt la libère) : `tabActive()` ne dit donc pas ce qui est enregistré. Le terme lit
# `melangeEnregistre`, posé par le VRAI corps du démarrage (même décision qu'`acquire`) et par le succès d'un partage.
# --------------------------------------------------------------------------- #
def test_case_decochee_onglet_encore_partage_le_niveau_plat_alerte() -> None:
    """Le scénario du constat M1 : « à distance » cochée, onglet partagé, case DÉCOCHÉE, Démarrer (`acquire(false)` :
    micro seul, `tabActive()` reste vrai). Le VRAI corps du démarrage recalcule `melangeEnregistre` (faux, et efface une
    valeur périmée) ; niveau plat -> l'alerte `muet` s'affiche (bannière, préfixe d'onglet, durée), sans verdict serveur."""
    # P1: `niveauAlerte()` revenue au terme `!i2dAudioSource.tabActive()` (onglet vivant : alerte tue) ; `remoteModeEl.checked` non lu au démarrage
    r = _scenario("""
jouer('melangeEnregistre = true');                                // valeur périmée d'un enregistrement précédent
demarrer();                                                       // VRAI corps du démarrage : case décochée, onglet vivant
out.melange = jouer('melangeEnregistre');
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.alerte = { cache: el('b').hidden, titre: titre(), cle: jouer('alerteKind'), texte: el('t').textContent,
               duree: el('d').textContent, serie: jouer('noSpeechStreak'), actif: jouer('noSpeechActive') };
""", remote=False, tab_actif=True)
    assert r["melange"] is False, "case décochée : le flux enregistré est le micro brut, pas le mélange"
    a = r["alerte"]
    assert a["cache"] is False, "case décochée + onglet encore partagé + niveau plat : l'alerte doit s'afficher : %s" % a
    assert a["titre"] == PREFIXE + TITRE and a["cle"] == "muet:local", a
    assert "Vérifie le micro" in a["texte"] and a["duree"] == "Silence depuis ~2 min.", a
    assert a["serie"] == 0 and a["actif"] is False, "aucun verdict serveur nécessaire : %s" % a


def test_derogation_micro_seul_onglet_encore_partage_le_niveau_plat_alerte() -> None:
    """Même défaut par l'autre porte : « démarrer quand même, au micro seul » cliqué alors que l'onglet est encore
    partagé. `acquire(false)` rend le micro brut (`!remoteBypass`) : le VRAI corps du démarrage pose
    `melangeEnregistre` à faux (la valeur neutre du harnais, case cochée, est vraie), l'alerte de niveau s'affiche."""
    # P1: `!remoteBypass` retiré du calcul de `melangeEnregistre` au démarrage
    r = _scenario("""
jouer('remoteBypass = true');                                     // le bouton de dérogation, onglet encore vivant
demarrer();
out.melange = jouer('melangeEnregistre');
jouer('niveauPlat = true; niveauMinutes = 3; rendreAlerte();');
out.alerte = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
""", remote=True, tab_actif=True)
    assert r["melange"] is False, "dérogation « micro seul » : le flux enregistré est le micro brut"
    assert r["alerte"] == {"cache": False, "titre": PREFIXE + TITRE, "duree": "Silence depuis ~3 min."}, r["alerte"]


def test_demarre_en_mode_distant_onglet_vivant_le_niveau_se_tait_puis_se_reveille_piste_coupee() -> None:
    """Décision A conservée par le VRAI démarrage : case cochée, sans dérogation, onglet vivant -> `acquire(true)` rend
    le mélange, le niveau plat se tait aux trois sites. La piste de l'onglet se coupe (`tabActive()` faux, sans `ended`) :
    l'alerte se réarme au rendu suivant (RR-3 inchangé) ; la piste revient : elle se tait de nouveau."""
    # P1: terme de `niveauAlerte()` sans le facteur `tabActive()` (piste coupée : alerte muette) ; `melangeEnregistre` non posé au démarrage
    r = _scenario("""
let tabActif = true;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
jouer('melangeEnregistre = false');                               // valeur périmée : le démarrage la recalcule
demarrer();
out.melange = jouer('melangeEnregistre');
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.vivante = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
tabActif = false; jouer('rendreAlerte();');                       // piste coupée (`muted`), sans `ended`
out.coupee = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
tabActif = true; jouer('rendreAlerte();');
out.rendue = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
jouer('resetNiveau();');                                          // arrêt / « Recommencer » : le drapeau ne survit pas à l'enregistrement
out.apres_reset = jouer('melangeEnregistre');
""", remote=True)
    assert r["melange"] is True, "case cochée, sans dérogation, onglet vivant : le flux enregistré est le mélange"
    assert r["vivante"] == {"cache": True, "titre": TITRE, "duree": ""}, r["vivante"]
    assert r["coupee"] == {"cache": False, "titre": PREFIXE + TITRE, "duree": "Silence depuis ~2 min."}, r["coupee"]
    assert r["rendue"] == {"cache": True, "titre": TITRE, "duree": ""}, r["rendue"]
    assert r["apres_reset"] is False, "`resetNiveau()` (arrêt, « Recommencer ») doit remettre `melangeEnregistre` à faux"


def test_derogation_puis_partage_reussi_en_cours_d_enregistrement_le_niveau_se_tait() -> None:
    """Démarré par la dérogation, onglet absent : niveau plat -> alerte réparable. Le partage réussit EN COURS
    d'enregistrement (`swapSource` donne le mélange aux enregistreurs) : le VRAI corps du succès pose
    `melangeEnregistre` AVANT son rendu, car `remoteBypass` et la case ne sont réécrits qu'APRÈS lui. L'alerte se tait
    aussitôt (décision A), sans lire une dérogation encore vraie."""
    # P1: `melangeEnregistre = true` retiré du succès de `demanderPartage` (ou posé après son `rendreAlerte()`)
    r = _scenario("""
let tabActif = false;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
jouer('remoteBypass = true');
demarrer();                                                       // dérogation, onglet absent : micro seul
jouer('niveauPlat = true; niveauMinutes = 2; rendreAlerte();');
out.avant = { cache: el('b').hidden, titre: titre(), cle: jouer('alerteKind') };
tabActif = true; repartage_ok();                                  // VRAI succès de `demanderPartage`
out.apres = { cache: el('b').hidden, titre: titre(), duree: el('d').textContent };
out.drapeaux = { melange: jouer('melangeEnregistre'), derogation: jouer('remoteBypass'), plat: jouer('niveauPlat') };
""", remote=True)
    assert r["avant"] == {"cache": False, "titre": PREFIXE + TITRE, "cle": "muet:distance"}, r["avant"]
    assert r["apres"] == {"cache": True, "titre": TITRE, "duree": ""}, \
        "partage réussi en cours d'enregistrement : l'alerte de niveau doit se taire aussitôt : %s" % r["apres"]
    assert r["drapeaux"] == {"melange": True, "derogation": False, "plat": True}, r["drapeaux"]


def test_script_entier_cocher_partager_decocher_demarrer_niveau_plat_alerte() -> None:
    """Le constat M1 sur le script inline ENTIER (VRAI clic sur « Démarrer », `acquire` résolu, VRAI `rec_niveau.js` et
    VRAI crochet `niveau`) : cocher « à distance », partager l'onglet, DÉCOCHER, Démarrer -> `acquire(false)` malgré
    l'onglet encore vivant ; 360 ticks plats -> alerte et préfixe d'onglet. Même parcours, case laissée COCHÉE ->
    `acquire(true)`, le niveau se tait ; piste coupée -> alerte (RR-3) ; piste rendue -> silence."""
    # P1: `niveauAlerte()` revenue au terme `!i2dAudioSource.tabActive()` ; `remoteModeEl.checked` non lu au démarrage ; facteur `tabActive()` retiré du terme
    r = _ecran_niveau("""
let tabActif = false, resoudreShare = null;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
bac.i2dAudioSource.shareTab = function () { return new Promise(function (ok) { resoudreShare = ok; }); };
const caseDistance = el('rec-remote-mode');
const partager = async () => { el('rec-share-tab')._on.click(); tabActif = true; resoudreShare({}); await tick(); };
const plat = () => { for (let i = 0; i < 360; i++) tick250(-61); };
out.crochet = typeof hooks.niveau === 'function';
if (!out.crochet) { console.log(JSON.stringify(out)); return; }
caseDistance.checked = true; caseDistance._on.change(); await tick();   // cocher
await partager();                                                        // partager l'onglet
caseDistance.checked = false; caseDistance._on.change(); await tick();   // DECOCHER : rien ne detache le partage
out.onglet_partage = tabActif;
await demarrer();
out.acquis = appels.filter(a => a[0] === 'acquire').map(a => a[1]);
plat();
out.decoche = alerte();
await arreter();
tabActif = false;                                                        // l'arret libere le partage : il faut le refaire
caseDistance.checked = true; caseDistance._on.change(); await tick();
await partager();
await demarrer();                                                        // case laissee cochee : le melange est enregistre
out.acquis2 = appels.filter(a => a[0] === 'acquire').map(a => a[1]);
plat();
out.coche = alerte();
tabActif = false; hooks.tabEtat(); await tick();                         // piste d'onglet coupee (`muted`), sans `ended`
out.coupee = alerte();
tabActif = true; hooks.tabEtat(); await tick();
out.rendue = alerte();
""")
    assert r["erreur"] is None, r["erreur"]
    assert r["crochet"], "le crochet `niveau` n'est pas câblé dans i2dAudioSource.on({...}) de record_libre.html"
    assert r["onglet_partage"] is True and r["acquis"] == [False], \
        "case décochée, onglet encore partagé : `acquire(false)` attendu : %s" % r
    d = r["decoche"]
    assert d["cache"] is False and d["titre"] == PREFIXE + TITRE, \
        "case décochée + onglet encore partagé + 360 ticks plats : l'alerte doit s'afficher : %s" % d
    assert "Vérifie le micro" in d["texte"], d
    assert r["acquis2"] == [False, True], "case cochée : `acquire(true)` attendu au 2e démarrage : %s" % r["acquis2"]
    assert r["coche"]["cache"] is True and r["coche"]["titre"] == TITRE, \
        "mélange enregistré, onglet vivant : le niveau se tait (décision A) : %s" % r["coche"]
    assert r["coupee"]["cache"] is False and r["coupee"]["titre"] == PREFIXE + TITRE, \
        "piste d'onglet coupée : l'alerte se réarme (RR-3) : %s" % r["coupee"]
    assert r["rendue"]["cache"] is True and r["rendue"]["titre"] == TITRE, r["rendue"]


def test_script_entier_derogation_micro_seul_puis_partage_en_cours_d_enregistrement() -> None:
    """La porte de la dérogation sur le script inline ENTIER. A : case cochée, onglet partagé, bouton « démarrer quand
    même, au micro seul » (confirm accepté), Démarrer -> `acquire(false)` malgré l'onglet vivant ; 360 ticks plats ->
    alerte. B : dérogation, onglet ABSENT, alerte réparable ; le bouton du bandeau partage l'onglet EN COURS
    d'enregistrement -> le niveau se tait aussitôt (le succès réécrit la dérogation après son rendu)."""
    # P1: `!remoteBypass` retiré du calcul de `melangeEnregistre` au démarrage ; `melangeEnregistre = true` retiré du succès de `demanderPartage`
    r = _ecran_niveau("""
let tabActif = false, resoudreShare = null;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
bac.i2dAudioSource.shareTab = function () { return new Promise(function (ok) { resoudreShare = ok; }); };
const caseDistance = el('rec-remote-mode');
const plat = () => { for (let i = 0; i < 360; i++) tick250(-61); };
out.crochet = typeof hooks.niveau === 'function';
if (!out.crochet) { console.log(JSON.stringify(out)); return; }
caseDistance.checked = true; caseDistance._on.change(); await tick();
el('rec-share-tab')._on.click(); tabActif = true; resoudreShare({}); await tick();     // onglet partage
el('rec-remote-bypass')._on.click(); await tick();                                    // derogation (confirm accepte)
await demarrer();
out.acquis = appels.filter(a => a[0] === 'acquire').map(a => a[1]);
out.onglet_partage = tabActif;
plat();
out.derogation = alerte();
await arreter();
tabActif = false;                                                        // l'arret libere le partage
caseDistance.checked = true; caseDistance._on.change(); await tick();   // le `change` remet la derogation a faux
el('rec-remote-bypass')._on.click(); await tick();                      // derogation, onglet ABSENT
await demarrer();
out.acquis2 = appels.filter(a => a[0] === 'acquire').map(a => a[1]);
plat();
out.sans_onglet = alerte();
const fluxMelange = { getTracks: function () { return []; }, getAudioTracks: function () { return []; } };
const creations = [], FabriqueRecorder = bac.MediaRecorder;             // fidélité de `swapSource` : sur QUEL flux les enregistreurs repartent
bac.MediaRecorder = function (s) { creations.push(s); return new FabriqueRecorder(s); };
el('rec-nospeech-fix')._on.click(); tabActif = true; resoudreShare(fluxMelange); await tick();   // partage EN COURS d'enregistrement
out.recorders_sur_melange = creations.filter(function (s) { return s === fluxMelange; }).length;
out.repare = alerte();
""")
    assert r["erreur"] is None, r["erreur"]
    assert r["crochet"], "le crochet `niveau` n'est pas câblé dans i2dAudioSource.on({...}) de record_libre.html"
    assert r["onglet_partage"] is True and r["acquis"] == [False], \
        "dérogation, onglet encore partagé : `acquire(false)` attendu : %s" % r
    d = r["derogation"]
    assert d["cache"] is False and d["titre"] == PREFIXE + TITRE, \
        "dérogation + onglet encore partagé + 360 ticks plats : l'alerte doit s'afficher : %s" % d
    assert r["acquis2"] == [False, False], r["acquis2"]
    s = r["sans_onglet"]
    assert s["cache"] is False and s["titre"] == PREFIXE + TITRE and "à distance" in s["texte"], s
    assert r["recorders_sur_melange"] >= 1, \
        "le VRAI `swapSource` doit relancer les enregistreurs sur le flux partagé (sinon le flux B ne prouve rien) : %s" % r
    assert r["repare"]["cache"] is True and r["repare"]["titre"] == TITRE, \
        "partage réussi en cours d'enregistrement : le niveau doit se taire aussitôt : %s" % r["repare"]


def test_script_entier_case_basculee_pendant_la_demande_du_micro_le_terme_suit_le_clic() -> None:
    """Re-revue F3, M1, amendement A1 : la case et la dérogation sont lues AU CLIC (`melangeVoulu`, l'argument même
    d'`acquire`), pas à la résolution, car la case n'est verrouillée qu'à la résolution d'`acquire` : la permission du micro
    est ici EN ATTENTE (promesse non résolue) pendant que la case change. A : cochée au clic, onglet partagé
    (`acquire(true)`), DÉCOCHÉE pendant l'attente -> le mélange est enregistré, le niveau plat se tait. B : décochée au
    clic, onglet encore vivant (`acquire(false)`), COCHÉE pendant l'attente -> le micro seul est enregistré, l'alerte
    s'affiche."""
    # P1: `melangeEnregistre` dérivé à la résolution (`remoteModeEl.checked && !remoteBypass && tabActive()`) au lieu de `melangeVoulu` lu au clic
    r = _ecran_niveau("""
let tabActif = false, resoudreShare = null, resoudreAcquire = null;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
bac.i2dAudioSource.shareTab = function () { return new Promise(function (ok) { resoudreShare = ok; }); };
bac.i2dAudioSource.acquire = function (a) { appels.push(['acquire', a]); return new Promise(function (ok) { resoudreAcquire = ok; }); };
const fauxFlux = { getTracks: function () { return []; } };
const caseDistance = el('rec-remote-mode');
const plat = () => { for (let i = 0; i < 360; i++) tick250(-61); };
out.crochet = typeof hooks.niveau === 'function';
if (!out.crochet) { console.log(JSON.stringify(out)); return; }
caseDistance.checked = true; caseDistance._on.change(); await tick();
el('rec-share-tab')._on.click(); tabActif = true; resoudreShare({}); await tick();      // cochée, onglet partagé
el('rec-start')._on.click(); await tick();                                              // clic : acquire(true), permission EN ATTENTE
caseDistance.checked = false; caseDistance._on.change(); await tick();                  // DÉCOCHÉE pendant l'attente
resoudreAcquire(fauxFlux); await tick();                                                // la permission est accordée
plat();
out.a = alerte();
await arreter();
tabActif = false;                                                                       // l'arrêt libère le partage : à refaire
caseDistance.checked = true; caseDistance._on.change(); await tick();
el('rec-share-tab')._on.click(); tabActif = true; resoudreShare({}); await tick();
caseDistance.checked = false; caseDistance._on.change(); await tick();                  // décochée, onglet encore vivant
el('rec-start')._on.click(); await tick();                                              // clic : acquire(false), permission EN ATTENTE
caseDistance.checked = true; caseDistance._on.change(); await tick();                   // COCHÉE pendant l'attente
resoudreAcquire(fauxFlux); await tick();
plat();
out.b = alerte();
out.acquis = appels.filter(a => a[0] === 'acquire').map(a => a[1]);
""")
    assert r["erreur"] is None, r["erreur"]
    assert r["crochet"], "le crochet `niveau` n'est pas câblé dans i2dAudioSource.on({...}) de record_libre.html"
    assert r["acquis"] == [True, False], "`acquire` doit recevoir la valeur lue AU CLIC : %s" % r["acquis"]
    assert r["a"]["cache"] is True and r["a"]["titre"] == TITRE, \
        "mélange voulu au clic (case décochée pendant l'attente) : le niveau doit se taire : %s" % r["a"]
    assert r["b"]["cache"] is False and r["b"]["titre"] == PREFIXE + TITRE, \
        "micro seul voulu au clic (case cochée pendant l'attente) : l'alerte de niveau doit s'afficher : %s" % r["b"]


def test_arret_pendant_la_fenetre_de_partage_le_partage_reussi_ne_pose_pas_le_drapeau() -> None:
    """Revue F4, F-a : « Arrêter » cliqué pendant la fenêtre de partage remet `melangeEnregistre` à faux ; le partage
    qui réussit ensuite (hors enregistrement) ne doit pas le reposer à vrai. Observable dans le harnais s21 (état global)."""
    # P1: `if (recordingActive)` retiré devant `melangeEnregistre = true` dans le succès de `demanderPartage`
    r = _scenario("""
let tabActif = false;
bac.i2dAudioSource.tabActive = function () { return tabActif; };
jouer('melangeEnregistre = false; recordingActive = false;');    // l'arrêt (resetNiveau) a eu lieu pendant la fenêtre de partage
tabActif = true; repartage_ok();
out.drapeau = jouer('melangeEnregistre');
jouer('recordingActive = true;'); jouer('melangeEnregistre = false;'); repartage_ok();
out.en_cours = jouer('melangeEnregistre');
""", remote=True)
    assert r["drapeau"] is False, "partage réussi hors enregistrement : le drapeau doit rester faux : %s" % r
    assert r["en_cours"] is True, "partage réussi en cours d'enregistrement : le drapeau doit passer à vrai : %s" % r
