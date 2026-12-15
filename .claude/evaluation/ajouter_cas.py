"""Seul ecrivain du jeu de reference d'evaluation du superviseur.

MEME REGLE QUE arbitrages.json ET runs.jsonl : le jeu `jeu_reference.jsonl` ne
s'edite jamais a la main. Une edition manuelle d'un fichier de donnees est
exactement le geste dont ce depot a prouve qu'il fabrique des donnees fausses
(4 acceptations ecrites avec le script de REFUS, mesure le 2026-09-19).

CE QU'IL REFUSE, et pourquoi :
  - une `classe` hors vocabulaire (import de evaluer_constats.CLASSES, pas une
    copie : une copie derivee ferait entrer des lignes que la mesure ignore) ;
  - un champ obligatoire vide — un cas sans preuve d'origine n'est pas un cas ;
  - ce qui ressemble a un secret ou a une adresse de personne. Le jeu est
    versionne et lu par des agents : on n'y met que des CHEMINS et des NATURES.

IDEMPOTENCE : l'identite d'un cas est (emetteur, projet, titre normalise).
Rejouer le meme ajout n'ecrit rien — une campagne d'import relancee ne doit pas
doubler le denominateur.

Usage :
  py .claude/supervision/evaluation/ajouter_cas.py
      --emetteur <audit-technique|agent-supervisor|agent-securite|veille>
      --projet <projet> --categorie <dimension ou categorie>
      --titre "<le constat TEL QU'IL FUT EMIS>"
      --preuve-origine "<ce que le constat donnait comme preuve>"
      --verdict-humain "<ce que l'humain a etabli, avec sa commande>"
      --classe <fonde-et-corrige|non-fonde|deja-resolu|refuse-par-choix|faux-negatif>
      --source-fichier <chemin> --source-date <AAAA-MM-JJ>

Env (tests) : AGENT_EVAL_JEU — chemin du jeu a ecrire.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))


def _evaluer_constats():
    spec = importlib.util.spec_from_file_location(
        "_eval_constats", os.path.join(ICI, "evaluer_constats.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_EV = _evaluer_constats()
CLASSES = _EV.CLASSES

OBLIGATOIRES = ("emetteur", "projet", "categorie", "titre", "preuve_origine",
                "verdict_humain", "classe", "source_fichier", "source_date")

EMETTEURS = ("audit-technique", "agent-supervisor", "agent-securite", "veille")

# Formes qui n'ont rien a faire dans un jeu versionne. Volontairement courtes
# et lisibles : une detection large refuserait des preuves honnetes (« key »
# seul apparait dans « custom field key »), donc on exige la forme AFFECTEE
# avec une valeur assez longue pour etre un secret et pas un nom de champ.
MOTIFS_INTERDITS = (
    (r"[\w.+-]+@[\w-]+\.[a-z]{2,}", "une adresse de courriel (personne)"),
    (r"(?i)\b(api[_-]?key|key|token|secret|password|passwd)\s*[=:]\s*['\"]?"
     r"[A-Za-z0-9/_+-]{12,}", "un secret affecte a une valeur"),
    (r"(?i)\b(sk-|ghp_|github_pat_|xox[baprs]-)[A-Za-z0-9]{10,}",
     "un jeton de fournisseur"),
)


def _args(argv):
    out, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            out[a[2:].replace("-", "_")] = argv[i + 1] if i + 1 < len(argv) else ""
            i += 2
        else:
            i += 1
    return out


def identite(emetteur, projet, titre):
    brut = "|".join((str(emetteur), str(projet), _EV._normalise(titre)))
    return hashlib.sha1(brut.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def _secret(cas):
    blob = " ".join(str(cas.get(k) or "") for k in OBLIGATOIRES)
    for motif, quoi in MOTIFS_INTERDITS:
        if re.search(motif, blob):
            return quoi
    return None


def construire(a):
    """(cas, erreur). Aucune ecriture ici — la validation doit pouvoir etre
    rejouee sans toucher au fichier."""
    manquants = [k for k in OBLIGATOIRES if not str(a.get(k) or "").strip()]
    if manquants:
        return None, (f"champ(s) obligatoire(s) vide(s) : {manquants}. Un cas "
                      "sans preuve d'origine ni source de verite n'est pas un "
                      "cas de reference, c'est une opinion.")
    classe = a["classe"].strip()
    if classe not in CLASSES:
        return None, (f"classe hors vocabulaire : « {classe} ». Connues : "
                      f"{list(CLASSES)} (evaluer_constats.CLASSES fait foi). "
                      "Une classe inconnue serait ecrite puis ignoree par la "
                      "mesure, donc invisible.")
    emetteur = a["emetteur"].strip()
    if emetteur not in EMETTEURS:
        return None, (f"emetteur inconnu : « {emetteur} ». Connus : "
                      f"{list(EMETTEURS)}.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a["source_date"].strip()):
        return None, (f"source-date « {a['source_date']} » n'est pas une date "
                      "AAAA-MM-JJ. La date est ce qui permet de dire si une "
                      "mesure porte sur l'ancien prompt ou le nouveau.")
    cas = {k: str(a[k]).strip() for k in OBLIGATOIRES}
    quoi = _secret(cas)
    if quoi:
        return None, (f"le cas contient ce qui ressemble a {quoi}. Le jeu est "
                      "versionne : n'y mettre que des chemins et des natures.")
    sortie = {
        "id": identite(cas["emetteur"], cas["projet"], cas["titre"]),
        "emetteur": cas["emetteur"],
        "projet": cas["projet"],
        "categorie": cas["categorie"],
        "titre": cas["titre"],
        "preuve_origine": cas["preuve_origine"],
        "verdict_humain": cas["verdict_humain"],
        "classe": cas["classe"],
        "source_verite": {"fichier": cas["source_fichier"],
                          "date": cas["source_date"]},
    }
    return sortie, None


def ajouter(cas, chemin):
    """True si la ligne a ete ecrite, False si le cas y etait deja."""
    for existant in _EV.charger(chemin):
        if existant.get("id") == cas["id"]:
            return False
    os.makedirs(os.path.dirname(os.path.abspath(chemin)) or ".", exist_ok=True)
    with open(chemin, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(cas, ensure_ascii=False) + "\n")
    return True


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    a = _args(argv)
    cas, erreur = construire(a)
    if erreur:
        print("ajouter_cas : REFUS - " + erreur + "\nRien n'a ete ecrit.",
              file=sys.stderr)
        return 1
    chemin = a.get("jeu") or _EV.chemin_jeu()
    try:
        ecrit = ajouter(cas, chemin)
    except (OSError, ValueError) as exc:
        print(f"ajouter_cas : ABANDON - {exc}", file=sys.stderr)
        return 2
    print(f"ajouter_cas : {'ajoute' if ecrit else 'deja present'} "
          f"[{cas['id']}] {cas['classe']} / {cas['projet']} -> {chemin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
