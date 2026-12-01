"""Construit les deux kits d'installation (ZIP) et le guide PDF.

  python kit/construire_kit.py [dossier_sortie]

Produit :
  CNX_Kit_PC1_Claude.zip       PC avec Claude (sans SolidWorks) : tout le système + FreeCAD
  CNX_Kit_PC2_SolidWorks.zip   PC avec la licence SolidWorks (sans Claude) : réception des pièces
  Guide_installation_CNX.pdf   (aussi inclus dans chaque kit)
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
    L.append(P("Reprise automatique des plans clients pour l'usinage, avec ton abonnement Claude et des logiciels "
               "gratuits. Deux ordinateurs, aucune clé API, aucune licence à acheter.", "soustitre"))

    L.append(P("1. Qui fait quoi", "h1"))
    L.append(tableau([
        ["", "PC 1 - « PC Claude »", "PC 2 - « PC SolidWorks »"],
        ["Rôle", "Fait tout le travail : Claude lit le plan client, CNX génère le dossier de fabrication.",
         "Reçoit seulement les dossiers. Rien n'y est connecté à Claude."],
        ["Logiciels installés", "Python, Claude Code (+ Claude Desktop si tu veux), FreeCAD (CAO gratuite), CNX.",
         "Rien d'obligatoire. FreeCAD en option. SolidWorks reste tel quel."],
        ["Kit", "CNX_Kit_PC1_Claude.zip", "CNX_Kit_PC2_SolidWorks.zip"],
        ["SolidWorks", "Pas nécessaire : FreeCAD le remplace (gratuit, sans licence).",
         "Facultatif : la macro fournie importe la pièce si tu veux l'utiliser."],
    ], [30 * mm, 72 * mm, 72 * mm]))
    L.append(Spacer(1, 6))
    L.append(P("Pour chaque plan client, le dossier généré contient :", "p"))
    L.append(tableau([
        ["Fichier", "À quoi il sert"],
        ["…_plan.pdf", "Plan de fabrication coté (vues, tolérances, ajustements, traitements, cartouche) à imprimer pour l'atelier."],
        ["….FCStd", "Pièce 3D + mise en plan dans FreeCAD (modifiable, cotable, exportable en PDF/DXF/STEP)."],
        ["….step / ….stl", "Modèle 3D pour la FAO, FreeCAD ou SolidWorks."],
        ["…_vues.dxf", "Vues à l'échelle 1 (esquisse, découpe, FAO 2D)."],
        ["…_rapport.md", "Ce qu'il faut vérifier avant de lancer la pièce (doutes de l'IA, hypothèses, points d'attention)."],
        ["…_import_solidworks.swb", "Facultatif : macro d'import pour le PC SolidWorks."],
    ], [40 * mm, 134 * mm]))

    L.append(P("2. Avant de commencer", "h1"))
    L.append(puces([
        "Un abonnement Claude qui inclut Claude Code (Pro ou Max). Rien d'autre à payer : les traitements comptent "
        "dans les limites d'utilisation normales de ton abonnement.",
        "Windows 10 ou 11, une connexion internet, environ 3 Go d'espace libre sur le PC 1.",
        "Le droit d'installer des logiciels (Windows demandera de confirmer pour FreeCAD).",
        "<b>Après le téléchargement</b> : clic droit sur le fichier ZIP › Propriétés › cocher « Débloquer » si la case "
        "existe › OK, puis clic droit › « Extraire tout… ». Ne pas lancer l'installateur depuis l'intérieur du ZIP.",
    ]))

    L.append(P("3. Installation du PC 1 (PC Claude) - environ 15 minutes", "h1"))
    L.append(puces([
        "Extraire <b>CNX_Kit_PC1_Claude.zip</b> (par exemple sur le Bureau).",
        "Double-cliquer sur <b>INSTALLER_PC1.bat</b>. Si Windows affiche « Windows a protégé votre ordinateur » : "
        "« Informations complémentaires » › « Exécuter quand même ».",
        "Répondre aux questions : le nom de ton atelier (pour le cartouche) et l'endroit où envoyer les dossiers "
        "générés (voir la partie 5). Appuyer sur Entrée garde la valeur proposée.",
        "Laisser l'installateur travailler : il installe Python 3.12, Claude Code, FreeCAD et Claude Desktop "
        "(si tu as répondu oui) avec winget, puis CNX et son moteur 3D (téléchargement de quelques centaines de Mo).",
        "Quand la fenêtre Claude Code s'ouvre : choisir la connexion avec ton <b>compte Claude</b> (abonnement), "
        "valider dans le navigateur, puis fermer la fenêtre. Cette connexion ne se fait qu'une fois.",
        "À la fin, l'explorateur s'ouvre sur <b>_ESSAI_CNX</b> : une pièce d'exemple générée pour vérifier que tout "
        "marche (plan PDF, STEP, fichier FreeCAD…). Ouvre le PDF et le .FCStd pour voir le résultat.",
        "Si tu utilises Claude Desktop : le quitter complètement (icône près de l'horloge › Quitter) et le relancer.",
    ], numerote=True))
    L.append(P("Raccourcis créés sur le Bureau : <b>CNX - 1 Déposer les plans clients</b>, <b>CNX - 2 Dossiers de "
               "fabrication</b>, <b>CNX - Claude Code</b>, <b>CNX - Mode automatique</b>, <b>CNX - Diagnostic</b>.", "encadre"))

    L.append(P("4. Installation du PC 2 (PC SolidWorks) - 2 minutes, facultative", "h1"))
    L.append(puces([
        "Copier <b>CNX_Kit_PC2_SolidWorks.zip</b> sur ce PC (clé USB, e-mail, transfert de fichiers…) et l'extraire.",
        "Double-cliquer sur <b>INSTALLER_PC2.bat</b>, choisir le même mode de transfert que sur le PC 1.",
        "FreeCAD est proposé en option (inutile si tu gardes SolidWorks).",
        "Raccourcis créés : <b>CNX - Pièces reçues</b> et <b>CNX - Mode d'emploi SolidWorks</b>.",
    ], numerote=True))
    L.append(P("Aucun logiciel de Claude n'est installé sur ce PC et rien ne s'y connecte.", "petit"))

    L.append(P("5. Faire passer les dossiers du PC 1 au PC 2", "h1"))
    L.append(tableau([
        ["Mode", "Comment", "Pour qui"],
        ["OneDrive (recommandé si tu l'as)", "Sur les deux PC, choisir « OneDrive » à l'installation, avec le même "
         "compte Microsoft. Les dossiers apparaissent tout seuls sur le PC 2.", "Le plus simple, automatique."],
        ["Manuel", "Dossiers dans C:\\CNX\\sorties (PC 1). Les copier vers C:\\CNX\\recus (PC 2) avec une clé USB ou "
         "le transfert de fichiers de ton logiciel d'accès à distance (RustDesk, AnyDesk…).", "Aucun service en ligne."],
        ["Autre dossier synchronisé", "Choisir « autre dossier » et indiquer le même dossier Google Drive, Dropbox "
         "ou dossier réseau sur les deux PC.", "Si tu utilises déjà un de ces services."],
    ], [38 * mm, 98 * mm, 38 * mm]))

    L.append(PageBreak())
    L.append(P("6. Utilisation au quotidien", "h1"))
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

    L.append(P("7. FreeCAD à la place de SolidWorks", "h1"))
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

    L.append(P("8. Dépannage", "h1"))
    L.append(tableau([
        ["Problème", "Solution"],
        ["« winget est absent »", "Installer « Programme d'installation d'application » (App Installer) depuis le "
         "Microsoft Store (la page s'ouvre toute seule), puis relancer l'installateur."],
        ["L'installateur s'arrête ou un logiciel a échoué", "Le relancer : il reprend là où il en était (rien n'est "
         "abîmé). Le journal est dans C:\\CNX\\installation_pc1.log."],
        ["CNX n'apparaît pas dans Claude Desktop", "Quitter complètement Claude Desktop (icône près de l'horloge) puis "
         "le rouvrir."],
        ["/reprendre-plan inconnu dans Claude Code", "Fermer et rouvrir Claude Code. Lancer « CNX - Diagnostic » : "
         "toutes les lignes doivent être [OK]."],
        ["Pas de fichier .FCStd", "FreeCAD n'était pas détecté : relancer INSTALLER_PC1.bat (il le détectera), ou "
         "utiliser la macro …_freecad.FCMacro."],
        ["Claude demande de se connecter", "Ouvrir « CNX - Claude Code » et suivre la connexion avec ton compte Claude."],
        ["Désinstaller", "DESINSTALLER_PC1.bat (tes plans et dossiers générés sont conservés)."],
    ], [52 * mm, 122 * mm]))

    L.append(P("9. Gratuit et sans licence", "h1"))
    L.append(P("FreeCAD (licence LGPL), Python, CadQuery/OpenCascade et CNX sont gratuits, sans compte ni licence, "
               "installables sur autant de PC que tu veux. Claude utilise ton abonnement existant. SolidWorks n'est "
               "plus nécessaire ; ta licence reste sur le PC 2 si tu veux continuer à t'en servir.", "p"))
    doc.build(L)


def fichiers_source() -> list[str]:
    r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RACINE, capture_output=True, text=True, check=True)
    return [f for f in r.stdout.splitlines() if f and not f.startswith(EXCLUS_SOURCE) and (RACINE / f).is_file()]


def construire(sortie: Path):
    sortie.mkdir(parents=True, exist_ok=True)
    chemin_guide = sortie / "Guide_installation_CNX.pdf"
    guide(chemin_guide)

    kit1 = sortie / "CNX_Kit_PC1_Claude.zip"
    with zipfile.ZipFile(kit1, "w", zipfile.ZIP_DEFLATED) as z:
        base = "CNX_Kit_PC1_Claude/"
        for f in ("INSTALLER_PC1.bat", "installer_pc1.ps1", "DESINSTALLER_PC1.bat", "desinstaller_pc1.ps1"):
            z.write(RACINE / "kit" / "PC1_Claude" / f, base + f)
        z.write(chemin_guide, base + chemin_guide.name)
        for f in fichiers_source():
            z.write(RACINE / f, base + "cnx-source/" + f)

    kit2 = sortie / "CNX_Kit_PC2_SolidWorks.zip"
    with zipfile.ZipFile(kit2, "w", zipfile.ZIP_DEFLATED) as z:
        base = "CNX_Kit_PC2_SolidWorks/"
        for f in ("INSTALLER_PC2.bat", "installer_pc2.ps1", "Mode_emploi_SolidWorks.txt"):
            z.write(RACINE / "kit" / "PC2_SolidWorks" / f, base + f)
        z.write(chemin_guide, base + chemin_guide.name)
    return kit1, kit2, chemin_guide


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else RACINE / "kit" / "dist"
    for p in construire(dest):
        print(f"{p}  ({p.stat().st_size // 1024} Ko)")
