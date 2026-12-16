# Diagnostic — transcription du dernier enregistrement libre (entretien 24, 2026-11-27)

Demande utilisateur du 2026-12-01 13:25 : lancer le site, corriger les problèmes de transcription du
dernier enregistrement libre qui existent toujours, être prêt pour 14 h. Deux diagnostics en lecture seule
(agents `general-purpose` sonnet, moteur + verrou SQLite), croisés avec le journal `data/logs/app.log` et la base
(sqlite3 `mode=ro`). **Aucun correctif n'est appliqué à `app/`** (voir « Pourquoi rien n'est appliqué »). R4 : propose → arbitre → applique.

Niveau de preuve : CONSTAT = code/journal/base lu ; HYPOTHÈSE = non établi. Les références `fichier:ligne` des agents
n'ont pas toutes été relues par la session principale ; relues par elle : `audio_transcribe.py:124` (MODEL_SIZE = « medium »),
`:196-216`, `:2007-2049` (le `except TranscriptionError: raise` à 2019-2020 et le repli séquentiel à 2046-2049).

## Ce qui est mesuré

- Entretien 24 : mission 32, enregistré 13:11-13:59, 3 fichiers audio (19,3 + 19,3 + 7,9 Mo, intacts sur disque, ~48 min), texte conservé 1 321 caractères,
  `tranches_manquantes=2`, premier marqueur « ⚠ [segment 1 non transcrit (délai dépassé) — relance possible] ». `audio_file_jobs` : 1 ligne `failed`
  (« modèle de transcription pas prêt en 30 min »), 0 bloc. (base lue en lecture seule le 2026-12-01 13:30)
- `app.log` : 15 réponses `transcribe-segment` 503 (≈ 150 s, retry 240 s) entre 14:12 et 15:22 ; des 200 de 2 103 / 1 243 / 540 s (13:47-13:54) ;
  un 200 de **7 172 s** (fini 15:54:12) ; 3 × « Modèle des workers non chargé en 1800 s » (15:59:04, 16:58:00, 17:58:45) ; un 500
  `database is locked` sur `GET /interviews/24/retranscrire/statut` (16:52:37).
