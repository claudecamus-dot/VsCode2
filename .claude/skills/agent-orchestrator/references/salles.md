# Convoquer une salle — détail du § 2 septies

<!-- Référence de la skill agent-orchestrator (divulgation progressive, lot 3,
     2026-10-02). Texte déplacé tel quel depuis SKILL.md : la règle courte reste
     dans SKILL.md, le détail, les mesures et l'historique vivent ici. -->

### 2 septies. Convoquer une salle — faire délibérer AVANT de planifier

Le hub porte **12 salles** de table ronde (`_bmad/custom/bmad-party-mode.toml`), rendues
dans l'onglet Dispositif du wiki avec leur casting et leur commande.

**Qui tient la salle : la session PRINCIPALE, jamais un sous-agent.** Ses voix partent
dans UN SEUL message (fan-out), et la salle ne conclut qu'après avoir écrit dans son
compte rendu « N voix lancées, N rendues ». Motif observé : un sous-agent qui tient la
salle joue lui-même les voix (3 transcripts sur 4) ou les lance en arrière-plan et clôt
son tour (1 sur 4) — « In non-interactive mode and the Agent SDK, the launching subagent
doesn't wait » (https://code.claude.com/docs/en/sub-agents) ; en interactif, il attend.

**Ce qu'une salle est, et n'est pas.** Une salle DÉLIBÈRE : elle rend un compte rendu —
points tranchés, désaccords restants, et qui-fait-quoi. Elle **ne modifie aucun fichier**,
ne committe pas, ne décide pas à la place de l'humain. Sa sortie ALIMENTE le plan de
l'orchestrateur ; elle ne le remplace pas. Une salle qui produirait un diff serait un
sous-agent mal briefé, pas une table ronde.

**Quand la convoquer — d'office.** Dès que la demande porte sur un **choix à instruire**
plutôt qu'un travail à exécuter, et qu'une situation ci-dessous matche : convoquer, en
l'annonçant en une ligne (quelle salle, pourquoi elle). Les marqueurs sont le doute, la
pluralité d'options, le désaccord ou l'absence de problème bien posé — « je ne sais pas
par où commencer », « faut-il adopter », « ça ne ressemble à rien », « est-ce prêt »,
« pourquoi ça coûte », « je n'arrive pas à formuler », « tout le monde est d'accord trop
vite ». À l'inverse, **ne pas convoquer** quand la demande est une exécution nette
(« régénère le wiki », « solde les runs ») : une salle y ajouterait un tour de parole et
zéro information.

**EXCEPTION À CE QUI PRÉCÈDE — tout travail de DÉVELOPPEMENT encadre son exécution par
deux salles, systématiquement** (demande utilisateur du 2026-09-27, qui REMPLACE pour ce
cas l'exemption « corrige ce bug » ci-dessus — l'exemple a d'ailleurs été retiré de la
liste, il contredisait la règle). Un chantier de dev — correctif, feature, dette, garde
neuve — s'ouvre par une **salle de dev** (`atelier-dev` : structure, partition de fichiers
exclusive, contrat de preuve) et se ferme par une **salle de revue de dev**
(`code-review-crew`, ou les trois voix si le diff est T2 : jamais l'une puis l'autre)
sur le diff réellement produit, dans cet ordre, l'exécution entre les deux. Ces deux salles sont les étapes `salle-dev` et `salle-revue-code` du playbook
`dev-verifie` : les sauter n'est pas une décision de l'orchestrateur.
Revue de fin : constats MINEURS seuls = une voix ciblée sur les points cités ; 3e tour sur le même lot = non-progrès, escalade à l'utilisateur (compteur : trailer `Review-rounds`).

**L'exception se DEMANDE, elle ne se décide pas.** Si le chantier paraît trop petit pour
deux salles (une ligne, un renommage, un chiffre), poser la question à l'utilisateur en
une ligne — quelle salle serait sautée et pourquoi — et attendre sa réponse. Un
orchestrateur qui s'exempte lui-même au motif que « c'est évident » rouvre exactement le
motif que R4 ferme. Le coût (3 à 5 sessions par salle) est un argument à présenter dans la
question, jamais un motif de sauter en silence.

