"""Story 2.3 (AC2.3.1, règle R5) -- la DÉCISION « niveau plat » de `app/static/rec_niveau.js`.

Module PUR (aucun DOM) : node le `require` et lui rejoue des séries SYNTHÉTIQUES, jamais d'audio
réel. Les constantes du contrat sont épinglées sous leur nom (aucun seuil abaissé « pour les
tests ») et la règle R5 est figée exactement :

  fenêtre glissante de W = PLAT_ALERTE_S * 1000 / TICK_MS = 360 ticks ; e[k] = 10^(dbfs[k] / 10) ;
  dès que la fenêtre est PLEINE : db = 10 * log10(max(moyenne(e), 1e-12)) ;
  non plat et db < -50 -> plat ; plat et db >= -47 -> plus plat ; sinon état inchangé.

La tolérance aux bruits brefs vient de la MOYENNE DE PUISSANCE (une rafale à -40 dBFS pèse
100 fois plus qu'un tick de plancher à -60 dBFS, mais 20 ticks sur 360 ne suffisent pas à
passer au-dessus de -50 dBFS). Les calculs à la main sont dans les commentaires de chaque série.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
REC_NIVEAU = RACINE / "app" / "static" / "rec_niveau.js"

# `window` défini AVANT le require : le module exporte `window.recNiveau` ET `module.exports`.
_PRELUDE = r"""
global.window = global.window || {};
const N = require(%(chemin)s);
const T0 = 1000;                       // performance.now() ne vaut pas 0 au premier tick
const rep = (n, db) => Array(n).fill(db);
// Rejoue `valeurs` sur le veilleur `v`, un tick toutes les 250 ms depuis `t0` ; rend les resultats.
function jouer(v, valeurs, t0) {
  const r = [];
  for (let k = 0; k < valeurs.length; k++) r.push(v.niveau(valeurs[k], (t0 === undefined ? T0 : t0) + 250 * k));
  return r;
}
const premier = (rs, f) => rs.findIndex(f);
const dbMoyen = (valeurs) => 10 * Math.log10(valeurs.reduce((s, x) => s + Math.pow(10, x / 10), 0) / valeurs.length);
const out = {};
%(corps)s
console.log(JSON.stringify(out));
"""


def _niveau(corps: str) -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : la règle R5 est du JS qui doit être EXÉCUTÉ.")
    script = _PRELUDE % {"chemin": json.dumps(str(REC_NIVEAU)), "corps": corps}
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True,
                         encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[:2000]      # HEAD : « Cannot find module … rec_niveau.js »
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_constantes_du_contrat_epinglees() -> None:
    # P1: PLAT_ALERTE_S 90 -> 900 (ou toute autre constante du contrat modifiée)
    r = _niveau("""
out.c = { plat: N.NIVEAU_PLAT_DBFS, fin: N.NIVEAU_FIN_DBFS, alerte: N.PLAT_ALERTE_S, tick: N.TICK_MS,
          trou: N.TROU_MAX_MS, creer: typeof N.creer };
const v = N.creer();
out.api = [typeof v.niveau, typeof v.etat, typeof v.reset];
""")
    assert r["c"] == {"plat": -50, "fin": -47, "alerte": 90, "tick": 250, "trou": 5000, "creer": "function"}
    assert r["api"] == ["function", "function", "function"]


def test_fenetre_pleine_requise_jamais_plat_avant_360_ticks() -> None:
    """Plancher à -61 dBFS : AUCUN des 359 premiers ticks n'est plat (fenêtre non pleine) ; le 360e l'est."""
    # P1: PLAT_ALERTE_S 90 -> 900 (le 360e tick n'est plus plat) ; fenêtre non exigée (plat dès le 1er tick)
    r = _niveau("""
const rs = jouer(N.creer(), rep(360, -61));
out.avant = rs.slice(0, 359).filter(x => x.plat || x.change).length;
out.dernier = rs[359];
""")
    assert r["avant"] == 0, "un tick plat avant que la fenêtre de 360 ticks soit pleine"
    assert r["dernier"] == {"plat": True, "change": True, "minutes": 1}


def test_plancher_plat_au_premier_tick_de_fenetre_pleine_minutes_au_moins_un() -> None:
    # P1: `minutes` sans le plancher Math.max(1, …) (0 minute annoncée) ; état plat non conservé ensuite
    r = _niveau("""
