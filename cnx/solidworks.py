"""Macro SolidWorks (VBA, format texte .swb) : import du STEP, propriétés personnalisées, sauvegarde SLDPRT.

Usage sur le poste SolidWorks (accès distant) : copier le dossier généré, puis
Outils > Macro > Exécuter… > choisir le fichier .swb (même dossier que le .step).
"""

from __future__ import annotations

from .normes.matieres import trouver_matiere
from .spec import SpecPiece


def _vb(s: str) -> str:
    return str(s).replace('"', '""').replace("\n", " ")


def generer_macro(spec: SpecPiece, nom_base: str, creer_mise_en_plan: bool = True) -> str:
    ca = spec.cartouche
    mat = trouver_matiere(spec.matiere.designation)
    nom_sw = mat.nom_solidworks if mat else ""
    proprietes = [
        ("Designation", ca.designation), ("Client", ca.client), ("RefClient", ca.reference_client),
        ("IndiceClient", ca.indice_client), ("Reference", ca.reference_interne or ca.reference_client),
        ("Indice", ca.indice), ("Matiere", spec.matiere.designation + (f" {spec.matiere.etat}" if spec.matiere.etat else "")),
        ("Traitement", " + ".join(t.description for t in spec.traitements) or "Aucun"),
        ("ToleranceGenerale", spec.tolerance_generale), ("EtatSurface", f"Ra {spec.etat_surface.ra_general}" if spec.etat_surface.ra_general else ""),
        ("Quantite", str(ca.quantite or "")), ("DessinePar", ca.dessine_par), ("Date", ca.date),
    ]
    lignes_prop = "\n".join(
        f'    cpm.Add3 "{_vb(k)}", 30, "{_vb(v)}", 2' for k, v in proprietes
    )
    return f'''' ============================================================================
' Macro CNX - import de la pièce {_vb(nom_base)} dans SolidWorks
' Générée automatiquement. Placer ce fichier dans le même dossier que
' {_vb(nom_base)}.step puis : Outils > Macro > Exécuter... > ce fichier.
' Effet : import STEP, propriétés personnalisées (cartouche), matière,
'         sauvegarde {_vb(nom_base)}.SLDPRT et (option) mise en plan 3 vues.
' ============================================================================
Option Explicit

Const CREER_MISE_EN_PLAN As Boolean = {"True" if creer_mise_en_plan else "False"}

Sub main()
    Dim swApp As Object
    Dim Part As Object
    Dim importData As Object
    Dim cpm As Object
    Dim dossier As String, fichierStep As String, fichierPrt As String
    Dim erreurs As Long, avert As Long

    Set swApp = Application.SldWorks
    dossier = swApp.GetCurrentMacroPathFolder
    If Right(dossier, 1) <> "\\" Then dossier = dossier & "\\"
    fichierStep = dossier & "{_vb(nom_base)}.step"
    fichierPrt = dossier & "{_vb(nom_base)}.SLDPRT"

    If Dir(fichierStep) = "" Then
        MsgBox "Fichier STEP introuvable : " & fichierStep, vbExclamation, "CNX"
        Exit Sub
    End If

    Set importData = swApp.GetImportFileData(fichierStep)
    Set Part = swApp.LoadFile4(fichierStep, "r", importData, erreurs)
    If Part Is Nothing Then
        MsgBox "Échec de l'import STEP (code " & erreurs & ")", vbCritical, "CNX"
        Exit Sub
    End If

    ' --- Propriétés personnalisées (reprises par le cartouche de mise en plan)
    Set cpm = Part.Extension.CustomPropertyManager("")
{lignes_prop}

    ' --- Matière (bibliothèque standard ; ignorée si absente)
    On Error Resume Next
    {"Part.SetMaterialPropertyName2 \"\", \"SOLIDWORKS Materials\", \"" + _vb(nom_sw) + "\"" if nom_sw else "' matière non reconnue : à affecter manuellement"}
    On Error GoTo 0

    ' --- Sauvegarde en pièce SolidWorks
    Part.SaveAs3 fichierPrt, 0, 1

    ' --- Mise en plan automatique 3 vues (projection européenne) avec le gabarit par défaut
    If CREER_MISE_EN_PLAN Then
        Dim gabarit As String
        Dim Drw As Object
        gabarit = swApp.GetUserPreferenceStringValue(10)
        If gabarit <> "" Then
            Set Drw = swApp.NewDocument(gabarit, 0, 0, 0)
            If Not Drw Is Nothing Then
                Drw.Create1stAngleViews2 fichierPrt
                Drw.SaveAs3 dossier & "{_vb(nom_base)}.SLDDRW", 0, 1
            End If
        End If
    End If

    MsgBox "Pièce importée : " & fichierPrt & vbCrLf & _
           "Vérifier la matière, les propriétés et compléter la cotation de la mise en plan si besoin.", _
           vbInformation, "CNX"
End Sub
'''
