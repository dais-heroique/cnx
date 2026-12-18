"""Chaîne complète : spécification -> dossier de fabrication (PDF, DXF, STEP, STL, macro, rapport)."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

from pydantic import ValidationError

from . import cad3d
from .dessin import construire_dessin, rendre_pdf
from .dessin.format import fmt
from .dxf import exporter_dxf
from .normes.matieres import trouver_matiere
from .normes.traitements import trouver_traitement
from .solidworks import generer_macro
from .spec import SpecPiece


def valider_spec(donnees: dict | str) -> tuple[SpecPiece | None, list[str]]:
    """Valide une spécification (dict ou JSON). Retourne (spec, erreurs lisibles)."""
    if isinstance(donnees, str):
        try:
            donnees = json.loads(donnees)
        except json.JSONDecodeError as e:
            return None, [f"JSON invalide : {e}"]
    try:
        return SpecPiece.model_validate(donnees), []
    except ValidationError as e:
        erreurs = []
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            erreurs.append(f"{loc} : {err['msg']}")
        return None, erreurs


def controles_metier(spec: SpecPiece) -> list[str]:
    """Contrôles de cohérence « bureau des méthodes » (n'empêchent pas la génération)."""
    msgs = []
    mat = trouver_matiere(spec.matiere.designation)
    if not mat:
        msgs.append(f"Matière « {spec.matiere.designation} » non reconnue dans la base : vérifier la désignation.")
    for tr in spec.traitements:
        tt = trouver_traitement(tr.type) or trouver_traitement(tr.description)
        if tt and mat and tt.familles and mat.famille not in tt.familles:
            msgs.append(f"Traitement « {tr.description} » inhabituel sur {mat.famille} ({mat.designation}).")
    if spec.type_piece == "prismatique":
        pr = spec.prismatique
        for p in pr.percages:
            if p.lamage and p.lamage.diametre <= p.diametre:
                msgs.append(f"Perçage {p.repere or ''} : Ø lamage ≤ Ø trou.")
            if p.profondeur is not None and p.profondeur <= 0:
                msgs.append("Perçage avec profondeur nulle.")
        for pc in pr.poches:
            if pc.profondeur is not None and pc.profondeur > pr.epaisseur:
                msgs.append(f"Poche {pc.repere or ''} plus profonde que l'épaisseur.")
    else:
        rv = spec.revolution
        L = sum(t.longueur for t in rv.troncons)
        dmax = max(t.diametre for t in rv.troncons)
        for a in rv.alesages:
            if a.diametre >= dmax:
                msgs.append(f"Alésage Ø{a.diametre} ≥ Ø extérieur maxi {dmax}.")
            if a.profondeur and a.profondeur > L:
                msgs.append(f"Alésage plus profond que la pièce ({a.profondeur} > {L}).")
        for g in rv.gorges:
            if g.position + g.largeur > L:
                msgs.append("Gorge au-delà de la longueur totale.")
    return msgs


def points_attention(spec: SpecPiece) -> list[str]:
    out = []
    for tr in spec.traitements:
        tt = trouver_traitement(tr.type) or trouver_traitement(tr.description)
        if tt:
            out += [f"[{tt.libelle}] {a}" for a in tt.attention]
    mat = trouver_matiere(spec.matiere.designation)
    if mat and mat.remarques:
        out.append(f"[{mat.designation}] {mat.remarques}")
    return out


def rapport_markdown(spec: SpecPiece, dessin, infos: dict, fichiers: list[str]) -> str:
    ca = spec.cartouche
    mat = trouver_matiere(spec.matiere.designation)
    L = [f"# Dossier de fabrication — {ca.designation or 'pièce'}", ""]
    L.append(f"- Client : {ca.client or '-'} — plan {ca.reference_client or '-'} ind. {ca.indice_client or '-'}")
    L.append(f"- Référence interne : {ca.reference_interne or '-'} ind. {ca.indice}")
    L.append(f"- Matière : {spec.matiere.designation}" + (f" ({mat.designation}, {mat.famille}, densité {mat.densite})" if mat else " (non reconnue)"))
    L.append(f"- Traitements : {', '.join(t.description for t in spec.traitements) or 'aucun'}")
    L.append(f"- Tolérance générale : {spec.tolerance_generale}")
    L.append(f"- Plan : format {infos.get('format')} à l'échelle {infos.get('echelle')}")
    if dessin.masse_kg:
        L.append(f"- Masse estimée : {fmt(dessin.masse_kg, 3)} kg")
    L.append("")
    if spec.points_a_verifier or dessin.avertissements or infos.get("controles"):
        L.append("## À vérifier par un humain avant lancement")
        for p in spec.points_a_verifier:
            L.append(f"- [ ] {p}")
        for p in dessin.avertissements + infos.get("controles", []):
            L.append(f"- [ ] {p}")
        L.append("")
    pa = points_attention(spec)
    if pa:
        L.append("## Points d'attention (traitements / matière)")
        L += [f"- {p}" for p in pa]
        L.append("")
    if spec.angles:
        L.append("## Angles")
        for a in spec.angles:
            L.append(f"- {a.libelle} : **{fmt(a.valeur)}°**" + (f" {a.tolerance}" if a.tolerance else "") + (f" ({a.mesure})" if a.mesure else ""))
        L.append("")
    if dessin.ajustements:
        L.append("## Cotes tolérancées")
        L.append("| Cote | Tolérance | Mini | Maxi |")
        L.append("|---|---|---|---|")
        for lib, tol, sup, inf, nom in dessin.ajustements:
            L.append(f"| {lib} | {tol} | {fmt(nom + inf)} | {fmt(nom + sup)} |")
        L.append("")
    if dessin.elements:
        L.append("## Éléments")
        for e in dessin.elements:
            L.append(f"- **{e.repere}** ×{e.quantite} : {e.designation}")
        L.append("")
    L.append("## Fichiers")
    L += [f"- {f}" for f in fichiers]
    return "\n".join(L) + "\n"


def generer_dossier(spec: SpecPiece, dossier: str, avec_3d: bool = True, macro_solidworks: bool = True) -> dict:
    # macro SolidWorks : uniquement si CNX_SOLIDWORKS=1 (SolidWorks n'est plus nécessaire, FreeCAD le remplace)
    """Écrit tous les livrables dans 'dossier'. Retourne un résumé (chemins, infos, avertissements)."""
    os.makedirs(dossier, exist_ok=True)
    base = spec.reference_fichier()
    dessin = construire_dessin(spec)
    fichiers = []
    iso = None
    solide = None
    if avec_3d and cad3d.disponible():
        try:
            solide = cad3d.construire_solide(spec)
            iso = cad3d.vue_iso(solide, spec.type_piece)
            cad3d.exporter(solide, os.path.join(dossier, base + ".step"), os.path.join(dossier, base + ".stl"))
            fichiers += [base + ".step", base + ".stl"]
            mat = trouver_matiere(spec.matiere.designation)
            if mat:
                dessin.masse_kg = cad3d.volume_mm3(solide) * mat.densite / 1e6
        except Exception as e:  # le plan reste prioritaire
            dessin.avertissements.append(f"Modèle 3D non généré : {e}")
    elif avec_3d:
        dessin.avertissements.append("CadQuery non installé : pas de STEP/STL ni de vue isométrique.")
    chemin_pdf = os.path.join(dossier, base + "_plan.pdf")
    infos = rendre_pdf(spec, dessin, chemin_pdf, iso=iso)
    fichiers.insert(0, base + "_plan.pdf")
    if exporter_dxf(dessin, os.path.join(dossier, base + "_vues.dxf"), spec.cartouche.designation):
        fichiers.append(base + "_vues.dxf")
    freecad_info = None
    if solide is not None:
        # --- FreeCAD (gratuit) : macro + fichier .FCStd si FreeCAD est installé
        from . import freecad as fc
        try:
            bb = solide.BoundingBox()
            bbox = (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax)
        except Exception:
            bbox = None
        macro = fc.generer_macro(spec, os.path.abspath(dossier), base, infos["format"], infos["facteur_echelle"],
                                 infos["echelle"], dessin.masse_kg, bbox)
        chemin_macro = os.path.join(dossier, base + "_freecad.FCMacro")
        with open(chemin_macro, "w", encoding="utf-8") as f:
            f.write(macro)
        fichiers.append(base + "_freecad.FCMacro")
        if os.environ.get("CNX_FREECAD_AUTO", "1") != "0" and fc.trouver_freecadcmd():
            ok, msg = fc.creer_fcstd(os.path.abspath(chemin_macro), os.path.abspath(os.path.join(dossier, base + ".FCStd")))
            for bak in Path(dossier).glob("*.FCBak"):
                bak.unlink(missing_ok=True)
            if ok:
                fichiers.append(base + ".FCStd")
                freecad_info = "fichier FreeCAD créé"
            else:
                dessin.avertissements.append(msg)
                freecad_info = "échec : " + msg
        else:
            freecad_info = "FreeCAD non trouvé : lancer la macro .FCMacro dans FreeCAD"
    if macro_solidworks and solide is not None and os.environ.get("CNX_SOLIDWORKS", "0") == "1":
        with open(os.path.join(dossier, base + "_import_solidworks.swb"), "w", encoding="cp1252", errors="replace") as f:
            f.write(generer_macro(spec, base).replace("\n", "\r\n"))
        fichiers.append(base + "_import_solidworks.swb")
    with open(os.path.join(dossier, base + "_spec.json"), "w", encoding="utf-8") as f:
        f.write(spec.model_dump_json(indent=2))
    fichiers.append(base + "_spec.json")
    infos["controles"] = controles_metier(spec)
    rapport = rapport_markdown(spec, dessin, infos, fichiers + [base + "_rapport.md"])
    with open(os.path.join(dossier, base + "_rapport.md"), "w", encoding="utf-8") as f:
        f.write(rapport)
    fichiers.append(base + "_rapport.md")
    return {
        "dossier": os.path.abspath(dossier),
        "fichiers": [os.path.join(os.path.abspath(dossier), f) for f in fichiers],
        "plan_pdf": os.path.abspath(chemin_pdf),
        "format": infos["format"], "echelle": infos["echelle"],
        "masse_kg": round(dessin.masse_kg, 4) if dessin.masse_kg else None,
        "modele_3d": solide is not None,
        "freecad": freecad_info,
        "avertissements": dessin.avertissements,
        "controles": infos["controles"],
        "points_a_verifier": spec.points_a_verifier,
        "points_attention": points_attention(spec),
    }


def generer_en_memoire(spec: SpecPiece, avec_3d: bool = True) -> tuple[bytes, bytes, dict]:
    """Version sans disque persistant (serverless) : retourne (pdf, zip, résumé)."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        res = generer_dossier(spec, tmp, avec_3d=avec_3d)
        with open(res["plan_pdf"], "rb") as f:
            pdf = f.read()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for chemin in res["fichiers"]:
                z.write(chemin, os.path.basename(chemin))
        res["fichiers"] = [os.path.basename(c) for c in res["fichiers"]]
        res.pop("dossier", None)
        res.pop("plan_pdf", None)
        return pdf, buf.getvalue(), res
