"""Tests de l'orchestrateur — étage O-A (journal log_run.py + hook orchestrator_gate.py)
et étage O-B (playbooks + générateur cycle-produit-bmad).

Scripts exercés en subprocess ; le journal est redirigé vers un chemin temporaire par env.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOG_RUN = ROOT / ".claude" / "orchestration" / "log_run.py"
GATE = ROOT / ".claude" / "hooks" / "orchestrator_gate.py"
PLAYBOOKS_DIR = ROOT / ".claude" / "orchestration" / "playbooks"
GEN_BMAD = ROOT / ".claude" / "orchestration" / "generate_bmad_playbook.py"


def _extract_playbook_json(path):
    """Récupère l'unique bloc ```json d'un fichier playbook."""
    m = re.search(r"```json\n(.*?)\n```", path.read_text(encoding="utf-8"), re.DOTALL)
    assert m, f"pas de bloc json dans {path.name}"
    return json.loads(m.group(1))


def _playbook_files():
    return sorted(p for p in PLAYBOOKS_DIR.glob("*.md") if p.name != "FORMAT.md")


def _log_run(tmp_path, payload, via_stdin=False, bom=False, extra=()):
    env = dict(os.environ, AGENT_ORCHESTRATION_RUNS=str(tmp_path / "runs.jsonl"))
    raw = json.dumps(payload, ensure_ascii=False)
    if bom:  # un pipe PowerShell 5.1 préfixe un BOM UTF-8 au stdin
        raw = "﻿" + raw
    args = [sys.executable, str(LOG_RUN)] + ([] if via_stdin else [raw]) + list(extra)
    return subprocess.run(
        args, input=raw if via_stdin else None,
        env=env, capture_output=True, text=True, timeout=30, encoding="utf-8",
    )


def _gate(prompt):
    return subprocess.run(
        [sys.executable, str(GATE)],
        input=json.dumps({"prompt": prompt}),
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )


def test_log_run_appends_valid_run_with_ts(tmp_path):
    payload = {
        "demande": "revue design parallèle",
        "qualification": "orchestre",
        "plan": [{"etape": "revue", "agent": "Explore", "mode": "parallele", "modele": "haiku"}],
        "resultat": "succes",
        "reprises": 0,
        "notes": "pytest 3 passed",  # preuve de verification exigee par le canon du 2026-10-22
        # Depuis le canon du 2026-09-11, un `succes` orchestré SANS trace de revue
        # d'incrément est refusé (cf. test dédié plus bas). Ce test-ci porte sur
        # l'append et l'horodatage, pas sur ce garde-fou : la dérogation motivée le
        # neutralise sans toucher au reste du payload (même geste que le hub dans
        # `tests/test_garde_fous_ecriture.py`). Une étape revue-increment au plan
        # ferait mentir l'assertion « 1 etape(s) » juste en dessous.
        "derogation_revue": "test d'append : ce run n'est pas un increment livre",
        # Canon du 2026-09-19 (`verifier_validation_utilisateur`) : `livrable_utilisateur`
        # est devenu OBLIGATOIRE a l'append sur tout `succes`. Motif du durcissement :
        # 194 runs journalises `succes` sans jamais declarer si un humain consommait un
        # artefact — la regle R5 disait quoi ECRIRE sans qu'aucun controle ne l'exige.
        # Un `false` nu etant la case a cocher qui desarme la garde, le motif est exige
        # avec lui. Ce run de test n'ouvre aucun artefact : `false` + motif.
        "livrable_utilisateur": False,
        "livrable_utilisateur_motif": "test d'append : aucun artefact ouvert par un humain",
    }
    result = _log_run(tmp_path, payload)
    assert result.returncode == 0, result.stderr
    assert "1 etape(s)" in result.stdout
    lines = (tmp_path / "runs.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    run = json.loads(lines[0])
    assert run["demande"] == "revue design parallèle"
    assert run["ts"]  # ajouté automatiquement

    # Deuxième run via stdin : append, pas d'écrasement.
    result = _log_run(tmp_path, payload, via_stdin=True)
    assert result.returncode == 0
    assert len((tmp_path / "runs.jsonl").read_text(encoding="utf-8").strip().splitlines()) == 2


def test_log_run_rejects_missing_fields_and_bad_qualification(tmp_path):
    assert _log_run(tmp_path, {"qualification": "orchestre"}).returncode == 1
    assert _log_run(tmp_path, {"demande": "x", "qualification": "nimporte"}).returncode == 1
    assert not (tmp_path / "runs.jsonl").exists()


def test_log_run_avertit_succes_sur_livrable_utilisateur_sans_validation(tmp_path):
    """Garde-fou « en-attente-validation » (diagnostic superviseur 2026-07-23,
    arbitré : 0/47 runs l'utilisaient) : un `succes` dont la demande/notes parlent
    d'un livrable utilisateur (deck/slide/écran/export) sans mention « validé par
    l'utilisateur » imprime un AVERTISSEMENT — non bloquant, le run est journalisé."""
    base = {"demande": "refonte du deck de restitution", "qualification": "orchestre",
            "resultat": "succes", "reprises": 0,
            "notes": "pytest 3 passed",  # preuve de verification exigee par le canon du 2026-10-22
            # Garde-fou revue-increment neutralisé : il est ORTHOGONAL à celui-ci et,
            # depuis le canon du 2026-09-11, il refuse au lieu d'avertir — sans cette
            # dérogation le run n'atteindrait même pas le contrôle de validation.
            "derogation_revue": "test du garde-fou validation, pas de la revue",
            # Canon du 2026-09-19 : la DECLARATION `livrable_utilisateur` est un refus
            # mecanique, l'AVERTISSEMENT heuristique teste ici en reste distinct et non
            # bloquant. On declare donc `false` + motif pour franchir le refus et prouver
            # que l'heuristique (« deck » dans la demande) continue d'avertir par
            # elle-meme : les deux gardes ne se sont pas fondues l'une dans l'autre.
            "livrable_utilisateur": False,
            "livrable_utilisateur_motif": "run de test, aucun artefact ouvert"}
    r = _log_run(tmp_path, base)
    assert r.returncode == 0, r.stderr  # non bloquant
    assert "AVERTISSEMENT" in r.stdout and "en-attente-validation" in r.stdout
    assert len((tmp_path / "runs.jsonl").read_text(encoding="utf-8").strip().splitlines()) == 1

    # Avec validation notée -> l'avertissement VALIDATION se tait (celui sur
    # l'étape revue-increment, orthogonal, est testé séparément ci-dessous —
    # d'où l'assertion sur le message précis, pas sur « AVERTISSEMENT »).
    ok = dict(base, notes="pytest 3 passed ; rendu final validé par l'utilisateur sur l'artefact exact")
    r2 = _log_run(tmp_path, ok)
    assert r2.returncode == 0 and "sans mention de validation" not in r2.stdout

    # en-attente-validation -> pas d'avertissement (c'est le statut attendu).
    att = dict(base, resultat="en-attente-validation")
    r3 = _log_run(tmp_path, att)
    assert r3.returncode == 0 and "AVERTISSEMENT" not in r3.stdout

    # succes sans livrable utilisateur (outillage) -> silencieux côté validation.
    outil = {"demande": "refactor du journal d'orchestration", "qualification": "orchestre",
             "resultat": "succes", "notes": "pytest 3 passed",
             "derogation_revue": "test du garde-fou validation, pas de la revue",
             "livrable_utilisateur": False,
             "livrable_utilisateur_motif": "outillage interne, aucun artefact humain"}
    r4 = _log_run(tmp_path, outil)
    assert r4.returncode == 0 and "sans mention de validation" not in r4.stdout


def _lignes_journal(tmp_path):
    p = tmp_path / "runs.jsonl"
    if not p.exists():
        return []
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_log_run_refuse_succes_sans_etape_revue_increment(tmp_path):
    """Garde-fou « revue-increment », DURCI par le canon du 2026-09-11.

    Il avertissait sans bloquer depuis le 2026-07-29 (ce que la version
    précédente de ce test encodait). Le hub a mesuré le résultat de cet
    avertissement sur 43 jours — 51 des 74 runs éligibles avertis, ZÉRO refusé
    (finding `VScode5:revue-obligatoire-sautee-sept-runs-sur-dix`) — et a
    converti le print en REFUS franchissable par motif explicite. Un
    avertissement ignoré 51 fois de suite n'est plus un garde-fou.

    Trois échappatoires, et trois seulement : étape revue-increment au plan,
    trace dans les notes (revue de campagne couvrant plusieurs runs), ou champ
    `derogation_revue` NON VIDE. Le point qui compte autant que le code de
    retour : un run refusé n'écrit RIEN dans le journal.

    Le canon du 2026-09-19 a ajouté un refus EN AMONT de celui-ci
    (`verifier_validation_utilisateur` : `livrable_utilisateur` obligatoire, contrôlé
    avant `verifier_revue_increment` pour qu'un run muet sur son livrable soit nommé
    pour ce qu'il est plutôt que renvoyé vers la boucle de revue). Le payload déclare
    donc `false` + motif : sans cela on ne testerait plus la revue mais la quittance."""
    base = {"demande": "refactor du journal d'orchestration", "qualification": "orchestre",
            "resultat": "succes", "plan": [{"etape": "implementation", "agent": "claude"}],
            "notes": "pytest 3 passed",  # preuve de verification exigee par le canon du 2026-10-22
            "livrable_utilisateur": False,
            "livrable_utilisateur_motif": "outillage interne, aucun artefact humain"}
    r = _log_run(tmp_path, base)
    assert r.returncode == 1, r.stdout  # bloquant depuis le canon 2026-09-11
    assert "sans etape terminale" in r.stdout
    assert _lignes_journal(tmp_path) == [], "un run refuse ne doit rien journaliser"

    # Échappatoire 1 — étape revue-increment au plan.
    au_plan = dict(base, plan=base["plan"] + [{"etape": "revue-increment", "agent": "revue-increment"}])
    r = _log_run(tmp_path, au_plan)
    assert r.returncode == 0 and "sans etape terminale" not in r.stdout
    assert len(_lignes_journal(tmp_path)) == 1

    # Échappatoire 2 — trace dans les notes (revue de campagne en fin de séance).
    en_notes = dict(base, notes="pytest 3 passed ; couvert par la revue-increment de fin de seance")
    r = _log_run(tmp_path, en_notes)
    assert r.returncode == 0 and "sans etape terminale" not in r.stdout
    assert len(_lignes_journal(tmp_path)) == 2

    # Échappatoire 3 — dérogation motivée explicite.
    derogation = dict(base, derogation_revue="correctif d'un commentaire, aucun code touche")
    r = _log_run(tmp_path, derogation)
    assert r.returncode == 0 and "sans etape terminale" not in r.stdout
    assert len(_lignes_journal(tmp_path)) == 3

    # …mais un champ PRÉSENT ET VIDE n'est pas un motif : ce serait rendre le refus
    # franchissable par une clé vide, donc par accident.
    vide = dict(base, derogation_revue="   ")
    r = _log_run(tmp_path, vide)
    assert r.returncode == 1 and "sans etape terminale" in r.stdout
    assert len(_lignes_journal(tmp_path)) == 3, "rien de neuf apres un refus"

    # Pas un succes -> passe (on n'exige pas la revue d'un run avorté), et R5
    # l'exige : un run raté doit rester journalisable.
    partiel = dict(base, resultat="partiel")
    r = _log_run(tmp_path, partiel, extra=("--cause-partiel", "budget"))  # cause exigee par le canon du 2026-11-16
    assert r.returncode == 0 and "sans etape terminale" not in r.stdout
    assert len(_lignes_journal(tmp_path)) == 4


def test_log_run_stdin_tolere_le_bom_powershell(tmp_path):
    """Régression 2026-07-23 : un pipe PowerShell 5.1 ('…' | py log_run.py) préfixe
    un BOM UTF-8 au stdin — le reconfigure(encoding=utf-8) strict le rejetait
    (« JSON invalide : Unexpected UTF-8 BOM »). stdin est désormais utf-8-sig ;
    sans BOM le comportement est identique (utf-8-sig == utf-8)."""
    payload = {"demande": "run journalisé via pipe PowerShell — accents intacts",
               "qualification": "orchestre", "resultat": "succes",
               "notes": "pytest 3 passed",  # preuve de verification exigee par le canon du 2026-10-22
               # Garde-fou revue-increment neutralisé : ce test porte sur le BOM.
               "derogation_revue": "test d'encodage stdin, pas un increment livre",
               # Canon du 2026-09-19 : `livrable_utilisateur` obligatoire sur tout
               # `succes` a l'append (194 runs ecrits sans cette declaration). Neutralise
               # ici par `false` + motif : ce test porte sur le BOM, pas sur la quittance.
               "livrable_utilisateur": False,
               "livrable_utilisateur_motif": "test d'encodage, aucun artefact humain"}
    r = _log_run(tmp_path, payload, via_stdin=True, bom=True)
    assert r.returncode == 0, r.stderr
    ligne = json.loads(
        (tmp_path / "runs.jsonl").read_text(encoding="utf-8").strip()
    )
    assert ligne["demande"] == payload["demande"]  # accents non mojibakés, BOM absorbé


def test_gate_injects_grid_except_for_slash_commands():
    result = _gate("corrige le bug d'export PPT et vérifie le rendu")
    assert result.returncode == 0
    assert "agent-orchestrator" in result.stdout

    result = _gate("/code-review high")
    assert result.returncode == 0
    assert result.stdout.strip() == ""


# --- Étage O-B : playbooks + générateur ---------------------------------------

VALID_MODES = {"cascade", "parallele", "asynchrone"}
VALID_STATUTS = {"eprouve", "jamais-joue"}
VALID_CONTRAT_TYPES = {"deterministe", "reel", "llm"}


@pytest.mark.parametrize("path", _playbook_files(), ids=lambda p: p.stem)
def test_playbook_structure_valide(path):
    pb = _extract_playbook_json(path)
    assert pb["nom"] == path.stem, "le nom du playbook doit être le nom du fichier"
    assert pb["statut"] in VALID_STATUTS
    assert pb["etapes"], "un playbook a au moins une étape"
    ids = [e["id"] for e in pb["etapes"]]
    assert len(ids) == len(set(ids)), "ids d'étape uniques"
    for e in pb["etapes"]:
        assert e["mode"] in VALID_MODES
        assert e["contrat"]["type"] in VALID_CONTRAT_TYPES
        assert e["contrat"].get("critere")
        # Une étape parallèle borne son fan-out (garde-fou §5). Exception : une
        # étape de SALLE (agent « salle <nom> … ») borne ses voix dans le manifeste
        # de la salle (_bmad/custom/bmad-party-mode.toml), pas dans le playbook —
        # canon dev-verifie du hub adopté le 2026-11-06 (arbitrage utilisateur).
        if e["mode"] == "parallele" and not e["agent"].startswith("salle "):
            assert 1 <= e.get("fan_out_max", 0) <= 4


def test_playbook_source_genere_marque_le_script():
    """Un playbook généré déclare sa source (garde-fou 'ne pas éditer à la main')."""
    pb = _extract_playbook_json(PLAYBOOKS_DIR / "cycle-produit-bmad.md")
    assert pb["source"].startswith("genere:")


def test_playbooks_de_dev_se_terminent_par_revue_increment():
    """Leçon superviseur rendue structurelle : la DoD clôt tout playbook de dev.

    Invariant PRÉCISÉ le 2026-07-27 (arbitrage utilisateur, constats superviseur
    prio 4 et 2) : `revue-increment` reste la dernière étape de REVUE, mais une
    étape de commit/journal peut la suivre — le journal s'accroche désormais au
    commit, pas à la fin de séance. Ce qui doit rester vrai est que **rien
    d'autre qu'un commit** ne passe après la definition-of-done : sinon le gate
    cesserait d'être un gate.
    """
    for name in ("dev-verifie", "export-ppt-verifie", "cycle-produit-bmad"):
        pb = _extract_playbook_json(PLAYBOOKS_DIR / f"{name}.md")
        ids = [e["id"] for e in pb["etapes"]]
        assert "revue-increment" in ids, f"{name} : pas de DoD"
        index = ids.index("revue-increment")
        assert "revue-increment" in pb["etapes"][index]["agent"], f"{name} : DoD sans la skill"
        # Checkpoint sur la DoD elle-même = garde-fou commit — sauf dev-verifie,
        # dont le canon du hub (adopté le 2026-11-06, arbitrage utilisateur) porte
        # le gate de commit sur `revue-finale`/`relecture-adverse`/`revue-avant-fusion`
        # (vérifié par test_dev_verifie_revoit_avant_de_committer).
        if name != "dev-verifie":
            assert pb["etapes"][index]["checkpoint"]
        # Après elle, uniquement du commit/journal — jamais une étape qui
        # produirait du code non revu.
        for etape in pb["etapes"][index + 1:]:
            assert etape["id"] in ("commit-et-journal",), (
                f"{name} : « {etape['id']} » passe APRÈS la definition-of-done"
            )


def test_dev_verifie_revoit_avant_de_committer():
    """Constat superviseur prio 4 du 2026-07-27 : 12 fichiers produit ont été
    poussés PUIS revus. Une revue adversariale jouée après le commit ne protège
    plus rien — l'étape doit précéder la DoD et porter un checkpoint bloquant."""
    pb = _extract_playbook_json(PLAYBOOKS_DIR / "dev-verifie.md")
    ids = [e["id"] for e in pb["etapes"]]
    # Canon du hub adopté le 2026-11-06 (arbitrage utilisateur) : l'ancienne
    # `revue-adversariale` s'appelle `relecture-adverse`, suivie de la revue
    # adverse avant fusion ; `autorisation-sous-agents` et `commit-et-journal`
    # n'existent plus. Reste invariant : revue de code en salle, puis les deux
    # relectures adverses, toutes bloquantes, AVANT la DoD et l'implémentation
    # en amont de toutes.
    for etape in ("revue-finale", "relecture-adverse", "revue-avant-fusion"):
        assert etape in ids, etape
        assert ids.index("implementation") < ids.index(etape) < ids.index("revue-increment")
        assert pb["etapes"][ids.index(etape)]["checkpoint"], f"{etape} doit bloquer le commit"
    assert ids.index("relecture-adverse") < ids.index("revue-avant-fusion")
    assert ids[-1] == "revue-increment"


def test_generateur_bmad_est_deterministe_et_synchro(tmp_path):
    """Regénérer produit exactement le .md versionné (sinon il a dérivé)."""
    out = tmp_path / "cycle-produit-bmad.md"
    env = dict(os.environ, PLAYBOOK_OUT=str(out))
    result = subprocess.run(
        [sys.executable, str(GEN_BMAD)],
        env=env, capture_output=True, text=True, timeout=60, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    versionne = (PLAYBOOKS_DIR / "cycle-produit-bmad.md").read_text(encoding="utf-8")
    assert out.read_text(encoding="utf-8") == versionne, (
        "le playbook BMAD versionné a dérivé du générateur — regénérer et committer"
    )


def test_generateur_bmad_resout_le_dag(tmp_path):
    """Sélection = required + fermeture des preceded-by ; ordre par phase."""
    out = tmp_path / "cycle-produit-bmad.md"
    subprocess.run(
        [sys.executable, str(GEN_BMAD)],
        env=dict(os.environ, PLAYBOOK_OUT=str(out)),
        capture_output=True, text=True, timeout=60, encoding="utf-8",
    )
    pb = _extract_playbook_json(out)
    agents = [e["agent"] for e in pb["etapes"]]
    # Le brief (preceded-by de la PRD) est tiré même s'il n'est pas required.
    assert "bmad-product-brief" in agents
    # Le cycle story est complet et code-review (EXTRA) présent. bmad-build
    # est le nom canonique depuis BMAD v6.12 (bmad-dev-story est un shim
    # deprecie qui redirige dessus, migration 2026-09-07).
    for expected in ("bmad-prd", "bmad-architecture", "bmad-build", "bmad-code-review"):
        assert expected in agents
    # bmad-ux (ni required ni preceded d'un required) est exclu.
    assert "bmad-ux" not in agents


# --- Extension O-C : inventaire git des agents (présents + supprimés) ---

INVENTORY = ROOT / ".claude" / "orchestration" / "git_agents_inventory.py"


@pytest.fixture
def tmp_path(tmp_path_git):
    """`git init` dans le `tmp_path` de pytest échoue quand la suite tourne
    élevée (ACL restrictive de `mode=0o700` sous Python 3.13+) — cf. conftest."""
    return tmp_path_git


def _git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=30
    )


def _repo_avec_agent_supprime(tmp_path):
    """Petit dépôt : une skill présente, un agent supprimé, un .md hors périmètre."""
    repo = tmp_path / "repo"
    (repo / ".claude" / "skills" / "ma-skill").mkdir(parents=True)
    (repo / ".claude" / "skills" / "ma-skill" / "SKILL.md").write_text(
        "---\nname: ma-skill\n---\n", encoding="utf-8"
    )
    (repo / ".opencode" / "agents").mkdir(parents=True)
    (repo / ".opencode" / "agents" / "relecteur.md").write_text("# relecteur\n", encoding="utf-8")
    (repo / "notes.md").write_text("pas un agent\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.local")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "ajout agents")
    _git(repo, "rm", "-q", ".opencode/agents/relecteur.md")
    _git(repo, "commit", "-qm", "retire relecteur")
    return repo