const v = N.creer();
const rs = jouer(v, rep(400, -61));
out.premier = premier(rs, x => x.plat);
out.changes = rs.filter(x => x.change).length;       // une seule bascule : pas de clignotement
out.fin = rs[399];
out.etat = v.etat();
""")
    assert r["premier"] == 359 and r["changes"] == 1
    assert r["fin"]["plat"] is True and r["fin"]["minutes"] >= 1 and r["fin"]["change"] is False
    assert r["etat"] == {"plat": True, "minutes": r["fin"]["minutes"]}


def test_moins_infini_est_accepte_comme_puissance_nulle() -> None:
    """-Infinity = silence numérique (puissance 0) : accepté, la moyenne est plafonnée à -120 dBFS."""
    # P1: -Infinity rejeté comme « non fini » (le silence numérique ne déclenche jamais l'alerte)
    r = _niveau("""
const v = N.creer();
const rs = jouer(v, rep(360, -Infinity));
out.premier = premier(rs, x => x.plat);
const mixte = jouer(N.creer(), rep(100, -Infinity).concat(rep(260, -61)));
out.mixte = premier(mixte, x => x.plat);
""")
    assert r["premier"] == 359
    assert r["mixte"] == 359                      # -Infinity et -61 dBFS mélangés : même fenêtre, même verdict


def test_moyenne_de_puissance_tolere_une_rafale_breve() -> None:
    """340 ticks à -61 dBFS + une rafale de 20 ticks (5 s) à -40 dBFS DANS la fenêtre.

    Calcul à la main : e(-61) = 10^-6.1 = 7,943e-7 ; e(-40) = 1e-4.
    somme = 340 x 7,943e-7 + 20 x 1e-4 = 2,70e-4 + 2,0e-3 = 2,270e-3 ; moyenne = 2,270e-3 / 360 = 6,306e-6
    soit 10 x log10(6,306e-6) = -52,0 dBFS < -50 : PLAT, alors que la règle littérale « 90 s consécutives
    sous -50 dBFS » ne s'enclencherait jamais (20 ticks sont au-dessus)."""
    # P1: règle littérale (compteur remis à zéro par un tick > -50 dBFS) au lieu de la moyenne de puissance
    r = _niveau("""
const serie = rep(170, -61).concat(rep(20, -40), rep(170, -61));
out.moyenne = dbMoyen(serie);
const rs = jouer(N.creer(), serie);
out.longueur = serie.length;
out.premier = premier(rs, x => x.plat);
""")
    assert r["longueur"] == 360 and -52.1 < r["moyenne"] < -51.9, r["moyenne"]
    assert r["premier"] == 359, "la rafale brève ne doit pas remettre la fenêtre à zéro"


def test_une_parole_plus_forte_empeche_le_plat() -> None:
    """340 ticks à -61 dBFS + 20 ticks à -30 dBFS : e(-30) = 1e-3, somme = 2,70e-4 + 2,0e-2 = 2,027e-2,
    moyenne = 5,63e-5 soit -42,5 dBFS >= -50 : PAS plat (cinq secondes de parole suffisent)."""
    # P1: décision sur la médiane / un quantile au lieu de la puissance moyenne
    r = _niveau("""
const serie = rep(170, -61).concat(rep(20, -30), rep(170, -61));
out.moyenne = dbMoyen(serie);
const rs = jouer(N.creer(), serie);
out.plats = rs.filter(x => x.plat).length;
""")
    assert -42.7 < r["moyenne"] < -42.3, r["moyenne"]
    assert r["plats"] == 0


def test_seuil_de_debut_moins_50_dbfs() -> None:
    # P1: NIVEAU_PLAT_DBFS -50 -> -55 (le plancher à -51 ne déclenche plus) ou -50 -> -45 (parole faible plate)
    r = _niveau("""
const bas = jouer(N.creer(), rep(720, -51));
const haut = jouer(N.creer(), rep(720, -49));
out.bas = premier(bas, x => x.plat);
out.haut = premier(haut, x => x.plat);
""")
    assert r["bas"] == 359, "-51 dBFS constant (sous -50) doit être plat dès que la fenêtre est pleine"
    assert r["haut"] == -1, "-49 dBFS constant (au-dessus de -50) ne doit JAMAIS être plat"


