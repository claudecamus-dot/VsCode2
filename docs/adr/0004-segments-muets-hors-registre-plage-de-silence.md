# ADR 0004 — Segments muets : hors du registre des segments perdus, une plage de silence marquée en place

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01 : blobs muets jetés,
  option A ; marqueur « ‖ [N min sans parole détectée] » ; identité de la plage par
  `lastIndexOf` du texte exact et génération d'enregistrement)
- Périmètre : `app/templates/interviews/record_libre.html` (branche `no_speech`,
  `marquerSilence`, `plageSilence`). Le producteur du texte du marqueur et le
  nettoyeur relèvent de l'ADR 0005.
- Revient sur la décision R1 du 2026-07-30 (« audio gardé au cas où »), écrite en
  commentaire dans `record_libre.html`.

## Contexte

Jusqu'ici, chaque segment répondu 422 `no_speech` entrait dans `lostSegments` avec son
blob, et écrivait `⚠ [segment N non transcrit (aucune parole détectée) — relance
possible]` dans la transcription. Un entretien à distance en accumule des dizaines.
Mission 33, entretien 25 : 65 « erreurs de segment » pour 65 minutes de silence.

Ces blobs ne servent à rien : rejouer les MÊMES octets rend le même résultat, comme le
dit déjà le commentaire de la branche `no_speech`. Et l'utilisateur voit des erreurs
là où il n'y a que du silence.

## Décision

1. **Le blob d'un segment muet est jeté au producteur (option A).** Pour un
   `no_speech` sans `lostId`, `noteNoSpeech()` est appelé comme avant, puis plus aucun
   appel à `keepLostSegment`.
   - Une réponse 2xx (204 compris) sans texte est déjà classée `no_speech` par
     `RETRY_PLAN.classer` : elle suit ce chemin, et son blob est jeté lui aussi.
   - Les deux tests de `tests/test_navigateur_s33.py` qui comptaient ces segments dans
     `lostSegments` attendent donc `perdus == 0` au lieu de `perdus == 2`
     (`test_reponse_2xx_sans_texte_vaut_aucune_parole_non_bloquant`,
     `test_vrai_upload_reponse_204_corps_vide_vaut_aucune_parole`).
   - C'est un écart à la clause P-h du contrat (« s33 en ajouts neutres seulement »).
     La session principale l'a arbitré le 2026-12-02 : l'assertion suit la valeur
     qu'exige le § 3, elle n'est pas affaiblie. Une mutation le prouve : l'ancien appel à
     `keepLostSegment` restauré rend les deux tests rouges. Écart à valider par
     l'utilisateur.
2. **Une seule plage marquée, mise à jour EN PLACE.**
   - `marquerSilence` est modelé sur `markLostSegmentAbandoned` : substitution,
     recalage de `flightSliceEnd` et de `coveredLen` quand la position précède la
     frontière, `refreshSegmentTail`, `persistDraft`.
   - Il n'est PAS modelé sur `replaceLostMarker` : la branche « déjà couvert » de
     celui-ci poste `postRecoveredJob`, ce qui enverrait un marqueur à l'extraction
     comme du verbatim.
   - Le texte du marqueur vient du producteur unique
     `recRetryPlan.marqueurSilence(n)` (ADR 0005).
3. **Identité de la plage active** : `plageSilence = { texte, gen, segments }`.
   - Le marqueur est retrouvé par `lastIndexOf(plageSilence.texte)`, sous la garde de
     la génération d'enregistrement.
   - Un marqueur introuvable (édité à la main) CLÔT la plage : le `no_speech` suivant
     en ouvre une nouvelle.
   - Seul le PREMIER marqueur d'une plage est ajouté en fin de transcription
     (`appendTranscript`). Quand le marqueur de la plage est introuvable, rien n'est
     ajouté en fin à sa place. La minute muette en cours n'est alors pas notée, et le
     segment muet suivant ouvre une nouvelle plage à « 1 min ».
4. **Progression** : `‖ [1 min sans parole détectée]` pour le premier segment muet,
   puis N+1 par segment muet consécutif. On calcule `minutesDe(segments)`, soit
   `Math.max(1, Math.round(segments * SEGMENT_MS / 60000))`, ce qui donne exactement
   le nombre de segments avec `SEGMENT_MS = 60000` (fonction auxiliaire de
   `marquerSilence`, revue du 2026-12-02).
   - La dernière tranche, partielle à l'arrêt, compte une minute pleine : un
     enregistrement sans parole de 02:05 affiche `‖ [3 min sans parole détectée]`.
     Écart accepté par l'utilisateur le 2026-12-02 (constat D de la revue de la
     story) : au plus +1 min par fin de plage, sans code. Compter la dernière tranche
     à sa durée a été écarté.
5. **Clôture et remise à zéro.**
   - La plage se clôt sur toute issue non muette d'un segment NEUF : la parole
     transcrite, ou tout marqueur ⚠ posé après le sien (échec bloquant, mise en attente,
     « texte reçu non ajouté »). La parenthèse du contrat (§ 3) illustre, elle ne ferme
     pas la liste.
   - « Recommencer » la remet à zéro (`plageSilence = null`, génération incrémentée).
   - L'arrêt ne la clôt PAS. Le gestionnaire d'arrêt passe `recordingActive` à faux,
     puis arrête l'enregistreur de segment, ce qui met en file la DERNIÈRE tranche. Son
     verdict arrive après le clic, avec la même génération, et prolonge le même
     marqueur de k à k+1. C'est la génération incrémentée au démarrage suivant qui
     clôt la plage.
   - La relance d'un VIEUX segment ne la clôt pas et ne l'avance pas.
   - Après restauration du brouillon, une nouvelle plage repart. C'est accepté, et
     écrit en commentaire.