def _inventaire(repo, *args):
    return subprocess.run(
        [sys.executable, str(INVENTORY), *args],
        env=dict(os.environ, AGENT_INVENTORY_REPO=str(repo)),
        capture_output=True, text=True, timeout=60, encoding="utf-8",
    )


def test_inventaire_git_classe_presents_et_supprimes(tmp_path):
    repo = _repo_avec_agent_supprime(tmp_path)
    out = _inventaire(repo, "--json")
    assert out.returncode == 0, out.stderr
    inv = json.loads(out.stdout)
    # Présent : la skill, et seulement elle (notes.md hors périmètre).
    assert [(e["nom"], e["type"], e["famille"]) for e in inv["presents"]] == [
        ("ma-skill", "skill", "claude")
    ]
    # Supprimé : l'agent, avec commit de suppression et commande de restauration qui marche.
    (s,) = inv["supprimes"]
    assert (s["nom"], s["type"], s["famille"]) == ("relecteur", "agent", "opencode")
    assert s["sujet"] == "retire relecteur"
    assert s["restaurer"] == f"git show {s['commit']}^:.opencode/agents/relecteur.md"
    restored = subprocess.run(
        ["git", "-C", str(repo), "show", f"{s['commit']}^:.opencode/agents/relecteur.md"],
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )
    assert restored.returncode == 0 and "# relecteur" in restored.stdout


def test_inventaire_git_ignore_les_recrees_et_rend_du_markdown(tmp_path):
    repo = _repo_avec_agent_supprime(tmp_path)
    # Agent recréé après suppression : présent, donc plus listé en supprimé.
    # (git rm a aussi retiré le dossier devenu vide — le recréer.)
    (repo / ".opencode" / "agents").mkdir(parents=True, exist_ok=True)
    (repo / ".opencode" / "agents" / "relecteur.md").write_text("# relecteur v2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "recree relecteur")
    inv = json.loads(_inventaire(repo, "--json").stdout)
    assert [e["nom"] for e in inv["supprimes"]] == []
    assert sorted(e["nom"] for e in inv["presents"]) == ["ma-skill", "relecteur"]
    # Rendu par défaut : markdown lisible avec les deux sections.
    md = _inventaire(repo).stdout
    assert "## Présents" in md and "## Supprimés" in md and "Aucun." in md
