"""Tests de l'étage 1 du superviseur d'agents (.claude/supervision/scan_transcripts.py).

Le script est exercé en subprocess avec des chemins surchargés par env — aucun accès aux
vrais transcripts ni au vrai wiki.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".claude" / "supervision" / "scan_transcripts.py"
WRITE_DIAG = Path(__file__).resolve().parents[1] / ".claude" / "supervision" / "write_diagnostic.py"
COMPTER_TRIAGE = (Path(__file__).resolve().parents[1] / ".claude" / "supervision"
                  / "compter_triage.py")


def _line(skill=None, subagent=None, ts="2026-07-17T10:00:00Z"):
    if skill:
        blk = {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": skill}}
    else:
        blk = {"type": "tool_use", "id": "t1", "name": "Task", "input": {"subagent_type": subagent}}
    return json.dumps({"timestamp": ts, "message": {"content": [blk]}}) + "\n"


def _env(tmp_path):
    return dict(
        os.environ,
        AGENT_SUPERVISION_TRANSCRIPTS=str(tmp_path / "transcripts"),
        AGENT_SUPERVISION_STATE=str(tmp_path / "state.json"),
        AGENT_SUPERVISION_WIKI_PAGE=str(tmp_path / "page.md"),
        AGENT_SUPERVISION_WIKI_INDEX=str(tmp_path / "index.md"),
        AGENT_SUPERVISION_WIKI_HTML=str(tmp_path / "wiki.html"),
        AGENT_SUPERVISION_RUNS=str(tmp_path / "runs.jsonl"),
        AGENT_SUPERVISION_ROUTING_HINTS=str(tmp_path / "routing-hints.json"),
        AGENT_SUPERVISION_DIAGNOSTIC=str(tmp_path / "diagnostic.json"),
        # Jamais la vraie base app ni les vrais arbitrages par défaut dans les tests.
        AGENT_SUPERVISION_OPENHUB_DB=str(tmp_path / "absent.db"),
        AGENT_SUPERVISION_ARBITRAGES=str(tmp_path / "arbitrages.json"),
        # TROISIÈME canal du scan, arrivé par le canon du 2026-09-11
        # (`scan_journal_usage`) : sans cette redirection, le scan retombe sur
        # `.claude/supervision/usage.jsonl` — le journal RÉEL du dépôt — et
        # mélange ses centaines d'invocations aux deux événements fabriqués
        # ici. Mesuré : « +376 evenement(s) » au lieu de « +2 », `revue-increment`
        # comptée utilisée, et les TODO d'élagage BMAD calculés sur l'usage
        # réel. Chaque nouveau chemin de lecture du canon doit être redirigé
        # ici, sinon la suite mesure le dépôt au lieu de mesurer le scan.
        AGENT_SUPERVISION_USAGE=str(tmp_path / "usage.jsonl"),
    )


def _run(tmp_path, args=()):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        env=_env(tmp_path), capture_output=True, text=True, timeout=60,
    )


def test_scan_counts_and_generates_page_and_index(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(
        _line(skill="run-dev-server") + _line(subagent="Explore"), encoding="utf-8"
    )
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "+2 evenement" in result.stdout

    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "`run-dev-server` | projet | 1" in page
    assert "`Explore` | 1" in page
    assert "Ne pas éditer à la main" in page

    index = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "## TODO agents" in index
    assert "technical/agents-supervision.md" in index


def test_le_scan_ne_lit_aucun_journal_reel_du_depot(tmp_path):
    """Garde d'HERMÉTICITÉ de la suite elle-même, pas d'une fonction du scan.

    Le canon du 2026-09-11 a ajouté `scan_journal_usage`, un troisième canal
    dont le chemin par défaut est `.claude/supervision/usage.jsonl` — le
    journal RÉEL de ce dépôt. `_env()` ne le redirigeait pas : quatre tests
    mesuraient donc l'usage réel du poste au lieu du scan, et les 8 rouges
    permanents de la suite en venaient pour moitié. Ce test échoue si un
    prochain sync du canon rajoute un canal de lecture sans redirection : les
    agrégats du journal doivent être VIDES quand aucun `usage.jsonl` n'existe
    dans le bac à sable, quoi que porte le dépôt."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    assert not (tmp_path / "usage.jsonl").exists()

    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "+1 evenement" in result.stdout, (
        "le compteur d'evenements doit refleter le SEUL transcript fabrique ici : "
        f"stdout={result.stdout!r}"
    )
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state.get("skills_journal", {}) == {}
    assert state.get("subagents_journal", {}) == {}


