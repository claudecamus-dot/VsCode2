# Mode gravitationnel (OFF par défaut)

Détail du mode activable décidé le 2026-10-23 (arbitrages GMAH 3, 7 et 8). Tant que le drapeau est OFF,
RIEN de ce fichier ne s'applique : R4, « comités en lecture seule » et « un seul rédacteur » valent à la lettre.

## Lire le drapeau

`py .claude/orchestration/gravite.py status` -> `gravite: on|off (plafond_bras=<4|10>, depuis=...)`.
Source : `gravite.actif_verifie()` (= `etat_verifie()[0]`), vrai seulement si `etat()['actif']` vaut strictement `true`,
sans `arret.flag`, avec un arbitrage encore valide et un état signé (clé inchangée) ; sinon `status` répond
`gravite: off` (`gravite: off (flag on, proof invalid)` si le drapeau est levé sans preuve valide).
Lire ON uniquement si la sortie commence par `gravite: on` ; tout le reste = OFF.
Ne jamais basculer le drapeau (`on`/`off`) sans demande explicite de l'utilisateur.

## Si ON

1. **Admission avant fan-out.** Avant de lancer N agents : `py scripts/plan_bras.py --demander N --agents <M>`
   où M = nombre d'agents en vol que l'orchestrateur suit lui-même (l'outil ne l'observe pas).
   Codes : 0 admis ; 1 refus de capacité (`cap_reached`, `worktrees_over_threshold`, `orphans_present`) :
   mettre en file ou réduire N, jamais contourner ; 2 état invalide ou `--agents` absent (fail-closed) : traiter comme un refus.
   Lecture seule : `py scripts/plan_bras.py --etat --agents <M>`. Consultatif : l'outil ne lance ni n'arrête rien.
2. **Plafond.** Plafond de bras du mode (`gravite.plafond_courant()`) : 4 en mode `standard` (`PLAFOND_STANDARD`),
   10 en mode `augmente` (`PLAFOND_AUGMENTE`, après la phrase tapée ADOPTE GMAH AUGMENTE) ; `status` l'affiche (`plafond_bras=`).
   `plan_bras` ne lit pas le mode (`DEFAUT_PLAFOND = 4`) : en mode `augmente`, lui passer `--plafond 10`.
   Ce plafond vaut UNIQUEMENT dans ce mode. Le plafond « 10 / 30 / Workflow » du § 2 ter
   reste la règle quand le drapeau est OFF, et reste un maximum absolu quand il est ON (le plus strict gagne).
3. **Dérogation R4 (auto-réparation, écritures de comité).** Seulement drapeau ON, avec retour arrière possible :
   `scripts/actions_gravitationnelles.py` (une action = UN commit sur `gmah-auto/<id>` dans un worktree donné,
   jamais de push, force ni stash). Annulation : `py scripts/actions_gravitationnelles.py annuler <id> --worktree <chemin>` ;
   inventaire : `... lister`. Ce script est présent dans l'arbre (`scripts/actions_gravitationnelles.py`) ;
   la dérogation reste soumise au drapeau ON (OFF ou script absent : R4 s'applique).
4. **Journal unique.** `log_run.py` reste le seul journal : passer le dict renvoyé par `appliquer` (champ proposé) ; pas de second journal.
   Un livrable à valider reste `en-attente-validation` (R5).

## Si OFF

Rien ne change : pas d'appel à `plan_bras`, pas d'écriture de comité, pas de dérogation.
