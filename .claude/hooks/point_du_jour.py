"""Hook SessionStart — le point du jour : ce qui attend VOTRE decision.

Rupture B de docs/reflexions/approche-disruptive-wiki-2026-07-31.md, arbitree le
2026-07-31. La mesure qui la fonde : sur 242 jobs enregistres depuis les boutons du
wiki, 241 etaient des artefacts de tests et UN SEUL une action humaine. Personne ne
vient sur la page. En revanche, la conversation sert tous les jours -- 67 runs
orchestres. Donc l'information ne s'affiche plus la ou personne ne regarde : elle
arrive dans le canal reellement utilise.

CE QUE CE HOOK NE FAIT PAS. Il ne redit rien de ce que `scan_transcripts.py` annonce
deja au meme demarrage (runs a solder, reliquat non commite, diagnostic perime,
constats ecartes) : deux hooks qui se repetent forment le mur qu'on cesse de lire --
exactement la maladie dont souffrait le site. Il ne dit qu'une chose, celle que
personne ne disait : **ce qui attend un arbitrage humain**.

Il reste volontairement COURT (3 lignes au plus). Un point du jour qui deborde
redevient un tableau de bord, et on aura deplace le probleme au lieu de le regler.

Hook LOCAL au hub : `scan_transcripts.py` appartient au canon propage aux six projets
(en-tete « GENERE -- NE PAS EDITER LOCALEMENT »), le modifier pour un besoin
d'affichage du hub casserait les cibles. Lecon payee le 2026-07-31.

stdout en ASCII STRICT : les tests capturent ce flux en subprocess, et une console
cp1252 leve UnicodeDecodeError sur tout caractere hors table (incident 2026-07-29).
"""

import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata

# --- bounded stdin read (anthropics/claude-code#87289) -------------------------
# Single source: _stdin_borne.lier_stdin (path relative to __file__). Absent helper
# (exported without it): _stdin_borne stays None and the hook reads nothing.
_stdin_borne = None
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _stdin_borne import lier_stdin as _lier
    from _stdin_borne import lire_stdin_borne as _lsb  # noqa: F401
    from _stdin_borne import signaler_fail_open as _signaler_fail_open
    _stdin_borne, _ecrire_journal_stdin, _journal_attente = _lier(globals(), __file__)
except Exception:  # noqa: BLE001, S110 - exported without the helper: no stdin read
    pass

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIAGNOSTIC = os.path.join(RACINE, ".claude", "supervision", "diagnostic.json")
VEILLE = os.path.join(RACINE, ".claude", "veille", "veille.json")
ARBITRAGES = os.path.join(RACINE, ".claude", "supervision", "arbitrages.json")
AUDITS = os.path.join(RACINE, ".claude", "audits")
# After a failed refresh, wait this long before relaunching (a broken script costs its delay).
AMELIORATION_ECHEC_PAUSE_S = 6 * 3600
AMELIORATION = os.path.join(RACINE, ".claude", "supervision", "amelioration.json")
AMELIORATION_PEREMPTION_JOURS = 14
AMELIORATION_RAFRAICHIR_JOURS = 7  # auto-refresh threshold (story 25.3)
AMELIORATION_DELAI_S = 20  # time bound of the SessionStart recompute
RUNS = os.path.join(RACINE, ".claude", "orchestration", "runs.jsonl")
# Phase 0 de l'amelioration : seuls les runs posterieurs a la mise en service du verdict
# sont reclames (un verdict sur un run de septembre ne s'etablit plus).
VERDICTS_DEPUIS = "2026-10-11"
VERDICTS_DELAI_H = 24
VERDICTS_PEREMPTION_JOURS = 14
PORTES_HISTORIQUE = os.path.join(RACINE, ".claude", "supervision", "portes_historique.jsonl")
CONFIRME_DELAI_H = 24  # story 25.8: age a run must reach before a verdict is proposed
# Tache recurrente du comite (hub seulement) : revue du fonctionnement agentic.
REVUE_FONCTIONNEMENT = os.path.join(RACINE, ".claude", "supervision", "revue_fonctionnement.json")
REVUE_FONCTIONNEMENT_JOURS = 7

# Au-dela, une decision qui attend n'est plus une file : c'est un oubli.
SEUIL_ALERTE_JOURS = 7


def _lancement_borne():
    """Shared bounded launcher (_lancement_borne.py next to this hook), or None:
    subprocess.run(capture_output, timeout) is not bounded on Windows when a
    descendant keeps the pipes open. Absent helper (older kit) -> previous call."""
    try:
        ici = os.path.dirname(os.path.abspath(__file__))
        if ici not in sys.path:
            sys.path.insert(0, ici)
        import _lancement_borne as lancement_borne
        return lancement_borne
    except Exception:  # noqa: BLE001
        return None