def test_incremental_scan_only_reads_new_lines_and_is_idempotent(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    transcript = tdir / "s1.jsonl"
    transcript.write_text(_line(skill="run-dev-server"), encoding="utf-8")
    _run(tmp_path)

    # Rescan sans nouveauté : 0 événement, pas de double comptage.
    result = _run(tmp_path)
    assert "+0 evenement" in result.stdout

    # Ajout d'une invocation : le compteur cumule sans relire l'ancien.
    with transcript.open("a", encoding="utf-8") as fh:
        fh.write(_line(skill="run-dev-server", ts="2026-07-18T09:00:00Z"))
    result = _run(tmp_path)
    assert "+1 evenement" in result.stdout
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state["skills"]["run-dev-server"]["n"] == 2
    assert state["skills"]["run-dev-server"]["last"].startswith("2026-07-18")

    # La section TODO de l'index est remplacée entre marqueurs, jamais dupliquée.
    index = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert index.count("## TODO agents") == 1


def test_wiki_html_block_replaced_between_markers_only(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")

    # Sans marqueurs : la page n'est pas touchée.
    html = tmp_path / "wiki.html"
    html.write_text("<html><body><p>page</p></body></html>", encoding="utf-8")
    result = _run(tmp_path)
    assert "sans marqueurs" in result.stdout
    assert html.read_text(encoding="utf-8") == "<html><body><p>page</p></body></html>"

    # Avec marqueurs : le bloc est injecté, le reste de la page intact, et c'est idempotent.
    html.write_text(
        "<html><body><p>avant</p>\n"
        "<!-- TODO-AGENTS-HTML:START -->placeholder<!-- TODO-AGENTS-HTML:END -->\n"
        "<p>après</p></body></html>",
        encoding="utf-8",
    )
    _run(tmp_path)
    txt = html.read_text(encoding="utf-8")
    assert "run-dev-server" in txt and "<p>avant</p>" in txt and "<p>après</p>" in txt
    assert "placeholder" not in txt
    _run(tmp_path)
    assert html.read_text(encoding="utf-8").count('id="agents-supervision"') == 1


def test_partial_trailing_line_is_not_consumed(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    complete = _line(skill="run-dev-server")
    partial = _line(skill="pptx-deck").rstrip("\n")  # sans \n final : ligne en cours d'écriture
    (tdir / "s1.jsonl").write_text(complete + partial, encoding="utf-8")
    _run(tmp_path)
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state["skills"]["run-dev-server"]["n"] == 1
    assert "pptx-deck" not in state["skills"]

    # La ligne se termine : elle est comptée au scan suivant.
    with (tdir / "s1.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("\n")
    _run(tmp_path)
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state["skills"]["pptx-deck"]["n"] == 1


# --- Incrément O-C : routing-hints.json (sens superviseur → orchestrateur) ---


def _run_line(**over):
    base = {
        "ts": "2026-07-17T18:00:00+02:00",
        "demande": "test",
        "qualification": "orchestre",
        "playbook": "dev-verifie",
        "plan": [{"etape": "impl", "agent": "general-purpose", "mode": "synchrone", "modele": "sonnet"}],
        "resultat": "succes",
        "reprises": 0,
        "notes": "",
    }
    base.update(over)
    return json.dumps(base) + "\n"


def test_routing_hints_croisent_usage_et_runs(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    # 3 invocations → « éprouvé » (PROVEN_MIN) ; revue-increment jamais invoquée.
    (tdir / "s1.jsonl").write_text(
        _line(skill="run-dev-server", ts="2026-07-15T10:00:00Z")
        + _line(skill="run-dev-server", ts="2026-07-16T10:00:00Z")
        + _line(skill="run-dev-server", ts="2026-07-17T10:00:00Z"),
        encoding="utf-8",
    )
    (tmp_path / "runs.jsonl").write_text(
        _run_line()
        + _run_line(resultat="echec", reprises=2, plan=[
            {"etape": "revue", "agent": "Explore", "mode": "parallele", "modele": "haiku", "reprises": 2}
        ])
        # Run journalisé à la composition du plan, pas encore soldé : compté à
        # part, jamais dans `n` (sinon il ferait chuter le taux de réussite).
        + _run_line(resultat="en-cours", reprises=0),
        encoding="utf-8",
    )
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "3 run(s) orchestrateur" in result.stdout
    assert "routing-hints.json a jour" in result.stdout

    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert "run-dev-server" in hints["eprouves"]
    assert "revue-increment" in hints["jamais_utilises"]
    assert any("revue-increment" in v for v in hints["verifications_oubliees"])
    # Plan vs réel : stats par playbook et par agent héritées du résultat du run.
    # `en-attente-validation` et `partiel` rejoignent `en-cours` : comptés à part,
    # jamais dans `n` (canon du hub, 2026-08-31 — un playbook sans aucun échec
    # s'affichait à 83 % parce que ses runs non soldés gonflaient le dénominateur).
    # `runs_fortes_reprises` : agrégat ajouté par le canon du 2026-09-11 — nombre de
    # runs dont les reprises atteignent REPRISE_PRUDENCE_SEUIL (2). Le run en échec
    # fabriqué ici en porte exactement 2, il compte donc pour 1 des deux côtés.
    # L'égalité stricte est CONSERVÉE (et non relâchée en sous-ensemble) : c'est elle
    # qui a signalé l'arrivée de la clé au lieu de la laisser passer en silence.
    assert hints["playbooks"]["dev-verifie"] == {
        "n": 2, "succes": 1, "echecs": 1, "reprises": 2, "en_cours": 1,
        "en_attente_validation": 0, "partiels": 0, "runs_fortes_reprises": 1,
    }
    assert hints["agents"]["Explore"] == {
        "n": 1, "succes": 0, "echecs": 1, "reprises": 2, "en_cours": 0,
        "en_attente_validation": 0, "partiels": 0, "runs_fortes_reprises": 1,
    }
    # Pas de diagnostic étage 2 : signalé comme à lancer.
    assert hints["diagnostic_a_jour"] is False
    assert "diagnostic agent-supervisor a lancer ou perime" in result.stdout


def test_diagnostic_etage2_fusionne_dans_page_et_hints(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "diagnostic.json").write_text(
        json.dumps({
            "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "findings": [
                {"categorie": "ko-repete", "cible": "pptx-verify", "priorite": 3,
                 "titre": "pptx-verify échoue sans LibreOffice",
                 "recommandation": "vérifier soffice avant de router"},
            ],
        }),
        encoding="utf-8",
    )
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "a lancer ou perime" not in result.stdout

    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "pptx-verify échoue sans LibreOffice" in page
    assert "à jour" in page

    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["diagnostic_a_jour"] is True
    assert hints["prudence"] == [
        {"cible": "pptx-verify", "raison": "pptx-verify échoue sans LibreOffice"}
    ]


def test_diagnostic_perime_signale_a_relancer(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "diagnostic.json").write_text(
        json.dumps({
            "generated": "2026-01-01T10:00:00+01:00",
            "findings": [{"categorie": "inefficacite", "cible": "Explore", "priorite": 1,
                          "titre": "Fan-out trop large"}],
        }),
        encoding="utf-8",
    )
    result = _run(tmp_path)
    assert "a lancer ou perime" in result.stdout
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "à relancer" in page
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["diagnostic_a_jour"] is False


def test_diagnostic_arbitre_disparait_du_todo_et_de_la_prudence_mais_reste_mesure(tmp_path):
    """Un constat qualitatif (étage 2) dont la cible est arbitrée doit sortir du TODO et
    de `prudence` (routing-hints) — même contrat que les constats déterministes
    (`test_arbitrages_closent_les_todos_et_restent_affiches`), jusqu'ici non couvert :
    `diagnostic_todos()`/`build_routing_hints()` ne consultaient jamais arbitrages.json."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "diagnostic.json").write_text(
        json.dumps({
            "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "findings": [
                {"categorie": "ko-repete", "cible": "pptx-verify", "priorite": 3,
                 "titre": "pptx-verify échoue sans LibreOffice",
                 "recommandation": "vérifier soffice avant de router"},
            ],
        }),
        encoding="utf-8",
    )
    html = tmp_path / "wiki.html"
    html.write_text(
        "<!-- TODO-AGENTS-HTML:START -->x<!-- TODO-AGENTS-HTML:END -->", encoding="utf-8"
    )

    # Sans arbitrage : le constat s'affiche et pèse sur le routage (comportement existant).
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "pptx-verify échoue sans LibreOffice" in page
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["prudence"] == [
        {"cible": "pptx-verify", "raison": "pptx-verify échoue sans LibreOffice"}
    ]

    # Avec arbitrage sur cette cible : le constat disparaît du TODO et de prudence,
    # mais le diagnostic reste "lancé" (pas "jamais lancé") et la décision reste visible.
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        # `categories` explicite : depuis l'amnistie de l'héritage (bascule
        # 2026-09-19, `scan_transcripts.AMNISTIE_HERITAGE`), un arbitrage daté AVANT
        # la bascule et sans `categories` ne ferme plus rien — 137 des 258 arbitrages
        # réels, écrits par `refuser_arbitrage.py` qui n'a jamais rempli ce champ,
        # masquaient à perpétuité TOUT constat futur de leur cible. Le contrat visé
        # ici (un constat qualitatif arbitré sort du TODO et de prudence) s'exprime
        # donc désormais par un arbitrage qui NOMME sa catégorie, ce que
        # `log_arbitrage.py` exige de toute nouvelle entrée.
        {"cible": "pptx-verify", "decision": "soffice installé sur le poste dev depuis le 2026-07-19",
         "date": "2026-07-19", "categories": ["ko-repete"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr

    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    # Plus un constat ACTIF (ni numéroté ni en gras) — mais nommé comme écarté depuis
    # le 2026-07-28, le filtrage ne devant plus être silencieux (cf.
    # test_un_constat_ecarte_par_arbitrage_reste_visible_comme_ecarte).
    assert "1. **pptx-verify échoue sans LibreOffice**" not in page
    assert "~~pptx-verify échoue sans LibreOffice~~" in page
    assert "Jamais lancé" not in page
    assert "rien à signaler, tous les constats précédents ont été arbitrés" in page
    assert "soffice installé sur le poste dev depuis le 2026-07-19" in page  # section Arbitrages

    html_txt = html.read_text(encoding="utf-8")
    assert '<p>pptx-verify échoue sans LibreOffice' not in html_txt  # pas un constat actif
    assert "<s>pptx-verify échoue sans LibreOffice</s>" in html_txt
    assert "Jamais lancé" not in html_txt
    assert "rien à signaler" in html_txt

    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["prudence"] == []
    assert hints["diagnostic_a_jour"] is True  # toujours à jour : l'arbitrage ne périme rien


# --- Étage 2 : écriture validée du diagnostic (write_diagnostic.py) ---


def _write_diag(tmp_path, payload):
    # `arbitrages.json` est TOUJOURS isolé dans tmp_path : depuis que le script est un
    # registre à état (2026-09-02), il lit ce fichier pour savoir quel constat reporter.
    # Sans cette ligne, les tests liraient les VRAIS arbitrages du dépôt et leur verdict
    # changerait à chaque décision humaine.
    return subprocess.run(
        [sys.executable, str(WRITE_DIAG), json.dumps(payload, ensure_ascii=False)],
        env=dict(os.environ, AGENT_SUPERVISION_DIAGNOSTIC=str(tmp_path / "diagnostic.json"),
                 AGENT_SUPERVISION_ARBITRAGES=str(tmp_path / "arbitrages.json")),
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )


def _arbitrages(tmp_path, *entries):
    (tmp_path / "arbitrages.json").write_text(
        json.dumps({"arbitrages": list(entries)}, ensure_ascii=False), encoding="utf-8")


def _cibles(tmp_path):
    diag = json.loads((tmp_path / "diagnostic.json").read_text(encoding="utf-8"))
    return [f.get("cible") for f in diag["findings"]]


def test_write_diagnostic_valide_et_horodate(tmp_path):
    out = _write_diag(tmp_path, {"findings": [
        {"categorie": "agent-mort", "cible": "bmad", "titre": "46 skills BMAD sans usage",
         "preuve": "0 invocation depuis l'install du 2026-07-16", "priorite": 4},
    ]})
    assert out.returncode == 0, out.stderr
    diag = json.loads((tmp_path / "diagnostic.json").read_text(encoding="utf-8"))
    assert diag["generated"][:4] == "2026" and len(diag["findings"]) == 1

    # Le scan le consomme tel quel (boucle complète étage 1 ↔ étage 2).
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    _run(tmp_path)
    assert "46 skills BMAD sans usage" in (tmp_path / "page.md").read_text(encoding="utf-8")


def test_un_constat_ecarte_par_arbitrage_reste_visible_comme_ecarte(tmp_path):
    """Le filtrage par arbitrage ne doit JAMAIS être silencieux (constat prio 5 du
    2026-07-28 : 3 constats sur 4 avaient disparu du tableau de bord sans laisser de
    trace, si bien que l'humain qui a arbitré ne pouvait pas savoir que sa décision
    continuait de fermer des constats neufs)."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "revue-increment", "decision": "règle déjà ajoutée le 2026-07-20",
         "date": dt.date.today().isoformat(), "categories": ["verification-manquante"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    # `re_challenge: False` explicite : depuis le 2026-09-19 (canon, finding
    # `VScode5:constat-neuf-masque-par-arbitrage-anterieur`), `write_diagnostic.py` pose
    # `re_challenge=True` par défaut sur tout constat JAMAIS VU (paire cible+titre neuve),
    # justement pour qu'il ne naisse pas masqué par un arbitrage antérieur sans rapport.
    # Ce test veut le cas simple « masquage silencieux rendu visible » : il doit donc
    # opter explicitement hors du re-challenge automatique (« un re_challenge explicite
    # de l'appelant prime », write_diagnostic.py) — sinon ce constat neuf échapperait au
    # masquage qu'on veut exercer ici, pour une tout autre raison que celle testée.
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "verification-manquante", "cible": "revue-increment",
         "titre": "un gap produit rangé en xfail", "preuve": "test auto-skippé sans Ollama (pytest -rs : 1 skip)",
         "re_challenge": False},
    ]}).returncode == 0

    result = _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    # Écarté du diagnostic actif...
    assert "1. **un gap produit rangé en xfail**" not in page
    # ...mais nommé comme écarté, et compté sur la sortie du scan.
    assert "1 constat(s) de ce diagnostic écarté(s) par un arbitrage" in page
    assert "~~un gap produit rangé en xfail~~" in page
    assert "1 constat(s) du diagnostic ecarte(s) par arbitrage" in result.stdout


def test_re_challenge_passe_outre_un_arbitrage_de_meme_cible_et_categorie(tmp_path):
    """La granularité par `categories` ne suffit pas : deux constats DIFFÉRENTS sur la
    même cible partagent souvent la même catégorie (2026-07-28 — un constat neuf « aucun
    rendu du deck » masqué par un arbitrage de 2026-07-22 sur « ne pas affirmer la charte
    de mémoire », tous deux `verification-manquante` sur `export-ppt-verifie`). Le
    superviseur doit pouvoir re-challenger explicitement, avec des données nouvelles."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "export-ppt-verifie", "decision": "rendre la référence avant d'implémenter",
         "titre": "le deck a changé sans aucun rendu", "date": "2026-07-22", "categories": ["verification-manquante"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    payload = {"categorie": "verification-manquante", "cible": "export-ppt-verifie",
               "titre": "le deck a changé sans aucun rendu",
               "preuve": "commit 38a040d touche build.py, pptx-verify absent depuis le 2026-07-23"}

    # Sans re_challenge : masqué (comportement voulu pour une redite déjà tranchée).
    # `re_challenge=False` explicite : depuis le 2026-09-19 (canon, finding
    # `VScode5:constat-neuf-masque-par-arbitrage-anterieur`), un constat JAMAIS VU (paire
    # cible+titre neuve) naît `re_challenge=True` par défaut, justement pour ne pas être
    # masqué en silence par un arbitrage antérieur sans rapport — l'inverse de ce que ce
    # premier temps du test veut exercer. Sans cet opt-out explicite, cette premiere
    # ecriture serait, elle aussi, auto-re-challengee.
    assert _write_diag(tmp_path, {"findings": [dict(payload, re_challenge=False)]}).returncode == 0
    _run(tmp_path)
    assert "le deck a changé sans aucun rendu" not in (
        tmp_path / "page.md").read_text(encoding="utf-8").split("écarté(s) par un arbitrage")[0]

    # Avec re_challenge : le constat s'affiche malgré l'arbitrage.
    assert _write_diag(tmp_path, {"findings": [dict(payload, re_challenge=True)]}).returncode == 0
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "1. **le deck a changé sans aucun rendu**" in page
    assert "écarté(s) par un arbitrage" not in page


def test_re_challenge_rouvre_l_affichage_mais_jamais_le_routage(tmp_path):
    """Trouvé en revue adversariale : `re_challenge` traversait aussi le calcul de
    `prudence`, donc le superviseur remettait de lui-même une cible sous surveillance
    de l'orchestrateur en écrasant une décision humaine — et le premier usage réel a
    placé `revue-increment` (étape terminale OBLIGATOIRE du playbook dev-verifie) dans
    `prudence`. Le re-challenge rouvre le débat devant l'humain, pas le routage."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "revue-increment", "decision": "règle ajoutée le 2026-07-20",
         "titre": "une séance se clôt sur un arbre sale", "date": "2026-07-20", "categories": ["ko-repete"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "ko-repete", "cible": "revue-increment", "re_challenge": True,
         "titre": "une séance se clôt sur un arbre sale", "preuve": "9 fichiers modifiés"},
    ]}).returncode == 0

    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "1. **une séance se clôt sur un arbre sale**" in page  # affiché
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["prudence"] == []  # mais le routage reste celui qu'a décidé l'humain


