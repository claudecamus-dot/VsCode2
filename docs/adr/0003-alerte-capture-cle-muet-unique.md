# ADR 0003 — Alerte de capture : née aussi dans le navigateur, une seule clé `muet`

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01 : règle R5 ; AC2.3.2
  « une seule voix » reportée ; décisions du 2026-12-02, re-revue de la Story 2.3 :
  RR-3, RR-4, RR-5 ; revue du lot F3 du 2026-12-02, M1 : l'onglet doit être dans le
  mélange enregistré)
- Périmètre : `app/templates/interviews/record_libre.html` (`rendreAlerte`, `majTitre`,
  `niveauAlerte`, état `melangeEnregistre`, crochets `niveau` et `tabEtat` dans
  l'`on({…})` d'`i2dAudioSource`),
  `app/static/rec_audio_source.js` (crochet optionnel `tabEtat`, point 7). La mesure
  et la règle sont décrites par l'ADR 0002.

## Contexte

L'alerte « Vérifie le micro » de la story 2.1 n'a qu'une source : le verdict serveur.
Deux segments consécutifs répondus 422 `no_speech` posent `noSpeechActive`. Elle ne
peut donc pas venir avant ≈ 121 s, et elle est venue ≈ 45 min après le début du
silence sur l'entretien 25 de la mission 33.

AC2.3.1 ajoute une seconde source, née dans le navigateur : `niveauPlat`, posé par le
veilleur R5 (ADR 0002). Deux sources pour la même situation (« on n'entend
personne ») font courir trois risques :

- une double annonce dans la région `role=alert`, lue par les lecteurs d'écran ;
- deux textes à tenir cohérents pour une seule situation ;
- un conflit avec les autres causes d'alerte : partage d'onglet perdu (`partagePerdu`)
  et micro coupé (`sourceAvert`).

## Décision

