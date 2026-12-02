# ADR 0002 — Mesure du niveau d'entrée : un contexte audio dédié, hors du chemin d'enregistrement

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01, salle atelier-dev
  de la Story 2.3 : règle R5 ; arbitrages du 2026-12-02, revue de la Story 2.3,
  § B et § G : horloge Worker, contexte suspendu ; re-revue du 2026-12-02, RR-1 :
  rafale du worker regroupée ; revue du lot F3 du 2026-12-02, M2 : limite du
  regroupement épinglée, nuance du risque accepté)
- Périmètre : `app/static/rec_niveau.js` (décision), `app/static/rec_audio_source.js`
  (mesure), `app/static/rec_horloge_mesure.js` (horloge de la mesure),
  `app/templates/base.html` (chargement). Revient sur l'en-tête de
  `rec_audio_source.js` (« en micro seul on rend le flux BRUT, sans AudioContext »).

## Contexte

L'alerte « Vérifie le micro » de la story 2.1 naît du verdict serveur : deux segments
de 60 s consécutifs répondus 422 `no_speech` (`NOSPEECH_ALERT_AFTER = 2` ×
`SEGMENT_MS`). Elle ne peut donc pas venir avant ≈ 121 s, et vient en pratique bien
plus tard, parce que les segments sont traités dans l'ordre de la file. Mission 33,
entretien 25 : le premier segment muet a été traité ≈ 45 min après le début du
silence.

AC2.3.1 demande une alerte née dans le navigateur, sans attendre aucun verdict
serveur, sous deux contraintes : la mesure n'est jamais sur le chemin
d'enregistrement (en micro seul, le flux enregistré reste le flux brut), et elle
échoue ouverte.

Jusqu'ici, en micro seul, `rec_audio_source.js` ne créait aucun AudioContext : le cas
présentiel ne payait pas le risque d'un contexte suspendu par le navigateur. Or
mesurer un niveau exige un AnalyserNode, donc un contexte.

## Décision

1. **Une décision pure, séparée de la mesure.** `rec_niveau.js` expose
   `window.recNiveau.creer()` : un veilleur sans DOM ni horloge propre.
   `niveau(dbfs, tMs)` rend `{ plat, change, minutes }` ; `etat()` et `reset()`
   complètent l'interface. Règle R5 :
   - puissance moyenne LINÉAIRE des 360 derniers ticks (90 s à 250 ms) ;
   - état « plat » sous `NIVEAU_PLAT_DBFS` (−50 dBFS), fin à `NIVEAU_FIN_DBFS`
     (−47 dBFS) : hystérésis ;
   - un trou de mesure de plus de `TROU_MAX_MS` (5000 ms) vide la fenêtre ;
   - un tick invalide (pas un nombre, NaN, horodatage non croissant) est ignoré sans
     rien mettre à jour ; `-Infinity` vaut puissance nulle.

   Les constantes sont exportées et épinglées par un test.
2. **Une mesure sur un contexte DÉDIÉ** (`ctxMesure`). Un AnalyserNode (fftSize 2048)
   est alimenté par `createMediaStreamSource(micStream)` et relié à rien : ni au
   mélange, ni à un enregistreur, ni à une destination. À chaque tick de l'horloge
   (point 5), toutes les `TICK_MS` (250 ms), la mesure lit l'analyseur et appelle le
   crochet `niveau(dbfs, performance.now())`. Le contexte n'existe que si
   l'écran a enregistré ce crochet par `on({ niveau })`. Il démarre dans
   `acquire(remote)` dès que le micro est obtenu, dans les DEUX modes, et s'arrête
   dans `release()`.