def _charge(chemin):
    try:
        with open(chemin, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _age_jours(iso):
    """Jours ecoules depuis une date ISO, ou None si illisible."""
    if not iso:
        return None
    try:
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if d.tzinfo:
            d = d.astimezone().replace(tzinfo=None)
        return (dt.datetime.now() - d).days
    except (ValueError, TypeError):
        return None


def _canon():
    """Charge scan_transcripts.py (meme dossier de supervision) pour REUTILISER sa
    logique de fermeture des findings au lieu de la reimplémenter.

    Lecon payee le jour meme de l'ecriture de ce hook (revue fraiche, 2026-07-31) :
    la premiere version croisait cible-contre-cible, sans categorie ni re_challenge.
    Deux faux negatifs reproduits par le relecteur — un arbitrage de routage fermait
    un finding de qualite sur la meme cible (friction cible-suppression, 2026-07-21),
    et un finding re-challenge restait masque par un arbitrage anterieur (constat
    prio 5 du 2026-07-28 : 3 constats sur 4 masques). Ces deux bugs avaient DEJA ete
    payes et corriges dans `finding_arbitre()` ; les reintroduire ici en les
    recodant de tete est exactement ce que la reutilisation evite.
    """
    import importlib.util
    chemin = os.path.join(RACINE, ".claude", "supervision", "scan_transcripts.py")
    spec = importlib.util.spec_from_file_location("scan_transcripts_pdj", chemin)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def findings_ouverts():
    """Findings du diagnostic non fermes par un arbitrage, au sens CANONIQUE.

    Un finding arbitre reste ecrit dans diagnostic.json (reecrit en entier a chaque
    diagnostic) : c'est un arbitrage a sa cible ET couvrant sa categorie qui le clot
    — et `re_challenge: true` prime sur les arbitrages anterieurs au diagnostic.
    Toute cette semantique vit dans `finding_arbitre()` du scan ; on l'appelle, on ne
    la recopie pas.

    Rend cible + titre + categorie : le judas du wiki
    (`scan_projets.render_decisions_html`) et la ligne de ce hook consomment la
    MEME collecte — une seule semantique d'ouverture, deux canaux d'affichage
    (arbitrage « Judas compte » + « Vous prevenir ailleurs », 2026-08-31).
    """
    diag = _diagnostic()  # story 30.3: the run's single read, shared with the agent cadence
    findings = diag.get("findings")
    if not isinstance(findings, list) or not findings:
        return []
    arb = _charge(ARBITRAGES) or {}
    arbitrages = arb.get("arbitrages")
    if not isinstance(arbitrages, list):
        arbitrages = []
    # FAIL-OPEN (2026-09-10, verifie par tests/test_point_du_jour_distribue.py) : ce
    # hook est distribue aux cibles et tourne en SessionStart. Un depot ou
    # scan_transcripts.py manque ou ne s'importe pas ne doit PAS voir son ouverture de
    # session bloquee par une pile d'exception -- on se tait, c'est tout.
    try:
        canon = _canon()
    except Exception:
        return []
    if canon is None:
        return []
    # write_diagnostic.py ecrit la cle "generated" (ancien nom "genere" tolere pour
    # les fichiers/tests anterieurs) -- une mauvaise cle ici laisse `genere` a "" en
    # permanence et court-circuite `finding_arbitre()` (cf. sa docstring, jour="").
    genere = str(diag.get("generated") or diag.get("genere") or diag.get("date") or "")
    ouverts = []
    for f in findings:
        if not isinstance(f, dict):
            continue
        cible = (f.get("cible") or "").strip()
        if not cible:
            continue
        if not canon.finding_arbitre(f, arbitrages, posterieur_a=genere):
            ouverts.append({"cible": cible,
                            "titre": (f.get("titre") or "").strip(),
                            "categorie": (f.get("categorie") or "").strip(),
                            "owner": (f.get("owner") or "").strip(),
                            "echeance": str(f.get("echeance") or "").strip(),
                            # Rebuilt dict: forgetting this key rendered an
                            # unverified finding as asserted (2026-09-29).
                            "statut_preuve": f.get("statut_preuve") or "mesure"})
    return ouverts


def findings_echus(ouverts=None, aujourdhui=None):
    """[(cible, titre, owner, jours de depassement)] des findings OUVERTS dont
    l'echeance posee par `write_diagnostic.py` est PASSEE, du plus en retard au moins.

    Pourquoi ici : un constat non arbitre est deja annonce par la ligne precedente, mais
    en TAS (« 11 finding(s) sans arbitrage »). Rien ne distinguait celui qui attend
    depuis deux jours de celui que plus personne ne traitera. L'echeance est la
    difference, et elle ne sert a rien si personne ne la lit — d'ou cette ligne, qui
    NOMME les depasses.

    Une echeance absente ou illisible ne compte PAS comme depassee : le fail-open du
    hook vaut aussi pour son contenu, et crier sur un champ qu'on n'a pas su lire
    apprend a ignorer la ligne. Un constat ecrit avant ce champ en recevra un a la
    prochaine ecriture du diagnostic.
    """
    aujourdhui = aujourdhui or dt.date.today()
    echus = []
    for f in (ouverts if ouverts is not None else findings_ouverts()):
        try:
            echeance = dt.date.fromisoformat(str(f.get("echeance") or "")[:10])
        except ValueError:
            continue
        retard = (aujourdhui - echeance).days
        if retard > 0:
            echus.append((f.get("cible") or "", f.get("titre") or "",
                          f.get("owner") or "", retard))
    echus.sort(key=lambda t: (-t[3], t[0]))
    return echus


def ligne_findings_echus(ouverts=None, aujourdhui=None):
    """La ligne du point du jour : NOMME le constat le plus en retard, son proprietaire
    et son retard, avec le verbe qui le traite — meme forme que les autres lignes.
    Vide s'il n'y a rien : une ligne « 0 echu » serait du bruit quotidien."""
    echus = findings_echus(ouverts, aujourdhui)
    if not echus:
        return ""
    cible, titre, owner, retard = echus[0]
    reste = f" (+{len(echus) - 1} autre(s))" if len(echus) > 1 else ""
    return _ascii(
        f"{len(echus)} finding(s) ECHU(s) : {cible} - {titre[:70]} (owner {owner},"
        f" {retard} j de retard){reste}"
        f" -- taper : applique {cible} | refuse {cible}")


def findings_non_arbitres():
    """Compat : les seules cibles, dans le meme ordre (consommee par les tests et
    les appels anterieurs a la collecte enrichie)."""
    return [f["cible"] for f in findings_ouverts()]


def _normalise(texte):
    """Ne garde que alphanumerique en minuscules -- pour comparer un slug d'arbitrage
    a l'URL/titre d'une trouvaille sans se faire avoir par la ponctuation (tirets,
    accents echappes en mojibake, etc.)."""
    return re.sub(r"[^a-z0-9]+", "", (texte or "").lower())


def _texte_entree(entree):
    """L'identite normalisee d'une trouvaille : son URL et son titre, sans ponctuation."""
    return _normalise((entree.get("url") or "") + " " + (entree.get("titre") or ""))


def _veille_arbitree(entree, arbitrages):
    """Vrai si une trouvaille de veille est deja couverte par un arbitrage.

    `veille.json` ne porte pas de champ `cible` (contrairement aux findings du
    diagnostic, que `finding_arbitre()` du canon ferme dessus en comparant deux
    cibles egales) : on reconstitue le rapprochement par le slug de la cible
    `veille:<slug>` contre l'URL/titre de la trouvaille -- la seule information
    stable qu'elle porte. Le slug choisi par l'humain qui arbitre n'est pas toujours
    le nom exact du depot (ex. `veille:multi-agent-observability` pour un depot
    `claude-code-hooks-multi-agent-observability`) : la comparaison se fait donc en
    "slug contenu dans le texte de la trouvaille", pas en egalite stricte.

    Meme principe structurel que `finding_arbitre()` : la presence d'un arbitrage
    concernant la cible ferme le constat -- avec UNE exception, mesuree le 2026-08-31
    sur le fichier reel. `veille:dev-browser` porte « INSTRUIT, ADOPTION CIBLEE EN
    ATTENTE » : l'arbitrage existe, mais il dit lui-meme que la decision n'est pas
    prise. Le fermer dessus enterrait la seule attente reelle du lot, c'est-a-dire
    reproduisait par l'autre bout le defaut que le finding
    `veille:decision-non-reinjectee` reprochait a ce hook.

    On ne lit donc du champ `decision` qu'UN marqueur de convention, « EN ATTENTE »,
    au meme titre que ACCEPTE / ECARTE / INSTRUIT -- pas une analyse de prose. Tout
    le reste (savoir si un ECARTE merite d'etre rouvert) reste un rearbitrage humain,
    pas une detection."""
    texte = _texte_entree(entree)
    if not texte:
        return False
    for arb in arbitrages or []:
        cible = arb.get("cible") or ""
        if not cible.startswith("veille:"):
            continue
        # Le verdict se lit dans la TETE de la decision, avant le premier « : » -- la
        # ou la convention du fichier le place (« INSTRUIT, ADOPTION CIBLEE EN ATTENTE
        # (statut etudie) : <prose> »). Chercher le marqueur dans toute la prose
        # rouvrait des verdicts conclusifs dont le corps mentionne « en attente » a
        # propos d'autre chose : mesure le 2026-08-31, 2 cas sur 3.
        # _normalise() retire les espaces : « EN ATTENTE » y devient « enattente ».
        verdict = (arb.get("decision") or "").split(":", 1)[0]
        if "enattente" in _normalise(verdict):
            continue  # l'arbitrage se declare lui-meme non conclusif
        slug = _normalise(cible[len("veille:"):])
        if slug and slug in texte:
            return True
    return False


def trouvailles_ouvertes():
    """Les trouvailles ni adoptees ni ecartees, et pas deja couvertes par un
    arbitrage (cf. `_veille_arbitree`) — les entrees COMPLETES, pour que le judas
    du wiki et la ligne du hook consomment la meme collecte.

    Sans le second filtre, une trouvaille reste annoncee "en attente de VOTRE
    decision" indefiniment des lors que personne ne reporte a la main le statut
    d'arbitrages.json dans veille.json -- panne mecanique mesuree le 2026-08-31 :
    3 des 4 trouvailles annoncees portaient deja une decision tracee depuis le
    2026-07-31."""
    v = _charge(VEILLE) or {}
    entrees = [e for e in (v.get("entrees") or [])
               if isinstance(e, dict) and e.get("statut") in ("nouveau", "etudie")]
    if not entrees:
        return []
    arb = _charge(ARBITRAGES) or {}
    arbitrages = arb.get("arbitrages")
    if not isinstance(arbitrages, list):
        arbitrages = []

    # UN arbitrage ne ferme QU'UNE trouvaille. La comparaison « slug contenu dans le
    # texte » est deliberee (le slug humain n'est pas le nom exact du depot), mais elle
    # devient fausse des que deux trouvailles partagent une racine : mesure le
    # 2026-09-01, `veille:awesome-claude-code` fermait a la fois
    # `hesreallyhim/awesome-claude-code` ET `VoltAgent/awesome-claude-code-subagents` —
    # un arbitrage humain en enterrait deux, dont un jamais tranche (1 slug sur 16).
    # La desambiguisation se fait ICI et pas dans `_veille_arbitree` : c'est le seul
    # endroit qui voit toutes les entrees. En cas d'ambiguite, l'arbitrage revient a la
    # trouvaille dont l'IDENTITE est la plus proche du slug — la plus courte, donc celle
    # que le slug decrit en entier plutot qu'en prefixe.
    fermees = set()
    for a in arbitrages:
        if not str(a.get("cible") or "").startswith("veille:"):
            continue
        candidats = [i for i, e in enumerate(entrees) if _veille_arbitree(e, [a])]
        if candidats:
            fermees.add(min(candidats, key=lambda i: len(_texte_entree(entrees[i]))))
    return [e for i, e in enumerate(entrees) if i not in fermees]


def trouvailles_en_attente():
    """(nombre, age de la doyenne) — la forme compacte pour la ligne du hook."""
    entrees = trouvailles_ouvertes()
    if not entrees:
        return 0, None
    v = _charge(VEILLE) or {}
    ages = [a for a in (_age_jours(e.get("date") or v.get("derniere_veille"))
                        for e in entrees) if a is not None]
    return len(entrees), (max(ages) if ages else None)


def _ascii(texte):
    """Plie un texte en ASCII strict (accents decomposes puis ignores) — la
    console cp1252 leve UnicodeDecodeError sur tout caractere hors table, et un
    titre de veille porte accents et tirets cadratins.

    Neutralise aussi les caracteres de controle (retour a la ligne compris) :
    un titre de veille ou de finding est un texte tiers reinjecte tel quel en
    contexte au SessionStart (audit securite VScode5, finding ASI01/ASI04,
    2026-09-20) — sans ce filtre, un retour a la ligne suffit a faire sortir
    une charge en colonne 0, hors du prefixe qui identifie une ligne du hook.
    La troncature (60-70 car.) qui suit cet appel n'est plus la seule garde.
    """
    plie = unicodedata.normalize("NFKD", texte or "").encode(
        "ascii", "ignore").decode("ascii")
    return "".join(c if c.isprintable() and c not in "\r\n\t" else " " for c in plie)


def ligne_decisions_audit(repertoire=None):
    """Les constats d'audit qui attendent une DECISION de l'utilisateur.

    Pourquoi cette ligne existe (demande utilisateur du 2026-09-09, quatrieme
    formulation du meme besoin : « fais en sorte que je n'aie pas a redemander »).
    Trois natures se cachaient sous le compteur « pratiques en ecart » : des
    defauts que le hub peut corriger, des notes de verification sans rien a
    faire, et des points qui ne se ferment QUE sur decision humaine — purge
    d'historique irreversible, choix produit sur l'authentification, masquage
    d'un detail nominatif. Les derniers n'etaient affiches nulle part : ils
    vivaient dans .claude/audits/<projet>.json, que seul le scan lit. L'utilisateur
    les revoyait donc dans le compteur, en demandait le traitement, et s'entendait
    repondre qu'ils attendaient sa decision — a chaque fois. La boucle ne tenait
    qu'a l'absence de cette ligne.

    Ne lit que les dimensions DEGRADEES : un constat `arbitrage` dans une
    dimension verte est de l'histoire, le ressortir ferait redecider une
    decision deja prise. Fail-open integral (repertoire absent, JSON casse) :
    ce hook s'execute a l'ouverture de session, il ne doit jamais la bloquer.
    """
    repertoire = repertoire or AUDITS
    par_projet = []
    total = 0
    try:
        fichiers = sorted(f for f in os.listdir(repertoire) if f.endswith(".json"))
    except OSError:
        return ""
    for nom_fichier in fichiers:
        try:
            with open(os.path.join(repertoire, nom_fichier),
                         encoding="utf-8") as fh:
                audit = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(audit, dict):
            continue
        projet = str(audit.get("projet") or nom_fichier[:-5])
        n = 0
        for dim in (audit.get("dimensions") or {}).values():
            if not isinstance(dim, dict):
                continue
            if dim.get("niveau") not in ("moyen", "critique"):
                continue
            for c in (dim.get("findings") or dim.get("constats") or []):
                if _constat_en_arbitrage(c):
                    n += 1
        if n:
            par_projet.append(f"{_ascii(projet)} {n}")
            total += n
    if not total:
        return ""
    detail = ", ".join(par_projet)
    return (f"{total} constat(s) d'audit attendent VOTRE decision ({detail})"
            " -- taper : tranche <projet>:<sujet> | montre les decisions")


# Copie du vocabulaire de `scan_projets.ALIAS_STATUT_CONSTAT` (:1929) et de
# `lot.ALIAS_STATUT_CONSTAT` (:78). Le hook est deploye chez les cibles et ne peut
# importer ni l'un ni l'autre : la troisieme copie est le prix du deploiement, pas
# un oubli. C'est celle qui avait ete tenue a la main SANS l'alias.
ALIAS_STATUT_CONSTAT = {"a-arbitrer": "arbitrage"}


def _constat_en_arbitrage(c):
    """Meme regle que `statut_constat` du scan, tenue ici a la main.

    Le hook est DEPLOYE chez les cibles (en-tete « GENERE -- NE PAS EDITER
    LOCALEMENT ») et ne peut donc pas importer scripts/scan_projets.py, qui
    n'existe qu'au hub. Deux implementations de la meme regle : celle-ci est
    volontairement minimale — le champ explicite, sinon le seul marqueur
    « arbitrage » dans le titre — et le test du hub verifie qu'elles s'accordent
    sur les titres reels des audits.

    L'ALIAS est la moitie qui manquait (2026-09-21). `statut_constat` traduit
    « a-arbitrer » en « arbitrage » (scan_projets.py:1951, lot.py:197) ; ici la
    comparaison etait directe, donc fausse des que le champ explicite etait
    renseigne — et le branchement `if explicite:` court-circuitait aussi le repli
    sur le titre. Or les audits reels n'ecrivent QUE « a-arbitrer » : le hook
    annoncait 0 decision en attente quand il y en avait 15 (VSCode3 11, VSCode 1,
    Vscode7-CAT 3). Le test existant ne l'attrapait pas, ses fixtures ecrivant
    deja « arbitrage » — un vocabulaire que la production n'emploie pas.
    """
    if not isinstance(c, dict):
        return False
    explicite = str(c.get("statut") or "").strip().lower()
    if explicite:
        return ALIAS_STATUT_CONSTAT.get(explicite, explicite) == "arbitrage"
    # `.upper()` des DEUX cotes : chercher « arbitrage » en minuscules dans une
    # chaine passee en majuscules ne matche jamais -- garde-fou qui compare autre
    # chose, attrape par le test avant tout commit (motif deja paye 3 fois).
    return "ARBITRAGE" in str(c.get("titre") or "").upper()


# --- Derive du kit : le seuil BLOQUANT (arbitre le 2026-09-19) ---------------------
# Cause racine « vehicule sans cadence » : le kit est corrige au hub, les cibles restent
# en arriere. Mesure du 2026-09-19 : une garde posee a 12h48 etait presente sur 2 depots
# sur 8 ; le mot « kit » apparait dans 11 arbitrages — la derive n'est pas arbitree une
# fois, elle est RE-arbitree chaque semaine. Le manque n'etait pas la mesure (affichee a
# chaque SessionStart depuis le 2026-09-08) : c'est qu'elle ne declenchait rien et se
# noyait dans la liste. Au-dela de ce seuil, elle passe EN TETE avec la commande exacte.
SEUIL_DERIVE_BLOQUANTE_JOURS = 3

# CRITERE D'ECHEC DE CE RAPPEL, pose par le superviseur le 2026-09-19, a relire tel quel :
# « dans 7 jours, point_du_jour annonce encore 7 cibles qui derivent ». Le chiffre est
# publie quotidiennement par `kit_installe.ligne_point_du_jour` — il suffit de le relire
# le 2026-09-26. Conclusion a appliquer sans discuter : UN RAPPEL QUI NE FAIT PAS BAISSER
# CE CHIFFRE EST UN RAPPEL MORT, A RETIRER PLUTOT QU'A RENFORCER — supprimer alors ce
# bloc et son seuil, ne pas les rendre plus bruyants.


# --- Plans de fond ecrits hors du canal de decision -------------------------------
# Mesure du 2026-09-20 : `docs/wiki/technical/plan-solde-des-ecarts.md` (6 381 octets,
# date du 2026-09-09) portait le remede de fond a la plainte « fais en sorte que je
# n'aie pas a redemander » -- et AUCUN des 273 arbitrages ne cite un `plan-*.md`. Onze
# jours, aucun arbitrage, aucune application ; la meme plainte a ete reformulee les
# 09/09, 11/09 et 20/09. Un remede ecrit hors de diagnostic.json n'est jamais arbitre,
# donc jamais applique : ce rappel ramene le plan dans le canal.
PLANS_TECHNIQUES = os.path.join(RACINE, "docs", "wiki", "technical")
# Au-dela, un plan que personne n'a tranche n'attend plus : il dort.
SEUIL_PLAN_NON_ARBITRE_JOURS = 7


def _age_plan(chemin):
    """Age du plan, en jours. La date de reference est le `updated:` du front-matter
    — c'est la date que l'auteur pose et que le wiki affiche ; le `mtime` ne sert que
    de repli, un checkout ou une regeneration le remet a zero et ferait taire le
    rappel sur le cas meme qu'il doit attraper."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            tete = fh.read(400)
    except OSError:
        return None
    m = re.search(r"^updated:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", tete, re.M)
    if m:
        age = _age_jours(m.group(1))
        if age is not None:
            return age
    try:
        return _age_jours(dt.datetime.fromtimestamp(os.path.getmtime(chemin)).isoformat())
    except OSError:
        return None


def plans_non_arbitres(repertoire=None):
    """[(nom de fichier, age en jours)] des `plan-*.md` de plus de
    SEUIL_PLAN_NON_ARBITRE_JOURS qu'AUCUN arbitrage ne cite par son nom.

    « Sans arbitrage » se decide ici par le MEME mecanisme que pour une trouvaille de
    veille (`_veille_arbitree`) : un plan ne porte pas de `cible` que
    `finding_arbitre()` pourrait comparer, sa seule identite stable est son nom de
    fichier. On le cherche donc, normalise par `_normalise`, dans le texte de
    l'arbitrage (cible + decision) — exactement la regle « slug contenu dans le texte »
    deja en service plus haut, pas une seconde definition de la meme question.

    Un plan CITE sort definitivement du rappel : c'est la sortie du dispositif. Sans
    elle, le rappel crierait a perpetuite et on apprendrait a l'ignorer — le defaut
    qu'il est cense corriger.
    """
    repertoire = repertoire or PLANS_TECHNIQUES
    try:
        noms = sorted(n for n in os.listdir(repertoire)
                      if n.startswith("plan-") and n.endswith(".md"))
    except OSError:
        return []
    if not noms:
        return []
    arb = _charge(ARBITRAGES) or {}
    arbitrages = arb.get("arbitrages")
    if not isinstance(arbitrages, list):
        arbitrages = []
    textes = [_normalise((a.get("cible") or "") + " " + (a.get("decision") or ""))
              for a in arbitrages if isinstance(a, dict)]
    orphelins = []
    for nom in noms:
        cle = _normalise(nom)
        if any(cle in t for t in textes):
            continue
        age = _age_plan(os.path.join(repertoire, nom))
        if age is not None and age > SEUIL_PLAN_NON_ARBITRE_JOURS:
            orphelins.append((nom, age))
    orphelins.sort(key=lambda t: (-t[1], t[0]))
    return orphelins


def ligne_plans_non_arbitres(repertoire=None):
    """La ligne du point du jour : nomme le fichier, son age, et le geste qui le sort
    du purgatoire (le reverser en findings arbitrables). Vide s'il n'y a rien."""
    orphelins = plans_non_arbitres(repertoire)
    if not orphelins:
        return ""
    nom, age = orphelins[0]
    reste = f" (+{len(orphelins) - 1} autre(s))" if len(orphelins) > 1 else ""
    return _ascii(
        f"{len(orphelins)} plan(s) de docs/wiki/technical attendent un arbitrage : {nom}, {age} j{reste}"
        " -- hors du canal de decision, un plan n'est jamais applique. Le reverser"
        " en finding(s) : py .claude/supervision/write_diagnostic.py --fusionner"
        )


def _blob_git(chemin):
    """Empreinte git (sha1 de `blob <taille>\\0<contenu>`) d'un fichier sur disque — la
    meme que celle que `git log --raw` imprime, donc comparable sans `git show`."""
    import hashlib
    try:
        with open(chemin, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    h = hashlib.sha1(usedforsecurity=False)
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def _date_plus_ancien_non_propage(source_rel, blob_copie):
    """Date ISO du PLUS ANCIEN commit du hub que la copie installee ne porte pas encore.

    QUELLE DATE DE REFERENCE, ET POURQUOI. Trois candidates etaient disponibles :
    - le `mtime` du fichier : detruit par tout checkout ou toute regeneration, il date
      le dernier passage du disque, pas le dernier changement reel — inexploitable ;
    - une date de derniere propagation : elle n'existe NULLE PART par fichier (ni dans
      `export/MANIFESTE.json`, ni dans `runs.jsonl`) — il aurait fallu l'inventer, donc
      partir de zero pour toute la flotte ;
    - l'historique git de la SOURCE dans le hub : il existe pour chaque source, il est
      stable (un checkout ne le change pas), et il mesure exactement ce dont on parle —
      « ce correctif attend d'etre propage depuis N jours ». C'est celui-la.

    Pas le DERNIER commit de la source, cependant : une source re-corrigee aujourd'hui
    remettrait le compteur a zero alors que la cible accumule du retard depuis huit
    jours — le rappel se tairait precisement sur le cas qu'il existe pour attraper. On
    remonte donc l'historique du plus recent au plus ancien jusqu'au commit dont
    l'empreinte de blob EGALE celle de la copie installee (c'est la version que la cible
    porte) : le commit juste apres est le plus ancien changement non propage.

    Un seul `git log --raw` par (source, copie) : les empreintes de blob sont dans sa
    sortie, aucun `git show` par commit, le hook reste sous sa seconde.

    REPLI CONSERVATEUR : si aucune empreinte ne correspond (cas reel : une copie en CRLF
    face a un depot en LF n'aura jamais le meme blob), on retombe sur la date du DERNIER
    commit. Cela SOUS-estime l'age au lieu de le surestimer — un rappel qui se tait a
    tort coute une journee, un rappel qui crie a tort se fait ignorer pour toujours.
    """
    try:
        cmd = ["git", "log", "-n", "40", "--format=C %cI", "--raw", "--abbrev=40",
               "--no-renames", "--", source_rel]
        lb = _lancement_borne()
        if lb is not None:
            out = lb.lancer_texte(cmd, delai=15, cwd=RACINE, errors="replace")
        else:  # no unbounded fallback: caught below -> None (fail-open)
            raise OSError("_lancement_borne indisponible: pas de lancement non borne")  # fail-open via les except existants
    except Exception:  # pragma: no cover - fail-open
        return None
    if out.returncode != 0:
        return None
    commits = []  # [(date_iso, blob_apres)], du plus recent au plus ancien
    date = None
    for ligne in out.stdout.splitlines():
        if ligne.startswith("C "):
            date = ligne[2:].strip()
        elif ligne.startswith(":") and date:
            champs = ligne.split()
            if len(champs) >= 4:
                commits.append((date, champs[3]))
                date = None
    if not commits:
        return None
    if blob_copie:
        for i, (_d, blob) in enumerate(commits):
            if blob == blob_copie:
                return commits[i - 1][0] if i > 0 else None
    return commits[0][0]


def retards_ages(derives, kit_installe, carte, chemins=None):
    """[(projet, destination, age_jours)] des RETARDS dont le plus ancien correctif non
    propage date d'au moins `SEUIL_DERIVE_BLOQUANTE_JOURS` jours, du plus ancien au plus
    recent.

    L'age n'est calcule QUE sur les destinations qualifiees `retard` par
    `kit_installe.qualifier()` : sur une specialisation ou un structurellement local, la
    divergence n'est pas un retard du hub et son « age » ne voudrait rien dire. Source
    inconnue de la carte, ou date illisible -> destination ignoree (fail-open).
    """
    dest_source = (carte or {}).get("destinations_cibles", {})
    chemins = chemins or {}
    ages = {}
    resultat = []
    for projet, etat in (derives or {}).items():
        for destination in etat.get("derive", []):
            qualif = etat.get("qualif", {}).get(destination) or {}
            if qualif.get("nature") != "retard":
                continue
            source = dest_source.get(destination)
            if not source:
                continue
            racine = chemins.get(projet)
            blob = _blob_git(os.path.join(racine, destination)) if racine else None
            cle = (source, blob)
            if cle not in ages:
                ages[cle] = _age_jours(_date_plus_ancien_non_propage(source, blob))
            age = ages[cle]
            if age is not None and age >= SEUIL_DERIVE_BLOQUANTE_JOURS:
                resultat.append((projet, destination, age))
    resultat.sort(key=lambda t: (-t[2], t[0], t[1]))
    return resultat


def ligne_derive_bloquante(derives, kit_installe, carte, projets=None):
    """La ligne placee EN TETE du point du jour quand un correctif du hub attend depuis
    plus de trois jours — avec la commande exacte de propagation, a copier-coller."""
    retards = retards_ages(derives, kit_installe, carte, projets)
    if not retards:
        return None
    projet, destination, age = retards[0]
    chemin = (projets or {}).get(projet, "<chemin du projet>")
    cibles = sorted({p for p, _d, _a in retards})
    return _ascii(
        "BLOQUANT -- {} correctif(s) du kit attendent depuis plus de {} j sur {} cible(s)"
        " ({} ; le plus ancien : {} chez {}, {} j). Propager MAINTENANT (cible deja"
        " installee : install_agentic sans --force est une no-op, avec --force il ecrase"
        " le local — finding install_agentic:force-ecrase-les-fichiers-locaux) :"
        " py .claude/dispositif/propager_socle.py --appliquer --projet <NOM>, puis"
        " --copie-integrale --poser-absents --appliquer --projet <NOM> (fichiers absents"
        " et retards purs), puis"
        " py .claude/dispositif/sync_dispositif.py --projet <NOM> (cible : \"{}\")"
        .format(len(retards), SEUIL_DERIVE_BLOQUANTE_JOURS, len(cibles), ", ".join(cibles),
                destination, projet, age, chemin))


def _chemins_projets(kit_installe):
    """{nom: chemin} depuis projets.json — pour que la commande soit copiable telle quelle."""
    data = _charge(kit_installe.PROJETS) or {}
    return {p.get("nom"): p.get("chemin") for p in data.get("projets", [])
            if p.get("nom") and p.get("chemin")}


# Plantages de garde (lot D, 2026-10-01) : le dispatcher PreToolUse journalise une garde
# qui plante (`motif: crash`, `issue: passe`) -- la commande est passee SANS controle.
# Fenetre d'une semaine de sessions ; cap recopie de guard_dispatch_pretooluse.CAP_CRASH
# (au-dela, le dispatcher n'ecrit plus aucun plantage), egalite verrouillee par un test.
FENETRE_CRASHS_JOURS = 7
CAP_JOURNAL_CRASHS = 500_000


def ligne_crashs_gardes(chemin=None, maintenant=None, jours=FENETRE_CRASHS_JOURS):
    """Une ligne ASCII comptant les plantages de garde recents par garde, ou None.

    Journal absent ou illisible : None (cas normal chez une cible, ou le dispatcher
    n'est pas expedie). Ligne mal formee, `ts` illisible ou futur : ignoree. Journal
    au-dela du cap sans plantage compte : on le DIT, le silence y serait un aveuglement.
    """
    chemin = chemin or os.environ.get("CLAUDE_REFUS_STDIN_LOG") or os.path.join(
        RACINE, ".claude", "supervision", "refus_stdin.jsonl")
    # dt.timezone.utc, pas dt.UTC (>= 3.11) : ce hook est expedie aux cibles.
    utc = dt.timezone.utc  # noqa: UP017
    maintenant = maintenant or dt.datetime.now(utc)
    debut = maintenant - dt.timedelta(days=jours)
    comptes = {}
    try:
        sature = os.path.getsize(chemin) > CAP_JOURNAL_CRASHS
        with open(chemin, encoding="utf-8", errors="replace") as fh:
            for brut in fh:
                try:
                    d = json.loads(brut)
                    if not isinstance(d, dict) or d.get("motif") != "crash":
                        continue
                    ts = dt.datetime.fromisoformat(str(d.get("ts")).replace("Z", "+00:00"))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=utc)
                    if not debut <= ts <= maintenant:
                        continue
                except (ValueError, TypeError):
                    continue
                garde = d.get("garde")
                garde = _ascii(garde)[:40] if isinstance(garde, str) and garde else "?"
                comptes[garde] = comptes.get(garde, 0) + 1
    except OSError:
        return None
    total = sum(comptes.values())
    if not total:
        if sature:
            return _ascii(
                f"journal des refus sature (> {CAP_JOURNAL_CRASHS // 1000} Ko) : un plantage de garde n'y serait plus"
                " ecrit -- archiver .claude/supervision/refus_stdin.jsonl"
                )
        return None
    tri = sorted(comptes.items(), key=lambda kv: (-kv[1], kv[0]))
    detail = ", ".join(f"{g} {n}" for g, n in tri[:3]) + (", ..." if len(tri) > 3 else "")
    return _ascii(
        f"{total} plantage(s) de garde sur {jours} j ({detail}) -- la commande est passee"
        " sans controle ; lire .claude/supervision/refus_stdin.jsonl")


# Processus git.exe orphelins (finding hooks:processus-git-orphelins-et-verrou-fige,
# 2026-10-01 : ~80 git.exe de 14h46 a 17h45 et un packed-refs.lock fige). Un git sain vit
# quelques secondes : au-dela de 30 min, c'est un orphelin. Sous Windows, le timeout d'un
# subprocess ne tue que l'enfant direct. MESURE seulement (aucun correctif de timeout).
SEUIL_GIT_ORPHELIN_MIN = 30
_PS_GIT = (
    "Get-CimInstance Win32_Process -Filter \"Name='git.exe' OR Name='python.exe' OR "
    "Name='py.exe' OR Name='pythonw.exe'\" | ForEach-Object { "
    "[pscustomobject]@{pid=$_.ProcessId; ppid=$_.ParentProcessId; nom=$_.Name; "
    "cmd=$_.CommandLine; "
    "debut=$_.CreationDate.ToUniversalTime().ToString('o')} } | ConvertTo-Json -Compress"
)
# One bounded call (<= 5 s, SessionStart only, never on the PreToolUse path).
DELAI_LISTE_PROCESSUS_S = 5


def lister_git_exe():
    """Liste les git.exe/python.exe/py.exe vivants : [{pid, ppid, nom, cmd, debut (UTC)}].

    None si impossible. Nom historique conserve : le filtre par nom est fait par
    `git_orphelins` / `hooks_orphelins`.

    Windows seulement (Get-CimInstance) ; ailleurs ou en cas d'echec : None, fail-open.
    """
    if os.name != "nt":
        return None
    try:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_GIT]
        lb = _lancement_borne()
        if lb is not None:
            r = lb.lancer_texte(cmd, delai=DELAI_LISTE_PROCESSUS_S, errors="replace")
        else:  # no unbounded fallback: caught below -> None (fail-open)
            raise OSError("_lancement_borne indisponible: pas de lancement non borne")  # fail-open via les except existants
        if r.returncode != 0:
            return None
        brut = (r.stdout or "").strip()
        if not brut:
            return []
        data = json.loads(brut)
        if isinstance(data, dict):
            data = [data]
        sortie = []
        for d in data:
            debut = dt.datetime.fromisoformat(str(d["debut"]).replace("Z", "+00:00"))
            sortie.append({"pid": d.get("pid"), "ppid": d.get("ppid"), "debut": debut,
                           "nom": str(d.get("nom") or "").lower(), "cmd": d.get("cmd") or ""})
        return sortie
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return None


def git_orphelins(processus=None, maintenant=None, seuil_min=SEUIL_GIT_ORPHELIN_MIN):
    """Les git.exe de plus de `seuil_min` minutes (strictement). `processus` injectable."""
    if processus is None:
        processus = lister_git_exe()
    if not processus:
        return []
    utc = dt.timezone.utc  # noqa: UP017 - hook expedie aux cibles (< 3.11)
    maintenant = maintenant or dt.datetime.now(utc)
    vieux = []
    for p in processus:
        if p.get("nom") and p.get("nom") != "git.exe":
            continue  # a python.exe/py.exe is counted by hooks_orphelins, not here
        debut = p.get("debut")
        if not isinstance(debut, dt.datetime):
            continue
        if debut.tzinfo is None:
            debut = debut.replace(tzinfo=utc)
        if maintenant - debut > dt.timedelta(minutes=seuil_min):
            vieux.append(p)
    return vieux


def ligne_git_orphelins(processus=None, maintenant=None, seuil_min=SEUIL_GIT_ORPHELIN_MIN):
    """Une ligne ASCII si des git.exe depassent le seuil, sinon None (silence)."""
    vieux = git_orphelins(processus, maintenant, seuil_min)
    if not vieux:
        return None
    parents = sorted({str(p.get("ppid")) for p in vieux})
    return _ascii(
        f"{len(vieux)} processus git.exe de plus de {seuil_min} min (parents {', '.join(parents[:3])}"
        f"{', ...' if len(parents) > 3 else ''}) -- orphelins probables, risque de verrou .git ;"
        " journal des Popen detaches : .claude/supervision/popen_detaches.jsonl")


# Debit de creation de git.exe, independant du filtre du faucheur (un orphelin que le filtre
# protege par erreur reste visible ici). Seuil NON MESURE, a ajuster apres lecture de
# orphelins_arretes.jsonl.
SEUIL_DEBIT_GIT = 40
FENETRE_DEBIT_GIT_MIN = 10


def ligne_debit_git(processus, maintenant=None, fenetre_min=FENETRE_DEBIT_GIT_MIN,
                    seuil=SEUIL_DEBIT_GIT):
    """Une ligne ASCII si au moins `seuil` git.exe ont moins de `fenetre_min` minutes, sinon None.

    Un instantane mesure un STOCK jeune, pas un debit : des git.exe deja termines ne sont pas
    vus, donc le compte est un PLANCHER du nombre reellement cree. Aucun listing supplementaire :
    `processus` est la liste partagee. Fail-open : entree malformee ignoree, jamais d'exception.
    """
    if not processus:
        return None
    utc = dt.timezone.utc  # noqa: UP017
    maintenant = maintenant or dt.datetime.now(utc)
    n = 0
    for p in processus:
        try:
            if not isinstance(p, dict) or p.get("nom") != "git.exe":
                continue
            debut = p.get("debut")
            if not isinstance(debut, dt.datetime):
                continue
            if debut.tzinfo is None:
                debut = debut.replace(tzinfo=utc)
            if dt.timedelta(0) <= maintenant - debut < dt.timedelta(minutes=fenetre_min):
                n += 1
        except Exception:  # noqa: BLE001
            continue
    if n < seuil:
        return None
    return _ascii(f"{n} git.exe nes en <{fenetre_min} min (seuil {seuil}) -- saturation probable ;"
                  " verifier le lanceur (extension)")


# Worktrees accumules (etude du 2026-10-12 : 78 worktrees, le script de nettoyage n'en voit que
# les agent-*). Alerte en LECTURE SEULE : le seuil est NON MESURE, rien n'est supprime ici.
SEUIL_WORKTREES = 50


def compter_worktrees(racine=None):
    """Nombre de worktrees secondaires (entrees de .git/worktrees), 0 si illisible.

    Aucun appel git : un listdir. Un depot sans worktree (ou dont .git est un fichier) -> 0.
    """
    try:
        return len(os.listdir(os.path.join(racine or RACINE, ".git", "worktrees")))
    except OSError:
        return 0


def ligne_worktrees(nombre, seuil=SEUIL_WORKTREES):
    """Une ligne ASCII si `nombre` >= `seuil`, sinon None. Fail-open sur entree invalide.

    Ce hook est livre par le kit : la ligne ne cite que des commandes presentes chez toute
    cible (git seul), jamais un script du hub absent du manifeste (story 32.2).
    """
    if not isinstance(nombre, int) or isinstance(nombre, bool) or nombre < seuil:
        return None
    return _ascii(f"{nombre} worktrees git (seuil {seuil}) -- git ralentit ; a trier a la main"
                  " (git worktree list, puis git worktree remove <chemin>), jamais --force :"
                  " un worktree sale, non pousse ou detache porte du travail")


_NOMS_PYTHON = ("python.exe", "py.exe", "pythonw.exe")


def hooks_orphelins(processus=None, maintenant=None, seuil_min=SEUIL_GIT_ORPHELIN_MIN):
    """python.exe/py.exe dont la ligne de commande vise `.claude/hooks` et plus vieux que
    `seuil_min` minutes (strictement). Un hook sain vit quelques secondes ; le scan du
    wiki detache par le lanceur vit plus longtemps mais est borne a < 15 min."""
    if processus is None:
        processus = lister_git_exe()
    if not processus:
        return []
    utc = dt.timezone.utc  # noqa: UP017
    maintenant = maintenant or dt.datetime.now(utc)
    vieux = []
    for p in processus:
        if p.get("nom") not in _NOMS_PYTHON:
            continue
        cmd = str(p.get("cmd") or "").replace("\\", "/")
        if ".claude/hooks" not in cmd:
            continue
        debut = p.get("debut")
        if not isinstance(debut, dt.datetime):
            continue
        if debut.tzinfo is None:
            debut = debut.replace(tzinfo=utc)
        if maintenant - debut > dt.timedelta(minutes=seuil_min):
            vieux.append(p)
    return vieux


def ligne_hooks_orphelins(processus=None, maintenant=None, seuil_min=SEUIL_GIT_ORPHELIN_MIN):
    """Une ligne ASCII si des processus de hook depassent le seuil, sinon None. Jamais de
    kill automatique (R4) : la commande est SUGGEREE, l'utilisateur decide."""
    vieux = hooks_orphelins(processus, maintenant, seuil_min)
    if not vieux:
        return None
    pids = [str(p.get("pid")) for p in vieux]
    cmd = " ".join(f"/PID {x}" for x in pids[:5])
    return _ascii(
        f"{len(vieux)} processus de hook (.claude/hooks) de plus de {seuil_min} min, pids "
        f"{', '.join(pids[:5])}{', ...' if len(pids) > 5 else ''} -- orphelins probables ; apres "
        f"verification : taskkill /F /T {cmd}")


def rafraichir_amelioration(chemin=None, script=None, delai_s=AMELIORATION_DELAI_S):
    """Relaunch scripts/tableau_amelioration.py when amelioration.json is stale (story 25.3).

    Stale = missing, unreadable JSON, mtime older than AMELIORATION_RAFRAICHIR_JOURS or
    in the future. The child is bounded by `delai_s`; it writes to a temp file that
    replaces the real one only on exit 0 + valid JSON, so a timeout or a crash keeps the
    old file. Returns None when nothing was needed/changed, else one short ASCII note.
    Fail-open: never raises.
    """
    try:
        chemin = chemin or AMELIORATION
        script = script or os.path.join(RACINE, "scripts", "tableau_amelioration.py")
        perime = True
        if os.path.isfile(chemin):
            age_s = time.time() - os.path.getmtime(chemin)
            perime = age_s < 0 or age_s > AMELIORATION_RAFRAICHIR_JOURS * 86400
            if not perime:
                try:
                    with open(chemin, encoding="utf-8") as fh:
                        json.load(fh)
                except (OSError, ValueError):
                    perime = True
        if not perime:
            return None
        if not os.path.isfile(script):
            return None
        tmp = chemin + ".tmp"
        echec = chemin + ".echec"
        try:  # a recent failure stamp: do not pay the launch again at every session start
            if time.time() - os.path.getmtime(echec) < AMELIORATION_ECHEC_PAUSE_S:
                return None
        except OSError:
            pass
        lb = _lancement_borne()
        if lb is None:  # no unbounded launch (subprocess.run timeout is not a bound on Windows)
            return None
        env = dict(os.environ, TABLEAU_AMELIORATION_SORTIE=tmp)
        try:
            r = lb.lancer_borne([sys.executable, script], delai=delai_s, cwd=RACINE, env=env)
            ok = r.returncode == 0 and os.path.isfile(tmp)
            if ok:
                with open(tmp, encoding="utf-8") as fh:
                    json.load(fh)
                os.replace(tmp, chemin)
                try:
                    os.remove(echec)
                except OSError:
                    pass
                return None
            note = "echec"
        except subprocess.TimeoutExpired:
            note = f"delai de {delai_s} s depasse"
        except (OSError, ValueError, subprocess.SubprocessError):
            note = "echec"
        try:
            os.remove(tmp)
        except OSError:
            pass
        try:
            with open(echec, "w", encoding="utf-8") as fh:
                fh.write(note)
        except OSError:
            pass
        return f"axes d'amelioration : rafraichissement auto non fait ({note}), ancien tableau conserve"
    except Exception:  # noqa: BLE001 - fail-open
        return None


def ligne_amelioration(chemin=None, maintenant=None):
    """One short line: the top improvement proposal (R4: proposal only, never applied).

    Fail-open: missing file -> None (silence); broken JSON or any error -> None;
    older than AMELIORATION_PEREMPTION_JOURS -> a 'tableau perime' line. Reads one
    small JSON file, no subprocess.
    """
    try:
        chemin = chemin or AMELIORATION
        if not os.path.isfile(chemin):
            return None
        with open(chemin, encoding="utf-8") as fh:
            d = json.load(fh)
        age = _age_jours(d.get("genere"))
        if age is None or age > AMELIORATION_PEREMPTION_JOURS:
            return ("axes d'amelioration : tableau perime -- le rafraichir : "
                    "py scripts/tableau_amelioration.py")
        props = d.get("propositions") or []
        if not props:
            return None
        titre = _ascii(str(props[0].get("titre") or "")).strip()
        if not titre:
            return None
        return (f"priorite d'amelioration proposee n1 : {titre} (a arbitrer) -- "
                "rafraichir : py scripts/tableau_amelioration.py")
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return None


def verdicts_en_attente(chemin=None, maintenant=None):
    """Runs `succes`/`partiel` de plus de VERDICTS_DELAI_H h, sans `verdict_aval`, les
    plus anciens d'abord. Lit la FIN du journal seulement (append-only), jamais en entier."""
    chemin = chemin or RUNS
    maintenant = maintenant or dt.datetime.now().astimezone()
    with open(chemin, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        fh.seek(max(0, fh.tell() - 120_000))
        brut = fh.read().decode("utf-8", "replace").splitlines()
    out = []
    for x in brut:
        try:
            r = json.loads(x)
            t = dt.datetime.fromisoformat(r["ts"])
        except (ValueError, KeyError, TypeError):
            continue
        if t.tzinfo is None:
            t = t.astimezone()
        age_h = (maintenant - t).total_seconds() / 3600
        if (r.get("resultat") in ("succes", "partiel") and "verdict_aval" not in r
                and r["ts"] >= VERDICTS_DEPUIS and VERDICTS_DELAI_H <= age_h
                <= VERDICTS_PEREMPTION_JOURS * 24):
            out.append(r)
    return out


def ligne_verdicts(chemin=None, maintenant=None):
    """One line: how many runs lack a verdict + the ready command for the oldest.
    Fail-open: any error or nothing to say -> None."""
    try:
        runs = verdicts_en_attente(chemin, maintenant)
        if not runs:
            return None
        r = runs[0]
        cle = r.get("run_id") or r["ts"]
        demande = _ascii(str(r.get("demande") or "")).strip()[:50]
        return (f"{len(runs)} run(s) sans verdict apres {VERDICTS_DELAI_H} h, le plus ancien "
                f"\"{demande}\" -- taper : py .claude/orchestration/log_run.py --verdict "
                f"{cle} <confirme|infirme|repris|non-evalue> \"<preuve : commit ou test>\"")
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return None


def _meme_sha(a, b):
    """True when two hex shas (7-40 chars, possibly abbreviated) designate the same commit."""
    a, b = str(a or "").lower(), str(b or "").lower()
    return len(a) >= 7 and len(b) >= 7 and (a.startswith(b) or b.startswith(a))


def _est_ancetre_git(ancetre, descendant):
    """git merge-base --is-ancestor, bounded; any failure -> False (no proposal)."""
    try:
        lb = _lancement_borne()
        if lb is None:  # no unbounded fallback: no proposal (fail-open)
            return False
        r = lb.lancer_texte(["git", "-C", RACINE, "merge-base", "--is-ancestor", ancetre, descendant],
                            delai=5, cwd=RACINE, errors="replace")
        return r.returncode == 0
    except Exception:  # pragma: no cover - fail-open
        return False


def _lire_jsonl(chemin):
    out = []
    with open(chemin, encoding="utf-8") as fh:
        for x in fh:
            try:
                d = json.loads(x)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
    return out


def _date(v):
    """Parsed aware datetime or None (never a string comparison: '+01:00' and naive stamps
    do not sort as text). A naive stamp is read as local time."""
    try:
        t = dt.datetime.fromisoformat(str(v))
    except (ValueError, TypeError):
        return None
    return t.astimezone() if t.tzinfo is None else t


PORTES_LUES_MAX = 200   # last lines of the gates history read (append-only, never the whole file)
ANCETRE_APPELS_MAX = 10  # git calls allowed per daily point
# --- Story 28.10 (AC28.10.1): SessionStart feeds `candidats/` ------------------------------------------------
# The feeding code sits HERE, away from `lignes_verdicts_proposes` .. `ligne_revue_fonctionnement`: that span
# is audited as write-free by tests/test_verdict_aval_propose_s258.py (AC3), and it holds the read-only digest.
# The launch itself (exclusive claim, stamp) lives in scripts/candidats_producteurs.py and the detached Popen in
# `_lancement_borne.lancer_detache` (the file the repo rule of tests/test_hooks_processus_orphelins.py allows
# to spawn): the detached child re-runs the pass under `_lancement_borne.lancer_borne` (tree killed past 600 s).
# The stamp is PER ROOT on purpose: each root (main checkout, each worktree) owns its own `candidats/` and
# its producers read that root's data, so one stamp per `candidats/` folder is the right granularity.
# Freshness limit, by design: the detached pass ends 150-250 s (measured 2026-12-09) AFTER this session printed
# its digest, so a pass launched here shows up in the NEXT session's digest (up to one 6 h window later), never
# in this one.
_VALEURS_NEUTRES = frozenset({"", "0", "false", "no", "off"})  # same convention as _faucheur_orphelins
CANDIDATS_ALIMENTATION_VAR = "CANDIDATS_ALIMENTATION_DESACTIVEE"
CAP_JOURNAL_POPEN = 100_000


def _alimentation_desactivee():
    return os.environ.get(CANDIDATS_ALIMENTATION_VAR, "").strip().lower() not in _VALEURS_NEUTRES


def _charger_producteurs(chemin):
    """Load scripts/candidats_producteurs.py by path. Its import inserts the scripts folders in sys.path: the
    path is restored afterwards (the hook must not leave a modified import path to the code that follows)."""
    import importlib.util
    avant = list(sys.path)
    try:
        spec = importlib.util.spec_from_file_location("candidats_producteurs", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:] = avant


def _journaliser_popen_detache(pid, chemin=None, cap=CAP_JOURNAL_POPEN):
    """Trace the detached child in popen_detaches.jsonl (convention of refresh_wiki_apres_action: it lets
    the orphan reaper tie a stray process to its launcher). Bounded, fail-open."""
    try:
        chemin = chemin or os.environ.get("CLAUDE_POPEN_DETACHES_LOG") or os.path.join(
            RACINE, ".claude", "supervision", "popen_detaches.jsonl")
        if os.path.exists(chemin) and os.path.getsize(chemin) > cap:
            return
        with open(chemin, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pid": pid,
                                 "ppid": os.getpid(), "hook": "point_du_jour"}) + "\n")
    except Exception:  # noqa: BLE001 - tracing never blocks the session
        return None


def alimenter_candidats(dossier=None, producteurs=None, racine=None, maintenant=None):
    """Feed `candidats/` through scripts/candidats_producteurs.py (at most 3 new files per pass, one per
    proposal, nothing is applied: R4). Writes: `candidats/` and its pass marks, plus the own state file of the
    self-writing producer seuils_detecteurs (.claude/supervision/seuils_detecteurs.json, git-ignored), nothing
    else. With injected `producteurs` the pass runs inline; otherwise it is launched DETACHED, bounded, at most
    once per 6 h and never while the machine probe is at level ALERTE (an orphan conhost alone does not block).
    Fail-open. Returns the pass summary (inline), {"lance": True, "pid": n} (launched) or None (disabled,
    absent, probe red, throttled, launch failed, broken)."""
    try:
        if _alimentation_desactivee():
            return None
        racine = racine or RACINE
        dossier = dossier or CANDIDATS
        chemin = os.path.join(racine, "scripts", "candidats_producteurs.py")
        mod = _charger_producteurs(chemin)  # an absent or broken script raises: fail-open below
        if producteurs is not None:
            return mod.session_start(dossier, producteurs, racine=racine)
        if mod.sonde_rouge():  # epic 28: a probe at ALERTE triggers nothing (and consumes no window)
            return None
        res = mod.lancer_passe(dossier, racine=racine, maintenant=maintenant)
        if res:
            _journaliser_popen_detache(res["pid"])
        return res
    except Exception:  # noqa: BLE001 - a hook never blocks the session
        return None


def ligne_passe_candidats(dossier=None):
    """One line when the last feeding pass failed (trace not `code=0`: producer error, expiry) or when its
    launch failed (`.derniere_passe.echec`); None otherwise. Read-only, fail-open."""
    dossier = dossier or CANDIDATS
    try:
        echec = os.path.join(dossier, ".derniere_passe.echec")
        if os.path.isfile(echec):
            with open(echec, encoding="utf-8", errors="replace") as fh:
                cause = " ".join(fh.read(200).split())[:80]
            return _ascii(f"alimentation de candidats/ : lancement echoue ({cause}), retente a la prochaine "
                          f"session -- details : {echec}")
        trace = os.path.join(dossier, ".derniere_passe.log")
        with open(trace, encoding="utf-8", errors="replace") as fh:
            premiere = fh.readline().strip()
        if premiere and premiere != "code=0":
            return _ascii(f"alimentation de candidats/ : derniere passe en echec ({premiere[:60]}) "
                          f"-- details : {trace}")
    except OSError:
        pass
    return None


def lignes_digest_candidats():
    """Launch the (detached) feeding, then read the digest: the lines come from candidats/ as it stood BEFORE
    this launch, the pass launched now appears in a later session (see the freshness note above). A failed
    pass or launch adds one line."""
    alimenter_candidats()
    lignes = lignes_candidats()
    echec = ligne_passe_candidats()
    return lignes + [echec] if echec else lignes


PROPOSITIONS_MAX = 3


def verdict_propose(run, runs, portes, est_ancetre=None):
    """Pure decision for one old `succes` run carrying `merge_sha` (story 25.8).

    Returns ("confirme", preuve) | ("infirme", commit_de_reprise) | None.
    A reprise = a later run with `reprise_de == run_id` (the explicit link, written by
    `log_run --lot --reprise-de`); it gives `infirme` only when exactly one such run carries a
    `merge_sha`, else (ambiguous) None. `lot` is written as `true` by log_run (never a lot name),
    so it identifies nothing: a lot redone WITHOUT `--reprise-de` is only caught by the same request.
    `confirme` needs: no later run with the same `reprise_de` link (a sibling resumption of the same
    parent) or the same request, no linked run with an unreadable date (fail closed), and a FULL
    green gate dated after the run at the same HEAD or a descendant (the
    most recent such gate is cited).
    """
    est_ancetre = est_ancetre or _est_ancetre_git
    sha = run.get("merge_sha")
    t_run = _date(run.get("ts"))
    if not sha or t_run is None:
        return None
    rid, parent, demande = run.get("run_id"), run.get("reprise_de"), str(run.get("demande") or "").strip()

    def lie(x):
        return bool((rid and x.get("reprise_de") == rid) or (parent and x.get("reprise_de") == parent))

    if any(lie(x) and _date(x.get("ts")) is None for x in runs if x is not run):
        return None  # a linked run whose date cannot be read: fail closed
    plus_recents = [x for x in runs if x is not run and (_date(x.get("ts")) or t_run) > t_run]
    reprises = [x for x in plus_recents if rid and x.get("reprise_de") == rid]
    if not reprises and any(lie(x) for x in plus_recents):
        return None  # a sibling resumption of the same parent: not ours to confirm
    if reprises:
        shas = [x["merge_sha"] for x in reprises if x.get("merge_sha")]
        return ("infirme", shas[0]) if len(reprises) == 1 and len(shas) == 1 else None
    if demande and any(str(x.get("demande") or "").strip() == demande for x in plus_recents):
        return None  # a more recent run touches the same work: a green gate proves nothing
    candidates = []
    for g in portes:
        t_g = _date(g.get("date"))
        if g.get("verdict") == "green" and g.get("full") is True and t_g and t_g > t_run:
            candidates.append((t_g, g))
    for _, g in sorted(candidates, key=lambda c: c[0], reverse=True):
        head = g.get("head")
        if _meme_sha(head, sha) or (head and est_ancetre(sha, head)):
            return ("confirme", f"merge {str(sha)[:10]}, porte verte complete au HEAD {str(head)[:10]} le "
                    f"{str(g.get('date'))[:16]}")
    return None


def lignes_verdicts_proposes(chemin_runs=None, chemin_portes=None, maintenant=None,
                             delai_h=None, est_ancetre=None):
    """Proposal lines `log_run.py --verdict <id> confirme|infirme "<preuve>"` (story 25.8).

    READ-ONLY by construction: never calls log_run, never opens a file for writing; the user
    answers by running the printed command (R5). Fail-open: any error -> [].
    Bounded: the last PORTES_LUES_MAX gates, ANCETRE_APPELS_MAX git calls, PROPOSITIONS_MAX lines.
    """
    try:
        delai_h = CONFIRME_DELAI_H if delai_h is None else delai_h
        maintenant = maintenant or dt.datetime.now().astimezone()
        runs = _lire_jsonl(chemin_runs or RUNS)
        portes = _lire_jsonl(chemin_portes or PORTES_HISTORIQUE)[-PORTES_LUES_MAX:]  # reads the whole file, keeps the tail; history is the RACINE one even from a worktree
        verifie = est_ancetre or _est_ancetre_git
        appels = [0]

        def borne(a, d):
            appels[0] += 1
            return appels[0] <= ANCETRE_APPELS_MAX and verifie(a, d)

        out = []
        for r in runs:
            t = _date(r.get("ts"))
            if t is None:
                continue
            if (r.get("resultat") != "succes" or "verdict_aval" in r or not r.get("merge_sha")
                    or (maintenant - t).total_seconds() / 3600 < delai_h):
                continue
            d = verdict_propose(r, runs, portes, borne)
            if not d:
                continue
            cle = r.get("run_id") or r["ts"]
            preuve = d[1] if d[0] == "confirme" else f"reprise du lot au commit {str(d[1])[:10]}"
            out.append(_ascii(f"proposition de verdict aval : py .claude/orchestration/log_run.py "
                              f'--verdict {cle} {d[0]} "{preuve}" (a taper pour valider, rien n\'est ecrit)'))
            if len(out) >= PROPOSITIONS_MAX:
                break
        return out
    except Exception:  # noqa: BLE001 - fail-open
        return []


CANDIDATS = os.path.join(RACINE, ".claude", "supervision", "candidats")
CANDIDATS_MAX = 3


def lignes_candidats(dossier=None):
    """One line per pending class-2 candidate (story 25.9), id first. Read-only, fail-open:
    a missing folder gives no line, an unreadable candidate is skipped, the others still show."""
    dossier = dossier or CANDIDATS
    try:
        noms = sorted(x for x in os.listdir(dossier) if x.endswith(".json"))
    except OSError:
        return []
    out = []
    for n in noms:
        try:
            with open(os.path.join(dossier, n), encoding="utf-8") as fh:
                d = json.load(fh)
            cid = str(d["id"])
        except (OSError, ValueError, KeyError, TypeError):
            continue  # fail-open on THIS file only
        # Story 30.5 (AC30.5.3): `adopte <id>` is the command that traces the arbitration and archives the
        # candidate (candidats_lib.adopter_candidat); ACCEPTE / ECARTE stay the one-word verbs of story 28.14.
        out.append(_ascii(f"candidat a arbitrer {cid} : {str(d.get('changement', ''))[:80]} "
                          f"(taper adopte {cid} = ACCEPTE {cid}, ou ECARTE {cid} ; "
                          "rien n'est applique par le hook)"))
        if len(out) >= CANDIDATS_MAX:
            break
    return out


def ligne_revue_fonctionnement(chemin=None, maintenant=None):
    """One line when the weekly committee review is due (never done, or older than
    REVUE_FONCTIONNEMENT_JOURS). Hub-only: silent where scripts/scan_projets.py is absent.
    Fail-open: any error -> None."""
    try:
        if chemin is None and not os.path.isfile(os.path.join(RACINE, "scripts", "scan_projets.py")):
            return None
        chemin = chemin or REVUE_FONCTIONNEMENT
        age = None
        if os.path.isfile(chemin):
            try:   # un etat illisible vaut « jamais faite » : on rappelle, on ne se tait pas
                with open(chemin, encoding="utf-8") as fh:
                    derniere = dt.date.fromisoformat(str(json.load(fh).get("derniere")))
                age = ((maintenant or dt.datetime.now()).date() - derniere).days
            except (ValueError, OSError, AttributeError):
                age = None
        if age is not None and age < REVUE_FONCTIONNEMENT_JOURS:
            return None
        depuis = "jamais faite" if age is None else f"faite il y a {age} j"
        return (f"revue du fonctionnement agentic : {depuis} -- taper : /orchestre comite : revue du "
                "fonctionnement agentic et des dysfonctionnements non corriges a la premiere demande ; "
                "puis noter : py scripts/revue_fonctionnement.py --fait")
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return None


# --- Story 30.3: per-agent diagnostic cadence -------------------------------------------
# Study of 2026-12-02 (C:/tmp/etude-boucles/rapport.md § 4.2): the per-agent analysis has
# stopped since 2026-10-02, 6 hub sub-agents out of 10 were never aimed at. This line NAMES
# the sub-agents (.claude/agents/*.md, never a hard-coded list) without a finding nor a
# measured « rien a signaler » pass for MORE than CADENCE_AGENTS_JOURS. It launches
# nothing: the per-agent agent-supervisor pass is billed, proposed to the user with its
# cost, never run automatically (D5=A, epic 28). Hub-only, fail-open.
AGENTS_DIR = os.path.join(RACINE, ".claude", "agents")
CADENCE_AGENTS_JOURS = 30
CADENCE_AGENTS_NOMMES_MAX = 3
MARQUEUR_AGENTS_SANS_CONSTAT = "sans constat depuis plus de"  # also named by the capped notice
_DIAG_DU_RUN = None  # diagnostic.json of the current main() run: read once, shared


def _diagnostic():
    """diagnostic.json as a dict: the copy main() read ONCE for this run, else a fresh read."""
    if _DIAG_DU_RUN is not None:
        return _DIAG_DU_RUN
    d = _charge(DIAGNOSTIC)
    return d if isinstance(d, dict) else {}


def _write_diagnostic():
    """write_diagnostic.py of the supervision folder: the single source of the agent list
    and of `agents_vises` (story 30.3), never a second copy. None when it cannot load."""
    try:
        import importlib.util
        chemin = os.path.join(RACINE, ".claude", "supervision", "write_diagnostic.py")
        spec = importlib.util.spec_from_file_location("write_diagnostic_pdj", chemin)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        chemins = list(sys.path)  # its sys.path insert must not reorder the hook's imports
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path[:] = chemins
        return mod
    except Exception:  # noqa: BLE001 - fail-open
        return None


def _date_iso(valeur):
    try:
        return dt.date.fromisoformat(str(valeur or "")[:10])
    except ValueError:
        return None


def _noter_vu(dernier, cible, jour, agents, wd, aujourdhui):
    """Records `jour` as the last sight of every agent that `cible` aims at. A date in the
    future (typo, clock skew) is unknown, never the « newest » that hides the agent."""
    if jour is None or jour > aujourdhui:
        return
    for agent in wd.agents_vises(cible, agents):
        if agent not in dernier or jour > dernier[agent]:
            dernier[agent] = jour


def _derniers_vus(diag, agents, wd, aujourdhui):
    """{agent: last date seen}: from the findings (`vu_le`) and from the measured
    « rien a signaler » passes (`passes_par_cible`). A pass whose proof is not measured
    (same oracle as the writer) is no pass."""
    dernier = {}
    diag = diag if isinstance(diag, dict) else {}
    findings = diag.get("findings")
    for f in findings if isinstance(findings, list) else []:
        if isinstance(f, dict):
            _noter_vu(dernier, f.get("cible"), _date_iso(f.get("vu_le")), agents, wd, aujourdhui)
    passes = diag.get("passes_par_cible")
    for cible, passe in (passes.items() if isinstance(passes, dict) else []):
        if isinstance(passe, dict) and wd._preuve_mesuree(str(passe.get("preuve") or "")):
            _noter_vu(dernier, cible, _date_iso(passe.get("date")), agents, wd, aujourdhui)
    return dernier


def agents_sans_constat(diag, agents, wd, aujourdhui=None, seuil=CADENCE_AGENTS_JOURS):
    """[(agent, days or None)] of the sub-agents whose last finding (`vu_le`) or measured
    « rien a signaler » pass (`passes_par_cible`, written by write_diagnostic.py) is MORE
    than `seuil` days old, or that were never aimed at (None). Never aimed at first, then
    the oldest. The last-seen dates come from `_derniers_vus` (a future date counts for
    nothing)."""
    aujourdhui = aujourdhui or dt.date.today()
    dernier = _derniers_vus(diag, agents, wd, aujourdhui)
    retards = []
    for agent in agents:
        jour = dernier.get(agent)
        age = None if jour is None else (aujourdhui - jour).days
        if age is None:
            retards.append((agent, None))
        elif age > seuil:
            retards.append((agent, age))
    retards.sort(key=lambda t: (t[1] is not None, -(t[1] or 0), t[0]))
    return retards


def ligne_agents_sans_constat(diag=None, dossier=None, aujourdhui=None):
    """Story 30.3: ONE line naming the sub-agents overdue for a diagnostic pass (at most
    CADENCE_AGENTS_NOMMES_MAX named, the rest counted), or None when all are up to date.
    `diag` defaults to the run's single read of diagnostic.json. Hub-only: silent where
    scripts/scan_projets.py is absent, unless a folder is injected (tests). A measure that
    fails SAYS so, it never raises."""
    if dossier is None and not os.path.isfile(os.path.join(RACINE, "scripts", "scan_projets.py")):
        return None
    try:
        wd = _write_diagnostic()
        if wd is None:
            return "cadence agents : mesure impossible (write_diagnostic.py ne se charge pas)"
        agents = wd.agents_du_depot(dossier or AGENTS_DIR)
        if not agents:
            return None
        retards = agents_sans_constat(_diagnostic() if diag is None else diag, agents, wd,
                                      aujourdhui)
    except Exception as exc:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return _ascii(f"cadence agents : mesure impossible ({exc})")
    if not retards:
        return None
    noms = [f"{a} jamais vise" if j is None else f"{a} sans constat depuis {j} j"
            for a, j in retards[:CADENCE_AGENTS_NOMMES_MAX]]
    reste = len(retards) - CADENCE_AGENTS_NOMMES_MAX
    autres = f" (+{reste} autre(s))" if reste > 0 else ""
    return _ascii(
        f"cadence agents : {len(retards)} sous-agent(s) du hub {MARQUEUR_AGENTS_SANS_CONSTAT}"
        f" {CADENCE_AGENTS_JOURS} j : {', '.join(noms)}{autres} -- passage agent-supervisor"
        " par agent, facture : a proposer avec son cout, jamais lance d'office")


# --- Story 30.4: due reviews of the pre-registered before/after measures ------------------
# log_arbitrage.py makes an APPLIQUE arbitrage aimed at an agent carry indicateur, commande,
# valeur_avant, fenetre, date_revue. Once date_revue is PAST (day D is not late, as for the
# findings' echeance) and no after-measure exists (`valeur_apres` on the entry, or on a LATER
# entry of the same cible), the review is due: this line names it with the command to rerun.
MARQUEUR_REVUE_ECHUE = "revue echue"
REVUES_ECHUES_NOMMEES_MAX = 2


def revues_echues(arbitrages, aujourdhui=None):
    """[(cible, date_revue, commande, days late)] of the due reviews, most late first.
    An entry without a readable date_revue is never due (fail-open on the content)."""
    aujourdhui = aujourdhui or dt.date.today()
    mesurees, echues = set(), []
    for e in reversed([e for e in arbitrages or () if isinstance(e, dict)]):
        cible = str(e.get("cible") or "").strip()
        if str(e.get("valeur_apres") or "").strip():
            mesurees.add(cible)
            continue
        if cible in mesurees:
            continue
        try:
            revue = dt.date.fromisoformat(str(e.get("date_revue")  # MUTANT-30.4.2
                                              or "")[:10])
        except ValueError:
            continue
        retard = (aujourdhui - revue).days
        if retard > 0:
            echues.append((cible, revue.isoformat(), str(e.get("commande") or "").strip(),
                           retard))
    echues.sort(key=lambda t: (-t[3], t[0]))
    return echues


def ligne_revues_echues(chemin=None, aujourdhui=None):
    """ONE line naming the due before/after reviews (story 30.4, AC30.4.2) with the command
    to run again, or None. Absent or unreadable arbitrages.json -> None (fail-open)."""
    donnees = _charge(chemin or ARBITRAGES)
    arbitrages = donnees.get("arbitrages") if isinstance(donnees, dict) else None
    if not isinstance(arbitrages, list):
        return None
    echues = revues_echues(arbitrages, aujourdhui)
    if not echues:
        return None
    noms = [f"{c} (revue du {d}, {j} j de retard) -- relancer : {cmd or 'commande absente'}"
            for c, d, cmd, j in echues[:REVUES_ECHUES_NOMMEES_MAX]]
    reste = len(echues) - REVUES_ECHUES_NOMMEES_MAX
    autres = f" (+{reste} autre(s))" if reste > 0 else ""
    return _ascii(
        f"{MARQUEUR_REVUE_ECHUE} : {len(echues)} arbitrage(s) applique(s) sans mesure apres :"
        f" {' ; '.join(noms)}{autres} -- puis garder ou retirer : votre decision")


# --- Cache des mesures lentes (2026-10-21 : le hook depassait son plafond de 25 s) -------
# On ne change JAMAIS ce qu'une mesure decide, seulement QUAND elle est recalculee.
# Fail-open de bout en bout : cache absent, corrompu, illisible ou non inscriptible ->
# la mesure est recalculee, sans bruit. `--sans-cache` force le recalcul (et reecrit).
CACHE = os.path.join(RACINE, ".claude", "supervision", "point_du_jour_cache.json")
CACHE_TTL_PROCESSUS_S = 600
CACHE_TTL_KIT_S = 3600
SANS_CACHE = False


def _head_sha():
    """SHA de HEAD du hub, lu dans .git sans lancer git ; None si illisible."""
    try:
        git = os.path.join(RACINE, ".git")
        if os.path.isfile(git):  # worktree : `gitdir: <chemin>`
            with open(git, encoding="utf-8") as f:
                git = f.read().split(":", 1)[1].strip()
            if not os.path.isabs(git):
                git = os.path.join(RACINE, git)
        with open(os.path.join(git, "HEAD"), encoding="utf-8") as f:
            tete = f.read().strip()
        if not tete.startswith("ref:"):
            return tete or None
        ref = tete.split(":", 1)[1].strip()
        commun = git
        try:
            with open(os.path.join(git, "commondir"), encoding="utf-8") as f:
                commun = os.path.normpath(os.path.join(git, f.read().strip()))
        except OSError:
            pass
        for base in (git, commun):
            try:
                with open(os.path.join(base, *ref.split("/")), encoding="utf-8") as f:
                    return f.read().strip() or None
            except OSError:
                continue
        with open(os.path.join(commun, "packed-refs"), encoding="utf-8") as f:
            for ligne in f:
                if ligne.strip().endswith(" " + ref):
                    return ligne.split()[0]
    except Exception:  # noqa: BLE001 - fail-open
        return None
    return None


CACHE_MAX_LIGNES = 20
CACHE_MAX_CARS = 1500


def _stat(chemin):
    try:
        s = os.stat(chemin)
        return f"{chemin}:{s.st_mtime_ns}:{s.st_size}"
    except OSError:
        return f"{chemin}:absent"


def _empreinte_kit():
    """Empreinte BON MARCHE de ce dont depend la derive de kit : os.stat (mtime_ns, taille)
    de export/MANIFESTE.json, de projets.json et de chaque fichier du manifeste chez chaque
    cible. Aucun git, aucune lecture de contenu hors le manifeste (liste des destinations).
    NB : le brief citait `.claude/kit-version.json`, qui n'existe pas ; la mesure compare les
    destinations du manifeste (kit_installe.mesurer), ce sont elles qu'on surveille."""
    try:
        manifeste = os.path.join(RACINE, "export", "MANIFESTE.json")
        projets = os.path.join(RACINE, "projets.json")
        morceaux = [_stat(manifeste), _stat(projets)]
        destinations = [f.get("destination") for f in
                        (_charge(manifeste) or {}).get("fichiers", [])
                        if isinstance(f, dict) and f.get("destination")]
        hub = os.path.normcase(os.path.abspath(RACINE))
        for pr in (_charge(projets) or {}).get("projets", []):
            chemin = pr.get("chemin") or ""
            if not chemin or os.path.normcase(os.path.abspath(chemin)) == hub:
                continue
            morceaux.extend(_stat(os.path.join(chemin, d)) for d in destinations)
        import hashlib
        return hashlib.sha1("\n".join(morceaux).encode("utf-8", "replace"), usedforsecurity=False).hexdigest()
    except Exception:  # noqa: BLE001 - fail-open : cle degradee, jamais d'exception
        return "empreinte-illisible"


def _assainir(valeur):
    """Relecture du cache = donnee non fiable : chaque ligne repasse par _ascii, bornee en
    longueur et en nombre. Forme inattendue -> None (recalcul). Les elements sont soit une
    chaine, soit [en_tete(bool), chaine]."""
    if not isinstance(valeur, list) or len(valeur) > CACHE_MAX_LIGNES:
        return None
    sortie = []
    for el in valeur:
        if isinstance(el, str):
            sortie.append(_ascii(el)[:CACHE_MAX_CARS])
        elif (isinstance(el, list) and len(el) == 2 and isinstance(el[0], bool)
              and isinstance(el[1], str)):
            sortie.append([el[0], _ascii(el[1])[:CACHE_MAX_CARS]])
        else:
            return None
    return sortie


def _cache_lire(nom, cle, ttl, maintenant=None):
    """Valeur memorisee pour `nom` si meme `cle` et plus jeune que `ttl` s, sinon None."""
    if SANS_CACHE:
        return None
    try:
        with open(CACHE, encoding="utf-8") as f:
            entree = json.load(f)[nom]
        age = (time.time() if maintenant is None else maintenant) - float(entree["t"])
        if entree["cle"] == cle and 0 <= age < ttl:
            return _assainir(entree["val"])
    except Exception:  # noqa: BLE001 - cache absent/corrompu : on recalcule
        pass
    return None


def _cache_ecrire(nom, cle, valeur, maintenant=None):
    """Ecriture atomique (tmp + os.replace) ; silencieuse en cas d'echec."""
    tmp = CACHE + f".{os.getpid()}.tmp"
    try:
        try:
            with open(CACHE, encoding="utf-8") as f:
                donnees = json.load(f)
            if not isinstance(donnees, dict):
                donnees = {}
        except Exception:  # noqa: BLE001
            donnees = {}
        donnees[nom] = {"cle": cle, "t": time.time() if maintenant is None else maintenant,
                        "val": valeur}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(donnees, f)
        os.replace(tmp, CACHE)
    except Exception:  # noqa: BLE001 - fail-open
        try:
            os.remove(tmp)
        except OSError:
            pass


# C3 (2026-12-12): the kit-drift pass (the BLOQUANT line) costs 157 s cold, the watchdog cuts at 25 s,
# and the cache key holds the hub HEAD: after every commit the key was stale, the pass was cut before
# it wrote anything, and the next session started cold again (cache not warmed for 29 h, measured).
# A stale key now still SHOWS its last value, stamped with the date and the HEAD of that measure,
# on the watchdog's cut (the pass is the last one: nothing else is lost). Only the names listed here.
NOMS_REPRISE_PERIMEE = frozenset({"kit"})
_REPRISE_PERIMEE = []  # [(en_tete, ligne estampillee)] while a pass of NOMS_REPRISE_PERIMEE computes


def _cache_perime(nom):
    """(valeur assainie, t, cle) of the entry `nom` WHATEVER its key and age ; None when absent,
    corrupt or of an unexpected shape. Never raises."""
    try:
        with open(CACHE, encoding="utf-8") as f:
            entree = json.load(f)[nom]
        valeur = _assainir(entree["val"])
        t, cle = float(entree["t"]), str(entree["cle"])
    except Exception:  # noqa: BLE001 - cache absent/corrompu : rien a reprendre
        return None
    return None if valeur is None else (valeur, t, cle)


def _reprise_estampillee(nom, maintenant=None):
    """[(en_tete, ligne)] of the last value of `nom`, each line ending with
    « (mesure du <date>, HEAD <sha>[, il y a N j]) » so nobody reads it as fresh ; [] when there
    is none. Never raises."""
    try:
        reprise = _cache_perime(nom)
        if not reprise:
            return []
        valeur, t, cle = reprise
        maintenant = time.time() if maintenant is None else maintenant
        jours = max(0, int((maintenant - t) // 86400))
        sha = _ascii(cle.split("|", 1)[0])[:8] or "?"
        estampille = (f" (mesure du {time.strftime('%Y-%m-%d', time.localtime(t))}, HEAD {sha}"
                      + (f", il y a {jours} j" if jours else "") + ")")
        return [(bool(el[0]), _ascii(el[1]) + estampille) for el in valeur
                if isinstance(el, (list, tuple)) and len(el) == 2]
    except Exception:  # noqa: BLE001 - fail-open
        return []


def _avec_cache(nom, cle, ttl, calcul):
    """`calcul()` -> (valeur, memorisable). Rejoue la valeur en cache tant qu'elle est fraiche."""
    global _REPRISE_PERIMEE
    valeur = _cache_lire(nom, cle, ttl)
    if valeur is not None:
        return valeur
    if nom in NOMS_REPRISE_PERIMEE and not SANS_CACHE:
        _REPRISE_PERIMEE = _reprise_estampillee(nom)  # what a watchdog cut will still show
    try:
        valeur, memorisable = calcul()
    finally:
        _REPRISE_PERIMEE = []
    if memorisable:
        _cache_ecrire(nom, cle, valeur)
    return valeur


def _lignes_processus():
    """Lignes du recensement git/hooks/worktrees ; (lignes, memorisable)."""
    lignes = []
    try:
        procs = lister_git_exe()  # ONE bounded call shared by both counters
        mesure = procs is not None or os.name != "nt"
        if procs is None and os.name == "nt":
            lignes.append("processus orphelins (git/hooks) : non mesure (liste indisponible"
                          f" ou > {DELAI_LISTE_PROCESSUS_S} s)")
        procs = procs if procs is not None else []  # never a 2nd (slow) listing
        for ligne_orph in (ligne_git_orphelins(procs), ligne_hooks_orphelins(procs),
                           ligne_debit_git(procs), ligne_worktrees(compter_worktrees())):
            if ligne_orph:
                lignes.append(ligne_orph)
        return lignes, mesure
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        lignes.append(f"git orphelins : mesure impossible ({_ascii(str(exc))})")
        return lignes, False


CACHE_TTL_REPETITIONS_S = 3600
CACHE_TTL_APPRENTISSAGES_S = 300
REPETITIONS = os.path.join(RACINE, ".claude", "supervision", "repetitions_actions.py")


def _lignes_repetitions():
    """Ligne « action repetee = candidate script 0 token » ; (lignes, memorisable).
    Lecture seule, silencieuse si le detecteur est absent (projet cible) ; fail-open."""
    try:
        chemin = REPETITIONS
        if not os.path.isfile(chemin):
            return [], False
        import importlib.util
        spec = importlib.util.spec_from_file_location("repetitions_actions", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ligne = mod.ligne_candidats(os.path.dirname(chemin),
                                    scripts_connus=mod.scripts_versionnes(RACINE))
        return ([ligne] if ligne else []), True
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return [], False


def _lignes_apprentissages():
    """Ligne « apprentissages remontes par les projets » ; (lignes, memorisable).
    HUB-ONLY (lit projets.json), silencieux ailleurs ; fail-open."""
    try:
        chemin = os.path.join(RACINE, "scripts", "apprentissages_projets.py")
        if not os.path.isfile(chemin):
            return [], False
        import importlib.util
        spec = importlib.util.spec_from_file_location("apprentissages_projets", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ligne = mod.ligne_point_du_jour()
        return ([ligne] if ligne else []), True
    except Exception:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return [], False


def _lignes_kit():
    """[(en_tete, ligne)] de la derive de kit ; (valeur, memorisable)."""
    sortie = []
    try:
        sys.path.insert(0, os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dispositif"))
        import kit_installe
        derives = kit_installe.derives_par_projet()
        if not derives:
            return [], True
        sortie.append((False, kit_installe.ligne_point_du_jour(derives)))
        # Seuil bloquant : la derive agee passe EN TETE (SEUIL_DERIVE_BLOQUANTE_JOURS).
        try:
            import carte_generes
            bloquante = ligne_derive_bloquante(
                derives, kit_installe, carte_generes.construire(),
                _chemins_projets(kit_installe))
            if bloquante:
                sortie.append((True, bloquante))
        except Exception as exc:  # fail-open : le point du jour reste affiche
            sortie.append((False, f"derive bloquante : mesure impossible ({_ascii(str(exc))})"))
            return sortie, False
        return sortie, True
    except Exception as exc:
        sortie.append((False, f"kit installe : mesure impossible ({_ascii(str(exc))})"))
        return sortie, False


def _story_mode():
    """Load the sibling story_mode hook (STORY ON/OFF state), or None."""
    import importlib.util
    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), "story_mode.py")
    if not os.path.exists(chemin):  # kit project without the mode: nothing to say
        return None
    spec = importlib.util.spec_from_file_location("story_mode_pdj", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _selection_stories():
    """Selection dict of scripts/prochaines_stories.py (read-only, nothing launched)."""
    if not os.path.exists(os.path.join(RACINE, "scripts", "prochaines_stories.py")):
        return None  # selector not shipped in the kit: silent
    sys.path.insert(0, os.path.join(RACINE, "scripts"))
    try:
        import prochaines_stories
        return prochaines_stories.calculer()
    finally:
        sys.path.pop(0)


def ligne_stories(selection=None):
    """'N stories pretes ; lot parallele propose : ...' only when STORY ON (story 15.27, AC15.27.5).

    Fail-open and read-only: an unreadable mode is OFF, a selector failure is SAID, never raised.
    """
    try:
        mode = _story_mode()
        if mode is None or not mode.est_allume():
            return None
        res = (selection or _selection_stories)()
        if res is None:
            return None
        lot = [_ascii(str(r["id"])) for r in res.get("lot", [])]
        prets = len(lot) + len(res.get("a_serialiser", []))
        if not prets:
            return None
        return f"{prets} stories pretes ; lot parallele propose : {', '.join(lot)}"
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        return f"stories pretes : mesure impossible ({_ascii(str(exc))})"


def _compter_ecarts_stories():
    """Gap count of scripts/etat_stories.py (story 19.15), or None when not shipped."""
    if not os.path.exists(os.path.join(RACINE, "scripts", "etat_stories.py")):
        return None  # hub-only script: silent in a target repo
    sys.path.insert(0, os.path.join(RACINE, "scripts"))
    try:
        import etat_stories
        return etat_stories.compter_ecarts_cache(RACINE)  # HEAD-keyed cache, git timeout 3 s
    finally:
        sys.path.pop(0)


def ligne_ecarts_stories(compter=None):
    """'N ecarts de statut de stories' when > 0 (story 19.15, AC19.15.3). Fail-open."""
    try:
        n = (compter or _compter_ecarts_stories)()
        return f"{n} ecarts de statut de stories" if n else None
    except subprocess.TimeoutExpired:
        return None  # slow git: silent, never delays the session further
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        return f"ecarts de statut de stories : mesure impossible ({_ascii(str(exc))})"


FUSIONS_SANS_RUN_JOURS = 14  # window of `git log --merges --first-parent --since` (story 28.1, AC28.1.3)
DELAI_GIT_FUSIONS_S = 5
MARQUEUR_FUSIONS_SANS_RUN = "fusion(s) sans run depuis"  # also named by the capped display's notice


def _log_run():
    """log_run.py of this repo, loaded with its import-time stdin/stdout reconfiguration kept off
    the hook's real streams (a hook stdin may already be read). None when absent."""
    import importlib.util
    import io
    chemin = os.path.join(RACINE, ".claude", "orchestration", "log_run.py")
    if not os.path.isfile(chemin):
        return None
    spec = importlib.util.spec_from_file_location("log_run_pdj", chemin)
    mod = importlib.util.module_from_spec(spec)
    flux = sys.stdin, sys.stdout
    try:
        sys.stdin, sys.stdout = io.StringIO(), io.StringIO()
        spec.loader.exec_module(mod)
    finally:
        sys.stdin, sys.stdout = flux
    return mod


def _git_log_fusions(depuis, racine):
    """`git log --merges --first-parent` of main since `depuis`, in the format lignes_rattrapage
    reads. ``--first-parent`` (review C-F1, 2026-11-28): a merge of main into a branch, or of one
    branch into another, reaches main through a second parent and is no merge of main (9 of 55 on
    the hub since 2026-11-14). `log_run --rattrapage` still lacks it (log_run.py:2430, outside this
    lot). None when git cannot answer (no main, no bounded launcher)."""
    lb = _lancement_borne()
    if lb is None:  # no unbounded launch (subprocess.run timeout is not a bound on Windows)
        return None
    r = lb.lancer_texte(["git", "-C", racine, "log", "--merges", "--first-parent", f"--since={depuis}",
                         "--format=%H%x09%cI%x09%s", "main", "--"],
                        delai=DELAI_GIT_FUSIONS_S, errors="replace")
    return r.stdout if r.returncode == 0 else None


def fusions_sans_run(depuis, racine=None, chemin_runs=None, module=None, sortie_git=None):
    """Merges of main since `depuis` without a run line (story 28.1, AC28.1.3), or None.

    The count is ``len(log_run.lignes_rattrapage(sortie_git, deja))`` with ``deja`` read by
    log_run's own ``_shas_journalises``, over first-parent merges only: the lines `log_run
    --rattrapage --depuis <d>` would append, minus the second-parent merges it still lists. READ-ONLY: lignes_rattrapage is pure and `--rattrapage` (which has no dry-run
    mode) is never called; git log and runs.jsonl are only read."""
    import contextlib
    import io
    mod = module or _log_run()
    if mod is None:
        return None
    if sortie_git is None:
        sortie_git = _git_log_fusions(depuis, racine or RACINE)
        if sortie_git is None:
            return None
    if chemin_runs:
        mod.RUNS_PATH = chemin_runs
    deja = set(mod._shas_journalises())
    with contextlib.redirect_stderr(io.StringIO()):  # its ambiguous-prefix warning stays off the hook
        return len(mod.lignes_rattrapage(sortie_git, deja))


def ligne_fusions_sans_run(compter=None, depuis=None):
    """'N fusion(s) sans run depuis <d> -- taper : ... --rattrapage --depuis <d>' when N > 0.

    Hub-only (scripts/livrer_lot.py, the merge writer, is present): elsewhere no merge writes a run
    line and the count would be permanent noise. Fail-open; a slow git is silent."""
    if compter is None and not os.path.isfile(os.path.join(RACINE, "scripts", "livrer_lot.py")):
        return None
    depuis = depuis or (dt.date.today() - dt.timedelta(days=FUSIONS_SANS_RUN_JOURS)).isoformat()
    try:
        n = (compter or (lambda: fusions_sans_run(depuis)))()
        if not n:
            return None
        return _ascii(f"{n} {MARQUEUR_FUSIONS_SANS_RUN} {depuis} -- taper : py "
                      f".claude/orchestration/log_run.py --rattrapage --depuis {depuis}")
    except subprocess.TimeoutExpired:
        return None
    except Exception as exc:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return f"fusions sans run : mesure impossible ({_ascii(str(exc))})"


def _compter_activations():
    """Pending target activations of scripts/file_activations.py (story 19.12), or None."""
    if not os.path.exists(os.path.join(RACINE, "scripts", "file_activations.py")):
        return None  # hub-only script: silent in a target repo
    sys.path.insert(0, os.path.join(RACINE, "scripts"))
    try:
        import file_activations
        return file_activations.compter_en_attente(ARBITRAGES)
    finally:
        sys.path.pop(0)


# Shared with lignes_affichees: a capped activation line is named, never hidden.
MARQUEUR_ACTIVATIONS = "activations en attente"


def ligne_activations(compter=None):
    """ONE line 'N activations en attente' + the grouped request command (AC19.12.2).

    Fail-open: an unreadable queue is SAID, never raised; an empty queue is silent.
    """
    try:
        n = (compter or _compter_activations)()
        if not n:
            return None
        return (f"{n} {MARQUEUR_ACTIVATIONS} -- arbitrage groupe :"
                " py scripts/file_activations.py --demande")
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        return f"{MARQUEUR_ACTIVATIONS} : mesure impossible ({_ascii(str(exc))})"


# Subagents never returned beyond 5 x p95 (finding ci:general-purpose-non-convergence,
# accepted 2026-11-02). Measured 2026-11-02 with
#   py .claude/supervision/convergence.py --historique
# -> "general-purpose n=3252 p95=168.2 min max=1263.9 min" : 5 x 168.2 = 841 min.
# (The header line of the same output, "p95 retenu 139.1 min / non convergent > 695.7",
# is the GLOBAL p95 over all agent types and 5 x that p95 -- not general-purpose.)
SEUIL_AGENT_SILENCIEUX_MIN = 841
PLAFOND_AGENTS_SILENCIEUX = 5
# The work runs in a daemon thread joined with this bound: SessionStart never waits more.
# Real block measured 0.44 s and 0.70 s on 2026-11-02 (reviewers saw up to 1.1 s on the
# 3.4 MB usage.jsonl): 1.5 s left no margin, 3 s is ~3x the worst observed cost.
BORNE_AGENTS_SILENCIEUX_S = 3.0
# Age ceiling: beyond 7 days an unreturned agent is a probable phantom (killed with no
# subagent-stop) rather than a blockage. Such agents are not listed one by one but
# summarised by ONE line, so nothing is hidden silently.
PLAFOND_AGE_AGENTS_SILENCIEUX_MIN = 7 * 24 * 60  # 10080
# No age ceiling: an agent blocked for days must still be listed. Only launches paired
# by agent_id are kept: FIFO pairing (lines without agent_id, before log_usage f162daa,
# 2026-09-20) closes the oldest launch with ANY stop -- wrong by construction per
# convergence.en_vol -- and measured 2026-11-02 it yielded ~175 phantom 100-day launches.


def _convergence():
    import importlib.util
    chemin = os.path.join(RACINE, ".claude", "supervision", "convergence.py")
    spec = importlib.util.spec_from_file_location("convergence_pdj", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SESSIONS_ILLISIBLES = 0


def agents_silencieux(maintenant=None, conv=None, seuil_min=None, entrees=None,
                      avec_derogations=True):
    """Launched subagents with no subagent-stop (closed by --clore = a stop) older than
    the threshold, derogated ones excluded, across every session of the journal.
    `seuil_min` / `entrees` / `avec_derogations` let a replay (scripts/
    rejouer_alerte_silencieux.py) reuse this filtering logic on a given journal slice
    (the 7-day phantom cap lives in ligne_agents_silencieux, not here).
    A threshold that is not a finite, non-negative number raises ValueError."""
    conv = conv or _convergence()
    if seuil_min is None:
        seuil_min = SEUIL_AGENT_SILENCIEUX_MIN
    elif (isinstance(seuil_min, bool) or not isinstance(seuil_min, (int, float))
          or not math.isfinite(seuil_min) or seuil_min < 0):
        raise ValueError(f"seuil_min invalide : {seuil_min!r}")
    entrees = conv.lire_journal() if entrees is None else list(entrees)
    sessions = []
    for e in entrees:
        sid = e.get("session_id")
        if e.get("tool") == "Agent" and sid and sid not in sessions:
            sessions.append(sid)
    trouves = []
    global SESSIONS_ILLISIBLES
    SESSIONS_ILLISIBLES = 0
    for sid in sessions:
        # Isolated PER SESSION: one corrupt line (e.g. a naive `ts` makes en_vol raise
        # TypeError, naive minus aware) must not erase the whole alert silently.
        try:
            salles = conv.en_vol(entrees, sid, maintenant)
            actives = conv.derogations(sid) if avec_derogations else []
        except Exception:  # noqa: BLE001 - fail-open per session, counted below
            SESSIONS_ILLISIBLES += 1
            continue
        for salle in salles:
            salle["session_id"] = sid
            if salle["age_s"] <= seuil_min * 60:
                continue
            if salle.get("appariement") != "agent_id":
                continue
            if conv.salle_deroge(salle, actives):
                continue
            trouves.append(salle)
    trouves.sort(key=lambda sa: -sa["age_s"])
    return trouves


def ligne_agents_silencieux(maintenant=None, conv=None, tout=False):
    """ONE physical line without `tout` (SessionStart stays short: test_reste_court,
    <= 4 non-empty lines); with `tout`, one multi-line entry (one line per agent,
    capped). None when there is nothing to say."""
    tous = agents_silencieux(maintenant, conv)
    plafond_s = PLAFOND_AGE_AGENTS_SILENCIEUX_MIN * 60
    trouves = [sa for sa in tous if sa["age_s"] <= plafond_s]
    fantomes = len(tous) - len(trouves)
    if not tous and not SESSIONS_ILLISIBLES:
        return None
    if not tout:
        # lignes_affichees caps ENTRIES, not physical lines: a multi-line entry here
        # broke the <= 4 lines contract as soon as 2 agents fired (review of s-s3).
        parties = []
        if trouves:
            doyen = trouves[0]
            parties.append(f"{len(trouves)} sous-agent(s) sans retour depuis > "
                           f"{SEUIL_AGENT_SILENCIEUX_MIN} min, le plus ancien "
                           f"{doyen.get('agent_id') or '(sans id)'} "
                           f"{int(doyen['age_s'] // 60)} min"
                           f" --session {doyen.get('session_id')}")
        if fantomes:
            parties.append(f"{fantomes} fantome(s) > 7 j")
        if SESSIONS_ILLISIBLES:
            parties.append(f"{SESSIONS_ILLISIBLES} session(s) illisible(s)")
        return _ascii(" ; ".join(parties)
                      + " -- detail : py .claude/hooks/point_du_jour.py --tout")
    lignes = [] if not trouves else [f"{len(trouves)} sous-agent(s) sans retour depuis > "
              f"{SEUIL_AGENT_SILENCIEUX_MIN} min -- clore : py .claude/supervision/"
              "convergence.py --session <sid> --clore <id> --motif ..."]
    for sa in trouves[:PLAFOND_AGENTS_SILENCIEUX]:
        lignes.append("    " + _ascii(f"{sa.get('agent_id') or '(sans id)'} "
                                       f"{str(sa.get('description'))[:60]} "
                                       f"{int(sa['age_s'] // 60)} min"
                                       f" --session {sa.get('session_id')}"))
    reste = len(trouves) - PLAFOND_AGENTS_SILENCIEUX
    if reste > 0:
        lignes.append(f"    +{reste} autres")
    if fantomes:
        lignes.append(f"{fantomes} sous-agent(s) muet(s) depuis > 7 j non listes"
                      " (fantomes probables) -- clore ou ignorer")
    if SESSIONS_ILLISIBLES:
        lignes.append(f"{SESSIONS_ILLISIBLES} session(s) du journal illisible(s) : "
                      "sous-agents non mesures")
    return chr(10).join(lignes)


def ligne_agents_silencieux_bornee(borne_s=None, tout=False):
    """Fail-open and time-bounded: an error or overrun is SAID (like
    ligne_ecarts_stories), never raised and never a silent empty result."""
    import threading
    res = {}

    def _travail():
        try:
            res["ligne"] = ligne_agents_silencieux(tout=tout)
        except Exception as exc:  # noqa: BLE001 - fail-open
            res["ligne"] = ("sous-agents sans retour : mesure impossible ("
                            + _ascii(exc.__class__.__name__) + ")")
    t = threading.Thread(target=_travail, daemon=True)
    t.start()
    t.join(BORNE_AGENTS_SILENCIEUX_S if borne_s is None else borne_s)
    if t.is_alive():
        return "sous-agents sans retour : mesure impossible (delai)"
    return res.get("ligne")


CI_OFF_FIN = dt.date(2026, 12, 1)  # decision 2026-11-04: CI_MODE back to on on this date
CI_OFF_PLAFOND_RUNS = 6


def ligne_ci_off(chemin_cache=None, chemin_tampon=None, aujourdhui=None):
    """One line while CI_MODE is off (G3, 2026-11-04), read from the LOCAL cache written by
    scripts/ci_mode.py (zero network call): days left, manual runs used / 6, age of the last
    green scripts/gate_ci_off.py stamp. From CI_OFF_FIN onward, a loud line. None when the
    cache is missing, unreadable or says on (projects without the CI mode see nothing)."""
    try:
        chemin_cache = chemin_cache or os.environ.get("CI_MODE_CACHE_PATH") or os.path.join(
            RACINE, ".claude", "supervision", "ci_mode_cache.json")
        chemin_tampon = chemin_tampon or os.environ.get("GATE_CI_OFF_STAMP_PATH") or os.path.join(
            RACINE, ".claude", "supervision", "gate_ci_off.json")
        cache = _charge(chemin_cache)
        if not isinstance(cache, dict) or cache.get("mode") != "off":
            return None
        aujourdhui = aujourdhui or dt.date.today()
        if aujourdhui >= CI_OFF_FIN:
            return (f"!!! CI MODE OFF au-dela du {CI_OFF_FIN.isoformat()} : remettre "
                    "`py scripts/ci_mode.py on` (la CI GitHub ne garde plus rien) !!!")
        since = str(cache.get("since") or "")
        runs = sum(1 for r in cache.get("runs") or [] if isinstance(r, str) and r[:10] >= since)
        tampon = _charge(chemin_tampon)
        if isinstance(tampon, dict) and tampon.get("verdict") == "green" and tampon.get("date"):
            age = (aujourdhui - dt.date.fromisoformat(str(tampon["date"])[:10])).days
            vert = f"dernier tampon vert il y a {age} j"
        else:
            vert = "aucun tampon vert (lancer `py scripts/gate_ci_off.py` avant de pousser)"
        return (f"CI MODE OFF : J-{(CI_OFF_FIN - aujourdhui).days} avant le {CI_OFF_FIN.isoformat()}, "
                f"runs manuels {runs}/{CI_OFF_PLAFOND_RUNS}, {vert}")
    except Exception:  # noqa: BLE001 - SessionStart hook: fail-open
        return None


def ligne_decisions_auto(chemin=None, maintenant=None):
    """Story 22.10 (AC22.10.4): one line with the number of AUTO decisions of the last 24 h and
    the registry path (DECISIONS_AUTO_PATH, else .claude/orchestration/decisions_auto.jsonl).
    HUB-ONLY by nature: the counting lives in scripts/decisions_auto.py (window included), absent
    from the targets -> silence there. None when the registry is missing or holds no decision of
    the window; an unreadable registry is SAID (a hidden cancellation must not go unnoticed)."""
    try:
        script = os.path.join(RACINE, "scripts", "decisions_auto.py")
        if not os.path.isfile(script):
            return None
        import importlib.util
        spec = importlib.util.spec_from_file_location("pdj_decisions_auto_mod", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        chemin = chemin or str(mod.chemin_registre())
        if not os.path.isfile(chemin):
            return None
        lignes = mod.charger(chemin)
        if lignes is None:
            return _ascii(f"registre des decisions AUTO illisible : {chemin}")
        n = mod.recentes(lignes, maintenant)
        if not n:
            return None
        return _ascii(f"{n} decision(s) AUTO sur les dernieres 24 h (appliquees par defaut, "
                      f"annulables : py scripts/decisions_auto.py annuler <id>) -- registre : {chemin}")
    except Exception:  # noqa: BLE001 - SessionStart hook: fail-open
        return None


ROUTAGE = os.path.join(RACINE, ".claude", "supervision", "routage_detecteur.json")
SIGNAUX_ROUTAGE = ("D1", "D2", "D3", "D4", "D5", "D6")


def lignes_routage(chemin=None):
    """Story 28.48 (AC28.48.4): at most ONE line per misrouting signal in alert (last day above
    the p90 of the previous days), read from the JSON written by scripts/detecteur_routage.py.

    Fail-open and never an import of scripts/: absent (fleet targets), unreadable, empty or
    wrongly shaped JSON -> no line, never an exception."""
    try:
        d = _charge(chemin or ROUTAGE)
        signaux = d.get("signaux") if isinstance(d, dict) else None
        if not isinstance(signaux, dict):
            return []
        commande = _ascii(str(d.get("commande") or "py scripts/detecteur_routage.py"))
        lignes = []
        for cle in SIGNAUX_ROUTAGE:
            s = signaux.get(cle)
            if not isinstance(s, dict) or s.get("alerte") is not True:
                continue
            jour = str(s.get("dernier_jour") or "?")
            v = (s.get("par_jour") or {}).get(jour) if isinstance(s.get("par_jour"), dict) else None
            ratio = (f"{v.get('num')}/{v.get('den')}" if isinstance(v, dict) else "?")
            lignes.append(_ascii(
                f"routage {cle} ({s.get('libelle') or ''}) au-dessus de son p90 : {ratio} le "
                f"{jour} (seuil {s.get('seuil')}) -- detail : {commande}"))
        return lignes
    except Exception:  # noqa: BLE001 - SessionStart hook: fail-open
        return []


def _delai_secrets(env=None):
    """Launcher cap of the secret scan, in seconds: default 5. CLAUDE_PDJ_SECRETS_DELAI_S overrides it
    (C8: on a loaded host the scan takes 3.3 to 6.5 s and was cut). Invalid, non-finite, <= 0 or > 120:
    back to 5, so the production default never changes by accident."""
    env = os.environ if env is None else env
    try:
        v = float(env.get("CLAUDE_PDJ_SECRETS_DELAI_S", ""))
    except (TypeError, ValueError):
        return 5
    if not math.isfinite(v) or v <= 0 or v > 120:
        return 5
    return int(v) if v == int(v) else v


SECRETS_DELAI_S = _delai_secrets()  # story 28.3, AC28.3.2 (fix P2-d): launcher cap (default 5 s); the hook's own ceiling is 25 s
CACHE_TTL_SECRETS_S = 3600
MARQUEUR_SECRETS = "secret(s) possible(s)"
TITRE_POINT = "Point du jour -- ce qui attend VOTRE decision :"

# --- secret scan (story 28.3, AC28.3.2) ----------------------------------------------------------
# Lives in this hook since story 30.4 (b) withdrew the pre-flight collector that first carried it
# (arbitrations story:28.3 of 2026-12-05: attached here, no new hook). The pass runs in a CHILD
# process -- this very file with `--secrets`, launched by the bounded launcher -- so the launcher's
# hard stop still caps it. It looks for the four families of the cadrage (rapport.md:235, arbitration
# hub:epic-28-auto-amelioration) in the tracked files changed since the last SessionStart
# (`git diff --name-only <HEAD of the last pass>`, working tree included; untracked files are out of
# scope). The result names file, line and family, NEVER the value, and SAYS what was not measured.
# INFORMATIONAL BY SPECIFICATION (fix-283 P3-c, not widened): anything outside these four families is
# NOT detected -- PGP private key blocks, ``gho_`` / ``ghs_`` / ``github_pat_`` tokens, ``sk_live_``
# style keys, AWS secret access keys (40 characters, no marker). A silent pass therefore means
# "none of the four families in the files read", never "no secret".
MOTIFS_SECRETS = (
    ("aws", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("github", re.compile(r"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9]{36}(?![A-Za-z0-9])")),
    ("cle-privee", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("sk", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}")),
)
# Allowlist (P3-b, deliberately small): the documented AWS example key ids are not secrets, and a
# generic ``sk-`` token needs a digit (an English kebab-case word such as ``sk-learn-...-docs`` has
# none) unless it carries a known vendor prefix.
EXEMPLES_DOC_AWS = frozenset({"AKIAIOSFODNN7EXAMPLE", "AKIAI44QH8DHBEXAMPLE", "ASIAIOSFODNN7EXAMPLE"})
PREFIXES_SK_CONNUS = ("sk-ant-", "sk-proj-")
SECRETS_PASSE_S = 3.5           # internal bound of the pass; the launcher kills at SECRETS_DELAI_S
SECRETS_BLOC = 1 << 20          # files are read by 1 MiB blocks, never whole (P2-b)
SECRETS_LIGNE_MAX = 1 << 20     # a line longer than this is scanned by windows
SECRETS_CHEVAUCHEMENT = 256     # characters kept between two windows of a very long line
SECRETS_OCTETS_MAX = 64 << 20   # per-file cap: beyond it the file is reported as read in part
SECRETS_ALERTES_MAX = 20
# Progressive cursor (story 28.3, P2-d, option a of the 2026-12-05 register): a long gap since the
# stamp is read by SLICES of whole first-parent commits, oldest first; the stamp (the cursor) moves to
# the last commit whose files were ALL read, so the next session continues where this one stopped.
# Measured on the hub (C:/tmp/s-283d/mesure_ecart.py, 2026-12-06): a 300-commit gap is 550 files and
# the 3.5 s bound read 37 of them; a 30-commit gap is 95 files, 63 read.
SECRETS_TRANCHE_FICHIERS = 100  # distinct files of committed history per slice (the first commit always)
SECRETS_TRANCHE_COMMITS = 200   # commits per slice: the window of the one per-commit `git log` call
_SHA = re.compile(r"[0-9a-f]{40}")
_DIFF = ("-c", "core.quotePath=false", "diff", "--name-only")  # accented paths unquoted
_LOG = ("-c", "core.quotePath=false", "log", "--first-parent", "--diff-merges=first-parent",
        "--no-color", "--name-only", "--format=%x01%H %P")


def _json_objet(chemin):
    """The JSON object stored at `chemin`, or {} (absent, unreadable, or not an object: a stamp
    holding a list or a number is no stamp, never a crash)."""
    try:
        with open(chemin, encoding="utf-8") as fh:
            val = json.load(fh)
    except (OSError, ValueError):
        return {}
    return val if isinstance(val, dict) else {}


def _etat_secrets(racine):
    return os.path.join(racine, ".claude", "supervision", "secrets_sessionstart.json")


# The three reasons of a cold start (fix-283f): the only texts the cold-start line ever displays.
RAISONS_FROID = ("aucun tampon", "tampon illisible", "tampon introuvable")


def _lire_tampon(etat):
    """(the stamp's 40-hex sha, None), or (None, cold-start reason): "aucun tampon" when the file is
    absent, "tampon illisible" when it is present but holds no JSON object with a 40-hex sha (truncated,
    a list, empty). The third reason, "tampon introuvable" (a sha git does not know), comes from the diff."""
    brut = _json_objet(etat).get("sha")
    if _SHA.fullmatch(str(brut or "")):
        return brut, None
    return None, (RAISONS_FROID[1] if os.path.lexists(etat) else RAISONS_FROID[0])


def _git_rc(racine, *args, delai=30):
    """(returncode, stdout); (None, "") when git could not even run, ran out of `delai` or the bounded
    launcher is absent: a failure stays visible, never a clean zero.

    Launched through `_lancement_borne.lancer_borne`: `subprocess.run(capture_output, timeout)` is not
    a bound on Windows when a descendant keeps the pipes (tests/test_hooks_pas_de_run_avec_timeout.py).
    The lower-level `lancer_borne` (decoded by `en_texte`, as `text=True` did), not `lancer_texte`, so
    the scan child of `_scan_secrets` stays the hook's only `lancer_texte` launch of this pass."""
    lb = _lancement_borne()
    if lb is None:  # no unbounded fallback: git is reported unavailable, never waited on
        return None, ""
    try:
        r = lb.lancer_borne(["git", "-C", racine, *args], delai=delai)
        return r.returncode, lb.en_texte(r.stdout, "utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None, ""


def _mtime(racine, rel):
    try:
        return os.stat(os.path.join(racine, rel)).st_mtime_ns
    except OSError:
        return 0


def fichiers_modifies(racine, depuis):
    """([tracked files changed since commit `depuis`, working tree included, NEWEST FIRST], problems).

    Problems: "tampon" (the stamp does not resolve: only the working tree is listed) and "git" (the
    list itself is unavailable). Newest first (P3-h) so a pass cut by its time bound has read the
    files most likely to hold a fresh secret. Untracked files are out of scope (documented)."""
    noms, problemes = set(), set()
    if depuis:
        rc, out = _git_rc(racine, *_DIFF, "--end-of-options", depuis, "--")
        if rc == 0:
            noms |= set(out.split("\n"))
        else:
            problemes.add("tampon")
    rc, out = _git_rc(racine, *_DIFF, "--end-of-options", "HEAD", "--")
    if rc == 0:
        noms |= set(out.split("\n"))
    else:
        problemes.add("git")
    propres = _noms("\n".join(noms))
    return sorted(propres, key=lambda n: (-_mtime(racine, n), n)), problemes


def _noms(sortie):
    """The file names of a `--name-only` listing: split on "\\n", one trailing "\\r" dropped, empty
    lines dropped -- never a strip (P3-A, lot s-283e): a name may start or end with a space, and a
    stripped name is a file that does not exist, counted handled and never read."""
    return [n[:-1] if n.endswith("\r") else n for n in sortie.split("\n") if n not in ("", "\r")]


def commits_ecart(racine, depuis):
    """([(commit, first parent or None, [files against it])] for the first-parent commits after the
    cursor `depuis` up to HEAD, OLDEST first; problem or None).

    ONE git call (`git log --first-parent --diff-merges=first-parent --name-only`): a merge commit
    carries everything its side branch brought. Measured on the hub (C:/tmp/s-283d/mesure_log.py,
    2026-12-06, loaded machine): 1.08 s for 300 commits, against 0.97 s for a bare rev-list -- one call
    instead of two. Problem "tampon": the cursor does not resolve (unknown or future sha, gc, shallow
    clone) -- a cold start; "git": git could not run or ran out of time -- the measure is impossible,
    never a cold start that would skip the history silently. A cursor that is not an ancestor of HEAD
    (history rewritten) still lists the commits of HEAD it does not reach; `tranche` diffs the first of
    them against it."""
    rc, out = _git_rc(racine, *_LOG, "--end-of-options", f"{depuis}..HEAD")
    if rc is None:
        return [], "git"
    if rc == 129:  # usage error: a git older than 2.31 lacks --diff-merges=first-parent (P3-C)
        return [], "git trop ancien (git log --diff-merges=first-parent exige git 2.31 ou plus)"
    if rc != 0:
        return [], "tampon"
    commits = []
    for bloc in out.split("\x01")[1:]:  # a control character in a path is quoted by git, never raw
        lignes = bloc.split("\n")
        entete = lignes[0].split()
        if entete and _SHA.fullmatch(entete[0]):
            commits.append((entete[0], entete[1] if len(entete) > 1 else None,
                            _noms("\n".join(lignes[1:]))))
    commits.reverse()
    return commits, None


def tranche(racine, depuis, commits, tete, maxi_fichiers=None, maxi_commits=None):
    """The next slice after the cursor: [(commit, [files])] oldest first, WHOLE commits only, at most
    `maxi_commits` commits and `maxi_fichiers` distinct files (the first commit always, whatever its
    size). None when git cannot give it (the caller then reads the whole gap in one unit, as before).

    When the cursor is NOT the first parent of the first commit (merged branch, rewritten history) or
    the gap is empty although the cursor is not HEAD (cursor ahead: reset, branch switched back), the
    first unit's files are the tree diff from the cursor -- the union of the units then covers
    `git diff <cursor> <slice end>` exactly as the single pass did."""
    maxi_fichiers = SECRETS_TRANCHE_FICHIERS if maxi_fichiers is None else maxi_fichiers
    maxi_commits = SECRETS_TRANCHE_COMMITS if maxi_commits is None else maxi_commits
    if not commits:
        if depuis == tete:
            return []
        rc, out = _git_rc(racine, *_DIFF, "--end-of-options", depuis, tete, "--")
        return [(tete, _noms(out))] if rc == 0 else None
    unites, vus = [], set()
    for i, (sha, parent, noms) in enumerate(commits[:max(1, maxi_commits)]):
        if i == 0 and parent != depuis:
            rc, out = _git_rc(racine, *_DIFF, "--end-of-options", depuis, sha, "--")
            if rc != 0:
                return None
            noms = _noms(out)
        nouveaux = set(noms) - vus
        if unites and len(vus | nouveaux) > maxi_fichiers:
            break
        vus |= nouveaux
        unites.append((sha, noms))
    return unites


def _plausible(famille, trouve):
    if famille == "aws":
        return trouve not in EXEMPLES_DOC_AWS
    if famille == "sk":
        return trouve.startswith(PREFIXES_SK_CONNUS) or any(c.isdigit() for c in trouve)
    return True


def _familles_ligne(ligne):
    """Families found on one line (at most one alert per family and line)."""
    trouvees = []
    for famille, motif in MOTIFS_SECRETS:
        if any(_plausible(famille, m.group(0)) for m in motif.finditer(ligne)):
            trouvees.append(famille)
    return trouvees


def _coupe(fh, lus, fin, horloge):
    """True when the read of one file must stop midway (the file is then reported "tronque").

    At the per-file byte cap the file is complete only if it ends exactly there, so one byte is
    peeked; below the cap only the time bound `fin` (a `horloge()` value, or None) can stop it."""
    if lus >= SECRETS_OCTETS_MAX:
        return bool(fh.read(1))
    return fin is not None and horloge() > fin


def _alertes_fichier(chemin_abs, rel, fin=None, horloge=time.monotonic):
    """((alerts (file, line, family)), status) of one file, read by blocks.

    status: "ok", "binaire" (NUL byte and no UTF-16 BOM: not read), "tronque" (time bound or
    per-file byte cap hit midway: the alerts found so far are kept). Lines are split on "\\n" only (a
    form feed or U+2028 is not a line break), so line numbers agree with `git grep -n` (P3-a). A
    UTF-16 file with a BOM is decoded, not skipped (P2-b)."""
    import codecs
    with open(chemin_abs, "rb") as fh:
        debut = fh.read(8192)
        utf16 = debut[:2] in (b"\xff\xfe", b"\xfe\xff")
        if b"\0" in debut and not utf16:
            return [], "binaire"
        fh.seek(0)
        decodeur = codecs.getincrementaldecoder("utf-16" if utf16 else "utf-8-sig")(errors="replace")
        vues, num, reste, lus, statut = set(), 0, "", 0, "ok"
        while True:
            brut = fh.read(SECRETS_BLOC)
            final = not brut
            lus += len(brut)
            morceaux = (reste + decodeur.decode(brut, final=final)).split("\n")
            reste = "" if final else morceaux.pop()
            for ligne in morceaux:
                num += 1
                for famille in _familles_ligne(ligne.rstrip("\r")):
                    vues.add((num, famille))
            if len(reste) > SECRETS_LIGNE_MAX:  # a very long line: scan it by windows
                for famille in _familles_ligne(reste):
                    vues.add((num + 1, famille))
                reste = reste[-SECRETS_CHEVAUCHEMENT:]
            if final:
                break
            if _coupe(fh, lus, fin, horloge):
                statut = "tronque"
                break
    return [{"fichier": rel, "ligne": n, "famille": f} for n, f in sorted(vues)], statut


def _ecrire_etat(etat, tete, reprise=None):
    """Atomic stamp write (temp file then os.replace): a concurrent reader never sees a half file.
    `reprise` ({"commit", "faits"}, lot s-283e) is written only when well formed; every write replaces
    the whole stamp, so a stale resume index never survives an acknowledgement."""
    tmp = f"{etat}.{os.getpid()}.tmp"
    contenu = {"sha": tete, "date": dt.datetime.now().isoformat(timespec="seconds")}
    if _reprise_bien_formee(reprise):
        contenu["reprise"] = {"commit": reprise["commit"], "faits": reprise["faits"]}
    try:
        os.makedirs(os.path.dirname(etat), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(contenu, fh)
        os.replace(tmp, etat)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def _reprise_bien_formee(reprise):
    """A resume index as the stamp may hold it: {"commit": 40 hex, "faits": int >= 1, never a bool}."""
    return (isinstance(reprise, dict) and _SHA.fullmatch(str(reprise.get("commit") or "")) is not None
            and type(reprise.get("faits")) is int and reprise["faits"] >= 1)


class _Curseur(str):
    """The sha to acknowledge, carrying the in-unit resume index of the pass (lot s-283e) so the
    hook's (line, head) pair keeps its shape: a plain str everywhere else."""
    reprise = None


def acquitter(racine, tete, etat=None, reprise=None):
    """Advance the stamp to `tete` (40 hex), with the pass's resume index when it stopped inside a
    commit (`reprise`, or the one `tete` carries). The hook calls it ONLY after the alert line was
    written to stdout and flushed (P2-a): an alert is consumed when displayed, never when computed."""
    if not _SHA.fullmatch(str(tete or "")):
        return False
    reprise = reprise if reprise is not None else getattr(tete, "reprise", None)
    return _ecrire_etat(etat or _etat_secrets(racine), str(tete), reprise)


def cle_cache(racine, etat=None, delai_git_s=3):
    """Cache key of a pass: stamp + HEAD + (path, mtime_ns, size) of every file changed against HEAD
    (P2-d). None when it cannot be computed (the caller then scans). One bounded git call."""
    import hashlib
    etat = etat or _etat_secrets(racine)
    depuis = _json_objet(etat).get("sha")
    depuis = depuis if _SHA.fullmatch(str(depuis or "")) else ""
    raison = "" if depuis else _lire_tampon(etat)[1]
    rc, tete = _git_rc(racine, "rev-parse", "HEAD", delai=delai_git_s)
    rc2, out = _git_rc(racine, *_DIFF, "--end-of-options", "HEAD", "--", delai=delai_git_s)
    if rc != 0 or rc2 != 0 or not _SHA.fullmatch(tete.strip()):
        return None
    lignes = []
    for rel in sorted(_noms(out)):
        try:
            st = os.stat(os.path.join(racine, rel))
            lignes.append(f"{rel}|{st.st_mtime_ns}|{st.st_size}")
        except OSError:
            lignes.append(f"{rel}|gone")
    empreinte = hashlib.sha256("\n".join(lignes).encode("utf-8", "replace")).hexdigest()
    cle = f"{depuis or 'froid'}|{tete.strip()}|{empreinte}"
    return f"{cle}|{raison}" if raison else cle


def _curseur_atteint(unites, faits, saut=0):
    """(the last commit of the slice whose files were ALL handled, every earlier commit too -- None:
    no complete commit --, the in-unit resume index or None). The first unit's first `saut` files were
    read by an earlier session (lot s-283e); the resume index {"commit", "faits"} names the first
    incomplete unit and how many of its leading files are handled, so a commit bigger than the time
    bound is crossed over several sessions instead of re-reading the same prefix. A commit with no
    file (an empty commit) is handled by construction."""
    curseur = None
    for j, (sha, noms) in enumerate(unites):
        k = saut if j == 0 else 0
        while k < len(noms) and noms[k] in faits:
            k += 1
        if k < len(noms):
            return curseur, ({"commit": sha, "faits": k} if k else None)
        curseur = sha
    return curseur, None


def _saut_reprise(reprise, unites):
    """How many leading files of the slice's FIRST unit an earlier session read: the stamp's resume
    index only when it names that very unit and 0 <= faits <= its file count (an int, never a bool);
    anything else -- unknown or rebased commit, hostile count -- is 0: the unit is re-read, never
    skipped."""
    if not unites or not isinstance(reprise, dict) or reprise.get("commit") != unites[0][0]:
        return 0
    faits = reprise.get("faits")
    return faits if type(faits) is int and 0 <= faits <= len(unites[0][1]) else 0


def _unites_secrets(racine, depuis, tete, maxi_fichiers, maxi_commits):
    """(sha list of the gap, slice units or None for a cold start, problem, resumable): problem None,
    "tampon" (unresolvable cursor: a cold start) or the text of an impossible measure; resumable is
    False for the whole-gap fallback, whose list (working tree included, newest first) is not stable
    from one session to the next, so no resume index may apply to it."""
    if not depuis:
        return [], None, None, False
    ecart, probleme = commits_ecart(racine, depuis)
    if probleme == "git":
        return [], None, "git log depuis le tampon indisponible", False
    if probleme:
        return [], None, probleme, False
    unites = tranche(racine, depuis, ecart, tete, maxi_fichiers, maxi_commits)
    if unites is None:  # no per-commit list: the whole gap in one unit, as before the cursor
        tous, pbs = fichiers_modifies(racine, depuis)
        if pbs:
            return [], None, "historique depuis le tampon illisible (git log et git diff)", False
        return [c[0] for c in ecart], [(tete, tous)], None, False
    return [c[0] for c in ecart], unites, None, True


def _lire_secrets(racine, noms, res, debut, delai_s, horloge):
    """Read `noms` in order under the time bound, filling `res`; the set of files handled in FULL
    (read to the end, binary, or not a file) -- an unreadable or partly read file is never in it."""
    fin = debut + delai_s
    alertes, faits = [], set()
    for i, rel in enumerate(noms):
        if horloge() - debut > delai_s:
            res["tronque"], res["non_lus"] = True, len(noms) - i
            break
        chemin = os.path.join(racine, rel)
        if not os.path.isfile(chemin):
            faits.add(rel)  # deleted or not a file: nothing to read
            continue
        try:
            trouvees, statut = _alertes_fichier(chemin, rel, fin, horloge)
        except OSError:
            res["illisibles"] += 1
            continue
        if statut == "binaire":
            res["binaires"] += 1
            faits.add(rel)
            continue
        res["fichiers_lus"] += 1
        alertes.extend(trouvees)
        if statut == "tronque":
            res["partiels"] += 1
            res["tronque"], res["non_lus"] = True, len(noms) - i - 1
            break
        faits.add(rel)
    res["alertes"], res["nb_alertes"] = alertes[:SECRETS_ALERTES_MAX], len(alertes)
    res["ignores"] = res["binaires"] + res["illisibles"]
    return faits


def _poser_curseur(res, unites, faits, commits, tete, depuis=None, saut=0, reprenable=False,
                   reprise_lue=None):
    """Set ``curseur``, ``reprise``, ``restants`` and ``complet`` in `res`; return the cursor (None:
    nothing to write). A pass that stopped inside the first unit acknowledges the UNCHANGED stamp
    `depuis` with its resume index; a stale resume index found in the stamp is dropped by rewriting
    `depuis` without it, even when nothing else moved."""
    lecture_complete = not (res["tronque"] or res["illisibles"] or res["partiels"])
    reprise = None
    if unites is None:  # cold start: HEAD is acknowledged only once everything listed was read
        curseur = tete if lecture_complete else None
    elif not unites:
        curseur = tete
    else:
        curseur, reprise = _curseur_atteint(unites, faits, saut)
        reprise = reprise if reprenable else None
        if curseur is None and (reprise or reprise_lue is not None):
            curseur = depuis
    if curseur == tete:
        res["restants"] = 0
    elif curseur is None or curseur not in commits:
        res["restants"] = len(commits)
    else:
        res["restants"] = len(commits) - commits.index(curseur) - 1
    res["curseur"], res["reprise"] = curseur, reprise
    res["complet"] = lecture_complete and res["restants"] == 0 and curseur is not None
    return curseur


def secrets(racine=RACINE, etat=None, delai_s=SECRETS_PASSE_S, horloge=time.monotonic,
            acquitter=False, maxi_fichiers=None, maxi_commits=None):
    """Masked secret alerts over the files changed since the last pass. Never returns a value.

    Pure scan: it writes NOTHING unless ``acquitter`` is true and the slice made progress (the hook
    acknowledges through ``acquitter()`` after display). ``complet`` is false for a truncated pass,
    a file read in part, an unreadable file, an impossible measure or a gap still open; the result
    says what was not measured (``non_lus``, ``illisibles``, ``binaires``, ``restants``, ``depart``,
    ``froid`` -- the reason of a cold start, unresolvable stamp included --, ``impossible``) so no
    caller can mistake a partial pass for a clean one.

    Progressive cursor (P2-d): the uncommitted files are read first (newest first, P3-h), then ONE
    slice of the committed history since the stamp (``tranche``: whole commits, oldest first).
    ``curseur`` is the commit to acknowledge -- the last one whose files were all read, or HEAD for a
    complete cold start -- and ``restants`` the commits still after it; a slice cut by the time bound
    still acknowledges its complete commits, never the one in progress."""
    debut = horloge()
    etat = etat or _etat_secrets(racine)
    depuis, raison_froid = _lire_tampon(etat)  # 40 hex only: never an option (P3-d)
    rc, sortie = _git_rc(racine, "rev-parse", "HEAD")
    tete = sortie.strip() if rc == 0 else ""
    res = {"alertes": [], "nb_alertes": 0, "fichiers_lus": 0, "binaires": 0, "illisibles": 0,
           "partiels": 0, "ignores": 0, "tronque": False, "non_lus": 0, "complet": False,
           "depart": None, "froid": None, "impossible": None, "curseur": None, "restants": 0,
           "tete": tete if _SHA.fullmatch(tete) else None,
           "depuis": str(depuis)[:12] if depuis else None, "duree_s": 0.0,
           "valeurs": "jamais affichees"}
    if not _SHA.fullmatch(tete):
        res["impossible"] = "git rev-parse HEAD indisponible"
        return res
    noms, problemes = fichiers_modifies(racine, None)  # the uncommitted files, newest first
    if "git" in problemes:
        res["impossible"] = "git diff HEAD indisponible"
        return res
    commits, unites, probleme, reprenable = _unites_secrets(racine, depuis, tete, maxi_fichiers,
                                                            maxi_commits)
    if probleme not in (None, "tampon"):
        res["impossible"] = probleme
        return res
    res["depart"] = "tampon-introuvable" if probleme else (None if depuis else "froid")
    # Every cold start carries its reason (fix-283f): a sha git does not know (rebase, gc) is a cold
    # start too -- only the working tree is listed -- acknowledged like any complete pass (P2-c).
    res["froid"] = RAISONS_FROID[2] if probleme else (None if depuis else raison_froid)
    reprise_lue = _json_objet(etat).get("reprise")
    saut = _saut_reprise(reprise_lue, unites) if reprenable else 0
    vus = set(noms)
    for j, (_sha, liste) in enumerate(unites or []):
        # the first `saut` files of the first unit were read by an earlier session (lot s-283e);
        # they stay out of `vus`, so a later commit of the slice that touches them reads them again
        reste = liste[saut:] if j == 0 else liste
        noms.extend(rel for rel in dict.fromkeys(reste) if rel not in vus)
        vus.update(reste)
    faits = _lire_secrets(racine, noms, res, debut, delai_s, horloge)
    curseur = _poser_curseur(res, unites, faits, commits, tete, depuis, saut, reprenable, reprise_lue)
    res["duree_s"] = round(horloge() - debut, 2)
    if acquitter and curseur:  # only what was read is acknowledged: the next pass continues from it
        _ecrire_etat(etat, curseur, res["reprise"])
    return res


def _cli_secrets(args):
    """`point_du_jour.py --secrets [--racine DIR]`: the child pass launched by `_scan_secrets`.
    Prints ONE compact ASCII JSON object (never a value) and exits 0; writes nothing."""
    racine = RACINE
    if "--racine" in args:
        i = args.index("--racine")
        if i + 1 >= len(args):
            print(json.dumps({"impossible": "--racine sans valeur", "complet": False}))
            return 2
        racine = args[i + 1]
    print(json.dumps(secrets(racine), ensure_ascii=True, separators=(",", ":")))
    return 0


def _scan_secrets(racine=None):
    """JSON of this hook's own `--secrets` pass (files changed since the last SessionStart), run as
    a bounded child, or None when the scan does not apply (pytest without a root, absent launcher).

    A scan that applies but fails is NEVER None (fix P2-b): the dict says what was not measured --
    the launcher cap is a truncated pass, a non-zero exit or an unreadable output is `impossible`."""
    if racine is None and os.environ.get("PYTEST_CURRENT_TEST"):
        return None  # under pytest the real repo's stamp is never touched (fixture isolation)
    racine = racine or RACINE
    lb = _lancement_borne()
    if lb is None:
        return None
    try:
        r = lb.lancer_texte([sys.executable, os.path.abspath(__file__), "--secrets", "--racine", racine],
                            delai=SECRETS_DELAI_S, errors="replace")
    except subprocess.TimeoutExpired:
        return {"tronque": True, "complet": False, "delai_hook": SECRETS_DELAI_S}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"impossible": f"lancement du scan impossible ({exc.__class__.__name__})",
                "complet": False}
    if r.returncode != 0:
        return {"impossible": f"le scan a echoue (code {r.returncode})", "complet": False}
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = None
    if not isinstance(res, dict):
        return {"impossible": "sortie du scan illisible", "complet": False}
    return res


def _n(valeur):
    try:
        return max(0, int(valeur))
    except (TypeError, ValueError):
        return 0


def _masquer(texte):
    """Every match of the four families replaced by ``***`` (fix-283f P1-a): a file NAME is repo text
    shown in the session context, and a name can hold a value."""
    for _famille, motif in MOTIFS_SECRETS:
        texte = motif.sub("***", texte)
    return texte


def _texte_sur(texte):
    """Repo-controlled text made displayable: masked on the raw text AND on its ASCII fold (the fold
    drops characters, so it can join a value a dropped character broke, or glue a letter to one), with
    no control character (`_ascii`)."""
    return _masquer(_ascii(_masquer(str(texte))))


def _nom_court(nom, maxi=60):
    """A file name is repo-controlled text read as session context: masked and ASCII (`_texte_sur`),
    THEN cut to `maxi` characters (the tail of a long path) -- never cut first, or the cut could leave
    a fragment of a value that no pattern matches any more."""
    nom = _texte_sur(nom)
    return nom if len(nom) <= maxi else "..." + nom[-(maxi - 3):]


def _trous_secrets(res):
    """What the pass did NOT measure, as short phrases (empty: complete for the text files)."""
    trous = []
    if res.get("delai_hook"):
        trous.append(f"scan TRONQUE : delai de {_n(res['delai_hook'])} s du hook atteint, rien de mesure")
    elif res.get("tronque"):
        trous.append(f"scan TRONQUE : {_n(res.get('non_lus'))} fichier(s) non lus, delai atteint")
    if _n(res.get("partiels")):
        trous.append(f"{_n(res['partiels'])} fichier(s) lu(s) en partie (plafond d'octets)")
    if _n(res.get("illisibles")):
        trous.append(f"{_n(res['illisibles'])} fichier(s) illisible(s)")
    if _n(res.get("restants")):  # P2-d: the gap since the stamp is read by slices
        trous.append(f"historique en cours de balayage : {_n(res['restants'])} commit(s) restant(s), "
                     "la session suivante continue")
    return trous  # an unresolvable stamp is a cold start since fix-283f: `ligne_depart_froid` says it


def _ligne_alertes(res):
    """The alert line (file:line (family), masked names) or the PARTIELLE line; None when the pass
    has neither an alert nor a gap."""
    alertes = [a for a in res.get("alertes") or [] if isinstance(a, dict)]
    trous = _trous_secrets(res)
    if not alertes and not trous:
        return None
    binaires = _n(res.get("binaires"))
    fin_notes = f" ({binaires} fichier(s) binaire(s) non analyse(s))" if binaires else ""
    if not alertes:
        return _ascii(f"{MARQUEUR_SECRETS} : mesure PARTIELLE -- {' ; '.join(trous)} ; "
                      f"0 alerte sur la partie lue{fin_notes}")
    n = _n(res.get("nb_alertes")) or len(alertes)
    lieux = ", ".join(f"{_nom_court(a.get('fichier'))}:{_n(a.get('ligne'))} "
                      f"({_ascii(str(a.get('famille')))[:12]})" for a in alertes[:3])
    suite = "..." if n > 3 else ""
    partiel = f" -- mesure PARTIELLE : {' ; '.join(trous)}" if trous else ""
    return _ascii(f"{n} {MARQUEUR_SECRETS} dans les fichiers modifies depuis le dernier "
                  f"SessionStart : {lieux}{suite} -- valeur masquee ; verifier, retirer, "
                  f"revoquer la cle{partiel}{fin_notes}")


def ligne_depart_froid(res):
    """The cold start said by ONE line of its own, 0 alert and 0 gap included (fix-283f: voice 2 P1-b
    and P2-c, voice 3 P2-F1): no usable stamp, so the committed history up to HEAD was NOT scanned.
    The reason is one of RAISONS_FROID; the line carries no path and no value."""
    raison = res.get("froid")
    if raison not in RAISONS_FROID:
        return None
    return (f"{MARQUEUR_SECRETS} : depart a froid ({raison}) -- historique anterieur NON balaye "
            "(commits jusqu'a HEAD) ; seules les modifications non commitees ont ete lues")


def ligne_secrets(resultat=None, racine=None):
    """The secrets lines -- never a value (AC28.3.2): the alert line naming file:line (family) of each
    possible secret, then the cold-start line of its own when the pass started cold.

    Only the location fields of the scan are read; a value field, if any, is never displayed. The lines
    say what was NOT measured (fix P2-b): a partial pass is worded PARTIELLE, an impossible one
    IMPOSSIBLE and a cold start is always said (fix-283f) -- silence only ever follows a complete pass
    from a valid stamp. Fail-open: an unreadable scan is SAID."""
    try:
        res = resultat if resultat is not None else _scan_secrets(racine)
        if not isinstance(res, dict):
            return None
        if res.get("impossible"):
            return (f"{MARQUEUR_SECRETS} : mesure IMPOSSIBLE ({_texte_sur(res['impossible'])}) -- "
                    "aucun fichier verifie, ce silence ne veut pas dire 'rien'")
        lignes = [x for x in (_ligne_alertes(res), ligne_depart_froid(res)) if x]
        return "\n  ".join(lignes) or None
    except Exception as exc:  # noqa: BLE001 - fail-open : un hook ne bloque jamais la session
        return f"{MARQUEUR_SECRETS} : mesure impossible ({_texte_sur(exc)})"


def _decision_secrets(racine=None):
    """(line to display or None, head to acknowledge or None).

    Cache keyed on (stamp, HEAD, mtimes of the changed files) -- fix P2-d: a session that changed
    nothing since the last one launches no scan. Only COMPLETE passes are cached; a truncated or
    impossible one is shown (PARTIELLE / IMPOSSIBLE) and rescanned next session. The head to
    acknowledge is the pass's ``curseur`` (story 28.3, progressive cursor): the commits it read in
    full, so a long gap moves forward slice by slice instead of being rescanned from the same stamp."""
    if racine is None and os.environ.get("PYTEST_CURRENT_TEST"):
        return None, None
    racine = racine or RACINE
    cle = None
    if os.environ.get("CLAUDE_PDJ_SECRETS_SANS_CACHE") is None:
        try:
            cle = cle_cache(racine)
        except Exception:  # noqa: BLE001 - no key: scan
            cle = None
    if cle:
        val = _cache_lire("secrets", cle, CACHE_TTL_SECRETS_S)
        if val and len(val) == 2 and isinstance(val[0], str) and isinstance(val[1], str):
            return (val[1] or None), (val[0] or None)
    res = _scan_secrets(racine)
    if res is None:
        return None, None
    ligne = ligne_secrets(resultat=res)
    complet = res.get("complet") is True
    tete = res.get("curseur") if "curseur" in res else (res.get("tete") if complet else None)
    tete = tete if isinstance(tete, str) and _SHA.fullmatch(tete) else None
    if cle and tete and complet:
        _cache_ecrire("secrets", cle, [tete, ligne or ""])
    if tete and _reprise_bien_formee(res.get("reprise")):  # stopped inside a commit (lot s-283e)
        tete = _Curseur(tete)
        tete.reprise = res["reprise"]
    return ligne, tete


def _acquitter_secrets(tete, racine=None):
    """Advance the stamp to `tete` (fail-open). Called ONLY after the alert line reached stdout."""
    try:
        acquitter(racine or RACINE, tete)
    except Exception:  # noqa: BLE001, S110 - fail-open: an unacknowledged alert is shown again next session
        pass


def _secrets_en_tete(racine=None):
    """Run the secret scan FIRST, write its line (with the title) to stdout and FLUSH it, and only
    then advance the stamp (fix P2-a). The line is printed before the slow passes and outside the
    display cap, so neither the 25 s watchdog nor the cap can lose it; if the write fails (reader
    gone) or the process is cut before it, the stamp stays and the next session alerts again.
    Returns True when the title and the line were written."""
    try:
        ligne, tete = _decision_secrets(racine)
    except Exception as exc:  # noqa: BLE001 - fail-open : une mesure impossible se DIT
        ligne, tete = f"{MARQUEUR_SECRETS} : mesure impossible ({_texte_sur(exc)})", None
    if not ligne:
        if tete:
            _acquitter_secrets(tete, racine)  # complete and nothing to say: nothing to lose
        return False
    try:
        sys.stdout.write(TITRE_POINT + "\n  " + ligne + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        return False  # not delivered: not acknowledged
    global _TITRE_ECRIT
    _TITRE_ECRIT = True  # story 28.3, P3-e: a cut after this point must not write the title again
    # Hooks review S1: the detached warm-up (`--sans-cache`, stdout on DEVNULL) displays to nobody,
    # so it must not consume the alert; only a run with the cache (the hook display) acknowledges.
    # A manual `--sans-cache` run shows the alert without acknowledging it (safe direction).
    if tete and not SANS_CACHE:
        _acquitter_secrets(tete, racine)
    return True


def main(argv=None):
    """Story 30.3: diagnostic.json is read ONCE per run and shared by its two readers
    (open findings, per-agent cadence); outside a run, each reader reads it afresh."""
    global _DIAG_DU_RUN
    _DIAG_DU_RUN = None
    _DIAG_DU_RUN = _diagnostic()
    global _LIGNES_COLLECTEES
    try:
        return _main(argv)
    finally:
        _DIAG_DU_RUN = None
        _LIGNES_COLLECTEES = None


def _main(argv=None):
    # `--tout` (2026-10-01, finding `point_du_jour:tout-voir-reaffiche-la-liste-tronquee`) :
    # la notice de troncature renvoyait a la commande nue, qui re-tronquait la meme
    # liste. Lu a la main, sans argparse : un argument inconnu ne doit jamais faire
    # planter un hook SessionStart (fail-open), il est simplement ignore.
    args = sys.argv[1:] if argv is None else argv
    tout = "--tout" in args
    global SANS_CACHE
    SANS_CACHE = "--sans-cache" in args
    # « Vous prevenir ailleurs » (salle atelier-idees, arbitre le 2026-08-31) : la
    # ligne ne DENOMBRE plus, elle donne la commande prete a taper — l'information
    # arrive dans le canal reellement utilise, avec le verbe qui la traite.
    lignes = []
    global _LIGNES_COLLECTEES, _TITRE_ECRIT, _SORTIE_FAITE, _TOUT_COLLECTE
    _TITRE_ECRIT = False
    _SORTIE_FAITE = False
    _TOUT_COLLECTE = tout
    _LIGNES_COLLECTEES = lignes  # story 28.3, P3-e: the watchdog finisher reads it on a cut

    # Story 28.3 / fix-283 P2-a: the secrets line is written and flushed FIRST -- before every slow
    # pass, outside the display cap -- and the stamp advances only after that write.
    titre_affiche = _secrets_en_tete()

    ligne_ci = ligne_ci_off()
    if ligne_ci:
        lignes.append(ligne_ci)

    ligne_silencieux = ligne_agents_silencieux_bornee(tout=tout)
    if ligne_silencieux:
        lignes.append(ligne_silencieux)

    ouverts = findings_ouverts()
    if ouverts:
        apercu = ", ".join(f["cible"] for f in ouverts[:3]) + (
            "..." if len(ouverts) > 3 else "")
        premier = ouverts[0]["cible"]
        lignes.append(
            f"{len(ouverts)} finding(s) du diagnostic sans arbitrage : {apercu}"
            f" -- taper : applique {premier} | refuse {premier}")

    # Parmi eux, ceux dont l'ECHEANCE est passee (2026-09-20) : la ligne precedente les
    # compte, celle-ci les nomme. Fail-open comme les autres mesures du hook.
    try:
        ligne_echus = ligne_findings_echus(ouverts)
        if ligne_echus:
            lignes.append(ligne_echus)
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        lignes.append(f"findings echus : mesure impossible ({_ascii(str(exc))})")

    # Un plan de fond ecrit hors de diagnostic.json (2026-09-20) : meme nature que la
    # ligne precedente -- quelque chose qui attend un arbitrage -- donc place juste
    # apres elle, dans la fenetre de 3 lignes reellement affichee.
    try:
        ligne_plans = ligne_plans_non_arbitres()
        if ligne_plans:
            lignes.append(ligne_plans)
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        lignes.append(f"plans non arbitres : mesure impossible ({_ascii(str(exc))})")

    entrees = trouvailles_ouvertes()
    n, age = trouvailles_en_attente()
    if n:
        suffixe = ""
        if age is not None:
            urgence = " -- a trancher" if age >= SEUIL_ALERTE_JOURS else ""
            suffixe = f" (la plus ancienne depuis {age} j{urgence})"
        def _age_ou_moins_un(e):
            a = _age_jours(e.get("date"))
            return -1 if a is None else a
        doyenne = _ascii((max(entrees, key=_age_ou_moins_un).get("titre")
                          or "").strip())[:60]
        verbes = (f' -- taper : adopte "{doyenne}" | ecarte "{doyenne}"'
                  if doyenne else "")
        lignes.append(
            f"{n} trouvaille(s) de veille attendent votre decision{suffixe}{verbes}")

    # Les constats d'audit qui attendent une decision humaine (2026-09-09) : ils
    # ne se ferment pas tout seuls et n'etaient affiches nulle part.
    #
    # Ce bloc etait le DERNIER de la fonction jusqu'au 2026-09-21, donc
    # systematiquement coupe par la troncature d'affichage (`lignes[:3]`) : la seule
    # ligne qui nomme une decision non delegable etait celle qu'on sacrifiait en
    # premier. Remonte ici, AVANT la derive de kit, qui est une mesure d'etat et non
    # une decision de l'utilisateur.
    try:
        ligne_audit = ligne_decisions_audit()
        if ligne_audit:
            lignes.append(ligne_audit)
    except Exception as exc:
        lignes.append(f"decisions d'audit : mesure impossible ({_ascii(str(exc))})")

    # Activations en cible en attente d'autorisation (story 19.12) : une decision de
    # l'utilisateur, donc avec les decisions, une seule ligne pour toute la file.
    ligne_act = ligne_activations()
    if ligne_act:
        lignes.append(ligne_act)
    # Story 22.10 : decisions appliquees par la boucle, a relire ou annuler (fail-open).
    ligne_auto = ligne_decisions_auto()
    if ligne_auto:
        lignes.append(ligne_auto)

    # Plantages de garde : APRES les decisions (le titre promet « VOTRE decision », la
    # lecon du 2026-09-21 interdit de les evincer), AVANT la derive de kit -- une garde
    # qui laisse passer sans controle pese plus qu'une copie en retard.
    try:
        ligne_crashs = ligne_crashs_gardes()
        if ligne_crashs:
            lignes.append(ligne_crashs)
    except Exception as exc:  # fail-open : un hook ne bloque jamais la session
        lignes.append(f"plantages de garde : mesure impossible ({_ascii(str(exc))})")

    # git.exe orphelins (> 30 min) : affiche seulement si > 0 ; fail-open.
    # Recensement en cache 10 min (2026-10-21 : ~5 s a chaque session) ; les lignes ne
    # sont memorisees que si la mesure a abouti (jamais « non mesure » ni erreur).
    lignes.extend(_avec_cache("processus", "", CACHE_TTL_PROCESSUS_S, _lignes_processus))

    ligne_st = ligne_stories()
    if ligne_st:
        lignes.append(ligne_st)
    ligne_ec = ligne_ecarts_stories()
    if ligne_ec:
        lignes.append(ligne_ec)
    ligne_fsr = ligne_fusions_sans_run()  # story 28.1: merges without a run line (read-only)
    if ligne_fsr:
        lignes.append(ligne_fsr)

    ligne_verd = ligne_verdicts()
    if ligne_verd:
        lignes.append(ligne_verd)

    lignes.extend(lignes_verdicts_proposes())
    lignes.extend(lignes_digest_candidats())  # story 28.10: launches the feeding, reads what is there

    ligne_rev = ligne_revue_fonctionnement()
    if ligne_rev:
        lignes.append(ligne_rev)
    # Story 30.3: sub-agents overdue for a diagnostic pass (named, nothing launched).
    ligne_cad = ligne_agents_sans_constat()
    if ligne_cad:
        lignes.append(ligne_cad)
    # Story 30.4: due before/after reviews of APPLIQUE arbitrages (fail-open).
    try:
        ligne_rev_echues = ligne_revues_echues()
        if ligne_rev_echues:
            lignes.append(ligne_rev_echues)
    except Exception as exc:  # noqa: BLE001 - un hook ne bloque jamais la session
        lignes.append(f"revues echues : mesure impossible ({_ascii(str(exc))})")

    lignes.extend(_avec_cache("repetitions", "", CACHE_TTL_REPETITIONS_S, _lignes_repetitions))

    lignes.extend(_avec_cache("apprentissages", "", CACHE_TTL_APPRENTISSAGES_S,
                              _lignes_apprentissages))

    note_ame = rafraichir_amelioration()
    if note_ame:
        lignes.append(note_ame)
    ligne_ame = ligne_amelioration()
    if ligne_ame:
        lignes.append(ligne_ame)
    # Story 28.48 (voice P2-a): routage lines are MEASURES, kept apart from `lignes` so they
    # never count against the decision cap nor push a decision behind the notice.
    mesures = lignes_routage()

    # Story 28.3, P3-e (option 1, user 2026-12-12): the kit drift is the LAST pass. It is by far the
    # slowest (157 s of a 172 s cold-cache run, 2026-12-12) and the watchdog cuts at 25 s: with every
    # other producer already written into `lignes`, a cut inside it still finds the decisions
    # (`_ecrire_lignes_collectees`). A "tete" line is still inserted at index 0, so only the
    # position of a non-head kit line moves (now after the other lines). Keep this block the last
    # statement before `_affichage_final`: tests/test_point_du_jour_chien_de_garde.py reads it.
    # Kit agentic installe chez les cibles vs kit publie (finding
    # flotte:write_diagnostic-deploye-refuse-les-categories-pratique, 2026-09-08) :
    # deux cibles refusaient ce que leur skill prescrivait sans qu'aucun etage le dise.
    # Fail-open : une mesure impossible se DIT, elle ne casse pas le point du jour.
    #
    # HUB-ONLY, silencieusement (finding VScode5:point_du_jour-kit_installe-jamais-expedie,
    # 2026-09-21) : kit_installe.py et carte_generes.py ne sont PAS expedies dans export/ --
    # ils comparent une source du hub a sa copie installee via l'historique GIT DU HUB
    # (_date_plus_ancien_non_propage), ce qu'un depot cible ne peut structurellement pas
    # faire (il n'a pas l'historique du hub). Ce n'est donc pas un oubli d'expedition a
    # corriger, mais une fonctionnalite HUB-ONLY par nature : sur les 6 cibles, l'import
    # echoue a CHAQUE session, pour toujours, et la ligne "mesure impossible" qui en
    # resultait etait du bruit permanent plutot qu'un signal. On ne tente le bloc que
    # si scripts/scan_projets.py est present (marqueur fiable du hub, deja utilise
    # ailleurs dans ce fichier) ; ailleurs, silence.
    if os.path.isfile(os.path.join(RACINE, "scripts", "scan_projets.py")):
        # Derive de kit : 157 s a froid (2026-12-12, cProfile du main complet), cache 1 h indexe sur le
        # HEAD du hub : la passe qui depasse seule les 25 s du chien de garde. Cle perimee : la derniere
        # valeur reste montree sur la coupe, estampillee (C3, `_avec_cache`), et le Stop la rechauffe
        # en detache apres un commit (refresh_wiki_apres_action).
        for el in _avec_cache("kit", (_head_sha() or "") + "|" + _empreinte_kit(),
                                           CACHE_TTL_KIT_S,
                                           _lignes_kit):
            if not (isinstance(el, (list, tuple)) and len(el) == 2):
                continue  # forme inattendue (cache forge) : ignoree, jamais d'exception
            tete, ligne_kit = el
            if tete:
                lignes.insert(0, ligne_kit)
            else:
                lignes.append(ligne_kit)

    _affichage_final(lignes, tout, mesures, titre_affiche)
    return 0


def _affichage_final(lignes, tout, mesures, titre_affiche):
    """The run's one display, after every pass. Holds `_VERROU_SORTIE` and marks `_SORTIE_FAITE`
    before writing, so a watchdog cut never writes the gathered lines a second time nor in the
    middle of this display (story 28.3, P3-e)."""
    global _SORTIE_FAITE
    a_ecrire = lignes_affichees(lignes, tout, mesures)
    with _VERROU_SORTIE:
        _SORTIE_FAITE = True
        if not lignes:
            # Le silence est une information : rien ne vous attend. On le dit une fois,
            # brievement, plutot que de ne rien afficher -- l'absence de message se lit
            # comme un hook casse.
            if not titre_affiche:  # an alert already written means something DOES await the user
                print("Point du jour : rien n'attend votre arbitrage.")
        elif not titre_affiche:
            print(TITRE_POINT)
        for ligne in a_ecrire:
            print("  " + ligne)


def _mesures_affichees(mesures, tout):
    """Routage measures, outside the decision cap: all with --tout, else at most ONE line."""
    mesures = list(mesures or [])
    if tout or len(mesures) <= 1:
        return mesures
    cles = ", ".join(m.split()[1] for m in mesures if len(m.split()) > 1)
    return [f"routage : {len(mesures)} signaux au-dessus de leur p90 ({cles}) -- tout voir :"
            " py .claude/hooks/point_du_jour.py --tout"]


def lignes_affichees(lignes, tout=False, mesures=None):
    """Les lignes de contenu a imprimer sous le titre. `tout` leve le plafond.
    `mesures` (story 28.48) are appended AFTER the cap, never counted in it."""
    if tout:
        return list(lignes) + _mesures_affichees(mesures, tout)
    return _lignes_plafonnees(lignes) + _mesures_affichees(mesures, tout)


def _lignes_plafonnees(lignes):
    # PLAFOND borne les lignes de CONTENU (hors titre) a 3, verrouille par
    # test_reste_court (<=4 lignes non vides au total). La notice de troncature
    # (2026-09-21) est elle-meme une ligne de contenu : elle consomme un slot au lieu
    # de s'ajouter, sinon la troncature redevient muette des qu'il y a >3 points --
    # exactement ce qu'elle corrige. D'ou PLAFOND-1 lignes reelles des que ca deborde.
    PLAFOND = 3
    caches = len(lignes) - PLAFOND
    a_afficher = lignes[:PLAFOND - 1] if caches > 0 else lignes[:PLAFOND]
    if caches > 0:
        caches = len(lignes) - len(a_afficher)
        # Story 19.12 (correctness-3, review 2026-11-19) : la ligne des activations en
        # attente est une decision de l'utilisateur ; masquee, elle est NOMMEE dans la
        # notice au lieu de disparaitre dans un compte anonyme -- sans evincer une autre
        # ligne ni depasser le plafond. Story 28.1 (review C-F2, 2026-11-28) : idem pour le
        # compte « fusion(s) sans run », mesure au rang 10 sur 14 au hub, donc jamais vu sans
        # --tout ; nomme ici, il n'evince aucune des lignes affichees.
        # Story 30.3: same for the per-agent cadence, placed after the decisions.
        nommees = [ligne for ligne in lignes[len(a_afficher):]
                   if MARQUEUR_ACTIVATIONS in ligne or MARQUEUR_FUSIONS_SANS_RUN in ligne
                   or MARQUEUR_AGENTS_SANS_CONSTAT in ligne]
        dont = f", dont : {' ; '.join(nommees)}" if nommees else ""
        a_afficher = a_afficher + [
            f"... et {caches} autre(s) point(s) masque(s) par l'affichage{dont} --"
            " tout voir : py .claude/hooks/point_du_jour.py --tout"]
    return a_afficher


def _signaler(exc):
    """Meme traitement que le scan : un hook qui plante le DIT et laisse une trace.

    Ce bloc portait le meme defaut que `scan_transcripts.py`, corrige le 2026-09-01 sur
    demande utilisateur : « ignore » se lit comme un saut delibere alors que c est un
    plantage, sans localisation, et la ligne disparait avec le defilement de la session.
    On REUTILISE la fonction du canon plutot que d en ecrire une seconde — deux
    definitions d une meme chose finissent par diverger, c est le finding
    `scan_transcripts.py:807` du meme jour.

    Repli si l import echoue : on imprime au moins la pile. Un garde-fou de confort ne
    doit jamais bloquer une session, meme quand il est lui-meme en panne.
    """
    try:
        import importlib.util
        chemin = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "supervision", "scan_transcripts.py")
        spec = importlib.util.spec_from_file_location("_st_incident", chemin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.signaler_incident(exc)
    except Exception:
        import traceback
        print(f"Point du jour : ECHEC ({exc.__class__.__name__}: {exc})")
        traceback.print_exception(type(exc), exc, exc.__traceback__)
        return 0


CHIEN_DE_GARDE_S = 25.0  # tested value: signalled, never raised without arbitration (AC19.19.3)
# The hook's own finisher fires this much BEFORE the shared helper's silent backstop, so
# the stdout line below is written while the process is still ours to end.
MARGE_CHIEN_DE_GARDE_S = 0.5

# Story 28.3, P3-e: what the watchdog may still say. `_main` shares the list of lines it is gathering
# (`_LIGNES_COLLECTEES`), whether the title is already on stdout (`_TITRE_ECRIT`) and whether its
# final display was made (`_SORTIE_FAITE`); `_VERROU_SORTIE` is held while that display is written,
# so the finisher never writes in the middle of it (a Lock, not an RLock: the finisher runs in the
# timer thread and must wait, then give up after ATTENTE_VERROU_SORTIE_S).
_LIGNES_COLLECTEES = None
_TITRE_ECRIT = False
_SORTIE_FAITE = False
_TOUT_COLLECTE = False  # `--tout`: the display cap is lifted, on a cut too
_VERROU_SORTIE = threading.Lock()
ATTENTE_VERROU_SORTIE_S = 0.25  # at most half of MARGE_CHIEN_DE_GARDE_S: the notice must still fit


def _ecrire_lignes_collectees():
    """Story 28.3, P3-e: on a cut, write the lines gathered so far BEFORE the notice.

    Measured 2026-12-12 (cold cache): the kit-drift pass outlives the 25 s alone while every earlier
    pass (the decisions awaiting the user) had already produced its line; the cut then lost them
    with the slow measures. The 25 s value is NOT raised (AC19.19.3). Same title rule and same
    three-line display cap as the normal display. Nothing gathered says nothing (never "nothing
    awaits you": a cut run knows nothing of the passes it did not reach). Never raises: the notice
    and the exit that follow are the last thing the hook does."""
    acquis = False
    try:
        acquis = _VERROU_SORTIE.acquire(timeout=ATTENTE_VERROU_SORTIE_S)
        if not acquis or _SORTIE_FAITE:
            return  # main is writing, or has written: its display is the one to keep
        prises = list(_LIGNES_COLLECTEES or [])
        for en_tete, ligne in list(_REPRISE_PERIMEE):  # C3: the stale (stamped) kit measure
            if en_tete:
                prises.insert(0, ligne)
            else:
                prises.append(ligne)
        if not prises:
            return
        a_ecrire = lignes_affichees(prises, _TOUT_COLLECTE, [])
        if not _TITRE_ECRIT:
            sys.stdout.write(TITRE_POINT + "\n")
        for ligne in a_ecrire:
            sys.stdout.write("  " + ligne + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001, S110 - fail-open: the notice below is the floor
        pass
    finally:
        if acquis:
            _VERROU_SORTIE.release()


def _fin_chien_de_garde(delai, code=0):
    """Watchdog finisher (D30 A1, 2026-11-02): never an empty stdout.

    Measured 2026-11-02: `--tout` printed 0 lines under load -- the helper's timer ended
    the process with exit 0 and only a stderr line, which Claude Code does not put in the
    session context; the instrument that counts what awaits a decision said nothing.
    One EXPLICIT stdout line (ASCII, same prefix as the hook's other lines) and the
    helper's stderr line, then ``os._exit(code)``.

    Exit code stays 0 ON PURPOSE: for a SessionStart hook, stdout reaches the session
    context only on exit 0 (a non-zero exit shows stderr to the user and drops stdout;
    it does not block the session). The loudness is the stdout line, read by the model,
    plus the stderr line, read by the user -- cf. remind_veille_agentic.py:3 (« stdout =
    contexte ») and tests/test_hooks_chien_de_garde.py (every armed hook exits 0).

    Story 28.3, P3-e: the lines `_main` had already gathered are written first
    (`_ecrire_lignes_collectees`), then the notice.
    """
    _ecrire_lignes_collectees()
    try:
        # Leading newline: written from the timer thread, the line may otherwise land
        # mid-line of main's output and a reader looking for the prefix at column 0 misses it.
        sys.stdout.write(
            f"\npoint_du_jour : chien de garde {delai:g} s depasse, sortie tronquee -- la"
            " machine est chargee ; relancer a la main : py .claude/hooks/point_du_jour.py"
            " --sans-cache\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass
    try:
        sys.stderr.write(f"hook: duree maximale {delai:g} s atteinte -- fail-open\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    os._exit(code)


def _minuterie(delai, fonction, args):
    """One daemon timer (seam for tests: armed for real it ends the calling process)."""
    import threading
    t = threading.Timer(delai, fonction, args)
    t.daemon = True
    t.start()


def _armer_chien_de_garde():
    """Bounded lifetime (< the 30 s SessionStart timeout); no-op when the helper is absent.

    When the timer fires the hook exits 0 with a TRUNCATED stdout that SAYS so (one
    stdout line, `_fin_chien_de_garde`) plus one stderr line (``hook: duree maximale <d>
    s atteinte -- fail-open``); the shared helper's silent timer stays armed as a
    backstop MARGE_CHIEN_DE_GARDE_S later. ``CLAUDE_PDJ_CHIEN_DE_GARDE_S`` lowers the
    delay for tests only (story 19.19); it never raises it above the default.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from _stdin_borne import armer_chien_de_garde
        delai = CHIEN_DE_GARDE_S
        try:
            delai = min(delai, float(os.environ.get("CLAUDE_PDJ_CHIEN_DE_GARDE_S", delai)))
        except (TypeError, ValueError):
            pass
        # Margin never eats the whole delay (env value <= 0.5 s would arm it at 0 s).
        marge = min(MARGE_CHIEN_DE_GARDE_S, delai / 2)
        _minuterie(delai - marge, _fin_chien_de_garde, (delai, 0))
        armer_chien_de_garde(delai, 0)
    except Exception:  # noqa: BLE001
        pass


def _argument_inconnu_sort_vite(args):
    """Story 24.18: unknown dash-argument exits BEFORE any costly pass (CLI only).

    Applied only from ``__main__``: ``main()`` called in-process (pytest, scan) keeps
    reading ``sys.argv`` of the host and must never skip its passes.
    """
    inconnus = [a for a in args if a.startswith("-") and a not in ("--tout", "--sans-cache")]
    if not inconnus:
        return False
    print("Point du jour : argument inconnu ignore (" + " ".join(inconnus)
          + ") -- usage : point_du_jour.py [--tout] [--sans-cache]")
    return True


def _stdin_rend_la_main():
    """Consume the SessionStart payload through the bounded helper (CLI only).

    The bound is the hook's own watchdog delay (so a never-closed stdin still ends on the
    watchdog's explicit truncated line) and ``CLAUDE_STDIN_DELAI_S`` lowers it. False when
    stdin never arrives within it: the hook then ends fail-open (exit 0, one stderr line).
    Called AFTER the watchdog is armed. A tty (manual run) and an absent helper are never waited on.
    """
    try:
        if _stdin_borne is None or sys.stdin is None or sys.stdin.isatty():
            return True
        if _stdin_borne(CHIEN_DE_GARDE_S) is None:
            _signaler_fail_open("point_du_jour.py", globals().get("_DELAI_S", 15.0))
            return False
    except Exception:  # noqa: BLE001, S110 - never block the session on the payload
        pass
    return True


if __name__ == "__main__":
    if sys.argv[1:2] == ["--secrets"]:  # story 28.3: the bounded child pass of `_scan_secrets`
        sys.exit(_cli_secrets(sys.argv[2:]))
    if _argument_inconnu_sort_vite(sys.argv[1:]):
        sys.exit(0)
    # `--sans-cache` = lancement MANUEL (jamais configure en SessionStart) : il recalcule
    # tout et rechauffe le cache, sans le plafond de 25 s qu'une machine chargee depasse.
    if "--sans-cache" not in sys.argv[1:]:
        _armer_chien_de_garde()
    if not _stdin_rend_la_main():
        sys.exit(0)
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - un hook ne doit jamais bloquer la session
        sys.exit(_signaler(exc))
