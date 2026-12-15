# Fiche 04 - péremption d'une mesure (`scripts/evaluation_agentic.py`, fonction `est_perime`)

## But
Dire si une mesure est trop ancienne (ou non datée) pour que sa note compte.

## Entrées
- `mesure_le` : date ISO 8601 (avec ou sans fuseau, `Z` accepté) ou absente.
- `now` : instant de référence, avec fuseau.
- `jours` : seuil, `7` par défaut (`PEREMPTION_JOURS`).

## Sorties
Un booléen : vrai = périmé.

## Règles
1. Date absente, vide ou illisible : périmé.
2. Date sans fuseau : lue comme UTC.
3. Périmé si `now - mesure_le` est strictement supérieur à 7 jours (7 jours pile : pas périmé).
Conséquence (fiche 05) : un axe périmé devient « non mesuré » d'un coup, sans dégradation progressive.

## Cas limites
- Date dans le futur : différence négative, donc non périmé.
- Pour l'axe hub, la date vient de la date de modification du fichier : un simple `touch` rafraîchit la note (limite connue).

## Exemples
Commande : `py -c "import sys; from datetime import *; sys.path.insert(0,'scripts'); import evaluation_agentic as ea; print(ea.est_perime(None, datetime.now(timezone.utc)))"`

```exemples
EXEMPLE perime("2026-12-01T12:00:00+00:00", "2026-12-08T12:00:00+00:00") => False
EXEMPLE perime("2026-12-01T11:59:59+00:00", "2026-12-08T12:00:00+00:00") => True
EXEMPLE perime(None, "2026-12-08T12:00:00+00:00") => True
EXEMPLE perime("pas une date", "2026-12-08T12:00:00+00:00") => True
EXEMPLE perime("2026-12-07T12:00:00Z", "2026-12-08T12:00:00+00:00") => False
```
