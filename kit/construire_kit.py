"""Construit les deux kits d'installation (ZIP) et le guide PDF.

  python kit/construire_kit.py [dossier_sortie]

Produit :
  CNX_Kit_Installation.zip     tout le système sur un seul PC (celui avec Claude) + FreeCAD
  Guide_installation_CNX.pdf   (aussi inclus dans le kit)
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate,  # noqa: E402
                                Spacer, Table, TableStyle)

from cnx.dessin.toile import POLICE, POLICE_GRAS  # noqa: E402  (enregistre la police Vera)
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402

registerFontFamily(POLICE, normal=POLICE, bold=POLICE_GRAS, italic=POLICE, boldItalic=POLICE_GRAS)

EXCLUS_SOURCE = ("kit/", "api/", "public/", "vercel.json", ".vercelignore", "Dockerfile", ".python-version")

VERT = colors.HexColor("#0f6b5c")
GRIS = colors.HexColor("#5d6763")
FOND = colors.HexColor("#eef4f2")

S = {
    "titre": ParagraphStyle("titre", fontName=POLICE_GRAS, fontSize=22, leading=27, textColor=VERT, spaceAfter=4),
    "soustitre": ParagraphStyle("st", fontName=POLICE, fontSize=11.5, leading=15, textColor=GRIS, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName=POLICE_GRAS, fontSize=15, leading=19, textColor=VERT, spaceBefore=14, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName=POLICE_GRAS, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3),
    "p": ParagraphStyle("p", fontName=POLICE, fontSize=9.6, leading=13.2, spaceAfter=5),
    "petit": ParagraphStyle("petit", fontName=POLICE, fontSize=8.4, leading=11, textColor=GRIS),
    "cell": ParagraphStyle("cell", fontName=POLICE, fontSize=8.8, leading=11.5),
    "cellg": ParagraphStyle("cellg", fontName=POLICE_GRAS, fontSize=8.8, leading=11.5),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=9, leading=12, backColor=FOND, borderPadding=4,
                           spaceBefore=3, spaceAfter=7, leftIndent=4),
    "encadre": ParagraphStyle("enc", fontName=POLICE, fontSize=9.4, leading=13, backColor=FOND, borderPadding=7,
                              spaceBefore=4, spaceAfter=10),
}


def P(t, s="p"):
    return Paragraph(t, S[s])


def puces(items, numerote=False):
    return ListFlowable([ListItem(P(i), leftIndent=12) for i in items], bulletType="1" if numerote else "bullet",
                        start="1" if numerote else None, leftIndent=14, bulletFontName=POLICE, bulletFontSize=9)


def tableau(lignes, largeurs, entete=True):
    data = [[P(c, "cellg" if (entete and i == 0) else "cell") for c in l] for i, l in enumerate(lignes)]
    t = Table(data, colWidths=largeurs, repeatRows=1 if entete else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d1cd")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    if entete:
        style.append(("BACKGROUND", (0, 0), (-1, 0), FOND))
    t.setStyle(TableStyle(style))
    return t


def guide(chemin: Path):
    doc = SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title="Guide d'installation CNX", author="CNX")
    L = []
    L.append(P("CNX - guide d'installation", "titre"))
    L.append(P("Reprise automatique des plans clients pour l'usinage, sur un seul ordinateur : ton abonnement Claude "
               "et des logiciels gratuits. Aucune clé API, aucune licence à acheter, SolidWorks n'est pas nécessaire.",
               "soustitre"))

    L.append(P("1. Ce que fait CNX", "h1"))
    L.append(P("Tu déposes le PDF du plan client, Claude le lit (cotes, tolérances, matière, traitements, cartouche…) "
               "et CNX génère le dossier de fabrication. Tout se passe sur le PC où Claude est installé ; "
               "<b>FreeCAD</b> (gratuit) remplace SolidWorks.", "p"))
    L.append(tableau([
        ["Fichier", "À quoi il sert"],
        ["…_plan.pdf", "Plan de fabrication coté (vues, tolérances, ajustements, traitements, cartouche) à imprimer pour l'atelier."],
        ["….FCStd", "Pièce 3D + mise en plan dans FreeCAD (modifiable, cotable, exportable en PDF/DXF/STEP)."],
        ["….step / ….stl", "Modèle 3D pour la FAO ou tout logiciel de CAO."],
        ["…_vues.dxf", "Vues à l'échelle 1 (esquisse, découpe, FAO 2D)."],
        ["…_rapport.md", "Ce qu'il faut vérifier avant de lancer la pièce (doutes de l'IA, hypothèses, points d'attention)."],
        ["…_freecad.FCMacro", "Recrée le fichier FreeCAD si besoin (voir partie 5)."],
    ], [40 * mm, 134 * mm]))

    L.append(P("2. Avant de commencer", "h1"))
    L.append(puces([
        "Un abonnement Claude qui inclut Claude Code (Pro ou Max). Rien d'autre à payer : les traitements comptent "
        "dans les limites d'utilisation normales de ton abonnement.",
        "Windows 10 ou 11, une connexion internet, environ 3 Go d'espace libre.",
        "Le droit d'installer des logiciels (Windows demandera de confirmer pour FreeCAD).",
        "<b>Après le téléchargement</b> : clic droit sur le fichier ZIP › Propriétés › cocher « Débloquer » si la case "
        "existe › OK, puis clic droit › « Extraire tout… ». Ne pas lancer l'installateur depuis l'intérieur du ZIP.",
    ]))

    L.append(P("3. Installation - environ 15 minutes, une seule fois", "h1"))
    L.append(puces([
        "Extraire <b>CNX_Kit_Installation.zip</b> (par exemple sur le Bureau).",
        "Double-cliquer sur <b>INSTALLER_CNX.bat</b>. Si Windows affiche « Windows a protégé votre ordinateur » : "
        "« Informations complémentaires » › « Exécuter quand même ».",
        "Donner le nom de ton atelier (affiché dans le cartouche des plans) ; Entrée pour passer.",
        "Laisser l'installateur travailler : il installe Python 3.12, Claude Code, FreeCAD et Claude Desktop "
        "(si tu as répondu oui) avec winget, puis CNX et son moteur 3D (téléchargement de quelques centaines de Mo).",
        "Quand la fenêtre Claude Code s'ouvre : choisir la connexion avec ton <b>compte Claude</b> (abonnement), "
        "valider dans le navigateur, puis fermer la fenêtre. Cette connexion ne se fait qu'une fois.",
        "À la fin, l'explorateur s'ouvre sur <b>_ESSAI_CNX</b> : une pièce d'exemple générée pour vérifier que tout "
        "marche (plan PDF, STEP, fichier FreeCAD…). Ouvre le PDF et le .FCStd pour voir le résultat.",
        "Si tu utilises Claude Desktop : le quitter complètement (icône près de l'horloge › Quitter) et le relancer.",
    ], numerote=True))
    L.append(P("Raccourcis créés sur le Bureau : <b>CNX - 1 Déposer les plans clients</b>, <b>CNX - 2 Dossiers de "
               "fabrication</b>, <b>CNX - Claude Code</b>, <b>CNX - Mode automatique</b>, <b>CNX - Diagnostic</b>. "
               "Les dossiers sont dans C:\\CNX (entrees, sorties).", "encadre"))

    L.append(P("4. Utilisation au quotidien", "h1"))
    L.append(P("A. Avec Claude Code (recommandé)", "h2"))
    L.append(puces([
        "Déposer le PDF du client dans <b>CNX - 1 Déposer les plans clients</b>.",
        "Ouvrir <b>CNX - Claude Code</b> et taper la commande ci-dessous (tu peux ajouter des consignes après le nom).",
    ], numerote=True))
    L.append(P("/reprendre-plan entrees\\nom_du_plan.pdf", "code"))
    L.append(P("Claude lit le plan (textes exacts, zoom sur le cartouche et les cotes), génère le dossier, le compare au "
               "plan client, corrige si besoin, puis te donne la liste des points à vérifier. Compter 1 à 3 minutes.", "p"))
    L.append(P("B. Avec Claude Desktop", "h2"))
    L.append(P("Nouvelle conversation : « Reprends le plan C:\\CNX\\entrees\\nom_du_plan.pdf ». Même résultat.", "p"))
    L.append(P("C. Tout seul (mode automatique)", "h2"))
    L.append(P("Lancer <b>CNX - Mode automatique</b> et laisser la fenêtre ouverte. Chaque PDF déposé dans le dossier "
               "d'entrée est traité automatiquement ; il est ensuite rangé dans <b>entrees\\traites</b> (ou "
               "<b>entrees\\erreurs</b> en cas de problème). Le compte rendu de Claude est dans chaque dossier "
               "(compte_rendu_claude.md).", "p"))
    L.append(P("D. Toujours avant de lancer une pièce", "h2"))
    L.append(P("Lire les <b>points à vérifier</b> (fin du compte rendu et fichier _rapport.md) et contrôler les cotes "
               "importantes sur le plan généré. L'IA signale ses doutes, mais un contrôle humain reste nécessaire, "
               "comme pour un plan repris par un dessinateur.", "encadre"))

    L.append(P("5. FreeCAD à la place de SolidWorks", "h1"))
    L.append(puces([
        "Double-cliquer sur le fichier <b>.FCStd</b> du dossier : FreeCAD s'ouvre avec la pièce 3D.",
        "Dans l'arborescence : <b>Mise_en_plan</b> = la mise en plan (vues en projection européenne, vue isométrique, "
        "cartouche rempli) ; <b>Infos</b> = client, références, matière, traitements, points à vérifier.",
        "Ajouter des cotes ou modifier la mise en plan : atelier <b>TechDraw</b>. Exporter : clic droit sur la page › "
        "Exporter en PDF (ou DXF).",
        "Mesurer la pièce, la modifier ou la réexporter en STEP : ateliers Part / Part Design.",
        "Le plan PDF de CNX reste le document de référence coté pour l'atelier.",
        "Si le .FCStd manque (FreeCAD installé après coup) : FreeCAD › Macro › Macros… › choisir le fichier "
        "…_freecad.FCMacro du dossier › Exécuter.",
    ]))

    L.append(P("6. Dépannage", "h1"))
    L.append(tableau([
        ["Problème", "Solution"],
        ["« winget est absent »", "Installer « Programme d'installation d'application » (App Installer) depuis le "
         "Microsoft Store (la page s'ouvre toute seule), puis relancer l'installateur."],
        ["L'installateur s'arrête ou un logiciel a échoué", "Le relancer : il reprend là où il en était (rien n'est "
         "abîmé). Le journal est dans C:\\CNX\\installation_cnx.log."],
        ["CNX n'apparaît pas dans Claude Desktop", "Quitter complètement Claude Desktop (icône près de l'horloge) puis "
         "le rouvrir."],
        ["/reprendre-plan inconnu dans Claude Code", "Fermer et rouvrir Claude Code. Lancer « CNX - Diagnostic » : "
         "toutes les lignes doivent être [OK]."],
        ["Pas de fichier .FCStd", "FreeCAD n'était pas détecté : relancer INSTALLER_CNX.bat (il le détectera), ou "
         "utiliser la macro …_freecad.FCMacro."],
        ["Claude demande de se connecter", "Ouvrir « CNX - Claude Code » et suivre la connexion avec ton compte Claude."],
        ["Désinstaller", "DESINSTALLER_CNX.bat (tes plans et dossiers générés sont conservés)."],
    ], [52 * mm, 122 * mm]))

    L.append(P("7. Gratuit et sans licence", "h1"))
    L.append(P("FreeCAD (licence LGPL), Python, CadQuery/OpenCascade et CNX sont gratuits, sans compte ni licence, "
               "installables sur autant de PC que tu veux. Claude utilise ton abonnement existant. SolidWorks n'est "
               "pas nécessaire : le PC qui porte la licence SolidWorks peut rester éteint.", "p"))
    doc.build(L)


def fichiers_source() -> list[str]:
    r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RACINE, capture_output=True, text=True, check=True)
    return [f for f in r.stdout.splitlines() if f and not f.startswith(EXCLUS_SOURCE) and (RACINE / f).is_file()]


def construire(sortie: Path):
    sortie.mkdir(parents=True, exist_ok=True)
    chemin_guide = sortie / "Guide_installation_CNX.pdf"
    guide(chemin_guide)

    kit = sortie / "CNX_Kit_Installation.zip"
    with zipfile.ZipFile(kit, "w", zipfile.ZIP_DEFLATED) as z:
        base = "CNX_Kit_Installation/"
        for f in ("INSTALLER_CNX.bat", "installer_cnx.ps1", "DESINSTALLER_CNX.bat", "desinstaller_cnx.ps1"):
            z.write(RACINE / "kit" / "windows" / f, base + f)
        z.write(chemin_guide, base + chemin_guide.name)
        for f in fichiers_source():
            z.write(RACINE / f, base + "cnx-source/" + f)
    return kit, chemin_guide


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else RACINE / "kit" / "dist"
    for p in construire(dest):
        print(f"{p}  ({p.stat().st_size // 1024} Ko)")