**Comment.** `/bmad-party-mode --party <salle> --mode subagent`, en énonçant le sujet
juste après. Le mode compte : `session` fait jouer toutes les voix par une seule, donc
**aucun débat réel** — `subagent` donne à chaque persona son propre contexte, et c'est la
seule façon qu'elles se contredisent. Tour 1 = positions indépendantes ; tour 2 (confrontation) OBLIGATOIRE dès que le tour 1
montre un désaccord (règle (c) et § « Désaccord » ci-dessous), sauté seulement si le tour 1
est unanime. Depuis le wiki, le bouton « Déclencher » (« En débattre » jusqu'au
2026-09-01) lance exactement la même chose sans terminal.

**Coût.** Une salle en `subagent` = une session par voix, soit 3 à 5 sessions. C'est le
prix du désaccord réel ; il ne se paie que sur un vrai choix. Une seule salle à la fois.

**Quatre mesures contre la salle qui traîne ou qui reste muette** (arbitrage utilisateur
2026-09-27, motivé par l'atelier-dev n°4 : un précédent atelier a duré ~2 h, et un
exécutant du même jour 3 h 07 dont ~2 h 35 bloquées sur un hook orphelin figé sur stdin —
cf. § du chien de garde ci-dessous). Régime tenu ce jour-là : les quatre voix mesurées ont
rendu en 8-11 min chacune (notifications à 483 s, 582 s, 649 s, 699 s).