def test_hysteresis_reste_plat_entre_moins_50_et_moins_47_puis_fin_a_moins_47() -> None:
    """Fenêtre pleine de plancher (-61 dBFS, plat), puis des ticks à -40 dBFS (1e-4) qui la remplacent.

    Calcul à la main, n ticks à -40 dans la fenêtre : moyenne(n) = (n x 1e-4 + (360-n) x 7,943e-7) / 360.
      n = 36 -> 1,071e-5 = -49,70 dBFS : entre -50 et -47, TOUJOURS plat ;
      n = 69 -> 1,981e-5 = -47,03 dBFS : sous -47, TOUJOURS plat ;
      n = 70 -> 2,008e-5 = -46,97 dBFS : >= -47, la fin survient exactement à ce tick."""
    # P1: NIVEAU_FIN_DBFS -47 -> -50 (la fin survient à n = 36) ; hystérésis supprimée (fin dès > -50)
    r = _niveau("""
const v = N.creer();
jouer(v, rep(360, -61));
const apres = [];
for (let n = 1; n <= 80; n++) apres.push(v.niveau(-40, T0 + 250 * (359 + n)));
out.moyenne36 = dbMoyen(rep(36, -40).concat(rep(324, -61)));
out.moyenne69 = dbMoyen(rep(69, -40).concat(rep(291, -61)));
out.moyenne70 = dbMoyen(rep(70, -40).concat(rep(290, -61)));
out.fin = premier(apres, x => !x.plat);               // indice 0-based : n - 1
out.avant_fin = apres.slice(0, 69).filter(x => !x.plat || x.change).length;
out.tick_fin = apres[69];
""")
    assert -49.8 < r["moyenne36"] < -49.6 and -47.1 < r["moyenne69"] < -46.95 and -47.0 < r["moyenne70"] < -46.9
    assert r["fin"] == 69, "la fin de l'état plat doit survenir au 70e tick à -40 dBFS (moyenne >= -47 dBFS)"
    assert r["avant_fin"] == 0 and r["tick_fin"] == {"plat": False, "change": True, "minutes": 0}


def test_minutes_comptees_depuis_le_premier_tick_de_la_fenetre() -> None:
    """Plancher continu depuis T0 : `debutPlatMs` = tMs du PREMIER tick de la fenêtre (T0), pas du tick
    de déclaration. Ticks à T0 + 250 k : k = 359 -> 89 750 ms -> 1 ; k = 479 -> 119 750 ms -> 1 ;
    k = 480 -> 120 000 ms -> 2 ; k = 719 -> 2 ; k = 720 -> 180 000 ms -> 3."""
    # P1: `debutPlatMs` pris au tick de déclaration (les minutes sont en retard d'une minute et demie)
    r = _niveau("""
const rs = jouer(N.creer(), rep(800, -61));
out.m = [359, 479, 480, 719, 720].map(k => rs[k].minutes);
""")
    assert r["m"] == [1, 1, 2, 2, 3]


def test_minutes_depuis_le_debut_de_la_fenetre_ou_le_plat_a_ete_declare() -> None:
    """100 ticks à -30 dBFS puis du plancher : le plat n'est déclaré QUE quand la parole est sortie de la
    fenêtre. Calcul à la main : avec j ticks sortis, il reste (100 - j) ticks à 1e-3 ; j = 96 -> moyenne
    1,19e-5 = -49,2 dBFS (pas plat) ; j = 97 -> 9,12e-6 = -50,4 dBFS : plat à l'indice k = 359 + 97 = 456,
    dont le premier tick de fenêtre est l'indice 97 (T0 + 24 250 ms). Les minutes comptent depuis CE tick :
    k = 480 -> 95 750 ms -> 1 ; k = 576 -> 119 750 ms -> 1 ; k = 577 -> 120 000 ms -> 2."""
    # P1: `debutPlatMs` pris au tout premier tick reçu (à k = 480 la valeur serait 2 au lieu de 1)
    r = _niveau("""
const rs = jouer(N.creer(), rep(100, -30).concat(rep(600, -61)));
out.premier = premier(rs, x => x.plat);
out.m = [456, 480, 576, 577].map(k => rs[k].minutes);
""")
    assert r["premier"] == 456
    assert r["m"] == [1, 1, 1, 2]