1. **Une seule clé `muet` pour les deux sources.** Le terme du niveau est défini une
   seule fois (re-revue RR-5, 2026-12-02 ; revue du lot F3, M1) :
   `function niveauAlerte() { return niveauPlat && !sourceAvert && !(melangeEnregistre && i2dAudioSource.tabActive()); }`.
   La clé d'alerte vaut :
   `partagePerdu ? 'partage' : ((noSpeechActive || niveauAlerte()) ? 'muet' : (sourceAvert ? 'source' : null))`.
   - Le partage perdu passe d'abord, comme avant.
   - Le niveau plat CÈDE devant `sourceAvert` : un micro coupé donne trivialement un
     niveau plat, et la cause précise reste affichée.
   - Le niveau plat se TAIT quand l'onglet est RÉELLEMENT dans le mélange enregistré :
     décision de l'utilisateur du 2026-12-02 (constat A de la revue de la story, précisée
     par son arbitrage « Corriger dans ce lot » sur le constat M1 de la revue du lot F3).
     La mesure porte sur le micro seul, alors que la voix distante passe par l'onglet. Le
     verdict serveur, lui, reste. Le terme a deux facteurs, `melangeEnregistre` ET
     `i2dAudioSource.tabActive()` (méthode existante, déjà doublée par les harnais s21 et
     s33) ; le second est relu à chaque rendu, ce qui garde RR-3 (point 7) : piste coupée
     ou terminée, l'alerte se réarme.
   - **Pourquoi `melangeEnregistre`, et non `tabActive()` seul (M1).** `tabActive()` dit
     que la piste d'onglet VIT, pas qu'elle est enregistrée. Cocher « à distance »,
     partager l'onglet, décocher la case, Démarrer : `acquire(false)` rend le micro brut
     (`rec_audio_source.js:343`, `if (!remote || !tabActive()) return mic;`), mais rien ne
     détache le partage (seul `release()`, à l'arrêt, le libère) : `tabActive()` restait
     vrai et un micro plat ne donnait aucune alerte de niveau avant le verdict serveur
     (≈ 2 min). Même défaut par la dérogation « démarrer quand même, au micro seul »
     cliquée onglet partagé. `melangeEnregistre` dit ce qui est enregistré : posé UNE fois
     au démarrage, avec la décision d'`acquire`. La case et la dérogation sont lues au clic,
     une seule fois, dans `var melangeVoulu = remoteModeEl.checked && !remoteBypass`
     (`record_libre.html:2986`), l'argument même passé à `acquire` ; la résolution fait
     `melangeEnregistre = melangeVoulu && i2dAudioSource.tabActive()` (`:2994`). Repassé à
     vrai par le succès de `demanderPartage` (`:1242`, `swapSource` donne alors le mélange
     aux enregistreurs) ; remis à faux par `resetNiveau` (arrêt, « Recommencer »).
   - **Pourquoi une valeur posée au démarrage, et non une lecture en direct de la case et
     de la dérogation** (le plus petit diff, proposé d'abord, écarté sur preuve). La case
     est verrouillée de « Démarrer » à « Arrêter » (`:3078`, `:3138`), mais `remoteBypass`
     change quand même en cours d'enregistrement : le bouton de dérogation, dans le
     panneau qui reste visible case cochée, reste cliquable (`:1302-1305`), et le succès de
     `demanderPartage` réécrit la case et la dérogation (`:1250-1252`) APRÈS son propre
     `rendreAlerte()` (`:1248`) : une lecture en direct verrait, à ce rendu, les valeurs
     d'AVANT le partage.
   - **Lecture au clic, pas à la résolution d'`acquire`** (amendement de l'orchestrateur du
     2026-12-02, résidu de la première version fermé). La case n'est verrouillée qu'à la
     résolution (`:3078`) : une case basculée pendant l'attente de la permission du micro
     aurait décalé le terme de ce qu'`acquire` avait reçu au clic. Avec `melangeVoulu`, ce
     qu'`acquire` reçoit et ce que l'écran retient sont une seule valeur ; seul `tabActive()`, relu à la résolution (`acquire` l'évalue avant `buildMix()`, qui peut résoudre plus tard : si la piste se termine entre les deux lectures, le drapeau est faux alors que le flux est le mélange, soit une alerte de trop, jamais une alerte manquée). Le succès de `demanderPartage` ne pose le drapeau qu'en cours d'enregistrement (`if (recordingActive)`, `:1242`) : « Arrêter » cliqué pendant la fenêtre de partage l'a déjà remis à faux, et un partage réussi après l'arrêt ou avant « Démarrer » ne doit pas le reposer (test `test_arret_pendant_la_fenetre_de_partage_le_partage_reussi_ne_pose_pas_le_drapeau`).
   - Le même terme, `niveauAlerte()`, est lu aux trois sites : la clé, le préfixe
     d'onglet (point 4) et la ligne de durée. Il était écrit inline trois fois ; la
     re-revue (RR-5) l'a nommé, pour qu'un site ne puisse plus diverger des deux autres.
     Conséquence sur la durée, épinglée par un test : sous « micro coupé »
     (`sourceAvert`), la durée du niveau (`Silence depuis ~M min.`) ne s'affiche plus.
   - Le verdict serveur garde sa préséance actuelle sur `sourceAvert` (story 2.1,
     inchangée).
2. **Même texte d'alerte pour les deux sources.** Seul le texte de durée diffère :
   - `noSpeechActive`, seul ou avec `niveauPlat` : texte EXISTANT inchangé,
     `Silence depuis ~M min (N segments).`, où N = `noSpeechStreak` et M =
     `minutesDe(N)`, la fonction qui arrondit déjà les marqueurs, appelée au lieu
     d'être recopiée (re-revue RR-4) : 2 segments de 75 s donnent « ~3 min » ;
   - `niveauPlat` seul : `Silence depuis ~M min.`, où M = `niveauMinutes`, rendu par le
     veilleur.
3. **Une seule écriture dans la région `role=alert` par transition**, par la garde
   d'égalité existante. Passer du niveau plat au verdict serveur ne change pas la clé :
   rien n'est réannoncé.
4. **Le préfixe d'onglet « ⚠ Micro muet — »** (`majTitre`) vaut aussi pour
   `niveauAlerte()`. Onglet dans le mélange enregistré, le niveau ne préfixe plus
   l'onglet (décision de l'utilisateur du 2026-12-02) ; le verdict serveur le préfixe
   toujours.
5. **Câblage.** Le crochet `niveau` est ajouté dans l'`on({…})` existant.
   - Il ignore le tick hors enregistrement (`!recordingActive`).
   - Il n'appelle `rendreAlerte()` que sur un changement d'état (`r.change`), ou sur un
     changement de minutes pendant l'état plat. Pas d'écriture à chaque tick (4 par
     seconde).
   - « Recommencer » et l'arrêt remettent à zéro le veilleur, `niveauPlat` et
     `niveauMinutes`.
6. **Ce qui ne change pas** : le suffixe `:distance`/`:local` de la clé et le bouton de
   partage (AC2.3.2 reportée). Les harnais s21 et s33 extraient les fonctions par leur
   NOM : toute fonction auxiliaire lue par `rendreAlerte` ou `majTitre` doit figurer à
   leurs listes d'extraction. La première version n'en lisait aucune (expressions
   inline) ; la re-revue en lit deux, `niveauAlerte` (RR-5) et `minutesDe` (RR-4),
   ajoutées aux deux listes. Absentes, le harnais s21, permissif, les remplacerait par
   une doublure vraie au lieu de lever. Aucune méthode neuve d'`i2dAudioSource` n'est
   lue par `rendreAlerte`. La correction M1 n'ajoute aucune fonction (la condition reste
   inline dans `niveauAlerte`) : les listes d'extraction ne bougent pas. Elle ajoute deux
   états : `melangeEnregistre` (lu par `niveauAlerte`) et `remoteBypass` (lu au clic par
   `melangeVoulu`), stubés à leur valeur neutre dans le harnais s21 (permissif : un nom
   inconnu y serait une doublure vraie, donc le terme toujours faux), et
   `melangeEnregistre` dans le harnais s33 (`let` : un nom manquant lèverait).
   `melangeVoulu`, locale du gestionnaire de « Démarrer », n'existe pas dans le `.then`
   que le harnais s21 extrait : `_scenario` y joue d'abord le VRAI énoncé, extrait du
   template (sans `var`), puis le `.then`.
   La durée est elle aussi composée par une conditionnelle inline, sans
   `[…].filter(Boolean).join(' ')` : le rendu est identique dans le navigateur, et le
   bac à sable du harnais ne fournit pas `Boolean`. Il y rendait une espace finale que
   le navigateur ne rend pas (constat séparé, consigné au triage de la story).
