# Catalogue de patterns — exemples de slides OCTO souhaités (2026-11-04)

Source : 6 captures d'écran d'un deck OCTO de proposition (gabarit OCTO 16:9), déposées
le 2026-11-04 comme **illustration de la forme attendue** pour les decks PPT générés au
format template OCTO. Les captures viennent d'un deck client : elles ne sont PAS copiées
ici, et aucun nom, logo ou chiffre client n'est repris — seules les FORMES sont décrites.

Méthode d'extraction : lecture visuelle des 6 captures (≈ 1320×710 px chacune), cotes
relevées en pixels puis converties en **% de la largeur / hauteur de slide** (valables
pour 13,33×7,5 in comme pour le gabarit 10×5,625 in, même ratio 16:9). Ce n'est PAS un
inventaire python-pptx : les `prstGeom` indiqués sont la forme prédéfinie qui REPRODUIT le
rendu observé, pas une forme lue dans le fichier source. Ajustements (`adj`) : estimation
à l'œil, à vérifier au rendu (`pptx-verify`).

## Couleurs (source : `template-octo.md` §3 et « Rampes de teintes »)

- **Navy** `#0E2356` (`dk1`) — titres, contours de cartes, onglets pleins, texte.
- **Cyan** `#00D2DD` (`accent3`) — accent, puces pleines, segment plein de l'anneau.
- Teintes cyan pâles des segments et pastilles d'impact : `Information insuffisante`
  (non mesurées au pixel). Prendre les paliers de la **rampe cyan** du gabarit
  (`#9EE9ED`, `#C6F1F5`, `#DAF6F9`…) — rapprochement visuel, pas une mesure.
- Gris d'en-tête de panneau (capture 2) : proche de `accent6` `#E7E9EE` — rapprochement
  visuel, `Information insuffisante` sur la valeur exacte.

## Index situation → pattern

| Situation | Pattern |
| --- | --- |
| N leviers / axes égaux, chacun détaillé en puces | Grille d'onglets 4×2 à filet et puces « o » (1) |
| Croiser des leviers × des axes de valeur avec une intensité | Matrice à rangées-pilules et pastilles d'impact (2) |
| Approche en 3 piliers autour d'un noyau | Anneau à 3 segments + encadrés à onglet reliés (3) |
| Convictions / principes (5-8) sans ordre | Cartes jointives en quinconce, icône à cheval (4) |
| « Pourquoi nous » : preuve + atouts | Panneau à coin arrondi + quadrants navy, colonne d'atouts (5) |
| Références / problématiques communes | Colonnes à onglet + cartes-références à pastille (6) |

---

## 1. Grille d'onglets 4×2 (icône + titre, filet, puces « o »)

- **Situation/intention** : présenter 6 à 8 leviers de même rang, chacun avec 2-4
  puces argumentées — la slide de référence dense d'une proposition.
- **Composition** :
  - Titre-message sur **2 lignes**, gras navy, ≈ 4-11 % de hauteur, aligné après le logo.
  - Grille : x 6 % → 95 % ; 4 colonnes de ≈ 22 % ; rangée 1 y 16 % → 53 %, rangée 2
    y 53 % → 96 % (la rangée 2 est plus haute : la hauteur suit le texte).
  - En-tête de cellule (≈ 9-11 % de hauteur) : forme à **grand rayon en haut à droite**,
    côté gauche droit qui s'adosse à l'onglet précédent → `round1Rect` (coin arrondi
    haut-droit) `adj ≈ 0.5` ; fond blanc, contour navy ≈ 1 pt. Icône trait navy
    (accents cyan) à gauche, sans pastille, ≈ 5 % de largeur ; titre 2 lignes gras navy.
  - **Filet** horizontal navy plein sous chaque rangée d'en-têtes.
  - Corps sans cadre propre, colonnes séparées par des **pointillés verticaux** navy
    (`dash_style = ROUND_DOT`, ≈ 0,75 pt). Le cadre extérieur de la grille porte un
    grand rayon aux coins bas-gauche et bas-droit.
  - Texte : puces **« o »** (caractère `o`, pas un disque), phrase d'attaque **en gras**
    puis suite en régulier, ≈ 9-10 pt navy.
- **Efficace parce que** : l'onglet donne à chaque levier une « porte » identifiable,
  le gras d'attaque permet une lecture diagonale des 8 leviers.