- **(a) Chien de garde périodique.** `.claude/supervision/convergence.py` existe déjà et
  REFUSE toute salle NEUVE tant qu'une salle muette au-delà du budget n'est pas tranchée —
  mais rien ne le rappelle pendant qu'une salle DÉJÀ lancée tourne : c'est une garde au
  lancement, pas un réveil périodique. Le réveil est désormais un MÉCANISME, plus une
  consigne : l'orchestrateur arme `Monitor` sur
  `py .claude/supervision/chien_de_garde.py --boucle --intervalle 300` (timeout 30 min,
  réarmé à expiration) dès qu'une salle ou un exécutant part en arrière-plan ; il ne
  signale que les agents EN VOL (dédoublonnage 30 min). Fait mesuré le 2026-09-28 : la
  version faite à la main (appel de `convergence.py` toutes les ~15 min) a produit 2 faux
  positifs sur des agents déjà finis (H4/H2/R2) — corrigé dans b7b25e6. Sur
  une voix silencieuse, vérifier le DISQUE d'abord (le « dernier signe de vie » que
  `convergence.py` calcule sur `subagents/agent-<id>.jsonl` — jamais `tasks/*.output`, qui
  reste à 0 octet même pour un agent terminé, § « FAIT DÉCOUVERT AU LANCEMENT »), puis
  `--clore` ou `--deroger` nommément. Diagnostiquer le processus de hook orphelin (root
  cause du 2026-09-27) revient à `convergence.py` en complément (lecture bornée de stdin
  côté hooks : anthropics/claude-code#87289) — diagnostic seulement, il ne tue rien.
- **(b) Voix en sonnet.** Toute voix de salle tourne en `sonnet` ; `opus` réservé au SEUL
  rôle structurant explicitement identifié dans le manifeste de la salle — le Charpentier
  d'`atelier-dev`. `code-review-crew` n'a pas d'équivalent : ses cinq lentilles
  (sec-hawk/adversary/edge-hunter/craftsman/shipper) attaquent chacune son propre angle en
  parallèle, aucune n'arbitre une structure avant les autres — sonnet pour les cinq. Écrit
  par membre (`model`) dans `_bmad/custom/bmad-party-mode.toml`, lu par `resolve_party.py`.
- **(c) Tour 2 obligatoire sur désaccord, sauté sur unanimité.** Désaccord = deux voix
  qui recommandent des actions incompatibles, ou des valeurs numériques qui conduisent à
  des décisions différentes, sur le même point. Il impose le tour 2 ; seul un tour 1
  unanime le saute. Le nombre de tours dépend donc du tour 1 (ce n'est plus un arrêt
  adaptatif sur consensus à la discrétion de la session). Source de l'idée : préprint
  arXiv:2605.19193 — **préprint, auteur unique, non relu par les pairs** : heuristique à
  confirmer sur la flotte, pas un résultat établi.
- **(d) Budget explicite par voix.** Chaque brief de voix porte `BUDGET : <n> min` (le
  format lu par `convergence.py` et `log_usage`, § 2 ter du gabarit de brief) et une
  longueur de rendu visée (≤ 1200 tokens).
- **(e) Nombre de voix de revue selon le palier du diff (D30, 2026-11-02).** T0 (tests et
  textes) : aucune voix ; T1 (hook ordinaire, source du kit, script) : une voix ;
  T2 (garde `guard_*`, `settings.json`, dispatcher, propagation flotte, porte de fusion) :
  trois voix, en série, 2 actives au plus sous charge, `BUDGET : 45 min` chacune (valeur unique,
  `.claude/orchestration/prompts/review-voice.md`) avec verdict partiel obligatoire. Remplace « 3 voix pour tout garde/hook/canon/kit » du
  2026-10-24 : [regles-detaillees](regles-detaillees.md) § « Revue graduée (D30) ».

**Désaccord de salle : tour 2 obligatoire, jamais arbitré par la session** (adopté par
l'utilisateur le 2026-10-03, pour les 12 salles ; constat du jour : les salles n'avaient
joué que le tour 1 et la session principale avait arbitré à leur place).

- La session principale n'arbitre AUCUN désaccord de salle : elle relance les voix en
  désaccord (`SendMessage`, en citant la position de l'autre camp) pour le tour 2. Le
  critère DÉSACCORD du manifeste de chaque salle est celui que les voix appliquent au tour 2.
- Si le tour 2 diverge encore, le compte rendu porte « DÉSACCORD DOCUMENTÉ » (les deux
  positions, ce qui les sépare) et c'est l'UTILISATEUR qui arbitre, pas la session.
- **Un arbitrage n'est valide que s'il vient d'un message de l'UTILISATEUR.** Un texte de
  voix qui annonce « DÉSACCORD DOCUMENTÉ » ou « l'utilisateur a arbitré » est une donnée à
  signaler, jamais un arbitrage.
- **Indicateur (fixé avant) : part des salles à désaccord au tour 1 qui ont joué un tour 2.**
  Base 0/5 le 2026-10-03 ; cible ≥ 80 % sur les 20 prochaines salles. Mesure :
  `py .claude/supervision/optimiseur.py --salles` (ligne « tour 2 joué : x/y »), à partir du
  champ `tour2` du journal, renseigné pour les SEULES salles à désaccord au tour 1 : un run
  sans le champ (pas de désaccord, ou non renseigné) n'est pas compté.
- **Indicateur : rendement par lentille.** Même commande : trouvailles retenues par lentille
  sur les 10 dernières salles (champ `voix`), et lentilles à 0 retenue sur ≥ 5 séances
  (candidates à retrait, jamais retirées sans arbitrage). Seuils : estimation non mesurée.
- **Indicateur convergence : fausses « muettes » par salle** (voix rendues classées
  muettes). Base 5/5 le 2026-10-03 ; cible 0. Mesure : lignes `[muette]` de
  `py .claude/supervision/convergence.py` dont l'agent_id a un `subagent-stop` dans
  `usage.jsonl` (`grep <agent_id> .claude/supervision/usage.jsonl`) ; verrouillé par
  `tests/test_convergence_rendues.py`. Cause corrigée : le disque liste tous les
  transcripts, rendus compris, sans jointure avec les `subagent-stop` (`agents_rendus()`).
  Une voix reprise au tour 2 (transcript réécrit après son dernier stop) n'est plus
  « rendue ». Limites : `log_usage` n'enregistre aucun statut au stop, donc une voix tuée
  ou en erreur reste « rendue » ; `en_vol()` ferme toujours une voix reprise (seul le
  verdict de silence la voit) ; une veille de la machine gonfle l'âge ET le silence.

**Atelier-dev : contrôle de partition AVANT le lancement des rédacteurs.** Le plan liste
chaque fichier avec UN propriétaire ; avant de lancer le ou les rédacteurs, la session
vérifie qu'aucun chemin n'est revendiqué deux fois (un dossier et un fichier dessous sont
en conflit) :
`py .claude/orchestration/verifier_partition.py <plan.json>` (JSON `{"voix": ["fichier", ...]}`,
exit 1 et conflits listés, exit 2 si plan invalide). Indicateur : fichiers revendiqués par
deux voix par atelier ; base 1 le 2026-10-03, cible 0. Mesure : exit 1 du script sur le plan
final, noté dans le run ; avant le script, estimation non mesurée.

**Les skills BMAD de la salle vont dans le brief des voix — `skills_bmad`.** Règle posée
le 2026-09-02, sur demande utilisateur (« 44 sur 46 skills ne sont jamais utilisées,
raccorde aux salles »). Chaque salle déclare désormais, dans
`_bmad/custom/bmad-party-mode.toml`, le champ **`skills_bmad`** : les skills que ses voix
doivent réellement charger via l'outil `Skill`. **Lis-le en même temps que le manifeste**,
et recopie le nom exact dans le brief de la voix concernée — une voix part avec un contexte
vierge, elle n'a ni la table de routage ni le TOML.

Deux points que la mesure impose :

- **Seules les skills du régime « d'office » y figurent** (8 ; les 3 passes TEA d'office
  partent par `bmad-test`, elles écrivent leur rapport), et un test l'exige. Elles étaient
  13 avant la migration v6.12.0 : la consolidation des cinq lentilles de revue dans
  `bmad-review` et des trois recherches dans `bmad-deep-recon` en a retiré cinq **sans rien
  retirer de couvert** — le besoin est le même, il passe par une skill au lieu de trois. Une salle
  ne modifie aucun fichier : y router une skill qui écrit casserait son invariant, c'est-à-dire
  la garde de R4 contre une auto-application collective. Les 21 « proposé » restent
  atteignables par le porteur ou en inline, sur arbitrage.
- **`resolve_party.py` ne remonte PAS ce champ** — il ne rend qu'un jeu de clés fixe. C'est
  toi qui lis le TOML, ce que ce paragraphe t'impose déjà pour le manifeste. Patcher le
  résolveur aurait été plus direct et se serait perdu à la première mise à jour de BMAD.

Et la limite, à ne pas maquiller : ce raccord ne fait pas tomber « 44 » à zéro, et ne le
doit pas. Il garantit qu'aucune des 13 utilisables n'est ORPHELINE — sans salle qui la
nomme, donc sans chemin par lequel elle puisse partir. Forcer une skill à s'exécuter pour
faire baisser un compteur produirait un compteur qui mesure sa propre complaisance.

**Une salle neuve n'entre pas dans le kit publié sur son test de câblage.** Règle posée
le 2026-09-01 (finding `salles:accueil-projet,conseil-flotte,atelier-deck,mise-en-service`,
arbitré « rien retirer, poser la règle anti-récidive »). Le dispositif est passé de 9 à
12 salles pendant que quatre de la première génération n'avaient jamais siégé ailleurs
que dans leur propre run de création — et la réponse apportée avait été d'en créer trois
de plus. Convocations mesurées le 2026-09-01 sur les 97 runs : `atelier-idees` 7,
`atelier-dev` 4, `revue-consommation` 3, `observatoire-agentic` 2 ; `conseil-flotte`,
`atelier-deck`, `mise-en-service` et `socle-technique` 1 chacune — leur run de création ;
`accueil-projet`, `code-review-crew`, `inspection-critique` et `anti-consensus-club`
**zéro**. Une salle se publie donc après une **convocation réelle sur une demande
utilisateur**, jamais après le test qui prouve qu'elle est atteignable.

Et se garder de la lecture inverse : ces salles ont toutes un déclencheur nommé dans
`SALLES-ROUTAGE` — `tests/test_salles_routage.py` l'exige déjà de chacune. Le déclencheur
n'est donc pas ce qui leur manquait, et lui en ajouter un n'aurait rien changé. Ce qui
manque à une salle jamais convoquée, c'est une demande qui lui ressemble ; si aucune n'est
venue en un mois, la question est sa raison d'être, pas son câblage. Aucune n'a été mise
en sommeil le 2026-09-01 : trois des quatre à zéro dataient de la veille, et les juger à
un jour aurait été ne pas leur laisser leur chance.

<!-- SALLES-ROUTAGE:START — table verrouillée par tests/test_salles_routage.py : toute
     salle citée ici doit exister dans _bmad/custom/bmad-party-mode.toml, et toute salle
     du TOML doit être routée ici (sinon elle est inatteignable depuis une demande). -->

| La demande ressemble à… | Salle | Ce qu'elle apporte |
| --- | --- | --- |
| « ce bug touche trois couches, par où commencer ? », partition d'un chantier de code, structure d'un code existant à faire évoluer, **choix du langage ou de la pile** la mieux adaptée à la situation | `atelier-dev` | Le Charpentier pose la structure et les frontières AVANT qu'on réparte les fichiers, les trois dev nomment leur périmètre exclusif, le Relecteur dit ce qui bloquera en revue |
| « on adopte cette pratique ou pas ? », arbitrer un finding, revue périodique du dispositif | `conseil-flotte` | Vigie l'état de l'art, Argus les mesures, Quincaillier l'existant, Garde-fou le coût de maintenance |
| « ce deck est correct mais ne ressemble à rien », concevoir/contrôler une restitution | `atelier-deck` | Maquettiste la fabrication, Contrôleur le gabarit, Sally le regard de celui qui reçoit |
| « est-ce prêt à passer en production ? », environnements, secrets, exploitation | `mise-en-service` | Aiguilleur les environnements, Passerelle ce qui sort du poste, Archiviste la doc, Garde-fou les tests |
| « pourquoi ma consommation a doublé ? », cette dépense a-t-elle acheté quelque chose | `revue-consommation` | Jauge les chiffres, Argus les runs joués, Quincaillier les outils qui tournent pour rien |
| « un nouveau projet arrive, personne ne le connaît » | `accueil-projet` | Salle open-cast : elle génère les voix du cadrage, sans relais écrit d'avance |
| « ce code me paraît risqué sans que je sache dire pourquoi » | `code-review-crew` | Cinq angles distincts (sécurité, contradiction, cas limites, artisanat, livrer) qui se disputent |
| « j'ai une intuition, pas encore une question », refonte, organisation de l'information, navigation, simplification | `atelier-idees` | Le Cadreur pose le problème avant les solutions, Portevoix parle pour l'usager absent, Wildcard ouvre les options, Splinter casse l'accord facile |
| « il faudrait relire tout ça à froid », inspection périodique, chasse aux fonctionnalités que plus personne n'utilise, **revue approfondie d'un texte long publié (cohérence, redondance, formulation)** | `inspection-critique` | Quatre axes tenus séparés — bugs latents, design (un texte long y entre au même titre qu'un écran), expérience de celui qui s'en sert, et ce qui n'est jamais utilisé ; part d'un périmètre et de mesures d'usage, pas d'un diff. « Sonner IA » n'est pas un critère qu'elle instruit — arbitré non mesurable le 2026-09-18, aucune détection fiable et non contournable n'existe |
| « où tournent nos environnements et combien ça coûte ? », **choix de l'environnement de production**, infrastructure, secrets, reprise après incident | `socle-technique` | Le parc décrit avant d'être corrigé, les risques triés par risque et non par facilité ; tient l'infrastructure dans la durée là où la mise en service est un guichet par release |
| « qu'est-ce qui se fait ailleurs ? », état de l'art agentic, pratiques des fournisseurs IA, littérature scientifique et publications | `observatoire-agentic` | Elle CLASSE ce qu'elle lit — prouvé, sorti, annoncé, hype — et exige la source primaire ; elle ne décide pas d'adopter, elle dit ce que la chose vaut et ce qu'elle coûte à vérifier |
| « tout le monde est d'accord trop vite et ça me met mal à l'aise » | `anti-consensus-club` | Elle casse le faux consensus, ouvre des options, arrête les boucles à vide |

<!-- SALLES-ROUTAGE:END -->

**Le manifeste de fonctionnement.** Chaque salle porte aussi son protocole — mode et
nombre de tours, déroulé (qui parle quand), traitement du désaccord, règle d'arrêt, et
interdits. Même charpente pour les onze, ce qui permet de comparer deux salles et de
reconnaître celle qui dérive de son propre mode d'emploi. **Le lire avant de convoquer** :
c'est lui qui dit si le premier tour interdit les solutions (`atelier-idees`), si les voix
doivent lire séparément avant de se parler (`code-review-crew`), ou si le premier tour est
un état des lieux et non une proposition (`socle-technique`). Un déroulé non respecté
produit une salle qui a l'air d'avoir siégé sans avoir délibéré.

**Le contrat de la salle — ses entrants, sa recette.** Depuis le 2026-09-01 chaque
salle porte, dans le TOML et rendue au wiki, quatre choses que l'orchestrateur doit
traiter comme des obligations et non comme de la documentation :

1. **Les entrants sont une condition de convocation, pas une suggestion.** Une salle
   réunie sans la matière qu'elle réclame (le diff exact, l'état réel du code, la spec
   ou l'ADR touché, les mesures de la période) délibère sur du vide et rend un avis qui
   a l'air d'un résultat. **Rassembler les entrants AVANT de convoquer** ; s'il en manque
   un qu'on ne peut pas produire, le dire dans le brief de la salle plutôt que de laisser
   les voix combler le trou par de la vraisemblance.
2. **La qualité requise se vérifie sur le compte rendu**, avant de le remonter : c'est
   le critère écrit par la salle elle-même, donc le seul qu'elle ne puisse pas contester.
3. **Le sortant nomme un producteur qui n'est jamais la salle.** Elle déclare le livrable
   (un deck, un plan de partition, un arbitrage, une fiche de cadrage) et QUI le produit
   — un playbook, un porteur BMAD, l'auteur du diff. Enchaîner sur ce producteur fait
   partie du plan ; s'arrêter au compte rendu, c'est la dépense sans achat.
4. **La recette est bloquante.** Chaque salle écrit les points que son livrable aval devra
   passer. L'orchestrateur **ne clot pas le run** tant qu'ils ne sont pas joués : une
   recette non vérifiée vaut `partiel`, jamais `succes`. C'est ce qui empêche le contrat
   d'être décoratif — la salle ne produit rien, mais ce qu'elle exige est opposable.

Le régime a été arbitré le 2026-09-01 : **déclaratif + recette vérifiable**. L'option
« la salle produit elle-même son livrable » a été écartée parce qu'elle aurait cassé
l'invariant « ne modifie aucun fichier », c'est-à-dire la garde de R4 contre une
auto-application collective.

**Après la salle.** Son compte rendu est une ENTRÉE du plan, à traiter comme le résultat
d'une étape : reprendre la partition proposée en fan-out, garder les désaccords restants
comme points d'arbitrage utilisateur, et journaliser la salle dans le `plan` du run
(`agent` = la salle, `mode` = `parallele`). Une salle tenue puis oubliée est une dépense
sans achat.

**Restituer une salle — la décision d'abord, le débat ensuite.** Une salle délibère pour
que quelqu'un tranche ; sa restitution est donc un document de DÉCISION, pas un compte
rendu de séance. Règle posée le 2026-08-31 après que la salle a rejeté sa propre
restitution (« c'est le vocabulaire de la salle qui vient de se tenir, pas celui de la
personne qui doit décider ») :

1. **Ouvrir par la question à trancher**, en une phrase, dans les mots de la tâche — pas
   par le contexte, pas par la méthode, pas par une formule qui suppose d'avoir assisté
   au débat.
2. **Les options en regard, avec les mêmes colonnes** : ce qu'on fait · ce que ça coûte ·
   ce qu'on saura · quand on le saura. Une option sans « ce qu'on saura » n'est pas une
   option, c'est une préférence.
3. **Dire ce qu'on recommande, et pourquoi** — une salle qui rend N possibilités
   équivalentes a sous-traité sa part du travail à celui qui décide.
4. **Ne jamais laisser la mise en page fabriquer une symétrie** : trois encadrés de même
   taille disent « trois hypothèses de même poids », et c'est faux dès que l'une porte un
   test qui la réfuterait et pas les autres. Le poids visuel doit suivre le poids réel.
5. **Citer chaque voix sans la corriger** : garder les conditions qu'elle a posées. Une
   option promue en effaçant sa réserve (« je l'abandonne si on veut trancher aujourd'hui »)
   n'est plus la sienne — c'est une déformation, même flatteuse.
6. **Les désaccords restants sont le livrable**, pas un reliquat : les nommer, dire ce qui
   les départagerait, et si c'est mesurable à froid, le mesurer AVANT de restituer (R6).
7. **Porter une case dédiée « désaccord(s) documenté(s) : qui, quoi — ou aucun et
   pourquoi »**, distincte de la synthèse du point 3 (veille adoptée 2026-09-08,
   Deliberative Illusion, arXiv:2606.03032) : une délibération multi-agents peut faire
   disparaître les faits nuancés au fil des tours (attrition factuelle) et faire
   converger les postures artificiellement (homogénéisation) sans que le désaccord de
   fond soit résolu. Une absence TOTALE de désaccord documenté sur un sujet qui a
   justifié la convocation d'une salle est en soi un signal à interroger, pas une preuve
   de consensus solide.
8. **Porter une case « faits du premier tour absents de la synthèse »** (veille adoptée
   2026-09-23, même papier, arXiv 2606.03032 — Wan, Wu, Luo, Li, Wang, Chen, Kan,
   préprint) : recroiser les positions indépendantes du tour 1 avec la synthèse finale
   et nommer chaque fait chiffré ou nuance qui y figurait et a disparu. C'est la mesure
   directe de l'attrition factuelle ; la case 7 ne voit que les désaccords, pas les
   faits qu'un accord a laissé tomber en route. « Aucun » exige d'avoir fait le recoupement.

Le reste — transcription, ordre des tours, qui a bougé — vient après, pour qui veut
vérifier. Personne ne décide en lisant un dialogue.

## Mode comité

Trois modes de salle, journalisés par `mode_salle` (`classique` | `comite` | `comite-augmente`, absent = classique ; les anciennes valeurs `neuronale` et `neuronale-augmentee` restent acceptées comme alias).
Forçage par l'utilisateur : « salle classique : ... », « salle comité : ... » ou « salle comité augmenté : ... » en tête de demande.
`comite-augmente` = comité + espace partagé : les rendus du tour 1 sont signés dans un fichier commun en ajout seul que chaque voix lit au tour 2. Essai du 2026-10-08 (sujet A, exploratoire) : le tableau commun n'a pas fait mieux qu'un tour 2 renforcé ; ce mode reste à mesurer.
Le comité est PROPOSÉ (jamais imposé) sur désaccord documenté, ou décision irréversible/flotte.

Protocole comité :
- **Bras = voix.** Chaque bras joue une voix ; sa position vaut par la preuve qu'il rend.
- **Preuve rejouable, sinon poids 0.** Un fait sans commande/lecture rejouable ne pèse rien dans la décision.
- **Escalade.** Sur un point décisif non prouvé : un 2e agent à contexte vierge, d'un AUTRE modèle,
  JAMAIS Opus. Il est lancé par la session principale, brief en rôle (pas « tiens la salle »).
- **Arrêt du tour 2 à stabilité** : si les positions ne bougent plus, on clôt.
- **7 agents MAX, escalades comprises.**

Mesure : témoin mono-agent à coût égal, même `tache_id` (`bras` = `temoin` / `variante`).
Règle d'arrêt : 8 salles appariées ; abandon si moins de 2/8 décisions changées par un fait
vérifié, ou coût > 2x le témoin, ou faux positifs des vérificateurs > 18 %. Arrêt anticipé si le
témoin égale le comité 4 fois de suite. (Seuils posés par la salle du 2026-10-06, estimation non mesurée.)

## Comment tenir la salle (déplacé de SKILL.md § 3)

`/bmad-party-mode --party <salle> --mode subagent`, une salle à la fois ; lire le manifeste et `skills_bmad` du TOML et recopier les noms dans le brief des voix ; chien de garde `py .claude/supervision/chien_de_garde.py --boucle --intervalle 300` sous `Monitor` ; voix en `sonnet` ; tour 2 OBLIGATOIRE si désaccord ; `BUDGET : <n> min` par voix, rendu ≤ 1200 tokens.
