"""Mesure la qualite des constats du superviseur contre un jeu de reference.

POURQUOI CE SCRIPT EXISTE : le hub porte ~2000 tests sur ses scripts
deterministes et, jusqu'a ce jour, ZERO mesure sur ses etages LLM. Objectif du
document source (« Principes pour une usine Agentic AI performante », § 8) :
« un systeme dans lequel on peut demontrer qu'une modification ameliore
statistiquement le resultat ». On ne peut pas demontrer sans jeu de reference.

CE QU'IL MESURE : sur des constats PASSES qui portent un verdict humain
trace, la part de ceux qui etaient
  - `non-fonde`        : le constat affirmait un fait faux (premisse fausse,
                         chemin absent du code, deux fichiers distincts pris
                         pour deux copies) ;
  - `deja-resolu`      : le constat decrivait un etat revolu — vrai la veille,
                         faux au moment de l'ecriture (categorie d'erreur a
                         part entiere, cf. R1 du CLAUDE.md) ;
  - `fonde-et-corrige` : le constat disait vrai et a ete corrige ;
  - `refuse-par-choix` : le constat disait vrai, l'humain a decide de ne rien
                         faire. CE N'EST PAS UNE ERREUR DU SUPERVISEUR, donc
                         cette classe est HORS du denominateur des taux.

CE QU'IL NE MESURE PAS : voir docs/wiki/technical/evaluation-superviseur.md.
En deux mots : pas l'utilite d'un constat fonde. Les FAUX NEGATIFS (defaut reel
non emis) sont mesures depuis le 2026-12-08 mais seulement ceux deja decouverts :
`faux-negatif` est un PLANCHER biaise, jamais un rappel. Chaque taux porte son
intervalle de Wilson (celui de scripts/evaluation_agentic.py, reutilise).

Usage :
  py .claude/supervision/evaluation/evaluer_constats.py [--json]
  py .claude/supervision/evaluation/evaluer_constats.py --cible .claude/audits/VSCode.json
  py .claude/supervision/evaluation/evaluer_constats.py --jeu <autre.jsonl>

`--repeter` est REFUSE (code 2) : voir REFUS_REPETER plus bas.

Le jeu ne s'enrichit JAMAIS a la main : `ajouter_cas.py` est le seul ecrivain
(meme regle que arbitrages.json / runs.jsonl).

Env (tests) : AGENT_EVAL_JEU — chemin du jeu a lire.
"""

from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
JEU_DEFAUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "jeu_reference.jsonl")

# Vocabulaire ferme. Ajouter une classe ici sans y toucher dans ajouter_cas.py
# ferait entrer dans le jeu des lignes que la mesure ignorerait en silence :
# ajouter_cas importe CETTE constante, il n'en garde pas de copie.
CLASSES = ("fonde-et-corrige", "non-fonde", "deja-resolu", "refuse-par-choix",
           "faux-negatif")

# Classes HORS du denominateur de precision (taux non-fonde / deja-resolu, portes
# par les constats EMIS). refuse-par-choix : constat vrai, refus assume.
# faux-negatif : defaut reel que le superviseur n'a PAS emis -- ce n'est pas un
# constat, il ne peut pas etre compte parmi ceux dont on mesure la precision.
HORS_PRECISION = ("refuse-par-choix", "faux-negatif")

# Defauts reels connus = ceux attrapes (constat vrai : corrige ou refuse par choix)
# + ceux rates. Le taux de faux negatifs est rate / connus : un PLANCHER biaise
# (on ne connait que les rates decouverts), jamais un rappel.
# Classes d'un constat EMIS (ce que le second juge doit trancher).
CLASSES_EMISES = tuple(k for k in CLASSES if k != "faux-negatif")

CLASSES_ATTRAPEES = ("fonde-et-corrige", "refuse-par-choix")

# Classes qui imputent une ERREUR au superviseur. Un refus assume n'en est pas
# une : l'humain a arbitre contre un constat vrai (R4).
CLASSES_ERREUR = ("non-fonde", "deja-resolu")

DIMENSIONS_AUDIT = ("robustesse", "performance", "risque_technique", "securite")