## 2. Matrice à rangées-pilules et pastilles d'impact

- **Situation/intention** : montrer quelle contribution chaque levier apporte à chaque
  axe de valeur, avec une intensité graduée (heatmap qualitative).
- **Composition** :
  - Panneau gauche x 5 % → 28 %, y 12 % → 94 % : contour navy, en-tête gris pâle
    (≈ 10 % de haut, `round2SameRect` grands coins hauts) portant un libellé en
    capitales centré ; 8 lignes icône + libellé gras navy, séparées par **pointillés**.
  - En-têtes de colonnes sur 2 niveaux : groupes en **pilules navy pleines**
    (`roundRect adj 0.5`, texte blanc capitales gras), couvrant 1, 3, 2 et 2 colonnes ;
    dessous, 8 sous-en-têtes en pilules **blanches contour cyan**, texte navy capitales
    ≈ 7 pt. Largeur de colonne ≈ 8,7 %.
  - 8 rangées = **pilules blanches contour navy** (`roundRect adj 0.5`), x 28 % → 99 %,
    hauteur ≈ 7,3 %, pas ≈ 8,9 % ; cellules séparées par des traits verticaux navy fins.
  - Intensité = 1 à 4 **pastilles rondes** (≈ 1,5 % de largeur, contour navy fin),
    teinte du plus pâle au **cyan moyen** (la 4e pastille n'est pas le cyan plein
    `#00D2DD` ; teinte exacte : `Information insuffisante`, non mesurée au pixel) ;
    cellule vide = pas de contribution.
  - Légende en bas à droite : « niveau d'impact » faible (1 pastille) → élevé (4).
- **Efficace parce que** : la quantité ET la teinte codent l'intensité, la pilule
  par rangée guide l'œil horizontalement sans grille lourde.

## 3. Anneau à 3 segments + encadrés à onglet navy reliés

- **Situation/intention** : présenter une approche structurée en 3 piliers autour d'un
  noyau commun.
- **Composition** :
  - Anneau centré (≈ 53 % x, 50 % y), diamètre ≈ 27 % de largeur : 3 segments en
    `blockArc` à frontières en chevron (effet cycle) — blanc contour navy, cyan pâle,
    cyan plein. Cercle central blanc contour navy (≈ 12 % de largeur), libellé 2 lignes
    navy ≈ 20 pt.
  - Une **pastille d'icône** par segment : cercle contour navy (≈ 6 %), icône trait ;
    fond blanc sur les segments haut et droit, **cyan pâle** sur le segment bas.
  - 3 encadrés : onglet **navy plein** (`round2SameRect`, petits rayons hauts), texte
    blanc gras « n. Titre » ; corps blanc contour navy à **coins diagonaux arrondis**
    (`round2DiagRect`, haut-droit + bas-gauche ; `flipH` selon le côté). Positions :
    haut-gauche (x 9-37 %, y 11-51 %), droite (x 70-98 %, y 27-70 %), bas-gauche
    (x 7-40 %, y 57-97 %).
  - **Connecteur** droit navy fin de chaque encadré vers la pastille de son segment.
  - Corps : 2 paragraphes réguliers navy ≈ 10 pt, sans gras.
- **À ne pas reproduire** : la capture affiche un glyphe manquant (carré barré) devant
  le 2e paragraphe — défaut de police, utiliser une vraie puce.
- **Efficace parce que** : le noyau rend visible ce que les piliers servent ; les
  connecteurs évitent la légende.

## 4. Cartes jointives en quinconce, icône ronde à cheval

