# Diagnostic — entretien libre prisme.ia (mission 33, entretien 25), 2026-12-01 14:08-16:02

Demande utilisateur du 2026-12-01 (≈ 16:10) : « je viens de finir l'entretien libre pour prisme.ia avec beaucoup d'erreur de
segment à nouveau, à analyser, corriger et faire en sorte que cela ne se reproduise pas autant ». Analyse en LECTURE SEULE
(journal `data/logs/app.log`, base `data/app.db` en `mode=ro`, sauvegardes audio de `data/recordings/`). **Aucun correctif n'est
appliqué à `app/`** : le playbook `dev-verifie` exige une story d'`epics.md` et la salle `atelier-dev` avant d'écrire (voir « À arbitrer »).
Niveau de preuve : CONSTAT = code/journal/base/audio lu ou mesuré ; HYPOTHÈSE = non établi. Horodatages : journal en heure locale, base en UTC.

## Verdict

Les 65 « erreurs de segment » ne sont **pas des échecs de transcription** : ce sont 65 minutes où le micro n'a rien capté. La voix de
l'interlocuteur n'a **pas été enregistrée pendant ≈ 95 min** (à partir de ≈ 14:25-14:30) ; le texte ne contient que les questions de
l'utilisateur. Même mode d'échec que la mission 16 (2026-07-30, Google Meet, « une seule voix sur deux »). Whisper n'a perdu aucune parole
présente dans l'audio (cohérence ci-dessous). La **cause** de la perte de capture (case « à distance » non cochée, partage d'onglet perdu,
bascule vers un casque) est **non établie** : l'état du navigateur n'est pas lisible côté serveur.

## Ce qui est mesuré

- **Journal** : 100 `transcribe-segment` de 14:12 à 16:08 : 35 × 200 (36 à 1 007 s chacun, somme 7 020 s) et 65 × 422 `no_speech` (1 à 4 s chacun,
  VAD seul). 0 × 503, 0 × 500 de segment. Le seul « Exception non gérée » (15:44:23) est la tâche de fond `warm_up_ollama` (timeout 300 s, après un 200).
  Le **premier** 422 de la séance date de **15:20:05**. Rafales de 19 (15:39), 19 (15:46) et 12 (15:54) requêtes en 1 à 4 s chacune : compatibles avec des
  « Relancer tous les segments » (HYPOTHÈSE, l'écran n'est pas journalisé) ; chaque rejeu rend le même 422.
