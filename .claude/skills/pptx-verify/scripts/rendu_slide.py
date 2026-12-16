"""Rend en PNG seulement quelques slides d'un deck (les autres sont écartées sur une copie temporaire).

Usage : py rendu_slide.py deck.pptx 7 13 [--dossier=D] [--dpi=80] [--moteur=auto|libreoffice|com]
Sans --dossier : sous-dossier neuf C:/tmp/rendu/rendu_XXXX. Les PNG portent le rang d'origine, slides masquées comprises (s007.png) ; une slide masquée demandée est
démasquée dans la copie, sinon le moteur l'omettrait. Moteur : PowerPoint COM s'il est installé (le rendu
de référence ; une instance déjà ouverte par l'utilisateur n'est jamais fermée), sinon LibreOffice headless avec
profil dédié ; un échec COM retombe sur LibreOffice. Choix explicite du moteur (--moteur l'emporte sur RENDU_MOTEUR) :
libreoffice = LibreOffice seul, jamais COM (comportement des projets sans PowerPoint ou voulant éviter COM) ;
com = COM seul, un échec lève au lieu de retomber sur LibreOffice ; auto (défaut) = COM puis repli. Police et moteur =
ceux de CETTE machine : un rendu complet reste nécessaire avant livraison. Ne modifie jamais le deck source.
"""
import os
import shutil
import subprocess
import sys
import tempfile

SOFFICE = shutil.which("soffice") or r"C:\Program Files\LibreOffice\program\soffice.exe"


def dossier_frais():
    """Sous-dossier neuf par exécution (le dossier partagé C:/tmp/rendu garde des PNG périmés)."""
    return tempfile.mkdtemp(prefix="rendu_", dir=_racine_rendu())


def _racine_rendu():
    racine = "C:/tmp/rendu" if os.path.isdir("C:/tmp") else tempfile.gettempdir()
    os.makedirs(racine, exist_ok=True)
    return racine


def mini_deck(deck, rangs, sortie):
    """Écrit dans `sortie` une copie de `deck` ne gardant que les slides de rang `rangs` (1-based, masquées incluses)."""
    from pptx import Presentation
    prs = Presentation(deck)
    n = len(prs.slides)
    hors = [r for r in rangs if not 1 <= r <= n]
    if hors:
        raise ValueError(f"rang(s) hors deck ({n} slides) : {hors}")
    ids = prs.slides._sldIdLst
    for i, sld_id in reversed(list(enumerate(list(ids), 1))):
        if i not in rangs:
            prs.part.drop_rel(sld_id.rId)
            ids.remove(sld_id)
    for sl in prs.slides:
        if sl._element.get("show") == "0":
            del sl._element.attrib["show"]
    prs.save(sortie)


def lancer(cmd, timeout):
    """Lance `cmd` ; au dépassement de `timeout`, tue l'ARBRE de NOTRE enfant (taskkill /F /T sur son PID,
    jamais un autre process : soffice.exe n'est que le lanceur de soffice.bin) puis lève TimeoutError."""
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
        else:
            proc.kill()
        proc.wait()
        raise TimeoutError(f"rendu : {timeout} s dépassées, processus {proc.pid} et enfants arrêtés") from None
    if rc:
        raise subprocess.CalledProcessError(rc, cmd)


POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
# PowerPoint COM export of a mini deck; quits PowerPoint only if it holds no other presentation
# (an instance the user already has open is never closed under their hands).
SCRIPT_COM = (
    "$ErrorActionPreference='Stop';$p=New-Object -ComObject PowerPoint.Application;"
    "try{$d=$p.Presentations.Open($args[0],$true,$false,$false);"
    "try{$i=0;foreach($s in $d.Slides){$i++;$s.Export((Join-Path $args[1] ('slide-{0:D3}.png' -f $i)),'PNG',[int]$args[2],[int]$args[3])}}"
    "finally{$d.Close()}}"
    "finally{if($p.Presentations.Count -eq 0){$p.Quit()};"
    "[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($p)}"
)


def moteur_com_disponible():
    return os.name == "nt" and POWERPOINT_OK and POWERSHELL is not None


def _powerpoint_installe():
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application"))
        return True
    except (ImportError, OSError):
        return False


POWERPOINT_OK = _powerpoint_installe()


