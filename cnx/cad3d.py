"""Modèle 3D de la pièce avec CadQuery (OpenCascade) : STEP, STL et vue isométrique.

Module optionnel : si CadQuery n'est pas installé, `disponible()` renvoie False et le reste
du dossier (plan PDF, DXF, macro) est produit quand même.
"""

from __future__ import annotations

import math

from .spec import SpecPiece


def disponible() -> bool:
    try:
        import cadquery  # noqa: F401
        return True
    except Exception:
        return False


# ======================================================================== prismatique
def _solide_prismatique(spec: SpecPiece):
    import cadquery as cq
    from shapely.geometry.polygon import orient
    from shapely.geometry import Polygon

    from .dessin.vues_prismatique import _positions
    from .normes.filetages import info_filetage, profondeur_percage_borgne

    pr = spec.prismatique
    c = pr.contour
    e = pr.epaisseur
    if c.type == "rectangle":
        L, W = c.longueur, c.largeur
        wp = cq.Workplane("XY").rect(L, W, centered=False).extrude(e)
        if c.rayon_angles > 0:
            wp = wp.edges("|Z").fillet(min(c.rayon_angles, L / 2 - 0.01, W / 2 - 0.01))
        elif c.chanfrein_angles > 0:
            wp = wp.edges("|Z").chamfer(c.chanfrein_angles)
        x0, y0, x1, y1 = 0, 0, L, W
    elif c.type == "disque":
        wp = cq.Workplane("XY").circle(c.diametre / 2).extrude(e)
        x0, y0, x1, y1 = -c.diametre / 2, -c.diametre / 2, c.diametre / 2, c.diametre / 2
    else:
        poly = orient(Polygon([(p.x, p.y) for p in c.points]), 1.0)
        pts = list(poly.exterior.coords)[:-1]
        wp = cq.Workplane("XY").polyline(pts).close().extrude(e)
        for p in c.points:
            if p.rayon > 0:
                try:
                    wp = wp.edges(cq.selectors.NearestToPointSelector((p.x, p.y, e / 2))).fillet(p.rayon)
                except Exception:
                    pass
        x0, y0, x1, y1 = poly.bounds
    solide = wp.val()

    def outil_trou(face, u, v, d, prof, deb, lamage=None, fraisure=None, chanfrein=None):
        # point d'entrée et direction de perçage
        if face == "dessus":
            P, D = (u, v, e), (0, 0, -1)
        elif face == "dessous":
            P, D = (u, v, 0), (0, 0, 1)
        elif face == "gauche":
            P, D = (x0, u, v), (1, 0, 0)
        elif face == "droite":
            P, D = (x1, u, v), (-1, 0, 0)
        elif face == "bas":
            P, D = (u, y0, v), (0, 1, 0)
        else:
            P, D = (u, y1, v), (0, -1, 0)
        Pv, Dv = cq.Vector(*P), cq.Vector(*D)
        recul = Dv * -0.5
        outils = [cq.Solid.makeCylinder(d / 2, prof + (1.0 if deb else 0.5), Pv + recul, Dv)]
        if not deb:
            pointe = (d / 2) / math.tan(math.radians(59))
            outils.append(cq.Solid.makeCone(d / 2, 0.0, pointe, Pv + Dv * prof, Dv))
        if lamage:
            outils.append(cq.Solid.makeCylinder(lamage.diametre / 2, lamage.profondeur + 0.5, Pv + recul, Dv))
        if fraisure:
            rf = fraisure.diametre / 2
            h = (rf - d / 2) / math.tan(math.radians(fraisure.angle / 2))
            if h > 0:
                outils.append(cq.Solid.makeCone(rf + 0.5 * math.tan(math.radians(fraisure.angle / 2)), d / 2, h + 0.5, Pv + recul, Dv))
        if chanfrein:
            rc = d / 2 + chanfrein
            outils.append(cq.Solid.makeCone(rc + 0.5, d / 2, chanfrein + 0.5, Pv + recul, Dv))
        return outils

    outils = []
    for p in pr.percages:
        filet = None
        if p.taraudage:
            try:
                filet = info_filetage(p.taraudage)
            except ValueError:
                pass
        d = filet["percage"] if filet else p.diametre
        if p.face in ("dessus", "dessous"):
            epf = e
        elif p.face in ("gauche", "droite"):
            epf = x1 - x0
        else:
            epf = y1 - y0
        if p.profondeur is None:
            if filet and p.profondeur_filet is not None and p.profondeur_filet < epf:
                prof = min(epf, profondeur_percage_borgne(p.profondeur_filet, filet["pas"]))
            else:
                prof = epf
        else:
            prof = min(p.profondeur, epf)
        deb = prof >= epf - 1e-6
        for (u, v) in _positions(p):
            outils += outil_trou(p.face, u, v, d, prof, deb, p.lamage, p.fraisure, p.chanfrein)

    for pc in pr.poches:
        prof = e if pc.profondeur is None else min(pc.profondeur, e)
        traverse = prof >= e - 1e-6
        z_base = (e - prof) if pc.face == "dessus" else 0.0
        h = prof + (1.0 if traverse else 0.5)
        if pc.face == "dessus":
            z0 = z_base - (0.5 if traverse else 0.0)
        else:
            z0 = -0.5
        wpp = cq.Workplane("XY", origin=(0, 0, z0))
        if pc.forme == "circulaire":
            outil = wpp.center(pc.x, pc.y).circle(pc.diametre / 2).extrude(h)
        elif pc.forme == "oblong":
            outil = wpp.center(pc.x, pc.y).slot2D(pc.longueur, pc.largeur, pc.angle).extrude(h)
        else:
            outil = wpp.center(pc.x, pc.y).rect(pc.longueur, pc.largeur).extrude(h)
            if pc.angle:
                outil = outil.rotate((pc.x, pc.y, 0), (pc.x, pc.y, 1), pc.angle)
            r = min(pc.rayon_angles, pc.longueur / 2 - 0.01, pc.largeur / 2 - 0.01)
            if r > 0:
                try:
                    outil = outil.edges("|Z").fillet(r)
                except Exception:
                    pass
        outils.append(outil.val())

    for rv in pr.rainures_v:
        demi = math.tan(math.radians(rv.angle / 2))
        prof = rv.profondeur if rv.profondeur else ((rv.ouverture / 2) / demi if rv.ouverture else None)
        if not prof or demi <= 1e-6:
            continue
        along = (y0, y1) if rv.direction == "Y" else (x0, x1)
        a0 = along[0] if rv.debut is None else rv.debut
        a1 = along[1] if rv.fin is None else rv.fin
        zs, sens = (e, -1) if rv.face == "dessus" else (0.0, 1)
        marge = 1.0
        pts2 = [(rv.position, zs + sens * prof), (rv.position - (prof + marge) * demi, zs - sens * marge),
                (rv.position + (prof + marge) * demi, zs - sens * marge)]
        if rv.direction == "Y":
            pts = [cq.Vector(u, a0 - (marge if a0 <= y0 + 1e-6 else 0), z) for u, z in pts2]
            vec = cq.Vector(0, (a1 - a0) + (marge if a0 <= y0 + 1e-6 else 0) + (marge if a1 >= y1 - 1e-6 else 0), 0)
        else:
            pts = [cq.Vector(a0 - (marge if a0 <= x0 + 1e-6 else 0), u, z) for u, z in pts2]
            vec = cq.Vector((a1 - a0) + (marge if a0 <= x0 + 1e-6 else 0) + (marge if a1 >= x1 - 1e-6 else 0), 0, 0)
        face = cq.Face.makeFromWires(cq.Wire.makePolygon(pts + [pts[0]]))
        outils.append(cq.Solid.extrudeLinear(face, vec))

    for o in outils:
        try:
            solide = solide.cut(o)
        except Exception:
            pass
    return solide