def test_un_arbitrage_de_verification_ne_ferme_pas_un_todo_d_usage(tmp_path):
    """Symétrique du filtre de l'étage 2 : les TODO déterministes (skill installée
    sans usage) sont de catégorie `agent-mort` et ne consultaient que la CIBLE. Une
    décision portant sur la vérification éteignait donc un constat d'usage sur la même
    skill — la friction que `categories` avait supprimée d'un seul côté du pipeline."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    # `priority-matrix` est une skill projet réelle du repo, sans usage dans ce scan.
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "priority-matrix", "decision": "rendu vérifié au render",
         "date": "2026-07-23", "categories": ["verification-manquante"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "priority-matrix" in page.split("## TODO agents")[1].split("##")[0]

    # Le même arbitrage, s'il ferme bien `agent-mort`, éteint le TODO.
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "priority-matrix", "decision": "conservée, reliée au playbook",
         "date": "2026-07-23", "categories": ["agent-mort"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "priority-matrix" not in page.split("## TODO agents")[1].split("##")[0]


def test_write_diagnostic_refuse_plus_de_cinq_constats(tmp_path):
    """Le scan n'affiche que les 5 premiers : au-delà, un constat se perdait sans
    trace. La priorisation se fait chez le superviseur, pas par troncature muette."""
    out = _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "titre": f"constat {i}", "preuve": "grep -c motif : 1"} for i in range(6)
    ]})
    assert out.returncode == 1 and "maximum 5" in out.stdout
    assert not (tmp_path / "diagnostic.json").exists()


# --- Registre à état : un constat ne disparaît que fermé par un arbitrage (2026-09-02) ---


def test_ecrire_un_diagnostic_ne_supprime_pas_les_constats_non_arbitres(tmp_path):
    """Le mode d'échec mesuré : `open(w)` + `dump` du seul contenu neuf effaçait les
    constats précédents non tranchés, sans trace ni avertissement — la boucle
    propose→arbitre→applique fuyait à son premier maillon. Des 5 constats du
    2026-09-01T23:00, un seul avait été arbitré quand l'écriture suivante les a tous
    remplacés."""
    _arbitrages(tmp_path)
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "interaction", "cible": "A", "titre": "constat A", "preuve": "grep -c motif : 1"},
        {"categorie": "autre", "cible": "B", "titre": "constat B", "preuve": "grep -c motif : 1"},
    ]}).returncode == 0

    out = _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "C", "titre": "constat C", "preuve": "grep -c motif : 1"}]})
    assert out.returncode == 0, out.stdout
    # Le constat neuf d'abord, les reportés ensuite — et surtout : A et B SURVIVENT.
    assert _cibles(tmp_path) == ["C", "A", "B"]
    assert "2 reporte(s)" in out.stdout


def test_un_constat_ferme_par_un_arbitrage_posterieur_disparait(tmp_path):
    """La contrepartie : le report n'est pas une accumulation sans fin. L'arbitrage
    humain reste le SEUL mécanisme qui retire un constat du registre."""
    _arbitrages(tmp_path)
    _write_diag(tmp_path, {"findings": [
        {"categorie": "interaction", "cible": "A", "titre": "constat A", "preuve": "grep -c motif : 1"},
        {"categorie": "autre", "cible": "B", "titre": "constat B", "preuve": "grep -c motif : 1"},
    ]})
    _arbitrages(tmp_path, {"cible": "A", "date": dt.date.today().isoformat(),
                           "decision": "ACCEPTÉ + APPLIQUÉ", "source": "test"})
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "D", "titre": "constat D", "preuve": "grep -c motif : 1"}]})
    assert _cibles(tmp_path) == ["D", "B"], "A est tranché, B ne l'est pas"


def test_un_arbitrage_anterieur_a_la_premiere_vue_ne_ferme_pas_le_constat(tmp_path):
    """`vu_le` date la fenêtre d'arbitrage. Une décision PRISE AVANT que le constat
    n'existe ne peut pas l'avoir tranché — sinon un vieil arbitrage sur la même cible
    enterrerait en silence tout constat futur, ce que le report existe pour empêcher."""
    _arbitrages(tmp_path, {"cible": "B", "date": "2020-01-01",
                           "decision": "décision sans rapport", "source": "test"})
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "B", "titre": "constat B", "preuve": "grep -c motif : 1"}]})
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "E", "titre": "constat E", "preuve": "grep -c motif : 1"}]})
    assert _cibles(tmp_path) == ["E", "B"]


def test_un_constat_reconduit_garde_sa_date_de_premiere_vue(tmp_path):
    """`vu_le` distingue « vu hier et toujours pas tranché » de « trouvé aujourd'hui ».
    Un constat re-signalé qui repartirait à la date du jour repousserait indéfiniment sa
    propre fenêtre d'arbitrage et ne serait jamais reconnu comme tranché."""
    _arbitrages(tmp_path)
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "B", "titre": "constat B", "preuve": "grep -c motif : 1"}]})
    diag = json.loads((tmp_path / "diagnostic.json").read_text(encoding="utf-8"))
    diag["findings"][0]["vu_le"] = "2026-01-15"
    (tmp_path / "diagnostic.json").write_text(json.dumps(diag, ensure_ascii=False),
                                              encoding="utf-8")
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "B", "titre": "constat B, reformule", "preuve": "p2 (grep -c : 2)"}]})
    reconduit = json.loads((tmp_path / "diagnostic.json").read_text(encoding="utf-8"))["findings"][0]
    assert reconduit["vu_le"] == "2026-01-15", "la reformulation ne rajeunit pas le constat"
    assert reconduit["preuve"] == "p2 (grep -c : 2)", "mais le contenu, lui, est bien celui du jour"