# --- Pourquoi `--repeter` est REFUSE ici, et pas implemente ------------------
# La veille du 2026-09-20 (« Success^k et surface de fiabilite multi-dimensionnelle »,
# [S3] survey ACL 2026 relu par les pairs, [S4] ReliabilityBench preprint : 96,9 %
# -> 88,1 % sous perturbation) inscrit l'action « ajouter a evaluer_constats.py une
# option --repeter N ... publier le success^5 ». Cette action est MAL POSEE, et la
# suivre aurait fabrique le garde-fou vert par construction que ce hub traque.
#
# Ce script ne fait tourner AUCUN modele. Il lit un JSONL fige de verdicts HUMAINS et
# compte. Mesure du 2026-09-20 : cinq executions de `--json`, empreintes SHA-256
# identiques (a14aadb7253a0156). Un `success^5` publie ici vaudrait donc 100 %, par
# construction, quelle que soit la qualite reelle du superviseur -- un chiffre
# rassurant qui ne mesure que le determinisme de Python.
#
# success^k (la tache reussit sur les k repetitions -- a ne pas confondre avec pass@k,
# au moins une fois sur k) ne se mesure que la ou il y a une variance a mesurer :
#   - REJOUER un meme brief de salle k fois et comparer les rendus (etage LLM) ;
#   - REJOUER `agent-supervisor` / `audit-technique` sur un code INCHANGE et comparer
#     les constats emis a ce meme jeu de reference -- c'est LA que le success^k du
#     superviseur se trouve, et il coute k diagnostics reels ;
#   - REJOUER une salle mono-agent contre un lot de salles (ablation.py donne l'unite).
# Aucune des trois ne passe par ce fichier. Le refus est explicite plutot que muet :
# une option silencieusement ignoree reviendrait plus tard sous forme de chiffre.
REFUS_REPETER = (
    "evaluer_constats : REFUS - --repeter n'a pas de sens ici. Ce script ne fait "
    "tourner aucun modele : il compte des verdicts humains figes. Cinq executions "
    "rendent cinq fois le meme chiffre (mesure le 2026-09-20, empreintes "
    "identiques), donc un success^k y vaudrait 100 % par construction.\n"
    "  Ou mesurer un success^k qui dise quelque chose : rejouer k fois un etage "
    "STOCHASTIQUE (agent-supervisor ou audit-technique sur un code inchange, un "
    "brief de salle) et comparer les sorties A ce jeu de reference. Ca coute k "
    "diagnostics reels -- c'est le prix du chiffre, et c'est un arbitrage humain."
)


def _wilson():
    """Wilson interval of scripts/evaluation_agentic.py, REUSED (never copied):
    one formula for the notes and for the reference set. Loaded by path, like
    ajouter_cas loads this file."""
    import importlib.util
    # Kit layout: evaluation_agentic.py sits NEXT TO this script
    # (.claude/evaluation/); hub layout: scripts/. Next-to-me wins.
    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "evaluation_agentic.py")
    if not os.path.isfile(chemin):
        chemin = os.path.join(ROOT, "scripts", "evaluation_agentic.py")
    spec = importlib.util.spec_from_file_location("_eval_agentic_wilson", chemin)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses need the module registered
    spec.loader.exec_module(mod)
    return mod.intervalle_wilson


def _ic(k, n):
    """[low, high] or None when there is no observation (never a fake 0 %)."""
    return None if not n else list(_wilson()(k, n))


def chemin_jeu(explicite=None):
    return explicite or os.environ.get("AGENT_EVAL_JEU") or JEU_DEFAUT


def charger(chemin):
    """[cas]. Une ligne vide est ignoree ; une ligne cassee est une erreur
    bruyante — un jeu muet donnerait un taux de 0 % tres rassurant."""
    cas = []
    if not os.path.exists(chemin):
        return cas
    with open(chemin, encoding="utf-8") as fh:
        for n, ligne in enumerate(fh, 1):
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                obj = json.loads(ligne)
            except ValueError as exc:
                raise ValueError(
                    f"{chemin}:{n} n'est pas du JSON ({exc}). Le jeu de "
                    "reference est append-only via ajouter_cas.py — une "
                    "edition a la main l'a probablement casse.") from exc
            cas.append(obj)
    return cas


def _normalise(titre):
    """Les titres reels font 200 caracteres, sont recopies d'un outil a
    l'autre et perdent leurs accents au passage : on compare sur une forme
    reduite, sinon aucune jointure ne tiendrait."""
    t = re.sub(r"[^a-z0-9]+", " ", str(titre or "").lower()).strip()
    return t[:120]


def titres_cible(chemin):
    """Les titres de constats d'un audit `.claude/audits/<projet>.json` OU du
    diagnostic `.claude/supervision/diagnostic.json`."""
    with open(chemin, encoding="utf-8") as fh:
        data = json.load(fh)
    titres = []
    for nom in DIMENSIONS_AUDIT:
        dd = (data.get("dimensions") or {}).get(nom) or {}
        titres.extend(str(c.get("titre") or "") for c in (dd.get("findings") or dd.get("constats") or []) if isinstance(c, dict))
    titres.extend(str(c.get("titre") or "") for c in (data.get("findings") or []) if isinstance(c, dict))
    return titres


def _taux(compte):
    """(denominateur, taux_non_fonde, taux_deja_resolu). Denominateur nul ->
    None, jamais 0.0 : « aucun cas mesure » et « aucune erreur » sont deux
    choses opposees, et les confondre publierait un 0 % flatteur."""
    den = sum(compte.get(k, 0) for k in CLASSES if k not in HORS_PRECISION)
    if den == 0:
        return 0, None, None
    return (den, compte.get("non-fonde", 0) / den,
            compte.get("deja-resolu", 0) / den)


