"""Construction des vues d'une pièce prismatique (plaque, bride, bloc)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import LineString, Point as SPoint, Polygon, box
from shapely.geometry.polygon import orient

from ..normes.filetages import info_filetage, profondeur_percage_borgne
from ..spec import Percage, Poche, Prismatique, SpecPiece
from .entites import (
    Arc, Axes, CoteLineaire, CoteOrdonnee, Cercle, Dessin, Fleche, Ligne, LigneTable, Repere, Vue,
)
from .format import fmt, texte_tol, tol_depuis

LETTRES = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # sans I ni O


# ======================================================================== contour
def _contour(c, avert):
    """Retourne (entités du contour, polygone shapely, sommets (x,y) pour cotation)."""
    ents = []
    sommets = []
    if c.type == "disque":
        r = c.diametre / 2
        if r <= 0:
            raise ValueError("Contour disque : diametre manquant")
        ents.append(Cercle(0, 0, r))
        return ents, SPoint(0, 0).buffer(r, quad_segs=64), sommets
    if c.type == "rectangle":
        L, W = c.longueur, c.largeur
        if L <= 0 or W <= 0:
            raise ValueError("Contour rectangle : longueur/largeur manquantes")
        r, ch = c.rayon_angles, c.chanfrein_angles
        if r > 0:
            r = min(r, L / 2, W / 2)
            ents += [
                Ligne(r, 0, L - r, 0), Ligne(L, r, L, W - r), Ligne(L - r, W, r, W), Ligne(0, W - r, 0, r),
                Arc(L - r, r, r, 270, 360), Arc(L - r, W - r, r, 0, 90), Arc(r, W - r, r, 90, 180), Arc(r, r, r, 180, 270),
            ]
            poly = box(r, r, L - r, W - r).buffer(r, quad_segs=32) if (L > 2 * r and W > 2 * r) else box(0, 0, L, W)
        elif ch > 0:
            pts = [(ch, 0), (L - ch, 0), (L, ch), (L, W - ch), (L - ch, W), (ch, W), (0, W - ch), (0, ch)]
            for i in range(8):
                ents.append(Ligne(*pts[i], *pts[(i + 1) % 8]))
            poly = Polygon(pts)
        else:
            ents += [Ligne(0, 0, L, 0), Ligne(L, 0, L, W), Ligne(L, W, 0, W), Ligne(0, W, 0, 0)]
            poly = box(0, 0, L, W)
        return ents, poly, sommets
    # polygone
    if len(c.points) < 3:
        raise ValueError("Contour polygone : au moins 3 points requis")
    poly0 = orient(Polygon([(p.x, p.y) for p in c.points]), 1.0)
    coords = list(poly0.exterior.coords)[:-1]
    rayons = {(p.x, p.y): p.rayon for p in c.points}
    n = len(coords)
    tangentes = []  # pour chaque sommet : (T_entree, T_sortie, arc|None)
    for i in range(n):
        P = coords[i]
        A = coords[i - 1]
        B = coords[(i + 1) % n]
        r = rayons.get(P, 0) or 0
        if r <= 0:
            tangentes.append((P, P, None))
            continue
        u1 = _unit(A[0] - P[0], A[1] - P[1])
        u2 = _unit(B[0] - P[0], B[1] - P[1])
        cosang = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        theta = math.acos(cosang) / 2
        if theta < 1e-6 or abs(theta - math.pi / 2) < 1e-6:
            tangentes.append((P, P, None))
            continue
        d = r / math.tan(theta)
        T1 = (P[0] + u1[0] * d, P[1] + u1[1] * d)
        T2 = (P[0] + u2[0] * d, P[1] + u2[1] * d)
        bis = _unit(u1[0] + u2[0], u1[1] + u2[1])
        h = r / math.sin(theta)
        C = (P[0] + bis[0] * h, P[1] + bis[1] * h)
        a1 = math.degrees(math.atan2(T1[1] - C[1], T1[0] - C[0]))
        a2 = math.degrees(math.atan2(T2[1] - C[1], T2[0] - C[0]))
        sweep = (a2 - a1) % 360
        arc = Arc(C[0], C[1], r, a1, a2) if sweep <= 180 else Arc(C[0], C[1], r, a2, a1)
        tangentes.append((T1, T2, arc))
    for i in range(n):
        _, Tout, arc = tangentes[i]
        Tin_next = tangentes[(i + 1) % n][0]
        if arc:
            ents.append(arc)
        ents.append(Ligne(Tout[0], Tout[1], Tin_next[0], Tin_next[1]))
        sommets.append(coords[i])
    # polygone approché pour les calculs (arcs discrétisés)
    pts = []
    for i in range(n):
        Tin, Tout, arc = tangentes[i]
        if arc:
            a0, a1 = arc.a0, arc.a1
            if a1 < a0:
                a1 += 360
            seg = [(arc.cx + arc.r * math.cos(math.radians(a)), arc.cy + arc.r * math.sin(math.radians(a)))
                   for a in _frange(a0, a1, 12)]
            d0 = math.dist(seg[0], Tin)
            d1 = math.dist(seg[-1], Tin)
            pts += seg if d0 <= d1 else seg[::-1]
        else:
            pts.append(Tin)
    poly = Polygon(pts).buffer(0)
    return ents, poly, sommets


def _unit(x, y):
    n = math.hypot(x, y) or 1.0
    return (x / n, y / n)


def _frange(a, b, n):
    return [a + (b - a) * i / n for i in range(n + 1)]


# ======================================================================== perçages
@dataclass
class TrouPlace:
    p: Percage
    face: str
    u: float  # coordonnées sur la face (dessus/dessous : x,y ; gauche/droite : y,z ; bas/haut : x,z)
    v: float
    d: float  # Ø du trou (perçage)
    d_nom: float  # Ø nominal (filet) ou Ø trou
    prof: float  # profondeur réelle du perçage (débouchant = traverse)
    deb: bool
    filet: dict | None
    prof_filet: float | None
    repere: str = ""
    motif_circ: tuple | None = None  # (cx, cy, R)


def _positions(p: Percage) -> list[tuple[float, float]]:
    face = p.face
    base = (p.x, p.y) if face in ("dessus", "dessous") else ((p.y, p.z) if face in ("gauche", "droite") else (p.x, p.z))
    r = p.repetition
    if r is None:
        return [base]
    if r.type == "grille":
        return [(base[0] + i * r.pas_x, base[1] + j * r.pas_y) for j in range(max(1, r.ny)) for i in range(max(1, r.nx))]
    if r.type == "lineaire":
        a = math.radians(r.angle)
        return [(base[0] + k * r.pas * math.cos(a), base[1] + k * r.pas * math.sin(a)) for k in range(max(1, r.nombre))]
    # circulaire
    n = max(1, r.nombre)
    total = r.angle_total or 360
    pas = total / n if abs(total - 360) < 1e-6 else (total / (n - 1) if n > 1 else 0)
    return [
        (r.centre_x + r.rayon * math.cos(math.radians(r.angle_depart + k * pas)),
         r.centre_y + r.rayon * math.sin(math.radians(r.angle_depart + k * pas)))
        for k in range(n)
    ]


def _epaisseur_face(face, pr: Prismatique, bounds):
    x0, y0, x1, y1 = bounds
    if face in ("dessus", "dessous"):
        return pr.epaisseur
    if face in ("gauche", "droite"):
        return x1 - x0
    return y1 - y0


def _designation_trou(t: TrouPlace, n: int, spec_avert) -> str:
    p = t.p
    morceaux = []
    if t.filet:
        f = t.filet
        nom = p.taraudage.strip()
        if t.deb and (t.prof_filet is None):
            morceaux.append(f"{nom} débouchant (perçage Ø{fmt(f['percage'])})")
        else:
            pf = t.prof_filet if t.prof_filet is not None else t.prof
            perc = f"perçage Ø{fmt(f['percage'])} " + ("débouchant" if t.deb else f"prof. {fmt(t.prof)}")
            morceaux.append(f"{nom} prof. {fmt(pf)} ({perc})")
    else:
        tol = texte_tol(tol_depuis(p.tolerance, p.diametre, spec_avert, f"Ø{p.diametre}"))
        txt = f"Ø{fmt(p.diametre)}" + (f" {tol}" if tol else "")
        txt += " débouchant" if t.deb else f" prof. {fmt(t.prof)}"
        morceaux.append(txt)
    if p.lamage:
        morceaux.append(f"lamage Ø{fmt(p.lamage.diametre)} prof. {fmt(p.lamage.profondeur)}")
    if p.fraisure:
        morceaux.append(f"fraisure Ø{fmt(p.fraisure.diametre)} à {fmt(p.fraisure.angle)}°")
    if p.chanfrein:
        morceaux.append(f"chanfrein {fmt(p.chanfrein)}x45°")
    if t.face != "dessus":
        morceaux.append(f"face {t.face}")
    r = p.repetition
    if r and r.type == "circulaire":
        tot = r.angle_total or 360
        if abs(tot - 360) < 1e-6:
            morceaux.append(f"équirépartis sur Ø{fmt(2 * r.rayon)} (1er à {fmt(r.angle_depart)}°)")
        else:
            morceaux.append(f"sur Ø{fmt(2 * r.rayon)}, secteur {fmt(tot)}° (1er à {fmt(r.angle_depart)}°)")
    if t.face in ("gauche", "droite"):
        morceaux.append(f"Y={fmt(t.u)} Z={fmt(t.v)}" if n == 1 else "positions : voir vues")
    elif t.face in ("bas", "haut"):
        morceaux.append(f"X={fmt(t.u)} Z={fmt(t.v)}" if n == 1 else "positions : voir vues")
    if p.tolerance_position:
        morceaux.append(f"position {p.tolerance_position}")
    if p.note:
        morceaux.append(p.note)
    return ", ".join(morceaux)


# ======================================================================== poches
def _poly_poche(pc: Poche):
    if pc.forme == "circulaire":
        return SPoint(pc.x, pc.y).buffer(pc.diametre / 2, quad_segs=32)
    L, W = pc.longueur, pc.largeur
    if pc.forme == "oblong":
        r = W / 2
        core = LineString([(-L / 2 + r, 0), (L / 2 - r, 0)]) if L > W else SPoint(0, 0)
        g = core.buffer(r, quad_segs=24)
    else:
        r = min(pc.rayon_angles, L / 2, W / 2)
        g = box(-L / 2 + r, -W / 2 + r, L / 2 - r, W / 2 - r).buffer(r, quad_segs=16) if r > 0 else box(-L / 2, -W / 2, L / 2, W / 2)
    from shapely import affinity
    g = affinity.rotate(g, pc.angle, origin=(0, 0))
    return affinity.translate(g, pc.x, pc.y)


def _ents_poche(pc: Poche, trait):
    """Contour exact d'une poche (lignes + arcs) dans la vue de dessus."""
    ents = []
    a = math.radians(pc.angle)
    ca, sa = math.cos(a), math.sin(a)

    def T(u, v):
        return (pc.x + u * ca - v * sa, pc.y + u * sa + v * ca)

    if pc.forme == "circulaire":
        return [Cercle(pc.x, pc.y, pc.diametre / 2, trait)]
    L, W = pc.longueur, pc.largeur
    if pc.forme == "oblong":
        r = W / 2
        e = max(0.0, L / 2 - r)
        p1, p2, p3, p4 = T(-e, -r), T(e, -r), T(e, r), T(-e, r)
        ents += [Ligne(*p1, *p2, trait), Ligne(*p3, *p4, trait)]
        c1, c2 = T(e, 0), T(-e, 0)
        ents += [Arc(*c1, r, pc.angle - 90, pc.angle + 90, trait), Arc(*c2, r, pc.angle + 90, pc.angle + 270, trait)]
        return ents
    r = min(pc.rayon_angles, L / 2, W / 2)
    hl, hw = L / 2, W / 2
    if r > 0:
        segs = [((-hl + r, -hw), (hl - r, -hw)), ((hl, -hw + r), (hl, hw - r)), ((hl - r, hw), (-hl + r, hw)), ((-hl, hw - r), (-hl, -hw + r))]
        for s0, s1 in segs:
            if math.dist(s0, s1) > 1e-6:
                ents.append(Ligne(*T(*s0), *T(*s1), trait))
        for (u, v), a0 in (((hl - r, -hw + r), 270), ((hl - r, hw - r), 0), ((-hl + r, hw - r), 90), ((-hl + r, -hw + r), 180)):
            ents.append(Arc(*T(u, v), r, a0 + pc.angle, a0 + 90 + pc.angle, trait))
    else:
        pts = [T(-hl, -hw), T(hl, -hw), T(hl, hw), T(-hl, hw)]
        for i in range(4):
            ents.append(Ligne(*pts[i], *pts[(i + 1) % 4], trait))
    return ents