- **Base** : entretien 25 (mission 33, créé 16:07:58 local), `a_transcrire`, 0 tour, `tranches_manquantes=0` ; texte brut 21 671 car. dont **65 marqueurs**
  « ⚠ [segment N non transcrit (aucune parole détectée) — relance possible] » ; texte réel 17 000 car. (≈ 2 914 mots). 16 jobs de tranche (positions 0-15) :
  14 `done`, 2 `failed` (pos 10 : « Ollama n'a pas répondu à temps », **40 mots** + 4 marqueurs ; pos 15 : « Aucun tour de parole détecté », **28 mots** + 12 marqueurs).
  Les marqueurs sont retirés avant l'IA (`ai_common.strip_segment_markers`) : l'IA a reçu 40 et 28 mots.
- **Audio** (6 sauvegardes, 114 min, VAD avec les options de l'application + RMS par minute ; script `vad_backups.py`, sortie `C:\tmp\ready_1400\vad_backups.json`) :
  parole VAD totale 1 205 s (20,1 min) ; **83 minutes sur 115 sous 3 s de parole** ; niveau RMS médian −61 dBFS pendant ces minutes (70 sur 83 sous −50, minimum −69, maximum −31 = bruits brefs ; les 32 minutes de parole : médiane −24, aucune sous −43 ; micro vivant, bruit de fond, pas du
  silence numérique) ; 1re sauvegarde : parole continue (54-60 s/min, −21 dBFS) pendant ≈ 16 min (une pause à la minute 8), puis chute ; interventions isolées ensuite à −26/−30 dBFS (vraisemblablement la voix de l'utilisateur au micro — HYPOTHÈSE).
- **Cohérence texte/audio** : ≈ 2 914 mots pour 20,1 min de parole VAD = 145 mots/min (débit normal) ; bloc initial 2 314 mots ↔ 15,2 min de parole en sauvegarde 1 ; blocs suivants ≈ 600 mots
  ↔ 295 s de parole (≈ 100 mots d'écart, ≈ 40 s) = au plus le segment en vol à l'enregistrement (HYPOTHÈSE). **Hors ≈ 40 s, rien de récupérable ne reste dans l'audio.**
- **Contenu** : après le bloc initial (conversation à plusieurs voix), uniquement des questions de l'utilisateur et des accusés (« Oui ? D'accord, ok. ») ; les réponses de l'interlocuteur manquent.

## Défauts de l'application (les nôtres)

| id | constat | preuve |
| --- | --- | --- |
| D1 | **Le silence est traité comme un échec** : un marqueur « non transcrit … relance possible » par minute muette (65), bandeau rouge « 65 segments de transcription non abouti », boutons de relance qui rejouent les mêmes octets (le bandeau l'admet : `record_libre.html:1227-1230`) | CONSTAT |
| D2 | **L'alerte « aucune parole » est tributaire de la file de transcription** : elle ne naît qu'à la réponse 422 du serveur (`record_libre.html:1889`), dans l'ordre FIFO (`pumpSegments`). Le 1er segment muet n'est traité qu'à 15:20:05 alors que le silence dure depuis ≈ 14:30 : ≈ 45-50 min de retard (déduit de l'ordre FIFO) | CONSTAT (code, journal) / retard exact déduit |
| D3 | Case « à distance » **décochée** : l'alerte dit « Vérifie le micro sélectionné et le volume de la salle », **sans bouton de partage** (`reparable = remoteModeEl.checked && …`, `record_libre.html:956-969`). `tabLost` ne sonne que sur `ended` de la piste d'onglet (`rec_audio_source.js:312`), pas sur un son d'onglet devenu plat | CONSTAT (code) |
| D4 | Case « à distance » **décochée par défaut**, sans mémoire du dernier choix (`record_libre.html:66`) | CONSTAT |
| D5 | **Whisper lent sous charge** : 35 requêtes = 7 020 s pour ≈ 20 min de parole décodée (facteur ≈ 5,8 sur la parole, ≈ 3,3 sur les 35 min d'audio envoyé ; mini 36 s, maxi 1 007 s pour un segment de 60 s). Cause de la charge : NON ÉTABLIE (visio Chrome/Teams, Ollama en parallèle, bridage d'un i7-1355U 15 W, 5,4 Go de RAM libres sur 31,6) | CONSTAT (durées) / HYPOTHÈSE (cause) |
| D6 | Enregistrer avec un segment en vol (16:07:58, dernier 200 à 16:08:56) : son texte est perdu (≤ 1 min), `transcription_incomplete` + audio présent force `a_transcrire` et **0 tour** malgré 14 tranches `done` (`interviews_libre.py:305`) | CONSTAT (code, base) |
| D7 | Tranches IA : pos 10 échoue sur 40 mots avec un message « tronçon trop volumineux » **faux** (stall Ollama) ; pos 15 : 28 mots → « aucun tour » | CONSTAT |

## Correctifs proposés (NON appliqués — R4)

- **C1 — veilleur de niveau côté navigateur** (prévention, temps réel, indépendant de la file) : un `AnalyserNode` de mesure sur l'entrée (jamais sur le chemin d'enregistrement) ; plat < −50 dBFS
  pendant ≥ 90 s en cours d'enregistrement → même alerte épinglée. Fichiers : `rec_audio_source.js`, `record_libre.html`, `record.html`. Preuve : harnais node (modèle `tests/test_alerte_no_speech_s21.py`) + e2e réel.
- **C2 — message « une seule voix »** : si de la parole a été vue puis ≥ 5 segments muets d'affilée, le texte nomme la situation (« seule ta voix semble captée… ») et le bouton de partage s'affiche même case décochée.
- **C3 — case « à distance » mémorisée** (dernier choix, `localStorage` en try/catch) ou cochée par défaut : décision produit.
- **C4 — silence ≠ erreur** : un seul marqueur par plage de silence, bandeau calme (non rouge), aucune relance proposée ; le motif de `strip_segment_markers` doit couvrir le nouveau marqueur.
- **C5 — tranches** : message d'erreur juste (stall ≠ volume) ; seuil de contenu pour une tranche quasi vide. Fichiers : `interview_segment_jobs.py`, `ai_common.py`.
- **C6 — charge** : pas d'appel Ollama pendant un segment live en vol, et/ou modèle de direct plus petit (le `medium` reste pour la retranscription depuis l'audio) — dépend du banc d'essai ci-dessous.

## Vitesse de Whisper au repos (banc d'essai du 2026-12-01, 2 fenêtres de 60 s de parole, mêmes options que l'application)

Mesuré de 16:37 à 16:50, machine au repos apparent (charge CPU 0 % juste avant ; Chrome ×27 et Teams ouverts), script `bench_whisper.py`, sortie `C:\tmp\ready_1400\bench_whisper.log` :
`medium` int8, `cpu_threads` par défaut : **129,9 s pour 60 s de parole continue** (148 mots), soit RTF 2,17 ; chargement du modèle 25,6 s. Le commentaire de tête d'`audio_transcribe.py`
(2026-07-16) donnait un RTF de 0,84-0,88 en séquentiel sur ce type de contenu : écart d'un facteur ≈ 2,5 (poste, charge ou bridage thermique — NON ÉTABLI). Conséquence arithmétique :
une conversation continue ne peut pas être suivie en direct ; la file prend du retard à chaque minute dense (cf. D2/D5). Résultats complets (2 fenêtres de 60 s de parole, mots transcrits entre parenthèses) :

| modèle (int8) | fenêtre 1 | fenêtre 2 | chargement |
| --- | --- | --- | --- |
| `medium`, threads par défaut | 129,9 s (148 mots), RTF 2,17 | 129,8 s (96 mots), RTF 2,16 | 25,6 s |
| `medium`, `cpu_threads=8` | 271,9 s, RTF 4,53 | 121,5 s, RTF 2,02 | 24,2 s |
| `small`, threads par défaut | **27,8 s (144 mots), RTF 0,46** | **19,4 s (99 mots), RTF 0,32** | 6,7 s |

Lecture : plus de threads n'apporte **aucun gain net** (272 s puis 121 s : variance dominée par l'environnement, pas un levier) ; `small` est 4,7 à 6,7 × plus rapide, donc tient le temps réel
avec une marge de 2 à 3 × ; le nombre de mots est voisin de celui de `medium` sur les mêmes fenêtres, mais la **qualité** (noms propres, vocabulaire métier, recouvrements — raison du passage à `medium`,
en-tête d'`audio_transcribe.py`) n'est PAS mesurée : à comparer par l'utilisateur sur un extrait réel avant tout changement de défaut. Deux mesures par configuration, une seule machine : ordre de grandeur, pas une garantie.

## Entretien 25 — que faire

- Ne PAS relancer la retranscription complète (114 min) : l'audio ne contient rien de plus que le texte (≤ 1 min de parole en écart), et le chemin « pool de workers » est celui qui cale (M-1, diagnostic du 27/11).
- Sur la fiche : « Structurer le texte disponible » (confirmation à l'écran) — les 14 tranches `done` portent déjà les tours ; clic de l'utilisateur, aucune écriture automatique en base réelle.
- Seul moyen de récupérer les réponses de l'interlocuteur : un enregistrement produit par la visio elle-même (Teams/Meet), à importer comme fichier audio — s'il existe.

## À instruire en salle `atelier-dev` (ce que le texte de la story 2.3 ne tranche pas)

- **Tolérance aux bruits brefs (AC2.3.1)** : sur les 83 minutes silencieuses, 13 ont un RMS entre −50 et −31 dBFS (bruits brefs, moins de 3 s de parole VAD). Un compteur « plat 90 s consécutives » sans tolérance serait remis à zéro par chacun d'eux :
  définir la mesure (fenêtre glissante, percentile, durée de bruit tolérée) et la rejouer sur l'audio de la mission 33 (`C:\tmp\ready_1400\vad_backups.json` donne le niveau par minute, pas par seconde : refaire la mesure à la seconde).
- **Marqueur de silence « mis à jour en place » (AC2.3.3)** : une substitution qui change la longueur du texte interagit avec `coveredLen` / `flightSliceEnd` (bookkeeping des tranches dans `record_libre.html`, voir ses commentaires « revue R3-M4 »,
  « coveredLen=68 pour un texte de 59 »). Variante sans toucher aux offsets : aucun marqueur dans le texte, compteur d'affichage séparé. À trancher avec l'utilisateur après instruction.
- **Blobs des segments muets** : aujourd'hui gardés en mémoire « au cas où » (`record_libre.html:1227-1230`) ; sans relance proposée, les garder ou non.

## Retranscription complète sur copie (2026-12-01 soir) — CORRIGE « rien de plus dans l'audio »

Script `C:\tmp\retrans_1201\retrans.py` (medium int8, beam 2, VAD, 6 sauvegardes, 3 274 mots, hors base) ; comparaison `cmp.py` par 4-grammes : 88 % des mots retrouvés dans la fiche.
**≈ 200 mots de parole de l'utilisateur absents de la fiche**, sauvegarde 5 (début ≈ 15:28), minutes 15:30-19:54 du fichier (≈ 15:44-15:48, ≈ 4 min) : risque d'explosion/démultiplication des agents, rôles de supervision, « petit starter », adhérence client. Texte : `C:\tmp\retrans_1201\apport_nouveau.txt` (à intégrer par l'utilisateur). Bribes de 8-13 mots en sauvegarde 1 (négligeables). Les réponses de l'interlocuteur restent absentes.
**HYPOTHÈSE NON VÉRIFIÉE** : ce passage a été classé `no_speech` (422) à tort pendant la rafale de 15:46 (19 requêtes en 1-4 s). Si confirmée, le direct perd de la vraie parole en plus de la capture : à ajouter au périmètre de la story 2.3 (AC2.3.3 : « silence ≠ erreur » suppose que le 422 est fiable). Vérification possible : rejouer le VAD du direct sur les blobs correspondants ; pas fait.

## Non établi

Pourquoi la capture s'est perdue vers 14:25-14:30 ; si les rafales de 422 sont des relances manuelles ; la cause de la charge machine ; si l'alerte (et laquelle) s'est affichée à l'écran avant 15:20.

## Arbitrages rendus le 2026-12-01 (avant 16:53, réponse à la question posée en séance)

1. **Périmètre : C1 + C2 (alerte temps réel + message clair), C4 (silence ≠ erreur), C3 (mémoriser « à distance »), C6 (rattraper la file).** C5 (messages d'erreur des tranches IA) NON retenu.
2. **Cadre : « Créer la story d'abord »** — l'utilisateur lance `bmad-create-epics-and-stories` ; l'agent ne crée jamais la story (playbook `dev-verifie`, R4). Dérogation à la salle `atelier-dev` NON accordée : elle reste due après la story.
   Brouillon fourni : `.claude/triage/2026-12-01-story-proposee-voix-manquante.md`.

## Reste à arbitrer / à faire

1. Création de la story (utilisateur), puis reprise : salle `atelier-dev` → worktree → preuve P1 (`scripts/preuve_p1.py`) → `bmad-code-review` (P3) → e2e navigateur (P5) → journal `en-cours` AVANT la 1re écriture sous `app/`.
2. Modèle de direct plus petit : comparaison de qualité `small` / `medium` par l'utilisateur sur un extrait réel (mission 33, minutes 2-3 par exemple) avant tout changement de défaut.
3. Redémarrage du site 8020 après fusion : fenêtre hors séance (un changement sous `app/` refroidit Whisper), `-CheckOnly`, attendre « préchauffage Whisper terminé ».
4. Entretien 25 : « Structurer le texte disponible » sur la fiche (clic de l'utilisateur) ; chercher un enregistrement Teams/Meet de la réunion pour récupérer les réponses de l'interlocuteur.
