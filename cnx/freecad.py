"""Intégration FreeCAD (logiciel de CAO gratuit, remplace SolidWorks).

Pour chaque pièce, CNX écrit une macro FreeCAD (`…_freecad.FCMacro`) qui construit un document FreeCAD :
  - la pièce 3D (importée du STEP, géométrie exacte) ;
  - une feuille « Infos » (client, références, matière, traitements, tolérances…) ;
  - une mise en plan TechDraw (cartouche FreeCAD rempli, vues en projection européenne, vue isométrique),
    prête à être complétée / cotée dans FreeCAD.
Si FreeCAD est installé sur le poste, CNX exécute la macro en arrière-plan (FreeCADCmd) et livre
directement le fichier `….FCStd`. Sinon la macro peut être lancée plus tard dans FreeCAD
(Macro > Macros… > Exécuter), y compris sur un autre PC.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .dessin.format import fmt
from .normes.matieres import trouver_matiere
from .spec import SpecPiece

PAGES = {"A4": (297.0, 210.0), "A3": (420.0, 297.0)}


def trouver_freecadcmd() -> str | None:
    """Chemin de FreeCADCmd (variable CNX_FREECAD prioritaire)."""
    env = os.environ.get("CNX_FREECAD")
    if env and Path(env).exists():
        return env
    for nom in ("FreeCADCmd", "freecadcmd", "FreeCADCmd.exe", "freecadcmd.exe"):
        p = shutil.which(nom)
        if p:
            return p
    if os.name == "nt":
        racines = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
                   os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
        trouves = []
        for r in racines:
            if r:
                trouves += glob.glob(os.path.join(r, "FreeCAD*", "bin", "FreeCADCmd.exe"))
                trouves += glob.glob(os.path.join(r, "FreeCAD*", "bin", "freecadcmd.exe"))
        if trouves:
            return sorted(trouves)[-1]  # version la plus récente (tri alphabétique des dossiers)
    elif sys.platform == "darwin":
        p = "/Applications/FreeCAD.app/Contents/Resources/bin/FreeCADCmd"
        if os.path.exists(p):
            return p
    return None


def _donnees(spec: SpecPiece, dossier: str, step: str, base: str, format_plan: str, echelle: float, echelle_lib: str,
             masse_kg: float | None, bbox: tuple[float, float, float, float, float, float] | None) -> dict:
    ca = spec.cartouche
    mat = spec.matiere.designation + (f" {spec.matiere.etat}" if spec.matiere.etat else "")
    trait = " + ".join(t.description for t in spec.traitements) or "Aucun"
    ra = f"Ra {fmt(spec.etat_surface.ra_general)}" if spec.etat_surface.ra_general else ""
    masse = f"{fmt(masse_kg, 3)} kg" if masse_kg else ""
    sous_titre = " - ".join(x for x in [ca.client, (f"plan {ca.reference_client}" if ca.reference_client else ""),
                                         (f"ind. {ca.indice_client}" if ca.indice_client else "")] if x)
    infos = [("Désignation", ca.designation), ("Client", ca.client), ("Réf. plan client", ca.reference_client),
             ("Indice client", ca.indice_client), ("Réf. interne", ca.reference_interne), ("Indice", ca.indice),
             ("Quantité", ca.quantite or ""), ("Matière", mat), ("Traitement(s)", trait),
             ("Tolérance générale", spec.tolerance_generale), ("État de surface", ra), ("Arêtes", spec.aretes),
             ("Masse estimée", masse), ("Plan de fabrication CNX", base + "_plan.pdf")]
    for i, a in enumerate(spec.angles, 1):
        infos.append((f"Angle {i}", f"{a.libelle} : {fmt(a.valeur)}°" + (f" {a.tolerance}" if a.tolerance else "")
                      + (f" ({a.mesure})" if a.mesure else "")))
    for i, n in enumerate(spec.notes, 1):
        infos.append((f"Note {i}", n))
    for i, p in enumerate(spec.points_a_verifier, 1):
        infos.append((f"À vérifier {i}", p))
    cartouche = {
        # gabarit français A3_Landscape_FR_m52 / A4
        "Titre": ca.designation, "Sous_titre": sous_titre, "NomAuteur": ca.dessine_par, "NomSuperviseur": ca.verifie_par,
        "DateDeCreation": ca.date, "DateVerification": "", "Echelle": echelle_lib, "Feuille": "1/1", "Poids": masse,
        "Societe": ca.societe, "Version": ca.indice,
        "COPYRIGHT": f"{mat} - {trait} - {spec.tolerance_generale}" + (f" - {ra}" if ra else ""),
        "A__": "", "B__": "", "C__": "", "D__": "", "E__": "", "F__": "", "G__": "", "H__": "", "I__": "",
        # gabarit ISO 7200 de FreeCAD
        "DRAWING_TITLE": ca.designation, "AUTHOR_NAME": ca.dessine_par, "PN": ca.reference_client,
        "DN": ca.reference_interne or ca.reference_client, "FC-DATE": ca.date, "FC-REV": ca.indice, "FC-SC": echelle_lib,
        "FC-SH": "1/1", "FreeCAD_DRAWING": ca.societe or "CNX", "SI-1": ca.client, "SI-2": mat, "SI-4": trait,
        "SI-5": spec.tolerance_generale, "SI-6": ra,
    }
    W, H = PAGES.get(format_plan, PAGES["A3"])
    # placement des vues : vue principale en haut à gauche, iso en bas à droite au-dessus du cartouche
    if bbox:
        dx, dy, dz = bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2]
    else:
        dx = dy = dz = 50.0
    if spec.type_piece == "prismatique":
        w, h, ep = dx * echelle, dy * echelle, dz * echelle
        pos_vues = (25 + w / 2 + 15, H - 25 - h / 2 - 10)
        projections = ["Top", "Left"]
        dir_iso, xdir_iso = (1.0, -1.0, 1.0), (1.0, 1.0, 0.0)
        _ = ep
    else:
        w, h = dx * echelle, max(dy, dz) * echelle
        pos_vues = (25 + w / 2 + 15, H - 25 - h / 2 - 20)
        projections = ["Left"]
        dir_iso, xdir_iso = (-1.0, 1.0, 1.0), (1.0, 0.0, 1.0)
    pos_iso = (W - 95, 100 if format_plan == "A3" else 85)
    gabarits = [f"{format_plan}_Landscape_FR_m52.svg", f"{format_plan}_Landscape_ISO7200TD.svg",
                f"{format_plan}_LandscapeTD.svg", f"{format_plan}_Landscape_blank.svg"]
    nom_doc = "".join(c if c.isalnum() else "_" for c in base)[:40] or "Piece"
    if nom_doc[0].isdigit():
        nom_doc = "P_" + nom_doc
    return {
        "dossier": dossier, "step": step, "fcstd": base + ".FCStd", "nom_doc": nom_doc,
        "designation": ca.designation or base, "infos": [(k, str(v)) for k, v in infos], "cartouche": cartouche,
        "gabarits": gabarits, "format": format_plan, "echelle": echelle, "projections": projections,
        "pos_vues": pos_vues, "dir_iso": dir_iso, "xdir_iso": xdir_iso, "pos_iso": pos_iso,
        "echelle_iso": max(min(echelle, 80.0 / max(dx, dy, dz, 1.0)), 0.05),
        "matiere_densite": (trouver_matiere(spec.matiere.designation).densite if trouver_matiere(spec.matiere.designation) else None),
    }


MACRO = r'''# -*- coding: utf-8 -*-
# =============================================================================
# Macro CNX pour FreeCAD — pièce « %(titre)s »
# Construit le document FreeCAD : pièce 3D (STEP), feuille « Infos », mise en plan TechDraw.
# Utilisation : FreeCAD > Macro > Macros… > choisir ce fichier > Exécuter
#               (le fichier .step doit être dans le même dossier que cette macro).
# Générée automatiquement par CNX. Aucune licence nécessaire (FreeCAD est gratuit).
# =============================================================================
import json
import os

import FreeCAD as App
import Part

DONNEES = json.loads(r"""%(json)s""")


def _dossier():
    candidats = []
    try:
        candidats.append(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    candidats.append(DONNEES["dossier"])
    for d in candidats:
        if d and os.path.exists(os.path.join(d, DONNEES["step"])):
            return d
    raise RuntimeError("Fichier STEP introuvable : " + DONNEES["step"] + " (le placer à côté de la macro)")


def _gabarit():
    rep = os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates")
    for nom in DONNEES["gabarits"]:
        p = os.path.join(rep, nom)
        if os.path.exists(p):
            return p
    import glob
    autres = sorted(glob.glob(os.path.join(rep, DONNEES["format"] + "_Landscape*.svg")))
    return autres[0] if autres else None


def construire(chemin_fcstd=None):
    dossier = _dossier()
    doc = App.newDocument(DONNEES["nom_doc"])
    forme = Part.read(os.path.join(dossier, DONNEES["step"]))
    piece = doc.addObject("Part::Feature", "Piece")
    piece.Label = DONNEES["designation"]
    piece.Shape = forme

    infos = doc.addObject("Spreadsheet::Sheet", "Infos")
    infos.set("A1", "CNX - informations de fabrication")
    for i, (cle, val) in enumerate(DONNEES["infos"], start=2):
        infos.set("A%%d" %% i, cle)
        infos.set("B%%d" %% i, "'" + val if val else "")
    try:
        infos.setColumnWidth("A", 160)
        infos.setColumnWidth("B", 520)
    except Exception:
        pass

    page = doc.addObject("TechDraw::DrawPage", "Mise_en_plan")
    gabarit = doc.addObject("TechDraw::DrawSVGTemplate", "Cartouche")
    chemin = _gabarit()
    if chemin:
        gabarit.Template = chemin
    page.Template = gabarit
    textes = dict(gabarit.EditableTexts)
    for cle, val in DONNEES["cartouche"].items():
        if cle in textes:
            textes[cle] = val or ""
    gabarit.EditableTexts = textes

    vues = doc.addObject("TechDraw::DrawProjGroup", "Vues")
    page.addView(vues)
    vues.Source = [piece]
    try:  # libellé exact selon la version de FreeCAD ("First Angle", "First angle"...)
        choix = [e for e in vues.getEnumerationsOfProperty("ProjectionType") if "first" in e.lower()]
        vues.ProjectionType = choix[0] if choix else "First Angle"
    except Exception:
        pass
    vues.ScaleType = "Custom"
    vues.Scale = DONNEES["echelle"]
    vues.addProjection("Front")
    vues.Anchor.Direction = App.Vector(0, 0, 1)
    try:
        vues.Anchor.XDirection = App.Vector(1, 0, 0)
    except Exception:
        pass
    for p in DONNEES["projections"]:
        vues.addProjection(p)
    vues.X, vues.Y = DONNEES["pos_vues"]

    iso = doc.addObject("TechDraw::DrawViewPart", "Vue_isometrique")
    page.addView(iso)
    iso.Source = [piece]
    iso.Direction = App.Vector(*DONNEES["dir_iso"])
    try:
        iso.XDirection = App.Vector(*DONNEES["xdir_iso"])
    except Exception:
        pass
    iso.ScaleType = "Custom"
    iso.Scale = DONNEES["echelle_iso"]
    iso.X, iso.Y = DONNEES["pos_iso"]
    try:
        iso.HardHidden = False
        iso.SmoothVisible = False
    except Exception:
        pass

    doc.recompute()
    chemin_fcstd = chemin_fcstd or os.path.join(dossier, DONNEES["fcstd"])
    if os.path.exists(chemin_fcstd):
        os.remove(chemin_fcstd)  # évite le fichier de sauvegarde .FCBak lors d'une régénération
    doc.saveAs(chemin_fcstd)
    return doc, chemin_fcstd


_doc, _fichier = construire(os.environ.get("CNX_FCSTD_SORTIE") or None)
try:
    print("CNX_FCSTD_OK " + _fichier.encode("ascii", "replace").decode("ascii"))
except Exception:
    print("CNX_FCSTD_OK")
if App.GuiUp:
    import FreeCADGui as Gui
    Gui.SendMsgToActiveView("ViewFit")
    try:
        Gui.ActiveDocument.ActiveView.viewIsometric()
    except Exception:
        pass
'''


def generer_macro(spec: SpecPiece, dossier: str, base: str, format_plan: str, echelle: float, echelle_lib: str,
                  masse_kg: float | None = None, bbox=None) -> str:
    d = _donnees(spec, dossier, base + ".step", base, format_plan, echelle, echelle_lib, masse_kg, bbox)
    j = json.dumps(d, ensure_ascii=False, indent=1).replace('"""', '\\"\\"\\"')
    titre = (spec.cartouche.designation or base).replace("\n", " ")
    return MACRO % {"json": j, "titre": titre}


def creer_fcstd(chemin_macro: str, chemin_fcstd: str, delai_s: int = 240) -> tuple[bool, str]:
    """Exécute la macro avec FreeCADCmd (sans interface) pour produire le .FCStd."""
    exe = trouver_freecadcmd()
    if not exe:
        return False, "FreeCAD non trouvé"
    env = dict(os.environ, CNX_FCSTD_SORTIE=chemin_fcstd)
    try:
        r = subprocess.run([exe, chemin_macro], capture_output=True, text=True, timeout=delai_s, env=env,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"FreeCAD : {e}"
    ok = "CNX_FCSTD_OK" in (r.stdout or "") and os.path.exists(chemin_fcstd)
    if ok:
        return True, ""
    lignes = [l for l in ((r.stderr or "") + "\n" + (r.stdout or "")).splitlines()
              if l.strip() and not l.lstrip().startswith("#") and "FreeCAD" not in l and "(c)" not in l]
    detail = " ".join(lignes)[-600:]
    return False, f"FreeCAD n'a pas produit le fichier (code {r.returncode}) : {detail.strip()}"
