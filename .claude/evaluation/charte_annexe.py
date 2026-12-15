"""Token sheet shared by the annex pages (story 11.3, decisions D11.1 and D11.2).

The single source of truth chosen by story 11.1 is the light ``:root`` at the top of
``scripts/wiki_style.css`` plus its ``@media (prefers-color-scheme: dark)`` ``:root``.
``ao_page``, ``ateliers_page``, ``blog_page`` and ``evaluation_page`` inline those two
blocks verbatim, then map their historical variable names onto the wiki tokens
(``ALIAS``): no colour value is declared in the pages any more. Accent = navy brand,
cyan OCTO decorative (D11.1), never the former violet.
"""
from __future__ import annotations

import os
import re

WIKI_CSS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wiki_style.css")


class FeuilleDeJetonsInvalide(SystemExit):
    """Token sheet unusable: typed message naming the file (same contract as scan_projets)."""


_CLAIR = re.compile(r"^:root \{.*?^\}", re.S | re.M)
_SOMBRE = re.compile(r"^@media \(prefers-color-scheme: dark\) \{\s*:root \{.*?^  \}", re.S | re.M)

# Historical page variable -> wiki token. Resolved on :root, so the dark set follows.
ALIAS = (
    ":root{--fg:var(--ink);--mut:var(--ink-soft);--acc:var(--brand);--bd:var(--line);"
    "--card:var(--surface);--acc-bg:var(--surface-2);--on-acc:var(--surface);"
    "--warn:var(--amber);--warn-bg:var(--amber-bg);--ko:var(--red);--ko-bg:var(--red-bg);"
    "--ok:var(--green);--ok-bg:var(--green-bg);--mid:var(--amber);--mid-bg:var(--amber-bg);"
    "--nm:var(--neutral);--nm-bg:var(--neutral-bg);--old:var(--brand-2);"
    "--old-bg:var(--surface-2);--sh:var(--shadow)}\n"
)


def jetons_css(chemin=None):
    """Light + dark token blocks of the wiki sheet, verbatim, followed by ALIAS."""
    chemin = chemin or WIKI_CSS_PATH
    try:
        with open(chemin, "rb") as fh:
            brut = fh.read()
        texte = brut.decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise FeuilleDeJetonsInvalide(
            f"charte_annexe : feuille de jetons illisible [{type(exc).__name__}] ({chemin})") from None
    clair, sombre = _CLAIR.search(texte), _SOMBRE.search(texte)
    if not clair or not sombre or "\x00" in texte:
        raise FeuilleDeJetonsInvalide(
            f"charte_annexe : blocs :root clair/sombre introuvables ({chemin}) — "
            "fichier source versionné, le restaurer via git.")
    return f"{clair.group(0)}\n{sombre.group(0)}\n}}\n{ALIAS}"