6. **Relance d'un bloquant qui répond `no_speech`.** Son marqueur « relance possible »
   est remplacé en place par le marqueur de silence d'un segment. L'entrée sort de
   `lostSegments`, aucun job n'est posté, et la plage active n'est ni close ni avancée.
7. **Le bandeau rouge ne compte plus que les vrais échecs.** Ses lecteurs, qui ne
   comptent que les entrées bloquantes, sont inchangés. Les phrases qui disaient
   « pas détecté de parole » de tout ce qui restait dans `lostSegments` sont
   réécrites : elles devenaient fausses (par exemple pour « texte reçu non ajouté »).
   Les deux textes neufs sont à valider par l'utilisateur sur l'écran réel :
   - la phrase des entrées non bloquantes : « Les autres ne bloquent pas
     l'enregistrement de l'entretien : leur audio reste gardé ici, la relance reste
     possible. » ;
   - le libellé du compte replié : « … N autre(s) segment(s) non affiché(s) — ».

## Écart au contrat approuvé pendant l'exécution

Le contrat figé (§ 3) donnait la forme `plageSilence = { texte, gen }`. Elle ne permet
pas de calculer « N+1 min » sans compteur. `noSpeechStreak` ne convient pas : seul un
succès le remet à zéro, alors qu'un échec bloquant clôt la plage (le test
`test_vrai_echec_garde_marqueur_bloquant` attend 2 min, l'échec, puis 1 min).

La voie écran a proposé le champ `segments`, et la session principale l'a approuvé le
2026-12-02 comme complément technique : le nom gelé, l'identité et le comportement
visible sont inchangés. Relire le nombre dans le texte du marqueur a été écarté : cela
couplerait l'écran au format du producteur.

## Écarté

- **B, une liste séparée sans lecteur.** Ce sont des données mortes ; le Relecteur l'a
  refusée.
- **C, garder les muets dans `lostSegments`, exclus du bandeau et des relances.** C'est
  l'option la moins chère en tests, mais elle garde la confusion dans le registre et
  oblige chaque lecteur à filtrer.
- **Un numéro de plage écrit dans le marqueur.** L'identité par texte exact et
  génération a été retenue, avec ses deux tests (deux plages de même texte ;
  `indexOf` au lieu de `lastIndexOf` en mutant).
- **Généraliser `replaceLostMarker`.** Voir le point 2 : sa branche « déjà couvert »
  poste un job.
- **Clore la plage à l'arrêt.** La session principale a posé cette condition par
  erreur, en lisant la partition P-h du contrat plutôt que son § 3. La voie écran l'a
  contestée avant d'écrire la ligne, et la condition a été retirée. Si le dernier
  segment est muet, cette clôture aurait produit un second marqueur « 1 min » après
  « k min » : c'est le cas central de la story, la voix distante non captée jusqu'au
  bout. Un test fige la règle : verdict tardif après l'arrêt, un seul marqueur, k+1.

## Vérification

- `tests/test_silence_marqueur_execution.py` :
  - `test_un_marqueur_par_plage` ;
  - `test_bandeau_ne_compte_pas_no_speech` ;
  - `test_vrai_echec_garde_marqueur_bloquant` : l'échec clôt la plage ;
  - `test_ancien_marqueur_restaure_relu` ;
  - `test_deux_plages_de_meme_texte_lastIndexOf_et_recalage_des_bornes` ;
  - `test_marqueur_introuvable_clot_la_plage_et_ne_colle_rien_en_fin` ;
  - `test_relance_vieux_segment_ne_cloture_pas_la_plage` ;
  - `test_relance_bloquant_no_speech_sans_marqueur_orphelin` (espion
    `postRecoveredJob` à 0) ;
  - `test_arret_reel_puis_verdict_tardif_prolonge_la_meme_plage` : l'arrêt ne clôt
    pas, k devient k+1 ;
  - `test_segment_neuf_mis_en_attente_clot_la_plage`.
- `tests/test_rec_retry_delai_retard_warmup.py` :
  `test_aucune_parole_ne_garde_ni_blob_ni_marqueur_perdu` (option A).
- `tests/test_navigateur_s33.py` : les deux tests 2xx et 204 du point 1.
- `tests/test_remise_a_zero_voix_manquante_execution.py` :
  `test_recommencer_remet_la_plage_a_zero`. Ce test fige le comportement, pas une
  ligne. La remise à null de « Recommencer » et la garde de génération se doublent,
  puisque « Recommencer » incrémente aussi la génération. Un mutant qui retire l'une
  OU l'autre le laisse vert (`scripts/preuve_p1.py`, 2026-12-02).
- `tests/test_e2e_alerte_voix_manquante.py` : vrai 422 `no_speech` du serveur, puis
  marqueur `‖ [1 min sans parole détectée]` dans la transcription, et bandeau rouge
  caché.