def test_le_plafond_refuse_d_ecrire_et_nomme_les_constats_en_attente(tmp_path):
    """Le plafond force l'ARBITRAGE humain au lieu de provoquer un oubli : plutôt que
    d'écraser des constats que personne n'a tranchés, on refuse d'écrire ET on les nomme,
    faute de quoi le superviseur ne saurait pas quoi arbitrer."""
    _arbitrages(tmp_path)
    for cible in ("A", "B", "C", "D"):
        _write_diag(tmp_path, {"findings": [
            {"categorie": "autre", "cible": cible, "titre": f"constat {cible}", "preuve": "grep -c motif : 1"}]})
    avant = (tmp_path / "diagnostic.json").read_text(encoding="utf-8")

    out = _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "X", "titre": "x", "preuve": "grep -c motif : 1"},
        {"categorie": "autre", "cible": "Y", "titre": "y", "preuve": "grep -c motif : 1"},
    ]})
    assert out.returncode == 1
    assert "2 constat(s) neuf(s) + 4 reporte(s) = 6, maximum 5" in out.stdout
    for cible in ("A", "B", "C", "D"):
        assert f"{cible} : constat {cible}" in out.stdout, "chaque constat en attente est nommé"
    assert (tmp_path / "diagnostic.json").read_text(encoding="utf-8") == avant, \
        "un refus ne touche pas au fichier"