- Le code du 27/11 est le HEAD actuel pour `app/` (`git status -- app/` vide ; dernier commit `app/` = a8a81cf du 2026-11-18). Les stories 3.1-3.9 sont donc EN PLACE : elles bornent l'attente, elles ne la contournent pas.
- Préchauffage Whisper (écart entre les deux lignes de préchauffage d'un même démarrage, lecture du journal, indicatif) : 6 à 30 min du 28/11 au 01/12 ; **13 s** le 01/12 à 13:30 (cache disque chaud).
- `HF_HUB_OFFLINE=False` ; contrôle réseau du Hub chronométré le 01/12 : 1,8 s (pas la cause aujourd'hui ; le 27/11 non établi).

## Faits du brief infirmés par les agents

Chronologie inversée (les 200 longs PRÉCÈDENT la série de 503) ; premier 503 à `retry_after_s=30` ; « 1 worker retenu » à 15:28 (pas 3) ;
5e79f4f date du 2026-11-18 (pas 19) ; « des transcriptions live tournaient à 16:52 » NON ÉTABLI ; aucun `workers.log` dans `data/logs`.

## Causes, par probabilité

| id | gravité | constat | preuve | correctif proposé (NON appliqué) |
| --- | --- | --- | --- | --- |
| M-1 | élevé | Aucun worker de la retranscription n'est prêt en 1 800 s ; un worker vivant mais figé n'est détecté par rien avant la borne. Cause du blocage (import ? chargement ? saturation machine ?) : **information insuffisante** | CONSTAT (mécanisme) / HYPOTHÈSE (déclencheur) ; H « worker mort au spawn » réfutée (aucun « Bloc n/N en échec » au journal) | Journaliser `prets`, `servis`, `is_alive()` des workers avant le `raise` de `chargement()` (`audio_transcribe.py` ~1648) ; test sur le motif de `tests/test_transcription_s32.py:179-196`, assertion caplog |
| M-2 | élevé | Après `TranscriptionBloqueeError`, aucun repli sur le modèle chaud du serveur (`_model` chaud depuis 10:33) : 3 relances = 3 × 1 800 s perdues | CONSTAT (`audio_transcribe.py:2019-2020`) | `except TranscriptionBloqueeError:` avant `except TranscriptionError:` → si `_model` n'est pas None, `logger.warning(...)` puis `break` (retombe dans la boucle séquentielle 2046-2049) ; test : faux pool dont `prets` reste figé, `CHARGEMENT_MODELE_TIMEOUT_S=0.3`, modèle factice, tous les blocs rendus. **Rejoint la décision utilisateur en attente** sur l'attente `_get_model` sans borne |
| M-3 | élevé | La requête live n'a pas de borne de bout en bout : l'inférence se fait DANS `_MODEL_LOCK`, sans échéance ; 7 172 s tenus. Le 503 à 150 s vient de `_MODEL_LOCK.acquire(timeout=150, LIVE)` | CONSTAT (mécanisme) / HYPOTHÈSE (cause de la lenteur : CPU saturé ? `cpu_threads` par défaut ?) | Générateur `_borne(segments, fin)` levant `TranscriptionBusyError` entre deux segments faster-whisper (limite : pas d'interruption dans un segment) ; test : faux modèle lent, `SEGMENT_INFERENCE_MAX_S=0.2`, un 2e `acquire(timeout=1, LIVE)` doit réussir |
| M-4 | moyen | Dedup de segment : `TTL_VOL_S=3600` fait démarrer un second fil pour le même segment après 1 h ; le fil n'est pas tuable | CONSTAT (lecture agent) | à instruire avec M-3 |
| S-1 | élevé | Base en journal DELETE (pas WAL), `busy_timeout` 5 s : un lecteur échoue dès qu'un commit dépasse 5 s. Détenteur du verrou à 16:52 : **non identifiable** | CONSTAT (condition, PRAGMA lus) / HYPOTHÈSE (saturation) | `app/db.py:50` : `create_engine(..., connect_args={"timeout": 30})` ; test `PRAGMA busy_timeout >= 30000`, preuve P1 par `scripts/preuve_p1.py` sur copie. WAL + `synchronous=NORMAL` : hors minimal, arbitrage séparé |
| S-2 | moyen | Tout `OperationalError` « locked » rend 500 « Exception non gérée » ; seul « Enregistrer » répond 503 + Retry-After. `record_libre_confirm` et `create_segment_job` sans gestion de verrou (500, rejoué 2 s puis 6 s par `rec_retry.js`) | CONSTAT | `@app.exception_handler(OperationalError)` après `main.py:242` : « locked/busy » → 503 `{"code":"busy","retry_after_s":5}` + `Retry-After: 5` (contrat client `rec_retry.js:63`) ; test : `segment_jobs_status` patché pour lever `OperationalError`, modèle `tests/test_enregistrement_libre_jobs_et_confirmation.py:196` |
| S-3 | faible | Le sondage de statut charge la ligne `AudioFileJob` entière (avec `blocks`) et tous les jobs avec `text` | CONSTAT | `segment_jobs_status_light` (`interview_segment_jobs.py:490`) ; test : zéro SELECT sur `interview_segment_jobs.text` |
| M-5 | faible | `_LIVE_COMPTEUR` > 0 pendant toute la vie du fil live → le fond est plafonné à 1 worker (explique « 1 demandé » à 15:28) | CONSTAT | — |

Instrumentation proposée avec M-1/S-1 : WARNING si `_commit` ou `_battement` dépasse 2 s (`audio_file_jobs.py:105`, `:336`).

## Pourquoi rien n'est appliqué (décision de la session, à confirmer)

1. Le serveur 8020 tourne en `--reload` : toute édition de `app/` le redémarre et refroidit Whisper (13 s le 01/12, mais 6 à 30 min d'ordinaire). Avant une séance enregistrée à 14 h, c'est un risque réel pour le premier segment live.
2. Moteur de transcription = changement à risque : P1 (preuve par `preuve_p1.py`), P3 (`bmad-code-review` obligatoire avant commit), P5 (clic rejoué en vrai navigateur) ne tenaient pas dans la fenêtre. Mémoire : « un tour de correction répète le défaut qu'il corrige » — relire les correctifs.
3. M-1 n'a pas de cause établie : M-2 évite le symptôme (échec ×3), pas le blocage.

## Précautions pour la séance de 14 h (aucune édition de `app/`)

- Site : `scripts/serveur-dev.ps1 -Port 8020 -CheckOnly` avant de commencer ; vérifier que « préchauffage Whisper terminé » est postérieur au dernier redémarrage (13:30:06 le 01/12).
- Ne lancer NI retranscription (entretien 24) NI import d'audio long avant ou pendant la séance : le chemin « pool de workers » est celui qui cale (M-1) ; préférer l'enregistrement direct.
- Ollama a été redémarré à la main le 01/12 13:35 (il était arrêté depuis le 30/11 ~17:00) ; `qwen2.5:3b-instruct` préchauffé, résident jusqu'à 14:05 (`keep_alive` 30 min), rechargé en ~7 s ensuite.
- Pas de pytest/e2e/outil lourd pendant la séance. Case « Partager l'audio de l'onglet » à cocher en capture d'onglet (alerte « muet » sinon).

## À arbitrer

1. Appliquer S-1 + S-2 (db timeout 30 s + 503 « busy ») : oui / non ? (changent peu de lignes, aucun format de fichier)
2. Appliquer M-2 (repli sur le modèle chaud) et/ou M-3 (échéance d'inférence live) : oui / non, et M-2 tranche la décision en attente sur l'attente `_get_model` ?
3. Retranscrire l'entretien 24 (~48 min d'audio, durée de calcul non mesurée) : après correctif M-2, hors séance.
4. Fenêtre de redémarrage du site (après la séance) pour appliquer le lot avec preuve P1, revue, e2e, `-CheckOnly`, attente de « Whisper prêt ».

## Tests navigateur rejoués le 2026-12-01 sur le HEAD (`tests/test_e2e_enregistrement_libre.py`)

Run 1 (13:37, charge élevée) : 2 passés, 1 échec (`test_enregistrer_ouvre_la_fiche_tout_de_suite_puis_structurer_en_tache_de_fond`, badge « fait » absent après 90 s), 312,9 s. Rejoué seul (13:44) : 1 passé, 119,8 s.
Interprétation : sensible à la charge (comme noté le 2026-11-19), pas de défaut établi — non prouvé. Journaux : `C:\tmp\ready_1400\e2e_libre.log`, `e2e_libre_rejeu.log`.