# ======================================================================== révolution
def _solide_revolution(spec: SpecPiece):
    import cadquery as cq

    from .dessin.vues_revolution import _polys, _profil_alesages, _profil_ext, _rayon_en
    from .normes.filetages import info_filetage

    rv = spec.revolution
    avert = []
    ext, places, L = _profil_ext(rv, avert)
    alez, infos = _profil_alesages(rv, L, avert)

    def revolve(g):
        sols = []
        for p in _polys(g):
            pts = [(x, max(y, 0.0)) for x, y in list(p.exterior.coords)[:-1]]
            w = cq.Workplane("XY").polyline(pts).close().revolve(360, (0, 0, 0), (1, 0, 0))
            sols.append(w.val())
        return sols

    sols = revolve(ext)
    solide = sols[0]
    for s in sols[1:]:
        solide = solide.fuse(s)
    if not alez.is_empty:
        for s in revolve(alez.buffer(0)):
            try:
                solide = solide.cut(s)
            except Exception:
                pass
    rmax = max(max(ra, rb) for _, _, _, ra, rb in places)
    for pr_ in rv.percages_radiaux:
        d = pr_.diametre
        if pr_.taraudage:
            try:
                d = info_filetage(pr_.taraudage)["percage"]
            except ValueError:
                pass
        if pr_.traversant:
            outil = cq.Solid.makeCylinder(d / 2, 2 * rmax + 2, cq.Vector(pr_.position, 0, -rmax - 1), cq.Vector(0, 0, 1))
        else:
            r_loc = _rayon_en(places, pr_.position)
            outil = cq.Solid.makeCylinder(d / 2, (pr_.profondeur or r_loc) + 0.5, cq.Vector(pr_.position, 0, r_loc + 0.5), cq.Vector(0, 0, -1))
        solide = solide.cut(outil)
    for pa in rv.percages_axiaux:
        d = pa.diametre
        if pa.taraudage:
            try:
                d = info_filetage(pa.taraudage)["percage"]
            except ValueError:
                pass
        prof = (pa.profondeur or L) + 0.5
        n = max(1, pa.nombre)
        for k in range(n):
            a = math.radians(pa.angle_depart + k * 360 / n)
            y, z = pa.rayon * math.sin(a), pa.rayon * math.cos(a)
            if pa.face == "gauche":
                outil = cq.Solid.makeCylinder(d / 2, prof, cq.Vector(-0.5, y, z), cq.Vector(1, 0, 0))
            else:
                outil = cq.Solid.makeCylinder(d / 2, prof, cq.Vector(L + 0.5, y, z), cq.Vector(-1, 0, 0))
            solide = solide.cut(outil)
    for rc in rv.rainures_clavette:
        r_loc = _rayon_en(places, rc.position + rc.longueur / 2)
        z0 = r_loc - rc.profondeur
        h = rmax + 1 - z0
        wpk = cq.Workplane("XY", origin=(0, 0, z0))
        if rc.forme == "fermee":
            outil = wpk.center(rc.position + rc.longueur / 2, 0).slot2D(rc.longueur, rc.largeur, 0).extrude(h)
        else:
            outil = wpk.center(rc.position + rc.longueur / 2, 0).rect(rc.longueur, rc.largeur).extrude(h)
        solide = solide.cut(outil.val())
    for m in rv.meplats:
        for sg in ([1, -1] if m.nombre == 2 else [1]):
            z0 = m.distance_axe if sg > 0 else -(rmax + 1)
            outil = cq.Solid.makeBox(m.longueur, 2 * rmax + 2, rmax + 1 - m.distance_axe,
                                     cq.Vector(m.position, -rmax - 1, z0))
            solide = solide.cut(outil)
    return solide