def test_un_diagnostic_sans_vu_le_est_date_par_son_ecriture(tmp_path):
    """Rétro-compatibilité : un diagnostic écrit avant l'existence de `vu_le` n'en porte
    pas. Sans repli sur sa date d'écriture, la comparaison `date >= ""` serait vraie pour
    n'importe quel arbitrage et refermerait en silence exactement ce qu'on veut sauver."""
    (tmp_path / "diagnostic.json").write_text(json.dumps({
        "generated": "2026-08-20T10:00:00+02:00",
        "findings": [{"categorie": "autre", "cible": "B", "titre": "ancien", "preuve": "grep -c motif : 1"}],
    }, ensure_ascii=False), encoding="utf-8")
    _arbitrages(tmp_path, {"cible": "B", "date": "2026-08-01",
                           "decision": "antérieure au constat", "source": "test"})
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "Z", "titre": "z", "preuve": "grep -c motif : 1"}]})
    assert _cibles(tmp_path) == ["Z", "B"], "l'arbitrage du 01/08 ne ferme pas un constat vu le 20/08"


def test_un_arbitrage_restreint_par_categorie_ne_ferme_pas_une_autre_categorie(tmp_path):
    """Miroir de `_couvre` côté scan : un arbitrage de *routage* ne doit pas masquer un
    constat de *vérification* sur la même cible. Les deux lectures doivent coïncider,
    sinon le scan afficherait un constat que le registre a déjà jeté."""
    _arbitrages(tmp_path)
    _write_diag(tmp_path, {"findings": [
        {"categorie": "verification-manquante", "cible": "A", "titre": "vérif absente",
         "preuve": "grep -c motif : 1"}]})
    _arbitrages(tmp_path, {"cible": "A", "date": dt.date.today().isoformat(),
                           "decision": "agent activé", "source": "test",
                           "categories": ["agent-mort"]})
    _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "W", "titre": "w", "preuve": "grep -c motif : 1"}]})
    assert _cibles(tmp_path) == ["W", "A"]


