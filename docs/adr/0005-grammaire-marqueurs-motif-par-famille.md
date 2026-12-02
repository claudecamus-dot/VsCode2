# ADR 0005 — Marqueurs de transcription : un motif par famille, figé par un test de contrat

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01 : marqueur
  « ‖ [N min sans parole détectée] », séance muette avec audio créée `a_transcrire`)
- Périmètre : `app/static/rec_retry.js` (producteur), `app/services/ai_common.py`
  (nettoyeur), `app/routers/interviews_libre.py` (routage d'une transcription faite
  de seuls marqueurs).

## Contexte

Le navigateur écrit des marqueurs dans la transcription d'un entretien libre. Pour un
segment en échec, c'est `⚠ [segment N non transcrit — …]`, produit par `marqueurPerdu`
dans `rec_retry.js`, avec des copies dans `record_libre.html` et `record.html`.
AC2.3.3 ajoute une famille : une plage de silence n'est plus une erreur, et elle porte
UN marqueur mis à jour en place. Le nettoyeur `ai_common.strip_segment_markers` doit
retirer tous ces marqueurs avant toute extraction IA.

Deux faits relevés par l'atelier-dev ont fixé la forme de la décision :

- la garde `"⚠" not in text` du nettoyeur sortait AVANT le motif : un marqueur sans
  `⚠` n'aurait jamais été retiré, quel que soit le motif ;
- l'idée d'un producteur unique (« seul `rec_retry.js` écrit des marqueurs ») était
  fausse : `record_libre.html` et `record.html` en écrivent aussi.

## Décision

1. **Un motif par famille, chacun ouvert par un glyphe.** La famille `⚠ [segment …]`
   est inchangée. La nouvelle est `‖ [… sans parole détectée]`, avec U+2016 écrit en
   échappement `‖` dans le code. Ce glyphe est présent dans DejaVu, Arial et
   Segoe UI, contrairement à ⏸. Le nettoyeur porte une seule expression,
   `(?:⚠ ?\[segment|‖ ?\[)[^\]\n]*\]`, et sa garde devient
   `_SEGMENT_MARKER_RE.search(text)` : la garde ne peut plus diverger du motif.
2. **Un producteur unique pour la famille silence** : `window.recRetryPlan.marqueurSilence(n)`
   (avec `GLYPHE_SILENCE`) dans `rec_retry.js`. L'écran ne construit jamais la chaîne
   lui-même.
3. **Un test de contrat confronte le producteur et le nettoyeur réels.**
   `tests/test_contrat_marqueur_silence.py` exécute le VRAI `marqueurSilence(n)` dans
   node, pour n ∈ {1, 2, 9, 10, 59, 60, 61, 125}, puis le VRAI `strip_segment_markers`
   en Python sur ce qu'il a produit.
   - Le texte exact et la grammaire sont épinglés : glyphe, espace, `[`, libellé sans
     `]` ni fin de ligne, `]`.
   - Un glyphe, une espace ou un libellé changé d'un seul côté rend le test rouge. Les
     deux côtés ont été prouvés par `scripts/preuve_p1.py` sur la branche
     d'intégration.
   - Des tests négatifs préservent « silence » et `[silence]` dans la parole. Un test
     jumeau garde la famille `⚠ [segment` couverte.
   - Les glyphes refusés viennent d'une liste fixe, sans lecture de police. Lire une
     police tend un piège : vert en local, rouge en CI.
4. **Une transcription faite de seuls marqueurs se route sur le texte NETTOYÉ.** Le
   routeur calcule `utile = bool(strip_segment_markers(texte).strip())`. Avec un audio
   serveur, une séance entièrement muette est créée `a_transcrire`, et la reprise
   repart de l'audio. Sans audio, elle reste `a_traiter`. Dans les deux cas, le texte
   est stocké tel quel.

## Écarté

- **Réutiliser `⚠` pour le silence.** C'est précisément la confusion que la story
  corrige : 65 « erreurs de segment » pour 65 minutes de silence (mission 33).
- **Un motif sur le libellé (« sans parole »).** Il retirerait de la vraie parole.
  C'est le glyphe de tête qui distingue un marqueur d'une phrase.
- **⏸, proposé par le texte initial de l'AC.** Absent de DejaVu, Arial et Segoe UI.
- **Élargir le motif sans toucher la garde.** La garde sortait avant le motif : prouvé
  sur copie pendant l'atelier.

## Dette nommée (hors Story 2.3, à arbitrer)

- Les marqueurs `⚠ [fichier : …]` (`record_libre.html`, `record.html`) ne sont pas
  retirés par ce motif.
- `record.html` garde sa propre copie du dispositif `no_speech` → marqueur.
- D'autres juges de « il y a du texte » ne nettoient pas : `missions.py`,
  `structuration_libre.py`, `tranches_echec.py`.
