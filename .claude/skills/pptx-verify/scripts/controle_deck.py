"""Controle de FOND et de FORME d'un .pptx en UNE commande, deterministe (0 token, aucun appel LLM).

Enchaine : extraction du texte + slide_lint (FOND, skill slide-text-polish), forme_check + densite_deck
+ integrite_pptx (FORME, skill pptx-verify). A appeler en fin de generation, AVANT le rendu reel.

CE QUE CE CONTROLE NE COUVRE PAS : le rendu reel (render-pptx + lecture des images), donc ni contraste,
ni alignement, ni composition, ni collision avec le gabarit. Zero constat ne prouve pas la qualite : le
rendu regarde (pptx-verify, etape 2) reste a faire et la sortie le rappelle a chaque fois.

Gravite (voir controler_deck) :
  bloquant     constats de fond (apres baseline) ; probleme d'integrite ; constats de forme OBJECTIFS
               (HORS_SLIDE, IMAGE_DEFORMEE, SLIDE_VIDE, PLACEHOLDER_VIDE, CORPS_VIDE, GABARIT_RESIDUEL,
               MARQUEUR_DE_TRAVAIL) ; avec --strict, tout avertissement de forme_check en plus
  avertissement  les autres constats de forme_check (seuils provisoires : un signal, pas un verdict)
  info           constats de forme d'information ; densite (information seulement)
--avertir : tout est liste mais le code de sortie reste 0 (mode d'introduction sur un deck existant).
--baseline f : constats de fond deja connus, ignores (fichier produit par
  `py slide_lint.py deck.pptx --ecrire-baseline f`) ; durcir = supprimer la baseline.

Usage :
  py controle_deck.py deck.pptx [--baseline f] [--strict] [--avertir] [--json [sortie.json]]
Code de retour : 0 ok, 1 constat bloquant, 2 erreur d'usage (fichier absent/illisible, python-pptx ou
skill slide-text-polish absents).

Depuis un generateur (une ligne) :
  from controle_deck import controler_deck   # sys.path += .claude/skills/pptx-verify/scripts
  r = controler_deck("deck.pptx"); sys.exit(r["code"]) if r["code"] else None
"""
import argparse
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(os.path.dirname(ICI))
POLISH = os.path.join(SKILLS, "slide-text-polish", "scripts")

FORME_BLOQUANTE = {"HORS_SLIDE", "IMAGE_DEFORMEE", "SLIDE_VIDE", "PLACEHOLDER_VIDE", "CORPS_VIDE",
                   "GABARIT_RESIDUEL", "MARQUEUR_DE_TRAVAIL"}
NON_COUVERT = ("Rendu reel NON couvert : lancer render-pptx puis LIRE les images (pptx-verify, etape 2). "
               "Ce controle ne voit ni contraste, ni alignement, ni composition.")


class ControleErreur(Exception):
    """Erreur d'usage ou d'environnement (code de sortie 2)."""


def _importer():
    for d in (ICI, POLISH):
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise ControleErreur("python-pptx absent") from exc
    if not os.path.isfile(os.path.join(POLISH, "slide_lint.py")):
        raise ControleErreur(f"skill slide-text-polish introuvable ({POLISH})")
    import slide_lint
    import extraire_pptx_vers_json
    import forme_check
    import densite_deck
    import integrite_pptx
    return Presentation, slide_lint, extraire_pptx_vers_json, forme_check, densite_deck, integrite_pptx


def controler_deck(chemin, baseline=None, strict=False, avertir=False):
    """Controle un .pptx. Retourne un dict :
    {fichier, code (0/1), bloquants, avertissements, infos : listes de {axe, slide, code, detail},
     densite : {rang: {car, zones, pct_petit}}, integrite : {comptes, problemes}, non_couvert : str}.
    `code` vaut 0 si avertir ; sinon 1 s'il y a au moins un bloquant. Leve ControleErreur (usage)."""
    if not os.path.isfile(chemin):
        raise ControleErreur(f"fichier introuvable ({chemin})")
    if baseline is not None and not os.path.isfile(baseline):
        raise ControleErreur(f"baseline introuvable ({baseline})")
    Presentation, lint, extr, forme, dens, integ = _importer()
    try:
        prs = Presentation(chemin)
    except Exception as exc:  # noqa: BLE001
        raise ControleErreur(f"fichier illisible ({chemin} : {exc})") from exc
    bloquants, avertissements, infos = [], [], []

    def ajouter(liste, axe, slide, code, detail):
        liste.append({"axe": axe, "slide": slide, "code": code, "detail": detail})

    fond = [(i + 1, c, m) for i, c, m in lint.lint_deck(extr.extraire_prs(prs))]
    if baseline:
        try:
            fond = lint.filtrer_baseline(fond, lint.charger_baseline(baseline))
        except (OSError, ValueError) as exc:
            raise ControleErreur(f"baseline illisible ({baseline} : {exc})") from exc
    for i, c, m in fond:
        ajouter(bloquants, "fond", i, c, m)

    for c in forme.analyser(prs, forme.charger_seuils()):
        cible = (infos if c["severite"] == "info" else
                 bloquants if (strict or c["code"] in FORME_BLOQUANTE) else avertissements)
        ajouter(cible, "forme", c["slide"], c["code"], (c["forme"] + " : " if c["forme"] != "-" else "") + c["detail"])

    try:
        integrite = integ.controler(chemin)
    except Exception as exc:  # noqa: BLE001 - zip invalide
        integrite = {"comptes": {}, "problemes": [f"illisible : {exc}"]}
    for p in integrite["problemes"]:
        ajouter(bloquants, "integrite", None, "INTEGRITE", p)

    densite = dens.mesurer(prs)
    for rang, v in sorted(densite.items(), key=lambda kv: -kv[1]["car"])[:3]:
        ajouter(infos, "densite", rang, "DENSITE", f"{v['car']} car., {v['zones']} zones, {v['pct_petit']} % sous 10 pt")

    return {"fichier": chemin, "code": 0 if (avertir or not bloquants) else 1,
            "bloquants": bloquants, "avertissements": avertissements, "infos": infos,
            "densite": densite, "integrite": integrite, "non_couvert": NON_COUVERT}


def tableau(r, avertir=False):
    lignes = [f"== controle_deck : {r['fichier']}",
              f"{'gravite':<13} {'axe':<9} {'slide':>5}  {'code':<20} detail"]
    for grav, cle in (("BLOQUANT", "bloquants"), ("avertissement", "avertissements"), ("info", "infos")):
        for c in r[cle]:
            lignes.append(f"{grav:<13} {c['axe']:<9} {c['slide'] if c['slide'] is not None else '-':>5}  "
                          f"{c['code']:<20} {c['detail']}")
    lignes.append(f"-> {len(r['bloquants'])} bloquant(s), {len(r['avertissements'])} avertissement(s), "
                  f"{len(r['infos'])} info(s)" + (" ; MODE AVERTISSEMENT : code 0" if avertir else ""))
    lignes.append(r["non_couvert"])
    return "\n".join(lignes)


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("deck")
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--avertir", action="store_true")
    ap.add_argument("--json", nargs="?", const="-", default=None, metavar="SORTIE")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        r = controler_deck(a.deck, a.baseline, a.strict, a.avertir)
    except ControleErreur as exc:
        print(f"controle_deck : {exc}.", file=sys.stderr)
        return 2
    if a.json == "-":
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(tableau(r, a.avertir))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=2)
    return r["code"]


if __name__ == "__main__":
    sys.exit(main())
