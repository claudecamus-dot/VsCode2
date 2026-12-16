---
name: slide-text-polish
description: Raise the writing quality of every slide's text — turn labels into claims, tighten bullets, kill filler, expand cryptic abbreviations, keep punctuation and parallel structure consistent. Ships a linter (slide_lint) with tests. Use when generating or reviewing a deck's copy (REX, restitution, synthesis) and you want each slide to read crisply rather than as a wall of vague bullets.
---

# slide-text-polish

Two layers: **principles** to rewrite by, and a **linter** to catch regressions.

## Principles (rewrite each slide against these)

1. **Title = a claim, not a label.** "Contexte" → "Pourquoi un export PowerPoint
   directement dans l'outil ?". The audience should get the takeaway from the
   title alone.
2. **One idea per bullet, ≤ ~2 lines.** If a bullet needs "et"/"—" to stitch two
   ideas, split it or cut one. Aim ≤ 200 characters.
3. **Lead with the point (BLUF).** Put the conclusion first, the justification
   after: "Ça marche : un clic produit le support" — not the reverse.
4. **Cut filler.** Drop "afin de", "il est important de", "au niveau de", "en
   termes de"… They add length, never information.
5. **Concrete over vague.** Numbers, names, verbs of action. "2 équipes, 7
   répondants" beats "plusieurs contributeurs".
6. **Expand a cryptic abbreviation on first use**, then reuse it: "US6.4",
   "python-pptx" are fine; an unknown acronym gets a gloss in parentheses once.
7. **Parallel structure.** Bullets in a list share grammatical shape and don't
   all start with the same word. Terminal punctuation is consistent (all end
   with "." or none do).
8. **No cryptic abbreviations in client deliverables** — write "écart-type", not
   "é-t".
9. **≤ 6 bullets per slide.** More means it's two slides.
10. **One message per slide, title in the title placeholder.** The claim of principle 1
    must sit in the layout's title placeholder, not in a free text box (otherwise the deck has
    no outline). `pptx-verify/scripts/forme_check.py` flags it (`TITRE_NON_PLACEHOLDER`) and
    flags walls of text (`MUR_DE_TEXTE`); its thresholds are provisional, see that script.
11. **Sentence-case titles, insight first.** Capitalise only the first word and proper nouns;
    open with the finding, use an active verb, and give figures with their source:
    "Le build passe de 12 à 4 min (mesure CI, oct. 2026)" — not "Évolution Du Temps De Build".

## Linter

```bash
python .claude/skills/slide-text-polish/scripts/slide_lint.py deck.json
# deck.json = [ {"title": "...", "bullets": ["...", "..."]}, ... ]
```
Or in-process:
```python
import sys; sys.path.insert(0, ".claude/skills/slide-text-polish/scripts")
from slide_lint import lint_deck, format_findings
print(format_findings(lint_deck(slides)))   # slides = list of {title, bullets}
```
**Directly on a `.pptx`** (extension detected; text extracted by `scripts/extraire_pptx_vers_json.py`:
title placeholder + paragraphs, groups and tables included, notes excluded):
```bash
py .claude/skills/slide-text-polish/scripts/slide_lint.py deck.pptx                     # exit 1 on findings
py .claude/skills/slide-text-polish/scripts/slide_lint.py deck.pptx --ecrire-baseline b.json   # record known findings
py .claude/skills/slide-text-polish/scripts/slide_lint.py deck.pptx --baseline b.json --avertir # list, exit 0
```
`--baseline` ignores findings already known (key = code + message), `--avertir` lists them but exits 0:
introduce the lint on an existing deck in warning mode, then harden by dropping the baseline.
**One line from a generator** (fond + forme together, before the real render):
`py .claude/skills/pptx-verify/scripts/controle_deck.py deck.pptx` (see pptx-verify, Step 1pre).

Codes: `WEAK_TITLE`, `LONG_BULLET`, `TOO_MANY`, `FILLER`, `MIXED_PUNCT`,
`ABBREV`, `DUP_LEAD`. Exit code is non-zero when anything is flagged (usable in CI).

## Workflow
1. Draft the deck's copy as a list of `{title, bullets}`.
2. Rewrite each slide against the principles above.
3. Run the linter; fix every finding (or justify leaving it).
4. Only then render the deck. Pairs with `pptx-deck` (layout), `pptx-verify`
   (visual render check), and `pptx-framed-image` (image frames).

## Tests
`python .claude/skills/slide-text-polish/tests/test_slide_lint.py` — 9 cases
covering each rule (clean slide passes; long bullet, too many bullets, filler,
mixed punctuation, unexplained vs expanded abbreviation, weak title, duplicate
lead word, deck-level index aggregation).