# ======================================================================== principal
def construire(spec: SpecPiece) -> Dessin:
    pr = spec.prismatique
    avert: list[str] = []
    e = pr.epaisseur
    if e <= 0:
        raise ValueError("Épaisseur nulle ou manquante")
    ents_contour, poly, sommets = _contour(pr.contour, avert)
    x0, y0, x1, y1 = poly.bounds
    if pr.contour.type == "rectangle":
        x0, y0, x1, y1 = 0, 0, pr.contour.longueur, pr.contour.largeur
    L, W = x1 - x0, y1 - y0

    # ---------------------------------------------------------------- perçages
    trous: list[TrouPlace] = []
    groupes: list[list[TrouPlace]] = []
    idx_lettre = 0
    reperes_utilises = {p.repere for p in pr.percages if p.repere} | {pc.repere for pc in pr.poches if pc.repere}

    def prochaine_lettre():
        nonlocal idx_lettre
        while True:
            l = LETTRES[idx_lettre % len(LETTRES)] + ("" if idx_lettre < len(LETTRES) else str(idx_lettre // len(LETTRES)))
            idx_lettre += 1
            if l not in reperes_utilises:
                return l

    for p in pr.percages:
        filet = None
        if p.taraudage:
            try:
                filet = info_filetage(p.taraudage)
            except ValueError as ex:
                avert.append(str(ex))
        epf = _epaisseur_face(p.face, pr, (x0, y0, x1, y1))
        d = filet["percage"] if filet else p.diametre
        d_nom = filet["diametre"] if filet else p.diametre
        prof_filet = p.profondeur_filet
        if p.profondeur is None:
            if filet and prof_filet is not None and prof_filet < epf - 1e-6:
                prof = min(epf, profondeur_percage_borgne(prof_filet, filet["pas"]))
                deb = prof >= epf - 1e-6
                if not deb:
                    avert.append(f"Taraudage {p.taraudage} : profondeur de perçage non donnée, prise à {fmt(prof)} mm (filet + 3 pas)")
            else:
                prof, deb = epf, True
        else:
            prof = min(p.profondeur, epf)
            deb = p.profondeur >= epf - 1e-6
        if filet and prof_filet is not None and prof_filet > prof + 1e-6:
            avert.append(f"Taraudage {p.taraudage} : longueur filetée {prof_filet} > perçage {prof}")
        rep = p.repere or prochaine_lettre()
        motif = None
        if p.repetition and p.repetition.type == "circulaire":
            motif = (p.repetition.centre_x, p.repetition.centre_y, p.repetition.rayon)
        groupe = []
        for (u, v) in _positions(p):
            t = TrouPlace(p, p.face, u, v, d, d_nom, prof, deb, filet, prof_filet, rep, motif)
            trous.append(t)
            groupe.append(t)
        groupes.append(groupe)
        # contrôle position dans la matière
        for t in groupe:
            if t.face in ("dessus", "dessous") and not poly.buffer(1e-6).contains(SPoint(t.u, t.v)):
                avert.append(f"Perçage {rep} en ({fmt(t.u)}, {fmt(t.v)}) hors du contour de la pièce")

    poches = []
    for pc in pr.poches:
        rep = pc.repere or prochaine_lettre()
        poches.append((pc, rep, _poly_poche(pc)))

    # ---------------------------------------------------------------- rainures en V (flancs inclinés)
    rv_list = []
    for rv in pr.rainures_v:
        rep = rv.repere or prochaine_lettre()
        demi_a = math.tan(math.radians(rv.angle / 2))
        if demi_a <= 1e-6 or not (0 < rv.angle < 180):
            avert.append(f"Rainure en V {rep} : angle {rv.angle}° impossible")
            continue
        prof = rv.profondeur if rv.profondeur else ((rv.ouverture / 2) / demi_a if rv.ouverture else None)
        if not prof:
            avert.append(f"Rainure en V {rep} : profondeur ou ouverture manquante")
            continue
        ouv = 2 * prof * demi_a
        if rv.profondeur and rv.ouverture and abs(ouv - rv.ouverture) > 0.15:
            avert.append(f"Rainure en V {rep} : ouverture cotée {fmt(rv.ouverture)} ≠ {fmt(ouv)} calculée avec {fmt(rv.angle)}° et prof. {fmt(prof)}")
        if prof >= e:
            avert.append(f"Rainure en V {rep} : profondeur {fmt(prof)} ≥ épaisseur {fmt(e)}")
            prof = e * 0.98
            ouv = 2 * prof * demi_a
        along = (y0, y1) if rv.direction == "Y" else (x0, x1)
        a0 = along[0] if rv.debut is None else rv.debut
        a1 = along[1] if rv.fin is None else rv.fin
        rv_list.append((rv, rep, prof, ouv, a0, a1, a0 <= along[0] + 1e-6, a1 >= along[1] - 1e-6))

    def _coupures(face, direction):
        """Intervalles (u0,u1) où le bord de face est coupé par une rainure en V débouchant sur le côté de la vue."""
        return [(rv.position - ouv / 2, rv.position + ouv / 2) for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list
                if rv.face == face and rv.direction == direction and o0 and o1]

    def _segments_sans(u_min, u_max, coupures):
        pts, cur = [], u_min
        for c0, c1 in sorted(coupures):
            if c0 > cur:
                pts.append((cur, c0))
            cur = max(cur, c1)
        if cur < u_max:
            pts.append((cur, u_max))
        return pts

    # ================================================================ VUE PRINCIPALE
    vp = Vue("principale", "principale", titre="")
    vp.geom += ents_contour
    vp.bbox = (x0, y0, x1, y1)
    for pc, rep, pg in poches:
        traverse = pc.profondeur is None or pc.profondeur >= e - 1e-6
        trait = "visible" if (pc.face == "dessus" or traverse) else "cache"
        inter = pg.intersection(poly)
        if inter.is_empty:
            avert.append(f"Poche {rep} hors de la pièce")
            continue
        if pg.within(poly.buffer(1e-6)):
            vp.geom += _ents_poche(pc, trait)
        else:  # poche ouverte : contour clippé
            for ring in _anneaux(inter):
                from .entites import Polyligne
                vp.geom.append(Polyligne(list(ring), True, trait))
        vp.cotes.append(Repere(pc.x, pc.y, rep, 0, 0))

    for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
        trait = "visible" if rv.face == "dessus" else "cache"
        u0, u1 = rv.position - ouv / 2, rv.position + ouv / 2
        for u in (u0, u1, rv.position):
            tr = trait if u != rv.position else ("fin" if rv.face == "dessus" else "cache")
            if rv.direction == "Y":
                vp.geom.append(Ligne(u, a0, u, a1, tr))
            else:
                vp.geom.append(Ligne(a0, u, a1, u, tr))
        for fermee, a in ((not o0, a0), (not o1, a1)):
            if fermee:
                vp.geom.append(Ligne(u0, a, u1, a, trait) if rv.direction == "Y" else Ligne(a, u0, a, u1, trait))
        vp.cotes.append(Repere(rv.position if rv.direction == "Y" else (a0 + a1) / 2,
                               (a0 + a1) / 2 if rv.direction == "Y" else rv.position, rep, 0, 0))

    for t in trous:
        p = t.p
        if t.face in ("dessus", "dessous"):
            vu_dessus = t.face == "dessus" or t.deb
            trait = "visible" if vu_dessus else "cache"
            if t.filet:
                vp.geom.append(Cercle(t.u, t.v, t.d / 2, trait))
                if t.face == "dessus" or (t.deb and t.prof_filet is None):
                    vp.geom.append(Arc(t.u, t.v, t.d_nom / 2, 100, 370, "fin" if trait == "visible" else "cache"))
            else:
                vp.geom.append(Cercle(t.u, t.v, t.d / 2, trait))
            ext_trait = "visible" if t.face == "dessus" else "cache"
            if p.lamage:
                vp.geom.append(Cercle(t.u, t.v, p.lamage.diametre / 2, ext_trait))
            if p.fraisure:
                vp.geom.append(Cercle(t.u, t.v, p.fraisure.diametre / 2, ext_trait))
            if p.chanfrein:
                vp.geom.append(Cercle(t.u, t.v, t.d_nom / 2 + p.chanfrein, ext_trait))
            rmax = max(t.d_nom / 2, (p.lamage.diametre / 2) if p.lamage else 0, (p.fraisure.diametre / 2) if p.fraisure else 0)
            vp.geom.append(Axes(t.u, t.v, rmax))
            vp.cotes.append(Repere(t.u, t.v, t.repere, rmax))
        else:
            # trou latéral : traits cachés dans la vue de dessus
            r = t.d / 2
            if t.face == "gauche":
                xa, xb, yc = x0, x0 + t.prof, t.u
                vp.geom += [Ligne(xa, yc - r, xb, yc - r, "cache"), Ligne(xa, yc + r, xb, yc + r, "cache"), Ligne(xa, yc, xb, yc, "axe")]
            elif t.face == "droite":
                xa, xb, yc = x1 - t.prof, x1, t.u
                vp.geom += [Ligne(xa, yc - r, xb, yc - r, "cache"), Ligne(xa, yc + r, xb, yc + r, "cache"), Ligne(xa, yc, xb, yc, "axe")]
            elif t.face == "bas":
                ya, yb, xc = y0, y0 + t.prof, t.u
                vp.geom += [Ligne(xc - r, ya, xc - r, yb, "cache"), Ligne(xc + r, ya, xc + r, yb, "cache"), Ligne(xc, ya, xc, yb, "axe")]
            else:  # haut
                ya, yb, xc = y1 - t.prof, y1, t.u
                vp.geom += [Ligne(xc - r, ya, xc - r, yb, "cache"), Ligne(xc + r, ya, xc + r, yb, "cache"), Ligne(xc, ya, xc, yb, "axe")]

    # cercles de perçage des motifs circulaires
    motifs_vus = set()
    for t in trous:
        if t.motif_circ and t.face in ("dessus", "dessous") and t.motif_circ not in motifs_vus:
            motifs_vus.add(t.motif_circ)
            cx, cy, R = t.motif_circ
            vp.geom.append(Cercle(cx, cy, R, "axe"))

    # ---------------------------------------------------------------- cotation principale
    c = pr.contour
    if c.type == "disque":
        R = c.diametre / 2
        vp.cotes.append(CoteLineaire((-R, 0), (R, 0), "h", f"Ø{fmt(c.diametre)}",
                                     tol_depuis(c.tolerance_diametre, c.diametre, avert, "Ø contour"), bord="haut", rang=0))
        vp.geom.append(Axes(0, 0, R, 4))
    else:
        vp.cotes.append(CoteLineaire((x0, y1), (x1, y1), "h", fmt(L),
                                     tol_depuis(c.tolerance_longueur, L, avert, "longueur"), bord="haut", rang=0))
        vp.cotes.append(CoteLineaire((x1, y0), (x1, y1), "v", fmt(W),
                                     tol_depuis(c.tolerance_largeur, W, avert, "largeur"), bord="droite", rang=0))
    if c.type == "rectangle" and c.rayon_angles > 0:
        r = min(c.rayon_angles, L / 2, W / 2)
        k = 1 - math.sqrt(0.5)
        vp.cotes.append(Fleche(x1 - r * k, y1 - r * k, f"4x R{fmt(c.rayon_angles)}", 45))
    if c.type == "rectangle" and c.chanfrein_angles > 0:
        ch = c.chanfrein_angles
        vp.cotes.append(Fleche(x1 - ch / 2, y1 - ch / 2, f"4x {fmt(ch)}x45°", 45))
    if c.type == "polygone":
        for p in c.points:
            if p.rayon > 0:
                vp.cotes.append(Fleche(p.x, p.y, f"R{fmt(p.rayon)}", 45))

    # ordonnées X (bas) et Y (gauche) : centres des trous dessus/dessous hors motifs circulaires, poches, sommets
    ox, oy = (0.0, 0.0) if c.type == "disque" else (x0, y0)
    itx: dict[float, tuple[float, float, tuple]] = {}
    ity: dict[float, tuple[float, float, tuple]] = {}

    def ajoute(px, py):
        kx, ky = round(px - ox, 3), round(py - oy, 3)
        # point d'attache : le plus proche du bord de cotation
        if kx not in itx or py < itx[kx][2][1]:
            itx[kx] = (kx, px, (px, py))
        if ky not in ity or px < ity[ky][2][0]:
            ity[ky] = (ky, py, (px, py))

    for t in trous:
        if t.face in ("dessus", "dessous") and not t.motif_circ:
            ajoute(t.u, t.v)
    for t in trous:
        if t.motif_circ and t.face in ("dessus", "dessous"):
            cx, cy, _ = t.motif_circ
            if c.type != "disque" or abs(cx) > 1e-6 or abs(cy) > 1e-6:
                ajoute(cx, cy)
    for pc, rep, pg in poches:
        ajoute(pc.x, pc.y)
    for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
        ajoute(*((rv.position, y0) if rv.direction == "Y" else (x0, rv.position)))
    for (sx, sy) in sommets:
        ajoute(sx, sy)
    if c.type != "disque":
        itx.pop(0.0, None)
        ity.pop(0.0, None)
        itx.pop(round(L, 3), None)
        ity.pop(round(W, 3), None)
    if itx:
        items = sorted(itx.values())
        if c.type != "disque":
            items = [(0.0, x0, (x0, y0))] + items
        vp.cotes.append(CoteOrdonnee("x", "bas", ox, items))
    if ity:
        items = sorted(ity.values())
        if c.type != "disque":
            items = [(0.0, y0, (x0, y0))] + items
        vp.cotes.append(CoteOrdonnee("y", "gauche", oy, items))

    # ================================================================ VUE DE DESSOUS (vue depuis Y+, placée sous la principale)
    vd = Vue("dessous", "dessous")
    vd.bbox = (x0, -e, x1, 0)
    vd.geom += [Ligne(x1, 0, x1, -e), Ligne(x0, -e, x0, 0)]
    for (ya, zb) in ((0, "dessous"), (-e, "dessus")):
        for (c0, c1) in _segments_sans(x0, x1, _coupures(zb, "Y")):
            vd.geom.append(Ligne(c0, ya, c1, ya))
    for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
        zs = e if rv.face == "dessus" else 0.0
        sens = -1 if rv.face == "dessus" else 1
        u0, u1 = rv.position - ouv / 2, rv.position + ouv / 2
        zf = zs + sens * prof
        if rv.direction == "Y":
            tr = "visible" if (o1) else "cache"
            vd.geom += [Ligne(u0, -zs, rv.position, -zf, tr), Ligne(rv.position, -zf, u1, -zs, tr)]
            if not o0 or not o1:  # rainure fermée d'un côté : le bord reste tracé, flancs en pointillés
                vd.geom.append(Ligne(u0, -zs, u1, -zs, "cache"))
        else:
            vd.geom.append(Ligne(a0, -zf, a1, -zf, "cache"))
            vd.geom.append(Ligne(a0, -zs, a1, -zs, "cache")) if False else None
    # arêtes verticales du contour vues depuis Y+
    for xv in _aretes_verticales(c, poly, ents_contour, "x", y1, x0, x1):
        vis = xv[1]
        vd.geom.append(Ligne(xv[0], 0, xv[0], -e, "visible" if vis else "cache"))
    for t in trous:
        _trou_vue_laterale(vd, t, "x", e, x0, x1, y0, y1)
    for pc, rep, pg in poches:
        prof = e if pc.profondeur is None else min(pc.profondeur, e)
        bx0, by0, bx1, by1 = pg.intersection(poly).bounds if not pg.intersection(poly).is_empty else pg.bounds
        ouvert = by1 >= y1 - 1e-6
        trait = "visible" if ouvert else "cache"
        za, zb = (e, e - prof) if pc.face == "dessus" else (0, prof)
        va, vb = -za, -zb
        vd.geom += [Ligne(bx0, va, bx0, vb, trait), Ligne(bx1, va, bx1, vb, trait)]
        if prof < e - 1e-6:
            vd.geom.append(Ligne(bx0, vb, bx1, vb, trait))
    vd.cotes.append(CoteLineaire((x0, 0), (x0, -e), "v", fmt(e), tol_depuis(pr.tolerance_epaisseur, e, avert, "épaisseur"),
                                 bord="gauche", rang=0))

    vues = [vp, vd]

    # ================================================================ VUE DE DROITE (vue depuis X-, placée à droite)
    lateraux = any(t.face in ("gauche", "droite") for t in trous)
    if lateraux or e > 0.3 * min(L, W) or any(r[0].direction == "X" for r in rv_list):
        vr = Vue("droite", "droite")
        vr.bbox = (0, y0, e, y1)
        vr.geom += [Ligne(0, y0, e, y0), Ligne(e, y1, 0, y1)]
        for (xa, zb) in ((0, "dessous"), (e, "dessus")):
            for (c0, c1) in _segments_sans(y0, y1, _coupures(zb, "X")):
                vr.geom.append(Ligne(xa, c0, xa, c1))
        for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
            zs = e if rv.face == "dessus" else 0.0
            sens = -1 if rv.face == "dessus" else 1
            u0, u1 = rv.position - ouv / 2, rv.position + ouv / 2
            zf = zs + sens * prof
            if rv.direction == "X":
                tr = "visible" if o0 else "cache"
                vr.geom += [Ligne(zs, u0, zf, rv.position, tr), Ligne(zf, rv.position, zs, u1, tr)]
            else:
                vr.geom.append(Ligne(zf, a0, zf, a1, "cache"))
        for yv in _aretes_verticales(c, poly, ents_contour, "y", x0, y0, y1):
            vr.geom.append(Ligne(0, yv[0], e, yv[0], "visible" if yv[1] else "cache"))
        for t in trous:
            _trou_vue_laterale(vr, t, "y", e, x0, x1, y0, y1)
        for pc, rep, pg in poches:
            prof = e if pc.profondeur is None else min(pc.profondeur, e)
            inter = pg.intersection(poly)
            bx0, by0, bx1, by1 = inter.bounds if not inter.is_empty else pg.bounds
            ouvert = bx0 <= x0 + 1e-6
            trait = "visible" if ouvert else "cache"
            za, zb = (e, e - prof) if pc.face == "dessus" else (0, prof)
            vr.geom += [Ligne(za, by0, zb, by0, trait), Ligne(za, by1, zb, by1, trait)]
            if prof < e - 1e-6:
                vr.geom.append(Ligne(zb, by0, zb, by1, trait))
        vues.append(vr)

    # ================================================================ tableau des éléments
    elements = []
    ajust = []
    for g in groupes:
        t = g[0]
        elements.append(LigneTable(t.repere, str(len(g)), _designation_trou(t, len(g), avert)))
        tl = tol_depuis(t.p.tolerance, t.p.diametre, None)
        if tl and not t.filet:
            ajust.append((f"Ø{fmt(t.p.diametre)} ({t.repere})", texte_tol(tl), tl.sup, tl.inf, t.p.diametre))
    for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
        axe = f"{'X' if rv.direction == 'Y' else 'Y'}={fmt(rv.position)}"
        txt = (f"Rainure en V {fmt(rv.angle)}° (angle inclus entre flancs), prof. {fmt(prof)}, ouverture {fmt(ouv)}, "
               f"arête du fond à {axe}, {'sur toute la longueur' if (o0 and o1) else f'de {fmt(a0)} à {fmt(a1)}'}")
        if rv.tolerance_angle:
            txt += f", angle {rv.tolerance_angle}"
        if rv.face == "dessous":
            txt += ", face dessous"
        if rv.note:
            txt += ", " + rv.note
        elements.append(LigneTable(rep, "1", txt))
        if rv.tolerance_angle:
            from ..normes.tolerances import ToleranceInconnue  # noqa: F401
    for pc, rep, pg in poches:
        if pc.forme == "circulaire":
            txt = f"Lamage/poche Ø{fmt(pc.diametre)}"
        else:
            txt = f"{'Rainure oblongue' if pc.forme == 'oblong' else 'Poche'} {fmt(pc.longueur)} x {fmt(pc.largeur)}"
            if pc.forme == "rectangle" and pc.rayon_angles:
                txt += f" R{fmt(pc.rayon_angles)}"
        txt += " débouchante" if (pc.profondeur is None or pc.profondeur >= e - 1e-6) else f" prof. {fmt(pc.profondeur)}"
        if pc.angle:
            txt += f", inclinée {fmt(pc.angle)}°"
        if pc.face != "dessus":
            txt += ", face dessous"
        if pc.note:
            txt += ", " + pc.note
        elements.append(LigneTable(rep, "1", txt))
        for nom, val, tt in (("long.", pc.longueur, pc.tolerance_longueur), ("larg.", pc.largeur, pc.tolerance_largeur),
                             ("prof.", pc.profondeur or 0, pc.tolerance_profondeur)):
            tl = tol_depuis(tt, val, avert, f"poche {rep} {nom}") if tt and val else None
            if tl:
                ajust.append((f"Poche {rep} {nom} {fmt(val)}", texte_tol(tl), tl.sup, tl.inf, val))
    for nom, val, tt in (("Longueur", L, c.tolerance_longueur), ("Largeur", W, c.tolerance_largeur),
                         ("Ø ext.", c.diametre, c.tolerance_diametre), ("Épaisseur", e, pr.tolerance_epaisseur)):
        if tt and val:
            tl = tol_depuis(tt, val, None)
            if tl:
                ajust.append((f"{nom} {fmt(val)}", texte_tol(tl), tl.sup, tl.inf, val))

    # ================================================================ volume
    vol = poly.area * e
    for pc, rep, pg in poches:
        prof = e if pc.profondeur is None else min(pc.profondeur, e)
        vol -= pg.intersection(poly).area * prof
    for rv, rep, prof, ouv, a0, a1, o0, o1 in rv_list:
        vol -= 0.5 * ouv * prof * max(a1 - a0, 0)
    for t in trous:
        vol -= math.pi * (t.d / 2) ** 2 * t.prof
        if t.p.lamage:
            vol -= math.pi * ((t.p.lamage.diametre / 2) ** 2 - (t.d / 2) ** 2) * t.p.lamage.profondeur
    return Dessin(vues, elements, ajust, None, max(vol, 0), avert)


def _anneaux(g):
    if g.geom_type == "Polygon":
        return [g.exterior.coords]
    if hasattr(g, "geoms"):
        out = []
        for gg in g.geoms:
            out += _anneaux(gg)
        return out
    return []


def _aretes_verticales(c, poly, ents, axe, extreme, a_min, a_max):
    """Sommets du contour produisant une arête dans une vue latérale.

    axe='x' : vue depuis Y+ -> abscisses x des sommets, visibles si aucun matériau entre le sommet et Y+.
    axe='y' : vue depuis X- -> ordonnées y des sommets, visibles si rien entre le sommet et X-.
    """
    res = []
    pts = []
    for e_ in ents:
        if isinstance(e_, Ligne):
            pts += [(e_.x1, e_.y1), (e_.x2, e_.y2)]
    vus = set()
    bx0, by0, bx1, by1 = poly.bounds
    for (px, py) in pts:
        coord = px if axe == "x" else py
        if coord <= a_min + 1e-6 or coord >= a_max - 1e-6:
            continue
        k = round(coord, 4)
        if k in vus:
            continue
        # arêtes de raccordement tangent (congés) : ignorées
        if _sommet_tangent(px, py, ents):
            continue
        vus.add(k)
        if axe == "x":
            ray = LineString([(px, py + 1e-3), (px, by1 + 1)])
        else:
            ray = LineString([(px - 1e-3, py), (bx0 - 1, py)])
        inter = ray.intersection(poly.buffer(-1e-4))
        vis = inter.is_empty or inter.length < 1e-3
        res.append((coord, vis))
    # fusion : si une même coordonnée est visible une fois, elle est visible
    out = {}
    for k, v in res:
        out[round(k, 4)] = out.get(round(k, 4), False) or v
    return sorted(out.items())


def _sommet_tangent(px, py, ents):
    for e_ in ents:
        if isinstance(e_, Arc):
            for a in (e_.a0, e_.a1):
                qx = e_.cx + e_.r * math.cos(math.radians(a))
                qy = e_.cy + e_.r * math.sin(math.radians(a))
                if abs(qx - px) < 1e-6 and abs(qy - py) < 1e-6:
                    return True
    return False


def _trou_vue_laterale(vue: Vue, t: TrouPlace, axe: str, e: float, x0, x1, y0, y1):
    """Dessine un trou dans la vue de dessous (axe='x', coords (x,-z)) ou de droite (axe='y', coords (z,y))."""
    p = t.p
    r = t.d / 2
    rn = t.d_nom / 2

    def P(along, z):  # along = coordonnée le long de l'axe de la vue, z = hauteur pièce
        return (along, -z) if axe == "x" else (z, along)

    def seg(a1, z1, a2, z2, trait):
        q1, q2 = P(a1, z1), P(a2, z2)
        vue.geom.append(Ligne(q1[0], q1[1], q2[0], q2[1], trait))

    if t.face in ("dessus", "dessous"):
        a = t.u if axe == "x" else t.v
        if t.face == "dessus":
            zs, sens = e, -1
        else:
            zs, sens = 0, 1
        zf = zs + sens * t.prof
        seg(a - r, zs, a - r, zf, "cache")
        seg(a + r, zs, a + r, zf, "cache")
        if t.filet:
            zfil = zs + sens * (t.prof_filet if t.prof_filet is not None else t.prof)
            seg(a - rn, zs, a - rn, zfil, "cache")
            seg(a + rn, zs, a + rn, zfil, "cache")
        if not t.deb:
            pointe = r * math.tan(math.radians(31))
            seg(a - r, zf, a, zf + sens * pointe, "cache")
            seg(a + r, zf, a, zf + sens * pointe, "cache")
            zf2 = zf + sens * pointe
        else:
            zf2 = zf
        if p.lamage:
            rl, pl = p.lamage.diametre / 2, p.lamage.profondeur
            seg(a - rl, zs, a - rl, zs + sens * pl, "cache")
            seg(a + rl, zs, a + rl, zs + sens * pl, "cache")
            seg(a - rl, zs + sens * pl, a + rl, zs + sens * pl, "cache")
        if p.fraisure:
            rf = p.fraisure.diametre / 2
            hf = (rf - r) / math.tan(math.radians(p.fraisure.angle / 2))
            seg(a - rf, zs, a - r, zs + sens * hf, "cache")
            seg(a + rf, zs, a + r, zs + sens * hf, "cache")
        seg(a, zs, a, zf2, "axe")
        return

    # trous latéraux
    if axe == "x":
        if t.face in ("bas", "haut"):
            # vu de face : cercle (visible si face haut, caché si face bas)
            trait = "visible" if t.face == "haut" else "cache"
            vue.geom.append(Cercle(t.u, -t.v, r, trait))
            if t.filet:
                vue.geom.append(Arc(t.u, -t.v, rn, 100, 370, "fin" if trait == "visible" else "cache"))
            vue.geom.append(Axes(t.u, -t.v, rn))
            vue.cotes.append(Repere(t.u, -t.v, t.repere, rn))
        else:  # gauche/droite : traits horizontaux cachés
            xa, xb = (x0, x0 + t.prof) if t.face == "gauche" else (x1 - t.prof, x1)
            z = t.v
            vue.geom += [Ligne(xa, -(z - r), xb, -(z - r), "cache"), Ligne(xa, -(z + r), xb, -(z + r), "cache"),
                         Ligne(xa, -z, xb, -z, "axe")]
    else:
        if t.face in ("gauche", "droite"):
            trait = "visible" if t.face == "gauche" else "cache"
            vue.geom.append(Cercle(t.v, t.u, r, trait))
            if t.filet:
                vue.geom.append(Arc(t.v, t.u, rn, 100, 370, "fin" if trait == "visible" else "cache"))
            vue.geom.append(Axes(t.v, t.u, rn))
            vue.cotes.append(Repere(t.v, t.u, t.repere, rn))
        else:  # bas/haut : traits verticaux cachés (le long de y)
            ya, yb = (y0, y0 + t.prof) if t.face == "bas" else (y1 - t.prof, y1)
            z = t.v
            vue.geom += [Ligne(z - r, ya, z - r, yb, "cache"), Ligne(z + r, ya, z + r, yb, "cache"), Ligne(z, ya, z, yb, "axe")]