7. **Piste d'onglet coupée** (re-revue RR-3, décision de l'utilisateur du
   2026-12-02). Une piste d'onglet `muted` rend `tabActive()` faux sans événement
   `ended` : `niveauAlerte()` changeait de valeur sans que la clé, le préfixe ni la
   durée soient redessinés avant le prochain changement d'état ou de minute du
   veilleur (point 5). `rec_audio_source.js` ajoute un crochet OPTIONNEL, `tabEtat`,
   enregistré par `on({ tabEtat })` et appelé par les écouteurs `mute` et `unmute`
   posés dans `shareTab()` à côté de `ended`. Un événement d'une session close
   (`release()`) ou d'un flux remplacé (re-partage) est ignoré : la génération ET
   l'identité du flux sont vérifiées. Sans crochet (`record.html`), rien ne change.
   Dans `record_libre.html`, le crochet a la forme de `tabLost` sans `partagePerdu`,
   parce qu'une piste coupée n'est pas un partage perdu : `refreshSource()`, puis
   `rendreAlerte()` pendant l'enregistrement. Conséquence avant l'enregistrement :
   `refreshSource()` fait suivre « Démarrer » à `sourceReady()` (piste coupée :
   bouton désactivé avec son titre existant ; piste rendue : bouton réactivé).

## Écarté

- **Une seconde clé `niveau` avec son propre texte.** Elle aurait fait deux annonces
  pour une seule situation, et deux textes à tenir cohérents.
- **Laisser le niveau plat passer devant `sourceAvert`.** La cause vague (« niveau
  plat ») aurait remplacé la cause précise (« micro coupé »).
- **Rendre l'alerte à chaque tick.** La garde protège la région `role=alert`, mais le
  titre d'onglet et le DOM auraient été réécrits quatre fois par seconde pour rien.
- **Une lecture en direct de la case et de la dérogation dans `niveauAlerte()`**
  (`remoteModeEl.checked && !remoteBypass && i2dAudioSource.tabActive()`, sans état
  neuf). Écartée sur preuve (point 1) : `remoteBypass` change en cours d'enregistrement,
  et le succès d'un partage réécrit la case et la dérogation après son rendu.

## Vérification