def rendre_com(mini, rangs, tmp, dossier, dpi):
    """PNG des slides de `mini` (une par rang demandé, dans l'ordre) via PowerPoint COM ; lève si un PNG manque."""
    from pptx import Presentation
    prs = Presentation(mini)
    largeur = round(prs.slide_width / 914400 * dpi)
    hauteur = round(prs.slide_height / 914400 * dpi)
    sortie_tmp = os.path.join(tmp, "com")
    os.makedirs(sortie_tmp)
    ps1 = os.path.join(tmp, "export_com.ps1")
    with open(ps1, "w", encoding="utf-8-sig", newline="\n") as f:  # BOM: PowerShell 5.1 lit sinon en ANSI
        f.write(SCRIPT_COM)
    lancer([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps1,
            mini, sortie_tmp, str(largeur), str(hauteur)], 180)
    sorties = []
    for i, rang in enumerate(rangs, 1):
        source = os.path.join(sortie_tmp, f"slide-{i:03d}.png")
        if not os.path.isfile(source):
            raise RuntimeError(f"rendu COM : PNG absent pour la slide de rang {rang}")
        chemin = os.path.join(dossier, f"s{rang:03d}.png")
        shutil.copyfile(source, chemin)
        sorties.append(chemin)
    return sorties


MOTEURS = ("auto", "libreoffice", "com")


def choisir_moteur(moteur=None):
    """`moteur` explicite (--moteur) > variable RENDU_MOTEUR > auto. Valeur inconnue : ValueError (jamais ignorée en silence)."""
    choix = (moteur or os.environ.get("RENDU_MOTEUR", "") or "auto").strip().lower()
    if choix not in MOTEURS:
        raise ValueError(f"moteur inconnu {choix!r} (attendu : {', '.join(MOTEURS)})")
    return choix


def rendre(deck, rangs, dossier, dpi=80, moteur=None):
    """Moteur : auto = PowerPoint COM si présent, sinon LibreOffice ; un échec COM retombe sur LibreOffice, jamais
    l'inverse. libreoffice = jamais COM. com = COM seul (indisponible ou en échec : l'erreur remonte)."""
    choix = choisir_moteur(moteur)
    rangs = sorted(set(rangs))
    os.makedirs(dossier, exist_ok=True)
    for rang in rangs:  # purge des seuls PNG demandés : aucun reliquat d'un rendu précédent ne passe pour frais
        try:
            os.remove(os.path.join(dossier, f"s{rang:03d}.png"))
        except FileNotFoundError:
            pass
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        mini = os.path.join(tmp, "mini.pptx")
        mini_deck(deck, rangs, mini)
        if choix == "com":
            if not moteur_com_disponible():
                raise RuntimeError("moteur=com demandé mais PowerPoint COM est indisponible sur cette machine")
            return rendre_com(mini, rangs, tmp, dossier, dpi)
        if choix == "auto" and moteur_com_disponible():
            try:
                return rendre_com(mini, rangs, tmp, dossier, dpi)
            except (OSError, RuntimeError, TimeoutError, subprocess.CalledProcessError) as exc:
                print(f"rendu_slide : PowerPoint COM en échec ({exc}), repli LibreOffice", file=sys.stderr)
        return _rendre_libreoffice(mini, rangs, tmp, dossier, dpi)


def _rendre_libreoffice(mini, rangs, tmp, dossier, dpi):
    import fitz
    profil = "-env:UserInstallation=file:///" + os.path.join(tmp, "lo").replace("\\", "/")
    lancer([SOFFICE, profil, "--headless", "--convert-to", "pdf", "--outdir", tmp, mini], 180)
    pdf = fitz.open(os.path.join(tmp, "mini.pdf"))
    try:
        if len(pdf) != len(rangs):
            raise RuntimeError(f"rendu : {len(pdf)} page(s) pour {len(rangs)} slide(s) demandée(s)")
        sorties = []
        for page, rang in zip(pdf, rangs, strict=True):
            chemin = os.path.join(dossier, f"s{rang:03d}.png")
            page.get_pixmap(dpi=dpi).save(chemin)
            sorties.append(chemin)
    finally:
        pdf.close()
    return sorties


if __name__ == "__main__":
    opt = dict(a.lstrip("-").split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
    pos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(pos) < 2:
        sys.exit(__doc__)
    try:
        for c in rendre(pos[0], [int(x) for x in pos[1:]], opt.get("dossier") or dossier_frais(), int(opt.get("dpi", 80)), opt.get("moteur")):
            print(c)
    except ValueError as exc:
        print(f"rendu_slide : {exc}", file=sys.stderr)
        sys.exit(2)
    except RuntimeError as exc:
        print(f"rendu_slide : {exc}", file=sys.stderr)
        sys.exit(3)
