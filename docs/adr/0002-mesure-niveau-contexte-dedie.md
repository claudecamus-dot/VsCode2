# ADR 0002 — Mesure du niveau d'entrée : un contexte audio dédié, hors du chemin d'enregistrement

- Date : 2026-12-02
- Statut : accepté (arbitrages de l'utilisateur du 2026-12-01, salle atelier-dev
  de la Story 2.3 : règle R5)
- Périmètre : `app/static/rec_niveau.js` (décision), `app/static/rec_audio_source.js`
  (mesure), `app/templates/base.html` (chargement). Revient sur l'en-tête de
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
   mélange, ni à un enregistreur, ni à une destination. Toutes les 250 ms, un tick
   appelle le crochet `niveau(dbfs, performance.now())`. Le contexte n'existe que si
   l'écran a enregistré ce crochet par `on({ niveau })`. Il démarre dans
   `acquire(remote)` dès que le micro est obtenu, dans les DEUX modes, et s'arrête
   dans `release()`.
3. **L'échec est ouvert partout.** Un contexte qui n'est pas `running` ne produit
   aucun tick : suspendu par le navigateur, il rendrait des zéros, donc un faux
   « plat ». Une exception à la création arrête la mesure. Un crochet qui lève est
   avalé. Un trou de mesure vide la fenêtre. Dans tous ces cas, il n'y a pas
   d'alerte de niveau, et l'alerte serveur de la story 2.1 reste.
4. **Un chargement classique, sans `defer`.** `base.html` charge `rec_niveau.js`
   après `rec_retry.js`, parce que le script inline de l'écran lit `window.recNiveau`
   à son exécution.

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
  `dest`, mesure optionnelle, contexte suspendu.
- `tests/test_rec_niveau_chargement_execution.py` : module défini quand l'inline le
  lit ; un `defer` rend le test rouge.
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
