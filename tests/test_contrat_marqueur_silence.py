"""Story 2.3 (AC2.3.3) -- contrat du marqueur de silence entre son PRODUCTEUR (JS) et son
NETTOYEUR (Python).

ADR « un motif par famille, figé par un test de contrat qui confronte chaque producteur connu
au nettoyeur » : le producteur du marqueur de plage de silence est `rec_retry.js`
(`marqueurSilence`, `GLYPHE_SILENCE`), le nettoyeur est `ai_common.strip_segment_markers`.
Ici node EXÉCUTE le producteur réel et python EXÉCUTE le nettoyeur réel sur ce qu'il a produit :
un glyphe, une espace ou un libellé changé d'un seul côté rend ce fichier rouge.

Le glyphe est tiré d'une liste FIXE écrite dans ce test, jamais d'un fichier de police : un test
qui dépend de la machine est vert en local et rouge en CI.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.ai_common import strip_segment_markers

RACINE = Path(__file__).resolve().parent.parent
REC_RETRY = RACINE / "app" / "static" / "rec_retry.js"

# Liste FIGÉE (constat rejoué le 2026-12-01) : U+2016 est présent dans DejaVu Sans, Arial, Segoe UI,
# Calibri, Tahoma et Times ; U+23F8 (⏸) est absent de ces polices et U+2205 (∅) de la plupart.
# Écrits en ÉCHAPPEMENT : jamais de glyphe littéral dans un fichier source.
GLYPHES_RETENUS = ("‖",)
GLYPHES_REFUSES = ("⏸", "∅")
MINUTES = (1, 2, 9, 10, 59, 60, 61, 125)

_NODE = r"""
const fs = require('fs'), vm = require('vm');
const win = {};
vm.runInNewContext(fs.readFileSync(%(chemin)s, 'utf-8'), { window: win, console: console });
const P = win.recRetryPlan;
const out = { type: typeof P.marqueurSilence, glyphe: P.GLYPHE_SILENCE, silence: {}, perdus: [] };
if (out.type === 'function') { for (const n of %(minutes)s) out.silence[n] = P.marqueurSilence(n); }
for (const pair of [[1, {}], [7, { statut: 422, code: 'no_speech' }], [12, { timeout: true }],
                    [3, { statut: 503, busy: true }]]) {
  out.perdus.push(P.marqueurPerdu(pair[0], P.raisonMarqueur('Aucune parole', pair[1])));
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def plan() -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : le producteur du marqueur est du JS qui doit être EXÉCUTÉ.")
    script = _NODE % {"chemin": json.dumps(str(REC_RETRY)), "minutes": json.dumps(list(MINUTES))}
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True,
                         encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[:2000]
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_le_producteur_exporte_marqueur_silence_et_son_glyphe(plan: dict) -> None:
    # P1: `marqueurSilence` retiré de l'objet exporté par rec_retry.js (ou exporté sous un autre nom)
    assert plan["type"] == "function", "rec_retry.js n'exporte pas `marqueurSilence` dans window.recRetryPlan"
    assert plan.get("glyphe") == "‖", "GLYPHE_SILENCE absent ou différent de U+2016"


def test_le_glyphe_est_dans_la_liste_figee_et_pas_dans_celle_des_refuses(plan: dict) -> None:
    # P1: glyphe remplacé par ⏸ (U+23F8), absent de DejaVu/Arial/Segoe UI : tofu dans le PDF
    assert plan.get("glyphe") in GLYPHES_RETENUS, "GLYPHE_SILENCE absent ou hors de la liste figée"
    assert plan["glyphe"] not in GLYPHES_REFUSES


@pytest.mark.parametrize("n", MINUTES, ids=lambda n: "n=%d" % n)
def test_marqueur_silence_grammaire_pinnee_et_retire_par_le_nettoyeur(plan: dict, n: int) -> None:
    # P1: glyphe, espace ou libellé changé côté producteur SANS le motif du nettoyeur (ou l'inverse)
    assert plan["type"] == "function", "rec_retry.js n'exporte pas `marqueurSilence`"
    marqueur = plan["silence"][str(n)]
    assert marqueur == "‖ [" + str(n) + " min sans parole détectée]"
    assert re.fullmatch(r"‖ \[[^\]\r\n]*\]", marqueur), "grammaire : glyphe, espace, `[`, libellé sans `]`/CR/LF, `]`"
    assert strip_segment_markers("a\n\n" + marqueur + "\n\nb") == "a\n\nb"   # paragraphes gardés
    assert strip_segment_markers(marqueur) == ""


@pytest.mark.parametrize("n", MINUTES, ids=lambda n: "n=%d" % n)
def test_le_mot_silence_dans_la_parole_est_preserve(n: int) -> None:
    """Négatif (vert sur HEAD) : « silence » et `[silence]` dans la parole ne sont pas un marqueur."""
    # P1: motif réduit au libellé (« silence » entre crochets) au lieu du glyphe
    parole = "Il y a eu un silence de %d min, puis [silence] a repris, ‖ sans crochets." % n
    assert strip_segment_markers(parole) == parole


@pytest.mark.parametrize("i", range(4), ids=["sans-cause", "no_speech", "delai", "occupe"])
def test_les_marqueurs_de_segment_existants_restent_retires(plan: dict, i: int) -> None:
    """Jumeau (vert sur HEAD) : le producteur historique `marqueurPerdu` reste couvert par le nettoyeur."""
    # P1: motif du nettoyeur remplacé au lieu d'être élargi (`⚠ [segment` n'est plus retiré)
    marqueur = plan["perdus"][i]
    assert marqueur.startswith("⚠ [segment "), marqueur
    assert strip_segment_markers("a\n\n" + marqueur + "\n\nb") == "a\n\nb"