def construire_solide(spec: SpecPiece):
    if spec.type_piece == "prismatique":
        return _solide_prismatique(spec)
    return _solide_revolution(spec)


def exporter(solide, chemin_step: str | None = None, chemin_stl: str | None = None):
    import cadquery as cq
    if chemin_step:
        cq.exporters.export(solide, chemin_step, cq.exporters.ExportTypes.STEP)
    if chemin_stl:
        cq.exporters.export(solide, chemin_stl, cq.exporters.ExportTypes.STL, tolerance=0.05, angularTolerance=0.2)


def volume_mm3(solide) -> float:
    return float(solide.Volume())


def vue_iso(solide, type_piece: str = "prismatique") -> list[list[tuple[float, float]]]:
    """Arêtes visibles projetées (lignes cachées éliminées) pour une vue isométrique."""
    import cadquery as cq
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    if type_piece == "prismatique":
        direction, xdir = (1, -1, 1), (1, 1, 0)
    else:
        direction, xdir = (-1, 1, 1), (1, 0, 1)
    algo = HLRBRep_Algo()
    algo.Add(solide.wrapped)
    proj = HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*direction), gp_Dir(*xdir)))
    algo.Projector(proj)
    algo.Update()
    algo.Hide()
    h2s = HLRBRep_HLRToShape(algo)
    polylignes = []
    for comp in (h2s.VCompound(), h2s.OutLineVCompound()):
        if comp is None or comp.IsNull():
            continue
        for edge in cq.Shape.cast(comp).Edges():
            try:
                if edge.geomType() == "LINE":
                    ts = [0.0, 1.0]
                else:
                    ts = [i / 32 for i in range(33)]
                pts = [(p.x, p.y) for p in edge.positions(ts)]
                polylignes.append(pts)
            except Exception:
                continue
    return polylignes