def _bloc(cas_list):
    compte = {k: 0 for k in CLASSES}
    for c in cas_list:
        cl = c.get("classe")
        if cl in compte:
            compte[cl] += 1
    den, tnf, tdr = _taux(compte)
    fn = compte["faux-negatif"]
    den_fn = fn + sum(compte[k] for k in CLASSES_ATTRAPEES)
    return {"total": len(cas_list), "denominateur": den,
            "taux_non_fonde": tnf, "taux_deja_resolu": tdr,
            "denominateur_faux_negatifs": den_fn,
            "taux_faux_negatif": fn / den_fn if den_fn else None,
            "intervalles": {"non_fonde": _ic(compte["non-fonde"], den),
                            "deja_resolu": _ic(compte["deja-resolu"], den),
                            "faux_negatif": _ic(fn, den_fn)},
            "par_classe": compte}


def evaluer(jeu=None, cible=None):
    cas = charger(chemin_jeu(jeu))
    hors_jeu = 0
    if cible:
        connus = {_normalise(c.get("titre")) for c in cas}
        titres = titres_cible(cible)
        vus = {_normalise(t) for t in titres}
        hors_jeu = sum(1 for t in titres if _normalise(t) not in connus)
        cas = [c for c in cas if _normalise(c.get("titre")) in vus]

    res = _bloc(cas)
    res["hors_jeu"] = hors_jeu
    res["cible"] = cible
    res["jeu"] = chemin_jeu(jeu)
    for axe, champ in (("par_projet", "projet"), ("par_categorie", "categorie"),
                       ("par_emetteur", "emetteur")):
        groupes = {}
        for c in cas:
            groupes.setdefault(str(c.get(champ) or "(inconnu)"), []).append(c)
        res[axe] = {k: _bloc(v) for k, v in sorted(groupes.items())}
    return res


def _pc(x):
    return "n/a" if x is None else f"{x * 100:.0f} %"


def _taux_ic(x, ic):
    """« 1,3 % IC95 [0,5-3,8] » : the interval, not the lone point."""
    if x is None or ic is None:
        return "n/a"
    return f"{x * 100:.1f} % IC95 [{ic[0] * 100:.1f}-{ic[1] * 100:.1f}]"


def _ic_court(ic):
    return "n/a" if ic is None else f"{ic[0] * 100:.0f}-{ic[1] * 100:.0f} %"


def _rendu(r):
    lignes = [f"Jeu de reference : {r['jeu']}"]
    if r["cible"]:
        lignes.append(f"Cible            : {r['cible']}")
        lignes.append(f"Constats de la cible SANS verdict humain (non notes) : "
                      f"{r['hors_jeu']}")
    lignes.append(f"Cas notes : {r['total']} — denominateur (hors refus "
                  f"assumes) : {r['denominateur']}")
    iv = r["intervalles"]
    lignes.append("  taux de constats NON FONDES : "
                  + _taux_ic(r["taux_non_fonde"], iv["non_fonde"]))
    lignes.append("  taux de constats DEJA RESOLUS : "
                  + _taux_ic(r["taux_deja_resolu"], iv["deja_resolu"]))
    lignes.append(f"  taux de FAUX NEGATIFS (plancher biaise, sur "
                  f"{r['denominateur_faux_negatifs']} defauts reels connus) : "
                  + _taux_ic(r["taux_faux_negatif"], iv["faux_negatif"]))
    lignes.append("  par classe : " + ", ".join(
        f"{k}={v}" for k, v in r["par_classe"].items()))
    for axe, titre in (("par_projet", "Par projet"),
                       ("par_categorie", "Par categorie"),
                       ("par_emetteur", "Par emetteur")):
        lignes.append(titre + " :")
        for k, v in r[axe].items():
            ivg = v["intervalles"]
            lignes.append(f"  {k:<32} n={v['total']:<3} den={v['denominateur']:<3} "
                          f"non-fonde={_pc(v['taux_non_fonde'])} "
                          f"(IC95 {_ic_court(ivg['non_fonde'])}) "
                          f"deja-resolu={_pc(v['taux_deja_resolu'])} "
                          f"(IC95 {_ic_court(ivg['deja_resolu'])}) "
                          f"faux-neg={_pc(v['taux_faux_negatif'])} "
                          f"(IC95 {_ic_court(ivg['faux_negatif'])})")
    return "\n".join(lignes)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    opts, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            opts["json"] = True
            i += 1
        elif a.startswith("--"):
            opts[a[2:]] = argv[i + 1] if i + 1 < len(argv) else ""
            i += 2
        else:
            i += 1

    if "repeter" in opts:
        print(REFUS_REPETER, file=sys.stderr)
        return 2

    cible = opts.get("cible") or None
    if cible and not os.path.exists(cible):
        print(f"evaluer_constats : REFUS - cible introuvable : {cible}",
              file=sys.stderr)
        return 1
    try:
        r = evaluer(jeu=opts.get("jeu"), cible=cible)
    except (OSError, ValueError) as exc:
        print(f"evaluer_constats : ABANDON - {exc}", file=sys.stderr)
        return 2
    if r["total"] == 0:
        print("evaluer_constats : aucun cas note. Le jeu est vide, ou aucun "
              "constat de la cible n'y figure (enrichir via ajouter_cas.py).",
              file=sys.stderr)
    print(json.dumps(r, ensure_ascii=False, indent=2) if opts.get("json")
          else _rendu(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
