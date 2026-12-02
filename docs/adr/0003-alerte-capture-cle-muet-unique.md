# ADR 0003 — Alerte de capture : née aussi dans le navigateur, une seule clé `muet`

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01 : règle R5 ; AC2.3.2
  « une seule voix » reportée)
- Périmètre : `app/templates/interviews/record_libre.html` (`rendreAlerte`, `majTitre`,
  crochet `niveau` dans l'`on({…})` d'`i2dAudioSource`). La mesure et la règle sont
  décrites par l'ADR 0002.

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

1. **Une seule clé `muet` pour les deux sources.** La clé d'alerte vaut :
   `partagePerdu ? 'partage' : ((noSpeechActive || (niveauPlat && !sourceAvert && !i2dAudioSource.tabActive())) ? 'muet' : (sourceAvert ? 'source' : null))`.
   - Le partage perdu passe d'abord, comme avant.
   - Le niveau plat CÈDE devant `sourceAvert` : un micro coupé donne trivialement un
     niveau plat, et la cause précise reste affichée.
   - Le niveau plat se TAIT quand l'onglet est partagé (`i2dAudioSource.tabActive()`) :
     décision de l'utilisateur du 2026-12-02 (constat A de la revue de la story). La
     mesure porte sur le micro seul, alors que la voix distante passe par l'onglet. Le
     verdict serveur, lui, reste. `tabActive()` est une méthode existante
     d'`i2dAudioSource`, déjà doublée par les harnais s21 et s33 : le point 6 tient.
   - Le même terme, `niveauPlat && !sourceAvert && !i2dAudioSource.tabActive()`, est
     écrit inline aux trois sites : la clé, le préfixe d'onglet (point 4) et la ligne de
     durée. Conséquence sur la durée, épinglée par un test : sous « micro coupé »
     (`sourceAvert`), la durée du niveau (`Silence depuis ~M min.`) ne s'affiche plus.
   - Le verdict serveur garde sa préséance actuelle sur `sourceAvert` (story 2.1,
     inchangée).
2. **Même texte d'alerte pour les deux sources.** Seul le texte de durée diffère :
   - `noSpeechActive`, seul ou avec `niveauPlat` : texte EXISTANT inchangé,
     `Silence depuis ~N min (N segments).` ;
   - `niveauPlat` seul : `Silence depuis ~M min.`, où M = `niveauMinutes`, rendu par le
     veilleur.
3. **Une seule écriture dans la région `role=alert` par transition**, par la garde
   d'égalité existante. Passer du niveau plat au verdict serveur ne change pas la clé :
   rien n'est réannoncé.
4. **Le préfixe d'onglet « ⚠ Micro muet — »** (`majTitre`) vaut aussi pour
   `niveauPlat && !sourceAvert && !i2dAudioSource.tabActive()`. Onglet partagé, le
   niveau ne préfixe plus l'onglet (décision de l'utilisateur du 2026-12-02) ; le
   verdict serveur le préfixe toujours.
5. **Câblage.** Le crochet `niveau` est ajouté dans l'`on({…})` existant.
   - Il ignore le tick hors enregistrement (`!recordingActive`).
   - Il n'appelle `rendreAlerte()` que sur un changement d'état (`r.change`), ou sur un
     changement de minutes pendant l'état plat. Pas d'écriture à chaque tick (4 par
     seconde).
   - « Recommencer » et l'arrêt remettent à zéro le veilleur, `niveauPlat` et
     `niveauMinutes`.
6. **Ce qui ne change pas** : le suffixe `:distance`/`:local` de la clé et le bouton de
   partage (AC2.3.2 reportée). Aucune fonction auxiliaire neuve dans `rendreAlerte` ni
   dans `majTitre` : ce sont des expressions inline, parce que le harnais extrait ces
   fonctions par leur NOM. Aucune méthode neuve d'`i2dAudioSource` n'est lue par
   `rendreAlerte`. La durée est elle aussi composée par une conditionnelle inline, sans
   `[…].filter(Boolean).join(' ')` : le rendu est identique dans le navigateur, et le
   bac à sable du harnais ne fournit pas `Boolean`. Il y rendait une espace finale que
   le navigateur ne rend pas (constat séparé, consigné au triage de la story).

## Écarté

- **Une seconde clé `niveau` avec son propre texte.** Elle aurait fait deux annonces
  pour une seule situation, et deux textes à tenir cohérents.
- **Laisser le niveau plat passer devant `sourceAvert`.** La cause vague (« niveau
  plat ») aurait remplacé la cause précise (« micro coupé »).
- **Rendre l'alerte à chaque tick.** La garde protège la région `role=alert`, mais le
  titre d'onglet et le DOM auraient été réécrits quatre fois par seconde pour rien.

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
    identifiant gelé est doublé à l'exécution du harnais s21, à sa valeur neutre.
- `tests/test_remise_a_zero_voix_manquante_execution.py` : remise à zéro à l'arrêt et
  à « Recommencer » ; écran chargé sans erreur quand `recNiveau` est absent. La garde
  `window.recNiveau ? … : null` est prouvée par mutant ; une lecture NUE de `recNiveau`
  ne lève pas dans ce harnais, qui ne la détecte donc pas (revue du 2026-12-02).
- `tests/test_e2e_alerte_voix_manquante.py` : vrai navigateur, faux micro au plancher,
  alerte en 110 s au plus avec `Silence depuis ~1 min.`, et arrêt qui la masque.
- `tests/test_alerte_no_speech_s21.py` : seules des entrées neutres ajoutées
  (`git diff -U0` sans ligne `-`), aucune assertion modifiée.
- `tests/test_navigateur_s33.py` : des entrées neutres ajoutées, et deux assertions qui
  passent de `perdus == 2` à `perdus == 0`. Cela ne découle pas de cette ADR mais de
  l'option A : voir l'ADR 0004, point 1.
