"""Story 2.3 (revue § B, contrat § 9 point B) -- l'horloge de la mesure de niveau, `app/static/rec_horloge_mesure.js`.

Le script est EXÉCUTÉ sous node dans une portée de worker simulée (ni `window` ni `document`, `self` = la portée) :
la page lui envoie la période, il poste alors un message par période (onglet caché, le `setInterval` d'un worker
dédié tient sa cadence, celui de la page tombe à 1/s : mesure du 2026-12-02, `C:/tmp/s23_lot/mesure_b/mesure_540.log`).

Et le fichier est servi SANS authentification (`/static/**` est public, app/auth.py) avec un type JavaScript : un
script de worker servi sous un autre type est refusé par le navigateur, sans exception au constructeur (seul un
événement `error` asynchrone le dit, d'où le repli côté page, testé dans test_rec_audio_source_niveau_execution.py).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
HORLOGE = RACINE / "app" / "static" / "rec_horloge_mesure.js"

_PORTEE = r"""
const fs = require('fs'), vm = require('vm');
const intervalles = [], postes = [];
const portee = {
  setInterval: function (fn, ms) { intervalles.push({ fn: fn, ms: ms }); return intervalles.length; },
  clearInterval: function () {},
  postMessage: function (d) { postes.push(d); },
  console: console
};
portee.self = portee;
vm.createContext(portee);
vm.runInContext(fs.readFileSync(%(chemin)s, 'utf-8'), portee);
const out = { avant: intervalles.length, gestionnaire: typeof portee.onmessage };
%(corps)s
console.log(JSON.stringify(out));
"""


def _portee(corps: str) -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : l'horloge est du JS qui doit être EXÉCUTÉ.")
    assert HORLOGE.is_file(), f"script de worker absent : {HORLOGE}"
    script = _PORTEE % {"chemin": json.dumps(str(HORLOGE)), "corps": corps}
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[:3000]
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_le_worker_poste_un_message_par_periode() -> None:
    """Rien ne bat avant la période ; la période reçue (100) règle l'unique horloge ; un message par tour ; une 2e
    période n'ajoute pas de 2e horloge."""
    # P1: le worker ignore la période reçue (250 en dur) ; le worker ne poste rien à chaque tour
    r = _portee("""
portee.onmessage({ data: 100 });
out.intervalles = intervalles.map(function (x) { return x.ms; });
for (let i = 0; i < 3; i++) intervalles[0].fn();
out.postes = postes.length;
portee.onmessage({ data: 40 });
out.intervalles_apres = intervalles.length;
""")
    assert r["avant"] == 0, "le worker ne doit pas battre avant d'avoir reçu la période"
    assert r["gestionnaire"] == "function", "le worker doit écouter les messages de la page (self.onmessage)"
    assert r["intervalles"] == [100], "le worker doit battre à la période reçue de la page"
    assert r["postes"] == 3, "un message par tour d'horloge"
    assert r["intervalles_apres"] == 1, "une 2e période ne doit pas créer une 2e horloge"


def test_periode_illisible_bat_a_250() -> None:
    """Une période illisible (pas un nombre > 0) ne laisse pas la mesure sans horloge : 250 ms."""
    # P1: période illisible acceptée telle quelle
    r = _portee("""
portee.onmessage({ data: 'x' });
out.intervalles = intervalles.map(function (x) { return x.ms; });
""")
    assert r["intervalles"] == [250]


def test_servi_sans_authentification_avec_un_type_javascript() -> None:
    """GET anonyme (aucun en-tête, aucun cookie) : 200 et un type JavaScript."""
    # P1: fichier absent (404) ou servi sous un type non JavaScript
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    client.headers.pop("Authorization", None)
    client.cookies.clear()
    reponse = client.get("/static/rec_horloge_mesure.js")
    assert reponse.status_code == 200, reponse.status_code
    assert "javascript" in reponse.headers.get("content-type", ""), reponse.headers.get("content-type")
