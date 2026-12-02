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
    from test_repartition_live import _bloc, _sans_commentaires
except ImportError:  # pragma: no cover
    from tests._harnais_ordre_js import jouer_ecran
    from tests.test_alerte_no_speech_s21 import PARTAGE, PREFIXE, TITRE, _scenario
    from tests.test_repartition_live import _bloc, _sans_commentaires

RACINE = Path(__file__).resolve().parent.parent
LIBRE = RACINE / "app" / "templates" / "interviews" / "record_libre.html"
REC_NIVEAU = RACINE / "app" / "static" / "rec_niveau.js"
GELES = ("niveauPlat", "niveauMinutes", "plageSilence", "veilleurNiveau", "marquerSilence", "memoriserDistance")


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
out.neutres = [jouer('niveauPlat') === false, jouer('niveauMinutes') === 0, jouer('plageSilence') === null];
""" % json.dumps(list(GELES)))
    assert r["poses"] == list(GELES), "identifiants gelés sans stub dans le harnais s21 : %s" % r["poses"]
    assert r["neutres"] == [True, True, True], r["neutres"]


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