def test_un_arbitrage_pris_depuis_le_diagnostic_referme_un_re_challenge(tmp_path):
    """La boucle propose→arbitre doit se TERMINER : sans cette règle, un constat
    re-challengé restait un TODO actif jusqu'à la réécriture du diagnostic (cadence
    14 j) alors même que l'humain venait de le trancher en ajoutant un arbitrage."""
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "verification-manquante", "cible": "export-ppt-verifie",
         "re_challenge": True, "titre": "le deck a changé sans aucun rendu",
         "preuve": "commit 38a040d, pptx-verify absent depuis le 2026-07-23"},
    ]}).returncode == 0
    ancien = {"cible": "export-ppt-verifie", "decision": "rendre la référence d'abord",
              "date": "2026-07-22", "categories": ["verification-manquante"]}

    # Arbitrage ANTÉRIEUR : le re-challenge tient, le constat s'affiche.
    (tmp_path / "arbitrages.json").write_text(
        json.dumps({"arbitrages": [ancien]}, ensure_ascii=False), encoding="utf-8")
    _run(tmp_path)
    assert "1. **le deck a changé sans aucun rendu**" in (
        tmp_path / "page.md").read_text(encoding="utf-8")

    # L'humain tranche AUJOURD'HUI : le constat se referme (et reste visible comme écarté).
    aujourdhui = dt.date.today().isoformat()
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        ancien,
        {"cible": "export-ppt-verifie", "decision": "seuil objectif sur chemin de diff",
         "date": aujourdhui, "categories": ["verification-manquante"]},
    ]}, ensure_ascii=False), encoding="utf-8")
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "1. **le deck a changé sans aucun rendu**" not in page
    assert "~~le deck a changé sans aucun rendu~~" in page


def test_re_challenge_sans_cible_est_refuse(tmp_path):
    """Un re-challenge conteste un arbitrage, qui porte toujours sur une cible : sans
    cible, le champ ne veut rien dire et deviendrait un passe-droit universel."""
    out = _write_diag(tmp_path, {"findings": [
        {"categorie": "ko-repete", "titre": "t", "preuve": "grep -c motif : 1", "re_challenge": True},
    ]})
    assert out.returncode == 1 and "sans cible" in out.stdout


def test_write_diagnostic_rejette_sans_preuve_ou_categorie_inconnue(tmp_path):
    sans_preuve = _write_diag(tmp_path, {"findings": [
        {"categorie": "inefficacite", "titre": "trop de fan-out"},
    ]})
    assert sans_preuve.returncode == 1 and "preuve" in sans_preuve.stdout
    mauvaise_cat = _write_diag(tmp_path, {"findings": [
        {"categorie": "ressenti", "cible": "x", "titre": "t", "preuve": "grep -c motif : 1"},
    ]})
    assert mauvaise_cat.returncode == 1 and "categorie invalide" in mauvaise_cat.stdout
    assert not (tmp_path / "diagnostic.json").exists()


# --- Incrément C : challenge (propositions, prudence déterministe, trous, OpenHub) ---