- **Situation/intention** : énoncer 5 à 8 convictions / principes sans ordre imposé.
- **Composition** :
  - Rangée haute : 4 cartes **jointives** (pas d'espace), x 6,6 % → 94 %, y 21,5 % → 56 %,
    ≈ 22 % chacune ; rangée basse : 3 cartes décalées d'une demi-carte, x 17,6 % → 83 %,
    y 55 % → 90 % (quinconce, bords partagés).
  - Cartes blanches contour navy ≈ 1 pt, **coins arrondis asymétriques** : grand rayon
    en haut-droit (rangée haute), en bas (rangée basse) → `round1Rect` / `round2SameRect`
    (avec `flipV`) selon la carte.
  - **Pastille d'icône** blanche contour navy, ≈ 7 % de largeur, centrée sur le bord
    haut de chaque carte, **à cheval** (moitié au-dessus). Une icône sur 7 en cyan plein.
  - Texte centré ≈ 10-11 pt navy, mots-clés **en gras**.
- **Efficace parce que** : le quinconce casse la grille sans désordre ; la pastille à
  cheval donne une entrée visuelle par conviction.

## 5. Panneau à coin arrondi + quadrants navy, colonne d'atouts

- **Situation/intention** : « pourquoi nous » — une affirmation, une preuve
  d'expérience, 4 qualités, puis une liste d'atouts.
- **Composition** :
  - Titre à gauche sur **3 lignes**, grand (≈ 28 pt) gras navy, mots-clés **soulignés**.
  - Illustration trait dans un cadre à grand rayon haut-droit (x 43-56 %, y 16-38 %).
  - Grand panneau gauche x 4,5 % → 56 %, y 38 % → 96 % : contour navy, **grand rayon
    haut-gauche** (`round1Rect` avec `flipH`). Dedans : intertitre gras 2 lignes,
    chapeau régulier, puis **bloc navy 2×2** (x 6,7-54 %, y 61-93 %) : 4 rectangles navy
    pleins séparés par un fin blanc, chacun arrondi sur son seul coin extérieur, avec
    une **étoile blanche à 4 branches** (`star4`) au centre ; texte blanc, attaque plus
    grande puis suite plus petite.
  - Colonne droite x 56 % → 94 %, y 7 % → 96 % : contour navy, grand rayon haut-droit ;
    intertitre gras + pastilles de logos de marque ; puces **disques cyan pleins**,
    mots-clés **en gras**, ≈ 11 pt.
- **À ne pas reproduire** : un soulignement ondulé visible sous un mot de l'intertitre
  ressemble à une marque de correcteur orthographique — `Information insuffisante`
  sur son intention.
- **Efficace parce que** : le bloc navy est la seule masse sombre de la slide — il
  porte les 4 qualités, l'étoile en fait un emblème.

## 6. Colonnes à onglet + cartes-références à pastille

- **Situation/intention** : montrer des problématiques communes (4 axes) puis des
  références comparables (5 cartes).
- **Composition** :
  - Titre-message 2 lignes gras navy + chapeau 2 lignes régulier ≈ 14 pt.
  - Bandeau haut x 6 % → 95 %, y 24 % → 52 % : 4 onglets (`round2SameRect`, grand rayon,
    ≈ 5,5 % de haut), titre gras navy centré ; **pastille d'icône** blanche contour
    navy (≈ 4 % de largeur) **à cheval sur le coin haut-gauche** de chaque onglet ;
    corps séparés par **pointillés verticaux** ; cadre extérieur arrondi en bas-gauche.
  - Phrase de transition avec segment **en gras**.
  - Rangée basse : 5 cartes, largeurs ≈ 16-19 %, **non uniformes**, écarts
    irréguliers (relevé à l'œil ; uniformiser en génération est une normalisation
    délibérée, pas une reprise de la capture), y 76 % → 99 %, contour
    navy, grand rayon haut-droit (`round1Rect`) ; **grande pastille ronde** (≈ 8 % de
    largeur, contour navy) à cheval sur le haut-gauche de la carte, réservée au logo de
    la référence ; texte régulier ≈ 10 pt.
- **Efficace parce que** : la pastille à cheval sépare l'identité (logo) du contenu
  sans cadre supplémentaire.

---

## Traits communs (NOTE.md, vérifiés contre les 6 captures)

| Trait annoncé | Vérifié | Écart observé |
| --- | --- | --- |
| Titre-message sur deux lignes | 1, 2, 6 | **Contredit** par 3 et 4 (une ligne) et 5 (trois lignes, colonne gauche) |
| Coins arrondis asymétriques | 1-6 | — |
| Pastilles d'icône contour navy | 3, 4, 6 | 1 et 2 : icônes sans pastille |
| Mots-clés en gras dans le texte | 1, 4, 5, 6 | 3 : corps sans gras ; 2 : pas de texte courant |
| Séparateurs pointillés | 1, 2, 6 | absents de 3, 4, 5 |
| Navy + cyan | 1-6 | — |

Constants observés en plus : contours navy fins (≈ 1 pt) sur fond blanc, pas d'ombre ;
badge de n° de slide en pilule contour navy en bas à droite (chrome du gabarit).