- `tests/test_alerte_voix_manquante_execution.py` : le vrai code inline appelé par le
  vrai crochet (harnais de la story 2.1).
  - `test_alerte_niveau_sans_verdict_serveur` : alerte et préfixe d'onglet sans verdict
    serveur ;
  - `test_priorite_partage_puis_niveau_puis_serveur_une_seule_annonce` : priorité des
    clés et une seule écriture dans la région `role=alert` ;
  - `test_source_avertie_garde_la_priorite_sur_le_niveau` : `sourceAvert` passe devant ;
  - `test_textes_de_duree_niveau_serveur_ou_les_deux` : les trois textes de durée ;
  - `test_niveau_reel_appele_par_le_vrai_code_inline` : crochet câblé, tick hors
    enregistrement ignoré, minute qui avance ;
  - `test_niveau_plat_puis_partage_reussi_alerte_tue`,
    `test_partage_perdu_pendant_le_plat_la_cle_partage_prime`,
    `test_sans_onglet_alerte_de_niveau_inchangee` et
    `test_verdict_serveur_onglet_partage_alerte_muet_inchangee` : onglet partagé, le
    niveau se tait aux trois sites et le verdict serveur reste (décision du
    2026-12-02) ;
  - `test_source_avertie_pendant_le_plat_aucune_duree_de_niveau` : sous `sourceAvert`,
    aucune durée de niveau ;
  - `test_identifiants_geles_stubs_poses_a_l_execution_du_harnais_s21` : chaque
    identifiant gelé est doublé à l'exécution du harnais s21, à sa valeur neutre
    (`melangeEnregistre` et `remoteBypass` s'y ajoutent à la revue du lot F3) ;
  - `test_piste_onglet_coupee_puis_rendue_alerte_redessinee_aussitot` : piste coupée
    puis rendue pendant le plat, clé, préfixe et durée redessinés aussitôt, sans tick ;
    coupée puis `ended` : clé `partage` (RR-3) ;
  - `test_tab_etat_hors_enregistrement_rafraichit_le_panneau_sans_rendre_l_alerte` :
    hors enregistrement, panneau de source rafraîchi, alerte non rendue (RR-3) ;
  - `test_avant_enregistrement_demarrer_suit_la_piste_onglet_coupee` : script entier,
    « Démarrer » suit `sourceReady()` quand la piste est coupée puis rendue (RR-3) ;
  - `test_banniere_du_verdict_serveur_arrondit_comme_les_marqueurs` : 2 segments de
    75 s donnent « ~3 min », et la bannière lit `minutesDe` (RR-4) ;
  - `test_les_trois_sites_lisent_le_meme_terme_niveau_alerte` : clé, préfixe et durée
    suivent `niveauAlerte()` (RR-5) ;
  - revue du lot F3, M1 (l'onglet doit être dans le mélange enregistré) :
    `test_case_decochee_onglet_encore_partage_le_niveau_plat_alerte` (le constat : case
    décochée, onglet encore partagé, le VRAI corps du démarrage, niveau plat : alerte
    `muet`, préfixe, durée, sans verdict serveur),
    `test_derogation_micro_seul_onglet_encore_partage_le_niveau_plat_alerte` (même défaut
    par la dérogation),
    `test_demarre_en_mode_distant_onglet_vivant_le_niveau_se_tait_puis_se_reveille_piste_coupee`
    (décision A conservée par le vrai démarrage ; piste coupée : l'alerte se réarme, RR-3),
    `test_derogation_puis_partage_reussi_en_cours_d_enregistrement_le_niveau_se_tait`
    (`melangeEnregistre` posé AVANT le rendu du succès),
    `test_script_entier_cocher_partager_decocher_demarrer_niveau_plat_alerte` et
    `test_script_entier_derogation_micro_seul_puis_partage_en_cours_d_enregistrement` (les
    mêmes parcours sur le script inline ENTIER : vrai clic sur « Démarrer », `acquire`
    résolu, vrai `rec_niveau.js` et vrai crochet `niveau`, 360 ticks plats ; le second
    relance les enregistreurs par le vrai `swapSource`, vérifié sur le flux partagé),
    `test_script_entier_case_basculee_pendant_la_demande_du_micro_le_terme_suit_le_clic`
    (`acquire` en attente : la case change entre le clic et la résolution, le terme suit
    la valeur du clic, dans les deux sens).
- `tests/test_rec_audio_source_niveau_execution.py` (RR-3, côté bibliothèque) :
  `test_piste_onglet_mute_unmute_crochet_optionnel_tab_etat` (crochet appelé à `mute`
  et à `unmute`, pas à `ended` ; sans crochet, aucune exception) et
  `test_tab_etat_ignore_apres_release_ou_pour_un_flux_remplace`.
- `tests/test_remise_a_zero_voix_manquante_execution.py` : remise à zéro à l'arrêt et
  à « Recommencer » ; écran chargé sans erreur quand `recNiveau` est absent. La garde
  `window.recNiveau ? … : null` est prouvée par mutant ; une lecture NUE de `recNiveau`
  ne lève pas dans ce harnais, qui ne la détecte donc pas (revue du 2026-12-02).
- `tests/test_e2e_alerte_voix_manquante.py` : vrai navigateur, faux micro au plancher,
  alerte en 110 s au plus avec `Silence depuis ~1 min.`, et arrêt qui la masque.
- `tests/test_alerte_no_speech_s21.py` : seules des entrées neutres ajoutées, puis à
  la re-revue une ligne d'extraction (`niveauAlerte`, `minutesDe`), puis à la revue du
  lot F3 deux entrées neutres de plus (`melangeEnregistre`, `remoteBypass`) et l'énoncé
  `melangeVoulu` joué avant le `.then` ; `git diff -U0` sans ligne `-`, aucune assertion
  modifiée.
- `tests/test_navigateur_s33.py` : des entrées neutres ajoutées, et deux assertions qui
  passent de `perdus == 2` à `perdus == 0`. Cela ne découle pas de cette ADR mais de
  l'option A : voir l'ADR 0004, point 1. À la re-revue, `niveauAlerte` et `minutesDe`
  rejoignent sa liste d'extraction. À la revue du lot F3, `let melangeEnregistre = false;`
  (harnais strict : un nom manquant lèverait).