def test_proposition_de_challenge_rendue_dans_la_page(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "agent-mort", "cible": "slide-text-polish",
         "titre": "slide-text-polish sans usage",
         "preuve": "0 invocation depuis 2026-07-15",
         "proposition": "élargir son déclencheur à toute revue de deck, sinon désinstaller"},
    ]}).returncode == 0
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "**Proposition** : élargir son déclencheur" in page


def test_prudence_deterministe_sur_echecs_repetes_et_trous_catalogue(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    echec = _run_line(resultat="echec", plan=[
        {"etape": "x", "agent": "bmad-quick-dev", "mode": "synchrone", "modele": "sonnet"}
    ])
    (tmp_path / "runs.jsonl").write_text(
        echec + echec
        + _run_line(resultat="partiel", notes="resolution: creation relecteur-pptx")
        + _run_line(resultat="partiel", notes="blocage puis resolution: creation relecteur-pptx"),
        encoding="utf-8",
    )
    _run(tmp_path)
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert {"cible": "bmad-quick-dev",
            "raison": "échecs répétés en orchestration (2/2 runs)"} in hints["prudence"]
    assert hints["trous_catalogue"] == [{"resolution": "creation", "nom": "relecteur-pptx", "n": 2}]
    # Trou récurrent (≥2) : remonté en TODO déterministe.
    assert "Trou récurrent du catalogue" in (tmp_path / "page.md").read_text(encoding="utf-8")


def test_diagnostic_perime_par_activite_meme_recent(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    assert _write_diag(tmp_path, {"findings": [
        {"categorie": "autre", "cible": "x", "titre": "t", "preuve": "grep -c motif : 1"},
    ]}).returncode == 0
    # 3 runs postérieurs au diagnostic : périmé malgré une date récente.
    futur = "2099-01-01T00:00:00+00:00"
    (tmp_path / "runs.jsonl").write_text(3 * _run_line(ts=futur), encoding="utf-8")
    result = _run(tmp_path)
    assert "a lancer ou perime" in result.stdout
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert hints["diagnostic_a_jour"] is False


def test_couverture_openhub_optionnelle(tmp_path):
    import sqlite3

    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")
    # Sans base : aucune section, le scan ne bronche pas (déjà couvert par les tests amont).
    _run(tmp_path)
    assert "OpenHub" not in (tmp_path / "page.md").read_text(encoding="utf-8")
    # Avec une base agent_results : section rendue, réels vs simulés distingués.
    db = tmp_path / "app.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE agent_results (agent_label TEXT, runtime_available INT, created_at TEXT)")
    con.executemany("INSERT INTO agent_results VALUES (?, ?, ?)", [
        ("Auditeur", 0, "2026-07-10T10:00:00"),
        ("Auditeur", 1, "2026-07-12T10:00:00"),
    ])
    con.commit()
    con.close()
    env_db = {"AGENT_SUPERVISION_OPENHUB_DB": str(db)}
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={**_env(tmp_path), **env_db}, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "## Agents OpenHub (app)" in page
    assert "1 réel(s), 1 simulé(s)" in page and "`Auditeur` ×2" in page


# --- Arbitrages : boucle propose→arbitre bouclée (décisions humaines qui closent un TODO) ---


def test_arbitrages_closent_les_todos_et_restent_affiches(tmp_path):
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "s1.jsonl").write_text(_line(skill="run-dev-server"), encoding="utf-8")

    # Sans arbitrage : les constats d'usage nagguent (skills BMAD réels du repo, 0 invocation).
    # Le canon du 2026-09-11 a SCINDÉ ce constat en deux : les shims que BMAD déclare
    # lui-même dépréciés sortent dans un TODO à part (« Désinstaller les shims BMAD
    # dépréciés »), le reste devient « Élaguer les skills BMAD : N/M » — le libellé
    # « Trier » ne sort plus que si AUCUN BMAD n'est déprécié, ce qui n'est plus le cas
    # ici (21 dépréciés sur 50 installés). C'est le TODO d'USAGE qu'on suit ci-dessous.
    _run(tmp_path)
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "Élaguer les skills BMAD" in page
    assert "Arbitrages enregistrés" not in page

    # Avec arbitrages : le TODO correspondant disparaît, la décision reste visible
    # (page + bloc HTML) et part dans routing-hints.json pour l'orchestrateur.
    (tmp_path / "arbitrages.json").write_text(json.dumps({"arbitrages": [
        {"cible": "famille:BMAD", "decision": "tri exécuté le 2026-07-18", "date": "2026-07-18"},
        # Exemple = un skill projet SANS dossier scripts/ et non cité par un agent :
        # non_invocation_skills (enh. A du canon) reclasse tout skill « bibliothèque »
        # (avec scripts/ ou cité par chemin) hors des « jamais utilisés ». Il faut donc
        # un vrai « jamais utilisé » pour tester la fermeture de TODO par arbitrage.
        {"cible": "priority-matrix", "decision": "conservée — outil de cadrage utile", "date": "2026-07-18"},
        {"cible": "sans-decision"},  # entrée invalide : ignorée, jamais bloquante
    ]}, ensure_ascii=False), encoding="utf-8")
    html = tmp_path / "wiki.html"
    html.write_text(
        "<!-- TODO-AGENTS-HTML:START -->x<!-- TODO-AGENTS-HTML:END -->", encoding="utf-8"
    )
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    page = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "Élaguer les skills BMAD" not in page
    assert "Trier les skills BMAD" not in page
    # …mais la proposition de désinstaller les shims DÉPRÉCIÉS survit, et c'est
    # délibéré : elle ne repose pas sur notre mesure d'usage mais sur la `description`
    # que BMAD publie lui-même. Un arbitrage « famille:BMAD » porte sur l'usage, il ne
    # peut pas trancher une déprécation décidée par l'éditeur.
    assert "Désinstaller les shims BMAD dépréciés" in page
    assert "## Arbitrages enregistrés" in page
    assert "tri exécuté le 2026-07-18" in page
    # La skill arbitrée sort de la ligne TODO « Skills projet sans usage »…
    todo_projet = [l for l in page.splitlines() if "Skills projet sans usage" in l]
    assert all("priority-matrix" not in l for l in todo_projet)
    # …mais l'usage réel reste mesuré : toujours listée en « Jamais utilisés ».
    assert page.count("priority-matrix") >= 2  # section jamais-utilisés + section arbitrages
    assert "Arbitrages enregistrés" in html.read_text(encoding="utf-8")
    hints = json.loads((tmp_path / "routing-hints.json").read_text(encoding="utf-8"))
    assert [a["cible"] for a in hints["arbitrages"]] == ["famille:BMAD", "priority-matrix"]
    assert "priority-matrix" in hints["jamais_utilises"]


