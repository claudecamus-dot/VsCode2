"""Story 2.3 (AC2.3.1) -- `rec_niveau.js` doit être DÉFINI quand le script inline de l'écran le lit.

Même piège que `rec_fetch.js` / `rec_draft.js` / `rec_retry.js` : le <script> inline de
`record_libre.html` lit `window.recNiveau` de façon SYNCHRONE à l'analyse du <body>. Avec `defer`, le
module ne s'exécuterait qu'APRÈS cette lecture : `window.recNiveau` serait `undefined` (TypeError au
chargement de l'écran) SANS aucune erreur côté base.html. `tests/test_rec_retry_chargement.py` n'est
que de la FORME (une regex sur la balise) ; ici node EXÉCUTE l'ordre :

  1. il lit les balises <script> de `app/templates/base.html` (commentaires Jinja retirés) ;
  2. un script classique (ni `defer` ni `async`) s'exécute à l'analyse du <head> dans un `vm` ;
  3. la ligne consommatrice `var NIVEAU = window.recNiveau;` s'exécute (script inline du <body>) ;
  4. seulement ensuite s'exécutent les scripts `defer`/`async`.

Un jumeau synthétique (vert sur HEAD) prouve que cette machinerie distingue bien classique, `defer`,
`async` et balise absente : sans lui, un harnais qui ne voit jamais le `defer` resterait vert.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
BASE_HTML = RACINE / "app" / "templates" / "base.html"
REC_NIVEAU = RACINE / "app" / "static" / "rec_niveau.js"

_NODE = r"""
const fs = require('fs'), vm = require('vm');
// `source` : fonction appelee SEULEMENT quand la balise existe (le module n'a pas a exister sinon).
function executer(html, source) {
  const sans = html.replace(/\{#[\s\S]*?#\}/g, '');          // les commentaires Jinja ne sont pas des balises
  const balises = Array.from(sans.matchAll(/<script\b([^>]*)>/g)).map(function (m) {
    return { src: (/src\s*=\s*"([^"]+)"/.exec(m[1]) || [])[1] || null,
             differe: /\bdefer\b/.test(m[1]) || /\basync\b/.test(m[1]) };
  });
  const win = {};
  const ctx = vm.createContext({ window: win, console: console });
  const b = balises.find(function (x) { return x.src && /rec_niveau\.js(\?|$)/.test(x.src); });
  const sortie = { balise: !!b, differe: !!(b && b.differe) };
  if (b && !b.differe) vm.runInContext(source(), ctx);        // classique : execute a l'analyse du <head>
  try {                                                         // le script inline consommateur (analyse du <body>)
    sortie.lu = vm.runInContext('var NIVEAU = window.recNiveau; NIVEAU && typeof NIVEAU.creer === "function" ? "ok" : String(typeof NIVEAU)', ctx);
  } catch (e) { sortie.lu = 'erreur: ' + e.message; }
  if (b && b.differe) vm.runInContext(source(), ctx);         // `defer` / `async` : APRES l'analyse
  sortie.apres = vm.runInContext('typeof window.recNiveau', ctx);
  return sortie;
}
%(corps)s
"""


def _node(corps: str) -> dict:
    if shutil.which("node") is None:
        pytest.fail("node est requis : l'ordre de chargement est prouvé par exécution.")
    res = subprocess.run(["node", "-e", _NODE % {"corps": corps}], capture_output=True, text=True,
                         encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[:2000]
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_module_defini_quand_l_inline_le_lit() -> None:
    # P1: `defer` ajouté à la balise <script src="/static/rec_niveau.js"> de base.html
    r = _node("""
const html = fs.readFileSync(%s, 'utf-8');
console.log(JSON.stringify(executer(html, function () { return fs.readFileSync(%s, 'utf-8'); })));
""" % (json.dumps(str(BASE_HTML)), json.dumps(str(REC_NIVEAU))))
    assert r["balise"] is True, "base.html ne charge pas /static/rec_niveau.js"
    assert r["differe"] is False, "rec_niveau.js est chargé avec defer/async : indéfini à la lecture de l'inline"
    assert r["lu"] == "ok", "window.recNiveau.creer n'est pas défini quand l'inline le lit : %r" % r["lu"]
    assert r["apres"] == "object"


def test_le_harnais_distingue_classique_defer_async_et_balise_absente() -> None:
    """Jumeau synthétique (vert sur HEAD) : la machinerie d'ordre voit un `defer`, un `async` et une absence."""
    # P1: machinerie qui traite `defer` comme un script classique (le mutant `defer` resterait vert)
    r = _node(r"""
const faux = function () { return 'window.recNiveau = { creer: function () {} };'; };
const tete = function (balise) { return '<head>{# commentaire <script src="/static/rec_niveau.js" defer> #}' + balise + '</head>'; };
console.log(JSON.stringify({
  classique: executer(tete('<script src="/static/rec_niveau.js"></script>'), faux),
  defer: executer(tete('<script src="/static/rec_niveau.js" defer></script>'), faux),
  async: executer(tete('<script src="/static/rec_niveau.js" async></script>'), faux),
  absente: executer(tete('<script src="/static/rec_retry.js"></script>'), faux),
}));
""")
    assert r["classique"] == {"balise": True, "differe": False, "lu": "ok", "apres": "object"}
    assert r["defer"] == {"balise": True, "differe": True, "lu": "undefined", "apres": "object"}
    assert r["async"] == {"balise": True, "differe": True, "lu": "undefined", "apres": "object"}
    assert r["absente"] == {"balise": False, "differe": False, "lu": "undefined", "apres": "undefined"}