def test_valeurs_invalides_ignorees_sans_changer_l_etat_ni_compter() -> None:
    """NaN, undefined, chaînes (même numériques), +Infinity, null, objets : IGNORÉS — le tick ne compte pas
    pour la fenêtre, l'état est inchangé, `change` est faux."""
    # P1: une valeur non numérique est comptée comme un tick (le plat est déclaré trop tôt) ou fait basculer l'état
    r = _niveau("""
const v = N.creer();
let t = T0;
const tick = (x) => v.niveau(x, t += 250);
for (let k = 0; k < 350; k++) tick(-61);
const junk = [NaN, undefined, 'abc', '-61', Infinity, null, {}].map(tick);
out.junk_ok = junk.every(x => x.plat === false && x.change === false);
for (let k = 0; k < 9; k++) tick(-61);                    // 350 + 9 = 359 ticks VALIDES : fenetre non pleine
out.apres_359 = v.etat();
out.a360 = tick(-61);                                     // le 360e tick valide
const junk2 = [NaN, 'x', undefined].map(tick);            // pendant le plat : rien ne bouge
out.junk2_ok = junk2.every(x => x.plat === true && x.change === false);
""")
    assert r["junk_ok"] is True
    assert r["apres_359"] == {"plat": False, "minutes": 0}
    assert r["a360"]["plat"] is True and r["a360"]["change"] is True
    assert r["junk2_ok"] is True


def test_tick_dont_le_temps_ne_progresse_pas_est_ignore() -> None:
    """Un `tMs` <= au précédent est ignoré : il ne compte pas pour la fenêtre."""
    # P1: tMs non strictement croissant accepté (un doublon compte comme un tick)
    r = _niveau("""
const v = N.creer();
jouer(v, rep(359, -61));                                   // derniers tMs = T0 + 250 x 358
const last = T0 + 250 * 358;
out.egal = v.niveau(-61, last);                            // meme tMs : ignore
out.avant = v.niveau(-61, last - 250);                     // tMs anterieur : ignore
out.etat_apres_ignores = v.etat();
out.suivant = v.niveau(-61, last + 250);                   // le 360e tick compte vraiment
""")
    assert r["egal"]["plat"] is False and r["egal"]["change"] is False
    assert r["avant"]["plat"] is False and r["avant"]["change"] is False
    assert r["etat_apres_ignores"] == {"plat": False, "minutes": 0}
    assert r["suivant"]["plat"] is True and r["suivant"]["change"] is True


def test_trou_de_mesure_superieur_a_5000_ms_remet_a_zero_echec_ouvert() -> None:
    """Plus de 5000 ms sans tick : RESET d'abord (jamais d'alerte à cause d'un trou de mesure). 200 ticks, un
    trou de 6000 ms, 200 ticks : la fenêtre repart de zéro. Sans reset elle compterait 400 ticks et serait
    plate. Un trou de EXACTEMENT 5000 ms n'est pas un trou (`>` strict) : 200 + 160 ticks = 360, plat."""
    # P1: reset du trou supprimé ; TROU_MAX_MS 5000 -> 50000 ; `>` remplacé par `>=` (le trou de 5000 ms reset)
    r = _niveau("""
const v = N.creer();
jouer(v, rep(200, -61));
const apres_trou = [];
for (let k = 0; k < 200; k++) apres_trou.push(v.niveau(-61, T0 + 250 * 199 + 6000 + 250 * k));
out.plats_apres_trou = apres_trou.filter(x => x.plat).length;
out.minutes_apres_trou = apres_trou[199].minutes;
// la fenetre repart bien de zero : encore 160 ticks apres le trou -> 360 depuis le reset -> plat
const suite = [];
for (let k = 200; k < 400; k++) suite.push(v.niveau(-61, T0 + 250 * 199 + 6000 + 250 * k));
out.plat_final = suite[suite.length - 1].plat;
out.trou_5001 = (() => { const w = N.creer(); jouer(w, rep(200, -61));
  const a = rep(160, -61).map((x, k) => w.niveau(x, T0 + 250 * 199 + 5001 + 250 * k)); return a.filter(x => x.plat).length; })();
out.trou_5000 = (() => { const w = N.creer(); jouer(w, rep(200, -61));
  const a = rep(160, -61).map((x, k) => w.niveau(x, T0 + 250 * 199 + 5000 + 250 * k)); return a.filter(x => x.plat).length; })();
""")
    assert r["plats_apres_trou"] == 0, "un trou de mesure de 6 s n'a pas remis la fenêtre à zéro"
    assert r["minutes_apres_trou"] == 0
    assert r["plat_final"] is True, "après le trou la fenêtre doit pouvoir se remplir à nouveau"
    assert r["trou_5001"] == 0, "un trou de 5001 ms (> TROU_MAX_MS) doit réinitialiser : 160 ticks ne suffisent pas"
    assert r["trou_5000"] == 1, "un trou de 5000 ms exactement n'est PAS un trou (comparaison stricte) : 200 + 160 = 360 ticks"