def test_runs_a_solder_signale_les_attentes_de_plus_de_24h():
    """Canon synchronisé le 2026-07-29 (constat interaction VSCode2 : 2 runs
    en-attente-validation oubliés 4 j et 1 j, le lot précédent soldé seulement
    sur relance explicite) : seuls les runs en attente depuis plus de
    RUN_A_SOLDER_H heures sont signalés au démarrage, du plus vieux au plus
    récent — un run frais attend sa validation dans la conversation en cours,
    le signaler ne ferait que du bruit. Un ts illisible n'échoue jamais."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("scan_canon", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    maintenant = dt.datetime(2026, 7, 29, 12, 0, tzinfo=dt.timezone.utc)
    runs = [
        {"resultat": "en-attente-validation", "ts": "2026-07-29T10:00:00+00:00",
         "demande": "frais (2 h) : pas encore un oubli"},
        {"resultat": "en-attente-validation", "ts": "2026-07-25T12:00:00+00:00",
         "demande": "vieux run"},
        {"resultat": "en-attente-validation", "ts": "2026-07-28T12:00:00+00:00",
         "demande": "un jour"},
        {"resultat": "succes", "ts": "2026-07-20T12:00:00+00:00", "demande": "termine"},
        {"resultat": "en-attente-validation", "ts": "pas-une-date", "demande": "invalide"},
    ]
    ouverts = mod.runs_a_solder(runs, maintenant=maintenant)
    assert [r["demande"] for r in ouverts] == ["vieux run", "un jour"]
    assert ouverts[0]["heures"] == 96  # tri du plus vieux au plus récent, âge exact


# --- Backlog de revue : compteur déterministe de .claude/triage (2026-09-02) ---


def _triage(tmp_path, nom, contenu):
    d = tmp_path / "triage"
    d.mkdir(exist_ok=True)
    (d / nom).write_text(contenu, encoding="utf-8")
    return d


def _compter(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("compter_triage", COMPTER_TRIAGE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.mesurer(str(tmp_path / "triage"))


def test_le_compteur_de_triage_separe_ouverts_et_clos(tmp_path):
    """La mesure qui manquait : une revue facturée dont les constats ne sont ni corrigés
    ni arbitrés est une dépense sans achat, et rien ne la voyait."""
    _triage(tmp_path, "2026-08-31-revue.md", (
        "| id | titre | statut |\n"
        "| --- | --- | --- |\n"
        "| B1 | un bloquant | **corrigé** (abc1234) |\n"
        "| F1 | un mineur | differe |\n"
        "| F2 | un autre | différé — portée réduite |\n"
        "| F3 | à moitié | **partiel** (2 écrans sur 3) |\n"
    ))
    m = _compter(tmp_path)
    assert m["total"]["corrige"] == 1
    assert m["total"]["differe"] == 2, "les deux graphies, accentuée ou non, comptent"
    assert m["total"]["partiel"] == 1
    assert m["ouverts"] == 3, "differe + partiel restent ouverts ; corrige non"


def test_le_compteur_signale_les_lignes_sans_statut_au_lieu_de_les_ignorer(tmp_path):
    """C'est la raison MESURÉE pour laquelle personne ne comptait ce backlog : les
    fichiers de triage n'avaient pas de structure commune. Un compteur qui les ignorerait
    en silence rendrait « 0 constat ouvert » sur un fichier qui en porte dix-huit."""
    _triage(tmp_path, "2026-09-02-revue.md", (
        "| id | Fichier | Constat |\n"
        "| --- | --- | --- |\n"
        "| MID-NEG | interviews.py:1824 | ouvre la route aux id négatifs |\n"
        "| CHURN | interviews.py:15 | mêle isort et correctif |\n"
    ))
    m = _compter(tmp_path)
    assert m["ouverts"] == 0
    assert m["total"]["sans_statut"] == 2, "signalées, donc corrigeables"


def test_le_compteur_date_le_plus_ancien_backlog_encore_ouvert(tmp_path):
    """Un backlog de 3 jours et un backlog de 3 mois ne disent pas la même chose. Un
    fichier entièrement soldé ne doit PAS vieillir le compteur."""
    _triage(tmp_path, "2026-01-01-vieille-revue-soldee.md", (
        "| id | statut |\n| --- | --- |\n| A1 | corrigé |\n"))
    _triage(tmp_path, "2026-08-20-revue-ouverte.md", (
        "| id | statut |\n| --- | --- |\n| B1 | differe |\n"))
    m = _compter(tmp_path)
    assert m["plus_ancien"] == "2026-08-20-revue-ouverte.md"
    assert m["age_jours"] == (dt.date.today() - dt.date(2026, 8, 20)).days


def test_le_compteur_ne_prend_ni_entetes_ni_separateurs_pour_des_constats(tmp_path):
    _triage(tmp_path, "2026-09-02-revue.md", (
        "| id | sév. | statut |\n"
        "| --- | :---: | --- |\n"
        "| B1 | bloquant | differe |\n"
    ))
    m = _compter(tmp_path)
    assert m["ouverts"] == 1 and m["total"]["sans_statut"] == 0
