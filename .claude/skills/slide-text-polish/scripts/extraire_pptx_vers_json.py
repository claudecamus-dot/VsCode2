"""Extrait d'un .pptx le texte de chaque slide en [{title, bullets}] (0 token, sans rendu).

Titre : placeholder de titre (TITLE / CENTER_TITLE), sinon vide. Puces : un paragraphe non vide par
entree, pour toutes les autres formes texte, y compris dans les groupes (recursif) et les cellules de
tableau. Les notes d'orateur sont exclues ; les placeholders vides ne produisent rien. Une slide sans
texte donne {"title": "", "bullets": []}.

Usage :
  py extraire_pptx_vers_json.py deck.pptx            # JSON UTF-8 sur stdout
  py extraire_pptx_vers_json.py deck.pptx sortie.json
Code de retour : 0, 2 si usage faux, python-pptx absent ou fichier illisible.
"""
import json
import sys

_TITRES = ("TITLE", "CENTER_TITLE")


def _est_titre(sh):
    try:
        return bool(sh.is_placeholder) and getattr(sh.placeholder_format.type, "name", "") in _TITRES
    except Exception:  # noqa: BLE001
        return False


def _paragraphes(sh):
    """Textes non vides d'une forme (texte ou tableau)."""
    out = []
    try:
        if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
            out += [p.text for p in sh.text_frame.paragraphs]
        elif getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                for cell in row.cells:
                    out += [p.text for p in cell.text_frame.paragraphs]
    except Exception:  # noqa: BLE001 - une forme illisible est ignoree
        pass
    return [t.strip() for t in out if t and t.strip()]


def _parcourir(shapes, titres, puces):
    for sh in shapes:
        try:
            enfants = sh.shapes if sh.shape_type is not None and "GROUP" in str(sh.shape_type) else None
        except Exception:  # noqa: BLE001
            enfants = None
        if enfants is not None:
            _parcourir(enfants, titres, puces)
        elif _est_titre(sh):
            titres += _paragraphes(sh)
        else:
            puces += _paragraphes(sh)


def extraire_prs(prs):
    slides = []
    for slide in prs.slides:
        titres, puces = [], []
        _parcourir(slide.shapes, titres, puces)
        slides.append({"title": " ".join(titres), "bullets": puces})
    return slides


def extraire(chemin):
    from pptx import Presentation
    return extraire_prs(Presentation(chemin))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if len(argv) not in (1, 2) or argv[0].startswith("-"):
        print("usage : extraire_pptx_vers_json.py deck.pptx [sortie.json]", file=sys.stderr)
        return 2
    try:
        data = extraire(argv[0])
    except ImportError:
        print("extraire_pptx_vers_json : python-pptx absent.", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"extraire_pptx_vers_json : fichier illisible ({argv[0]} : {exc}).", file=sys.stderr)
        return 2
    texte = json.dumps(data, ensure_ascii=False, indent=2)
    if len(argv) == 2:
        with open(argv[1], "w", encoding="utf-8") as f:
            f.write(texte + "\n")
    else:
        print(texte)
    return 0


if __name__ == "__main__":
    sys.exit(main())