def test_etat_est_une_copie_en_lecture_seule_sans_effet_de_bord() -> None:
    # P1: etat() rend l'objet interne (une écriture de l'appelant fausse l'état) ou avance la fenêtre
    r = _niveau("""
const v = N.creer();
out.initial = v.etat();
const serie = rep(400, -61);
const a = jouer(v, serie);
const e1 = v.etat(); e1.plat = false; e1.minutes = 99;             // l'appelant abîme sa copie
out.apres_ecriture = v.etat();
const w = N.creer(), b = [];
for (let k = 0; k < serie.length; k++) { w.etat(); w.etat(); b.push(w.niveau(serie[k], T0 + 250 * k)); w.etat(); }
out.memes_resultats = JSON.stringify(a) === JSON.stringify(b);   // etat() n'a aucun effet sur la suite
out.fin = a[399];
""")
    assert r["initial"] == {"plat": False, "minutes": 0}
    assert r["apres_ecriture"] == {"plat": True, "minutes": r["fin"]["minutes"]}
    assert r["memes_resultats"] is True


def test_reset_vide_la_fenetre_et_l_etat() -> None:
    # P1: reset() ne vide pas la fenêtre (le plat revient au 1er tick) ou laisse l'état plat
    r = _niveau("""
const v = N.creer();
jouer(v, rep(400, -61));
v.reset();
out.apres_reset = v.etat();
const rs = jouer(v, rep(360, -61), T0 + 250 * 400);
out.premier = premier(rs, x => x.plat);
const w = N.creer(), x = N.creer();                              // deux veilleurs sont independants
jouer(w, rep(400, -61));
out.autre = jouer(x, rep(10, -61)).filter(y => y.plat).length;
""")
    assert r["apres_reset"] == {"plat": False, "minutes": 0}
    assert r["premier"] == 359, "après reset() la fenêtre doit se remplir entièrement avant le plat"
    assert r["autre"] == 0


def test_trou_apres_etat_plat_rend_plat_faux_et_change_vrai() -> None:
    """P-a (contrat § 8) : un trou > TROU_MAX_MS qui remet à zéro un état PLAT rend `change: true` sur ce
    tick (sinon l'écran, qui ne redessine qu'aux bascules, garderait une alerte périmée)."""
    # P1: `change` calculé après le reset du trou (change faux, alerte périmée à l'écran)
    r = _niveau("""
const v = N.creer();
jouer(v, rep(400, -61));
out.avant = v.etat();
out.apres_trou = v.niveau(-61, T0 + 250 * 399 + 6000);
out.etat = v.etat();
const w = N.creer();
jouer(w, rep(400, -61));
w.reset();
out.apres_reset = w.niveau(-61, T0 + 250 * 400);
""")
    assert r["avant"]["plat"] is True
    assert r["apres_trou"] == {"plat": False, "change": True, "minutes": 0}
    assert r["etat"] == {"plat": False, "minutes": 0}
    assert r["apres_reset"] == {"plat": False, "change": False, "minutes": 0}, "après reset() on compare à l'état vidé"


def test_tick_ignore_rend_plat_et_minutes_inchanges_sans_rien_mettre_a_jour() -> None:
    """P-b (contrat § 8) : un tick ignoré rend `{ plat, change: false, minutes }` du dernier tick compté et
    ne met à jour ni la fenêtre ni `dernierTMs` (un tick valide juste après un `tMs` rejeté compte)."""
    # P1: tick ignoré rendu avec `minutes: 0` / `plat: false` en dur ; `dernierTMs` mis à jour par un tick rejeté
    r = _niveau("""
const v = N.creer();
const rs = jouer(v, rep(500, -61));
const dernier = rs[499];
const t = T0 + 250 * 499;
out.dernier = dernier;
out.nan = v.niveau(NaN, t + 250);
out.chaine = v.niveau('-61', t + 250);
out.passe = v.niveau(-61, t);
out.futur_rejete = v.niveau(Infinity, t + 100000);       // rejeté : ne doit PAS avancer dernierTMs (sinon trou)
out.suivant = v.niveau(-61, t + 250);
""")
    assert r["dernier"]["plat"] is True and r["dernier"]["minutes"] >= 1
    for cle in ("nan", "chaine", "passe", "futur_rejete"):
        assert r[cle] == {"plat": True, "change": False, "minutes": r["dernier"]["minutes"]}, cle
    assert r["suivant"]["plat"] is True and r["suivant"]["change"] is False, "un tick rejeté a avancé dernierTMs"