3. **L'échec est ouvert partout.** Un contexte qui n'est pas `running` ne produit
   aucun tick : suspendu par le navigateur, il rendrait des zéros, donc un faux
   « plat ». Une exception à la création arrête la mesure. Un crochet qui lève est
   avalé. Un trou de mesure vide la fenêtre. Dans tous ces cas, il n'y a pas
   d'alerte de niveau, et l'alerte serveur de la story 2.1 reste. Décision AD (b) :
   un contexte de mesure suspendu ne produit aucun tick, l'alerte de niveau se tait
   sans signal, seul le verdict serveur reste (décision de l'utilisateur du 2026-12-02).
4. **Un chargement classique, sans `defer`.** `base.html` charge `rec_niveau.js`
   après `rec_retry.js`, parce que le script inline de l'écran lit `window.recNiveau`
   à son exécution.
5. **L'horloge de la mesure est un worker dédié** (`rec_horloge_mesure.js`). Onglet
   caché, Chromium cale les minuteries de la page sur la seconde : le `setInterval`
   de page qui cadençait la mesure tombait à 1 tick/s, et l'alerte R5 venait vers
   6 min au lieu de 90 s. C'est pourtant le cas d'usage principal du distanciel :
   l'utilisateur est sur l'onglet de la visio, l'onglet de l'app est caché. Le
   `setInterval` d'un worker dédié garde sa cadence. Mesure du 2026-12-02 (Edge
   headless, micro simulé, onglets vérifiés `hidden`, run de 9 min,
   `C:/tmp/s23_lot/mesure_b/mesure_540.log`) :

   | Horloge, onglet caché | ticks/min | trou max | alerte R5 (360 ticks) |
   | --- | --- | --- | --- |
   | `setInterval` de page (l'app avant ce point 5) | 59-60 | 1023 ms | 358,4 s |
   | `setInterval` de page, page avec sortie audio | 59-60 | 1015 ms | 355,5 s |
   | AudioWorklet | 230-240 | 590 ms | 90,4 s |
   | Worker dédié | 239-240 | 284 ms | 89,4 s |

   Le palier de 1 tick/min n'a pas été observé en 9 min (cause non établie).
   Protocole : la page envoie au worker UN message, la période (`recNiveau.TICK_MS`
   si le module est chargé, sinon 250 ms, lue au démarrage de la mesure) ; le worker
   poste alors un message par période, et chaque message accepté (rafale regroupée,
   ci-dessous) déclenche sur la page la MÊME lecture qu'avant (garde `running`,
   `getFloatTimeDomainData`, dBFS, crochet).
   La règle R5 garde sa lettre (360 ticks × 250 ms). Repli, échec ouvert, sur
   `setInterval(lecture, période)` dans trois cas : `Worker` absent, constructeur
   qui lève, événement `error` du worker (404, refus CSP : un échec de chargement
   n'arrive qu'en asynchrone). Jamais deux horloges : `arreterMesure()` termine le
   worker ET efface le repli, et un message ou une erreur d'un worker arrêté ou
   remplacé est ignoré. Le fichier est servi par l'app sous `/static/` (public ; la
   CSP, `script-src 'self' 'unsafe-inline'` sans `worker-src`, l'admet par sa source
   `'self'`) : jamais de worker `blob:`, CSP inchangée. Sans crochet `niveau` (cas de
   `record.html`), aucun worker n'est créé.

   **Rafale regroupée** (re-revue RR-1, arbitrage de l'utilisateur du 2026-12-02 :
   « Coder le regroupement »). Après un blocage du fil principal, les messages du
   worker restés en file arrivent en rafale. Chacun relirait le même instantané de
   l'analyseur, et ces lectures tiendraient lieu d'une durée que rien n'a mesurée. Sur
   le chemin worker seulement, un message arrivé moins d'une demi-période (125 ms à
   250 ms) après le précédent message ACCEPTÉ est ignoré. Le délai se mesure à
   `performance.now()`, l'horloge des horodatages passés au crochet `niveau`. La
   référence appartient à chaque démarrage d'horloge (`demarrerHorloge`) : une
   nouvelle horloge part à neuf. Elle ne bouge que sur un message accepté : un flux
   régulier plus serré que la demi-période garde une lecture sur deux, sans famine. Le
   repli `setInterval` est inchangé.

   Risque accepté par l'utilisateur : un message en retard de plus d'une demi-période,
   suivi d'un message à l'heure, fait perdre une lecture, car le second arrive moins de
   125 ms après le premier. « Jamais plus tôt » vaut pour le DÉCOMPTE des lectures, pas
   pour la moyenne de la fenêtre (revue du lot F3, 2026-12-02 ; `rec_niveau.js:49-56`) :
   l'alerte ne vient jamais avant 360 lectures, donc jamais avant 90 s de mesure, et
   chaque lecture perdue retarde ce plancher de 250 ms. Mais la décision se prend sur la
   moyenne linéaire des 360 dernières lectures : quand cette moyenne se tient au seuil
   (−50 dBFS à l'entrée, −47 dBFS à la sortie), une lecture perdue décale la fenêtre d'une
   lecture et peut déplacer la décision d'une lecture, dans un sens ou dans l'autre (une
   lecture sonore perdue, seule à tenir la moyenne au-dessus de −50 dBFS, peut faire
   venir l'alerte plus tôt ; une lecture muette perdue peut la retarder). Effet marginal,
   borné par le plancher de 360 lectures, non mesuré. Marge mesurée avant le
   regroupement, onglet caché : écart max
   359 ms entre deux lectures (lane F2, Vérification, e2e onglet caché), puis 430 ms
   au rejeu de `baf41d3` après fusion (2026-12-02 : 360 lectures en 89,9 s, 4,01/s,
   `C:/tmp/s23_lot/apres_fusion/test_e2e_alerte_onglet_cache.log`), soit 109 puis
   180 ms de retard pour une tolérance de 125 ms : la tolérance a déjà été dépassée
   une fois sur ce poste, avant tout regroupement. Après le regroupement, même e2e
   (2026-12-02) : 360 lectures en 90,0 s (4,00/s), écart max 400 ms, alerte à 93,1 s
   contre 92,9 s au rejeu de `baf41d3`. 400 ms dépasse une période plus la
   demi-période (375 ms) : un retard de plus de 125 ms s'est produit au moins une
   fois et a pu coûter une lecture (déduit, non mesuré).

## Pourquoi un contexte séparé, et pas celui du mélange

- En micro seul, le flux enregistré reste le flux brut : rien ne change pour les
  MediaRecorder, comme l'exige l'AC.
- Le contexte du mélange porte sa propre surveillance. Quand il ne redémarre pas,
  `reprendre()` signale `resume`, et l'écran affiche « l'enregistrement peut être
  silencieux » (`record_libre.html`). Ce message serait faux en micro seul, où ce
  contexte n'enregistre rien.
- Un contexte suspendu rend des zéros. Partager le contexte du mélange aurait
  confondu « le navigateur a suspendu l'audio » et « personne ne parle ».

## Vérification

- `tests/test_rec_niveau_decision.py` : règle, hystérésis, trou de mesure, tick
  invalide, constantes.
- `tests/test_rec_audio_source_niveau_execution.py` : analyseur jamais relié à
  `dest`, mesure optionnelle, contexte suspendu ; horloge worker (un tick par
  message, aucun `setInterval` quand il marche), période `TICK_MS` sinon 250 sur
  les deux horloges, repli unique sur constructeur qui lève et sur `error`, message
  ou erreur tardifs après l'arrêt ignorés, une seule horloge vivante après Arrêter
  puis Démarrer, aucun tick d'un contexte suspendu sur le chemin worker, aucun
  worker sans crochet `niveau` (`record.html`). Rafale regroupée (RR-1) :
  `test_rafale_du_worker_regroupee_en_une_lecture_repli_jamais_regroupe` (20 messages
  en 5 ms : une lecture ; messages espacés d'une période : tous lus ; repli jamais
  regroupé), `test_flux_du_worker_toutes_les_100_ms_une_lecture_sur_deux_sans_famine`
  et `test_horloge_redemarree_repart_a_neuf_message_de_l_ancien_worker_ignore`
  (référence propre à chaque horloge : redémarrée moins de 125 ms après la dernière
  lecture, son premier message est lu ; l'ancien worker reste ignoré). Limite du
  regroupement (revue du lot F3, M2) :
  `test_regroupement_limite_124_125_126_ms_horloge_exacte_reference_sur_le_dernier_accepte`
  (horloge exacte : un message à 124 ms du dernier message ACCEPTÉ est ignoré ; à 125 ms
  et à 126 ms il est lu ; accepté à T, ignoré à T + 124, le message à T + 125 est lu : un
  message ignoré ne déplace pas la référence). Il épingle la limite elle-même
  (`rec_audio_source.js`, `if (t - dernierAccepte < periode / 2) return;`), que les écarts
  des tests précédents (0,25 à 100 ms, puis 250 ms) ne posaient pas entre 100 et 250 ms.
- `tests/test_horloge_mesure_execution.py` : le script du worker, exécuté dans une
  portée de worker simulée, poste un message par période reçue ; une période
  illisible bat à 250 ms ; le fichier est servi sans authentification, avec un type
  JavaScript.
- `tests/test_rec_niveau_chargement_execution.py` : module défini quand l'inline le
  lit ; un `defer` rend le test rouge.
- `tests/test_e2e_alerte_voix_manquante.py` : vrai navigateur, onglet au premier
  plan, micro plat : alerte de niveau au plus 110 s après le clic. Mesuré le
  2026-12-02 après le regroupement (RR-1) : alerte à 92,5 s après le clic, contre
  91,5 s au rejeu de `baf41d3` (`C:/tmp/s23_lot/phase2b/avant_plan.log`).
- `tests/test_e2e_alerte_onglet_cache.py` : même montage, onglet d'enregistrement
  caché (vérifié à chaque relevé). Mesuré le 2026-12-02 : alerte de niveau 92,2 s
  après le clic, 360 lectures en 89,8 s onglet caché (4,01/s, écart max 359 ms).
  Sur le code d'avant ce point 5 (horloge de page), le même test est rouge : pas
  d'alerte à 110 s, 1,01 lecture/s onglet caché, heure R5 projetée vers 359 s
  (projection à cette cadence, pas une mesure). Rejoué après le regroupement (RR-1),
  le 2026-12-02 : alerte de niveau 93,1 s après le clic, 360 lectures en 90,0 s onglet
  caché (4,00/s, écart max 400 ms), `C:/tmp/s23_lot/f3/logs/e2e_onglet.log`.
- Rejeu hors ligne sur des séries de niveaux dérivées de sauvegardes audio réelles
  (calibrage de l'atelier-dev, aucun audio client dans le dépôt) : 0 tick en
  désaccord avec la référence R5 sur 27 372. R5 alerte 7 plages muettes sur 7 de la
  mission 33, avec une latence médiane de 75 s.

## Écarté

- **Règle littérale « 90 s consécutives sous −50 dBFS ».** Elle n'alertait que 3
  plages muettes sur 7 de la mission 33 : un bruit bref remet le compteur à zéro.
  L'utilisateur a retenu R5 le 2026-12-01.
- **Mesurer dans le mélange (`buildMix`).** Cela lie la mesure au partage d'onglet et
  au signal `resume` du contexte de mélange (voir plus haut).
- **`acquire({ mesure: true })`.** `acquire(remote)` prend un booléen positionnel :
  un objet est truthy, donc lu comme « mode distant ».
- **Un seuil abaissé par configuration pour accélérer les tests.** Un test en vrai
  navigateur avec un seuil abaissé ne prouverait pas la constante : un `900`
  passerait. L'e2e attend la vraie fenêtre de 90 s.
- **Garder le `setInterval` de page et documenter la limite.** Onglet caché,
  l'alerte viendrait vers 6 min (358,4 s mesurées), dans le cas d'usage principal du
  distanciel.
- **Une fenêtre bornée en temps (90 s d'horodatages).** Elle alerte à 90 s même à
  1 tick/s, mais s'écarte de la lettre de R5 (360 ticks × 250 ms, arbitrée le
  2026-12-01) ; l'échantillonnage resterait clairsemé onglet caché (environ 43 ms
  d'audio lues par seconde au lieu d'environ 170 ms, déduit, non mesuré) ; et un
  palier de 1 tick/min viderait la fenêtre à chaque trou de plus de 5 s s'il
  s'appliquait.
- **Une horloge AudioWorklet.** 4 ticks/s aussi (230-240 ticks/min, trou max
  590 ms), mais plus lourde : un module de worklet et un nœud relié à la sortie par
  un gain nul.
- **Un worker `blob:`.** La CSP (`script-src 'self' 'unsafe-inline'`, ni `worker-src`
  ni `child-src`, donc `script-src` décide) le refuse ; un fichier servi par l'app passe.
