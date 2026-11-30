"""Export DXF des vues à l'échelle 1 (géométrie seule, calques normalisés) pour la FAO ou une esquisse CAO."""

from __future__ import annotations

from .dessin.entites import Arc, Axes, Cercle, Dessin, Ligne, Polyligne

CALQUES = {
    "visible": ("CONTOUR", 7, "CONTINUOUS", 50),
    "fin": ("FIN", 8, "CONTINUOUS", 25),
    "cache": ("CACHE", 1, "DASHED", 25),
    "axe": ("AXE", 3, "CENTER", 25),
}


def exporter_dxf(dessin: Dessin, chemin: str, titre: str = "") -> bool:
    try:
        import logging

        import ezdxf
        logging.getLogger("ezdxf").setLevel(logging.ERROR)
    except ImportError:
        return False
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for nom, couleur, lt, lw in CALQUES.values():
        if nom not in doc.layers:
            doc.layers.add(nom, color=couleur, linetype=lt, lineweight=lw)
    doc.layers.add("TEXTE", color=2)
    msp = doc.modelspace()
    x_off = 0.0
    for vue in dessin.vues:
        if vue.role == "iso":
            continue
        bx0, by0, bx1, by1 = vue.calc_bbox()
        dx, dy = x_off - bx0, -by0
        for e in vue.geom:
            calque = CALQUES.get(getattr(e, "trait", "visible"), CALQUES["visible"])[0]
            att = {"layer": calque}
            if isinstance(e, Ligne):
                msp.add_line((e.x1 + dx, e.y1 + dy), (e.x2 + dx, e.y2 + dy), dxfattribs=att)
            elif isinstance(e, Cercle):
                msp.add_circle((e.cx + dx, e.cy + dy), e.r, dxfattribs=att)
            elif isinstance(e, Arc):
                msp.add_arc((e.cx + dx, e.cy + dy), e.r, e.a0, e.a1, dxfattribs=att)
            elif isinstance(e, Polyligne):
                msp.add_lwpolyline([(x + dx, y + dy) for x, y in e.pts], close=e.ferme, dxfattribs=att)
            elif isinstance(e, Axes):
                r = e.r + 2
                msp.add_line((e.cx - r + dx, e.cy + dy), (e.cx + r + dx, e.cy + dy), dxfattribs={"layer": "AXE"})
                msp.add_line((e.cx + dx, e.cy - r + dy), (e.cx + dx, e.cy + r + dy), dxfattribs={"layer": "AXE"})
        msp.add_text(f"Vue {vue.nom}", height=3.5, dxfattribs={"layer": "TEXTE"}).set_placement((x_off, (by1 - by0) + 6))
        x_off += (bx1 - bx0) + 30
    if titre:
        msp.add_text(titre, height=5, dxfattribs={"layer": "TEXTE"}).set_placement((0, -20))
    doc.saveas(chemin)
    return True
