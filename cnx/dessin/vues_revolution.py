"""Construction des vues d'une pièce de révolution (axe, bague, entretoise, goupille...)."""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point as SPoint, Polygon, box
from shapely.ops import unary_union

from ..normes.filetages import info_filetage, profondeur_percage_borgne
from ..spec import SpecPiece
from .entites import (
    Axes, Cercle, Arc, CoteLineaire, CoteOrdonnee, Dessin, Fleche, Hachure, Ligne, LigneTable, Polyligne, Repere, Vue,
)
from .format import fmt, texte_tol, tol_depuis
from .vues_prismatique import LETTRES

EPS = 1e-6


def _polys(g):
    if g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]


def _profil_ext(rv, avert):
    """Demi-profil extérieur (y >= 0) sous forme de polygone shapely + liste des tronçons placés."""
    places = []
    x = 0.0
    morceaux = []
    for i, t in enumerate(rv.troncons):
        if t.longueur <= 0 or t.diametre <= 0:
            raise ValueError(f"Tronçon {i + 1} : diamètre et longueur doivent être > 0")
        ra = t.diametre / 2
        rb = (t.diametre_fin if t.diametre_fin else t.diametre) / 2
        xa, xb = x, x + t.longueur
        places.append((t, xa, xb, ra, rb))
        morceaux.append(Polygon([(xa, 0), (xb, 0), (xb, rb), (xa, ra)]))
        x = xb
    L = x
    poly = unary_union(morceaux)
    # chanfreins (uniquement sur arêtes extérieures)
    d = 1.0
    for i, (t, xa, xb, ra, rb) in enumerate(places):
        r_prev = places[i - 1][4] if i > 0 else 0.0
        r_next = places[i + 1][3] if i + 1 < len(places) else 0.0
        c = t.chanfrein_gauche
        if c:
            if ra > r_prev + EPS:
                c = min(c, ra - r_prev, xb - xa)
                tri = Polygon([(xa - d, ra - c - d), (xa + c + d, ra + d), (xa - d, ra + d)])
                poly = poly.difference(tri)
            else:
                avert.append(f"Chanfrein gauche du tronçon {i + 1} ignoré (arête rentrante)")
        c = t.chanfrein_droite
        if c:
            if rb > r_next + EPS:
                c = min(c, rb - r_next, xb - xa)
                tri = Polygon([(xb + d, rb - c - d), (xb - c - d, rb + d), (xb + d, rb + d)])
                poly = poly.difference(tri)
            else:
                avert.append(f"Chanfrein droit du tronçon {i + 1} ignoré (arête rentrante)")
    for g in rv.gorges:
        poly = poly.difference(box(g.position, g.diametre_fond / 2, g.position + g.largeur, 1e6))
    poly = poly.buffer(0)
    return poly, places, L


def _profil_alesages(rv, L, avert):
    morceaux = []
    infos = []
    for a in rv.alesages:
        filet = None
        if a.taraudage:
            try:
                filet = info_filetage(a.taraudage)
            except ValueError as ex:
                avert.append(str(ex))
        dperc = filet["percage"] if filet else a.diametre
        r = dperc / 2
        prof = L if a.profondeur is None else min(a.profondeur, L)
        deb = prof >= L - EPS
        if a.cote == "gauche":
            g = box(0, 0, prof, r)
            if a.chanfrein_entree:
                c = a.chanfrein_entree
                g = g.union(Polygon([(0, 0), (0, r + c), (c, r), (c, 0)]))
            if not deb and a.fond_conique:
                g = g.union(Polygon([(prof, 0), (prof, r), (prof + r / math.tan(math.radians(59)), 0)]))
        else:
            g = box(L - prof, 0, L, r)
            if a.chanfrein_entree:
                c = a.chanfrein_entree
                g = g.union(Polygon([(L, 0), (L, r + c), (L - c, r), (L - c, 0)]))
            if not deb and a.fond_conique:
                g = g.union(Polygon([(L - prof, 0), (L - prof, r), (L - prof - r / math.tan(math.radians(59)), 0)]))
        morceaux.append(g)
        infos.append((a, r, prof, deb, filet))
    return (unary_union(morceaux).buffer(0) if morceaux else Polygon()), infos


def _sommets(poly):
    """Sommets (x, y>0) du contour d'un polygone, colinéaires exclus."""
    pts = []
    for p in _polys(poly):
        for ring in [p.exterior] + list(p.interiors):
            cs = list(ring.coords)[:-1]
            n = len(cs)
            for i in range(n):
                a, b, c = cs[i - 1], cs[i], cs[(i + 1) % n]
                cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                if abs(cross) > 1e-9 and b[1] > EPS:
                    pts.append((round(b[0], 6), round(b[1], 6)))
    return sorted(set(pts))


def _segments(poly, exclure_axe=True):
    segs = []
    for p in _polys(poly):
        for ring in [p.exterior] + list(p.interiors):
            cs = list(ring.coords)
            for a, b in zip(cs, cs[1:]):
                if exclure_axe and abs(a[1]) < EPS and abs(b[1]) < EPS:
                    continue
                if math.dist(a, b) > EPS:
                    segs.append((a, b))
    return segs


def construire(spec: SpecPiece) -> Dessin:
    rv = spec.revolution
    avert: list[str] = []
    ext, places, L = _profil_ext(rv, avert)
    alez, infos_al = _profil_alesages(rv, L, avert)
    rmax = max(max(ra, rb) for _, _, _, ra, rb in places)
    coupe = not alez.is_empty
    solide = ext.difference(alez).buffer(0) if coupe else ext

    vp = Vue("principale", "principale")
    vp.bbox = (0, -rmax, L, rmax)

    # trous radiaux (axe perpendiculaire au plan de la vue)
    radiaux = []
    for pr_ in rv.percages_radiaux:
        filet = None
        if pr_.taraudage:
            try:
                filet = info_filetage(pr_.taraudage)
            except ValueError as ex:
                avert.append(str(ex))
        d = filet["percage"] if filet else pr_.diametre
        radiaux.append((pr_, d, filet))

    if coupe:
        sect = solide
        for pr_, d, filet in radiaux:
            sect = sect.difference(SPoint(pr_.position, 0).buffer(d / 2, quad_segs=24))
        for p in _polys(sect):
            vp.geom.append(Hachure([tuple(c) for c in p.exterior.coords], [[tuple(c) for c in r.coords] for r in p.interiors]))
        # demi-vue supérieure en coupe : contour de la section
        for a, b in _segments(sect):
            vp.geom.append(Ligne(a[0], a[1], b[0], b[1]))
        # arêtes vues au fond des alésages
        for (x, y) in _sommets(alez):
            if 0 < x < L:
                vp.geom.append(Ligne(x, 0, x, y))
        # demi-vue inférieure extérieure
        for a, b in _segments(ext):
            vp.geom.append(Ligne(a[0], -a[1], b[0], -b[1]))
        for (x, y) in _sommets(ext):
            vp.geom.append(Ligne(x, 0, x, -y))
        # taraudages intérieurs : trait fin au Ø nominal
        for a, r, prof, deb, filet in infos_al:
            if filet:
                pf = prof if not a.profondeur or a.taraudage and deb else prof
                rn = filet["diametre"] / 2
                if a.cote == "gauche":
                    vp.geom.append(Ligne(0, rn, pf, rn, "fin"))
                    if not deb:
                        vp.geom.append(Ligne(pf, r, pf, rn))
                else:
                    vp.geom.append(Ligne(L - pf, rn, L, rn, "fin"))
                    if not deb:
                        vp.geom.append(Ligne(L - pf, r, L - pf, rn))
    else:
        for a, b in _segments(ext):
            vp.geom.append(Ligne(a[0], a[1], b[0], b[1]))
            vp.geom.append(Ligne(a[0], -a[1], b[0], -b[1]))
        for (x, y) in _sommets(ext):
            vp.geom.append(Ligne(x, -y, x, y))
    vp.geom.append(Ligne(0, 0, L, 0, "axe"))

    # filetages extérieurs
    reperes_libres = iter([l for l in LETTRES])
    elements: list[LigneTable] = []
    ajust = []

    def lettre(rep=""):
        return rep or next(reperes_libres)

    for i, (t, xa, xb, ra, rb) in enumerate(places):
        if t.filetage:
            try:
                f = info_filetage(t.filetage)
            except ValueError as ex:
                avert.append(str(ex))
                continue
            lf = min(t.longueur_filetage or t.longueur, t.longueur)
            x1_, x2_ = (xb - lf, xb) if t.filetage_depuis == "droite" else (xa, xa + lf)
            rmin = (f["diametre"] - 1.2269 * f["pas"]) / 2
            vp.geom.append(Ligne(x1_, -rmin, x2_, -rmin, "fin"))
            vp.geom.append(Ligne(x1_, rmin, x2_, rmin, "fin" if not coupe else "fin"))
            xlim = x1_ if t.filetage_depuis == "droite" else x2_
            if lf < t.longueur - EPS:
                vp.geom.append(Ligne(xlim, -ra, xlim, ra))
            if abs(f["diametre"] - t.diametre) > 0.3:
                avert.append(f"Tronçon {i + 1} : Ø {t.diametre} différent du Ø nominal du filetage {t.filetage}")

    # perçages radiaux
    for pr_, d, filet in radiaux:
        rep = lettre(pr_.repere)
        vp.geom.append(Cercle(pr_.position, 0, d / 2))
        if filet:
            vp.geom.append(Arc(pr_.position, 0, filet["diametre"] / 2, 100, 370, "fin"))
        vp.geom.append(Axes(pr_.position, 0, (filet["diametre"] if filet else d) / 2))
        vp.cotes.append(Repere(pr_.position, 0, rep, (filet["diametre"] if filet else d) / 2, 135))
        if filet:
            txt = f"{pr_.taraudage} " + ("débouchant" if pr_.traversant else f"prof. {fmt(pr_.profondeur or 0)}")
            txt += f" (perçage Ø{fmt(filet['percage'])})"
        else:
            tl = texte_tol(tol_depuis(pr_.tolerance, pr_.diametre, avert))
            txt = f"Ø{fmt(pr_.diametre)}" + (f" {tl}" if tl else "") + (" débouchant" if pr_.traversant else f" prof. {fmt(pr_.profondeur or 0)}")
        elements.append(LigneTable(rep, "1", "Perçage radial " + txt + f", axe à X={fmt(pr_.position)}"))

    # méplats (face vers l'observateur) : demi-vue inférieure
    for m in rv.meplats:
        rep = lettre(m.repere)
        r_loc = _rayon_en(places, m.position + m.longueur / 2)
        if m.distance_axe >= r_loc:
            avert.append(f"Méplat {rep} : distance à l'axe {m.distance_axe} ≥ rayon {r_loc}")
            continue
        w = math.sqrt(r_loc ** 2 - m.distance_axe ** 2)
        xa, xb = m.position, m.position + m.longueur
        y_hi = 0 if coupe else w
        vp.geom += [Ligne(xa, -w, xb, -w), Ligne(xa, -w, xa, y_hi), Ligne(xb, -w, xb, y_hi)]
        if not coupe:
            vp.geom.append(Ligne(xa, w, xb, w))
        vp.geom += [Ligne(xa, -w, xb, y_hi, "fin"), Ligne(xa, y_hi, xb, -w, "fin")]
        vp.cotes.append(Repere((xa + xb) / 2, -w, rep, 0, -60))
        txt = (f"2 méplats, surplat {fmt(2 * m.distance_axe)}" if m.nombre == 2 else f"Méplat à {fmt(m.distance_axe)} de l'axe")
        elements.append(LigneTable(rep, str(m.nombre), f"{txt}, long. {fmt(m.longueur)} depuis X={fmt(m.position)}"))

    # rainures de clavette (face vers l'observateur)
    for rc in rv.rainures_clavette:
        rep = lettre(rc.repere)
        b2 = rc.largeur / 2
        xa, xb = rc.position, rc.position + rc.longueur
        if rc.forme == "fermee":
            xa2, xb2 = xa + b2, xb - b2
            if coupe:
                vp.geom += [Ligne(xa2, -b2, xb2, -b2), Arc(xa2, 0, b2, 180, 270), Arc(xb2, 0, b2, 270, 360)]
            else:
                vp.geom += [Ligne(xa2, -b2, xb2, -b2), Ligne(xa2, b2, xb2, b2), Arc(xa2, 0, b2, 90, 270), Arc(xb2, 0, b2, 270, 90)]
        else:
            y_hi = 0 if coupe else b2
            vp.geom += [Ligne(xa, -b2, xb, -b2), Ligne(xa, -b2, xa, y_hi), Ligne(xb, -b2, xb, y_hi)]
            if not coupe:
                vp.geom.append(Ligne(xa, b2, xb, b2))
        vp.cotes.append(Repere((xa + xb) / 2, -b2, rep, 0.01, -90))
        tl = tol_depuis(rc.tolerance_largeur, rc.largeur, avert, "largeur clavette")
        if tl:
            ajust.append((f"Rainure clavette {rep} larg. {fmt(rc.largeur)}", texte_tol(tl), tl.sup, tl.inf, rc.largeur))
        r_loc = _rayon_en(places, (xa + xb) / 2)
        elements.append(LigneTable(rep, "1", f"Rainure de clavette {fmt(rc.largeur)}{(' ' + texte_tol(tl)) if tl else ''} x {fmt(rc.longueur)}"
                                              f" {'fermée' if rc.forme == 'fermee' else 'débouchante'}, prof. {fmt(rc.profondeur)}"
                                              f" (cote sur fond {fmt(2 * r_loc - rc.profondeur)}), depuis X={fmt(xa)}"))

    # gorges
    for g in rv.gorges:
        rep = lettre(g.repere)
        vp.cotes.append(Repere(g.position + g.largeur / 2, -g.diametre_fond / 2, rep, 0, -90))
        tl_d = texte_tol(tol_depuis(g.tolerance_diametre, g.diametre_fond, avert))
        tl_l = texte_tol(tol_depuis(g.tolerance_largeur, g.largeur, avert))
        elements.append(LigneTable(rep, "1", f"Gorge largeur {fmt(g.largeur)}{(' ' + tl_l) if tl_l else ''}, "
                                              f"Ø fond {fmt(g.diametre_fond)}{(' ' + tl_d) if tl_d else ''}, flanc gauche à X={fmt(g.position)}"))
        for nom, val, tt in (("Gorge " + rep + " larg.", g.largeur, g.tolerance_largeur), ("Gorge " + rep + " Ø fond", g.diametre_fond, g.tolerance_diametre)):
            tl = tol_depuis(tt, val, None)
            if tl:
                ajust.append((f"{nom} {fmt(val)}", texte_tol(tl), tl.sup, tl.inf, val))

    # ---------------------------------------------------------------- cotation
    # intervalles en X déjà occupés (trous radiaux, gorges, clavettes, cotes d'alésage)
    occupes = [pr_.position for pr_, _, _ in radiaux] + [g.position + g.largeur / 2 for g in rv.gorges]
    intervalles = [(pr_.position - d / 2 - 0.8, pr_.position + d / 2 + 0.8) for pr_, d, _ in radiaux]
    intervalles += [(g.position - 0.5, g.position + g.largeur + 0.5) for g in rv.gorges]
    intervalles += [(rc.position - 1, rc.position + rc.longueur + 1) for rc in rv.rainures_clavette]
    # alésages : demi-cotes + profondeurs
    rang_haut = 1
    for k, (a, r, prof, deb, filet) in enumerate(infos_al):
        # zone propre de l'alésage (non recouverte par un alésage plus grand du même côté)
        plus_grands = [p for (b, rr, p, _, _) in infos_al if b.cote == a.cote and rr > r + EPS]
        debut = max(plus_grands) if plus_grands else 0.0
        if a.cote == "gauche":
            xm = (debut + prof) / 2
        else:
            xm = L - (debut + prof) / 2
        occupes.append(xm)
        intervalles.append((xm - 4.5, xm + 0.8))
        if filet:
            texte = a.taraudage + ("" if deb else f" prof. {fmt(prof)}")
            vp.cotes.append(CoteLineaire((xm, -filet["diametre"] / 2), (xm, filet["diametre"] / 2), "v", texte, None, position=xm, demi=True))
        else:
            tl = tol_depuis(a.tolerance_diametre, a.diametre, avert, f"Ø alésage {a.diametre}")
            if tl:
                ajust.append((f"Ø{fmt(a.diametre)} alésage", texte_tol(tl), tl.sup, tl.inf, a.diametre))
            vp.cotes.append(CoteLineaire((xm, -r), (xm, r), "v", f"Ø{fmt(a.diametre)}", tl, position=xm, demi=True))
        if not deb:
            tlp = tol_depuis(a.tolerance_profondeur, prof, avert, "prof. alésage")
            if tlp:
                ajust.append((f"Prof. alésage Ø{fmt(a.diametre)} {fmt(prof)}", texte_tol(tlp), tlp.sup, tlp.inf, prof))
            if a.cote == "gauche":
                vp.cotes.append(CoteLineaire((0, r), (prof, r), "h", fmt(prof), tlp, bord="haut", rang=rang_haut))
            else:
                vp.cotes.append(CoteLineaire((L - prof, r), (L, r), "h", fmt(prof), tlp, bord="haut", rang=rang_haut))
            rang_haut += 1
        if a.chanfrein_entree:
            c = a.chanfrein_entree
            xc = c / 2 if a.cote == "gauche" else L - c / 2
            vp.cotes.append(Fleche(xc, r + c / 2, f"{fmt(c)}x45°", 165 if a.cote == "gauche" else 15, 7))

    # diamètres extérieurs
    chanfreins_inter: dict[float, list] = {}
    prec = None
    for i, (t, xa, xb, ra, rb) in enumerate(places):
        tl = tol_depuis(t.tolerance_diametre, t.diametre, avert, f"Ø tronçon {i + 1}")
        if tl:
            ajust.append((f"Ø{fmt(t.diametre)} (tronçon {i + 1})", texte_tol(tl), tl.sup, tl.inf, t.diametre))
        tll = tol_depuis(t.tolerance_longueur, t.longueur, avert, f"long. tronçon {i + 1}")
        if tll:
            ajust.append((f"Long. {fmt(t.longueur)} (tronçon {i + 1})", texte_tol(tll), tll.sup, tll.inf, t.longueur))
        meme = prec is not None and abs(prec[0] - ra) < EPS and not t.diametre_fin and not prec[1] and not t.filetage and not t.tolerance_diametre
        prec = (rb, bool(t.diametre_fin))
        if meme:
            continue
        lg = xb - xa
        cands = [xa + lg * f for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88)]

        def gene(c):
            # texte à gauche de la ligne de cote (≈ 4,5 mm), ligne elle-même
            a0, a1 = c - 4.5, c + 0.8
            return sum(max(0.0, min(a1, i1) - max(a0, i0)) for i0, i1 in intervalles)

        xm = min(cands, key=lambda c: (round(gene(c), 2), abs(c - (xa + xb) / 2)))
        occupes.append(xm)
        intervalles.append((xm - 4.5, xm + 0.8))
        if t.diametre_fin:
            dx = min(2.0, (xb - xa) / 4)
            vp.cotes.append(CoteLineaire((xa + dx, -ra), (xa + dx, ra), "v", f"Ø{fmt(t.diametre)}", tl, position=xa + dx))
            vp.cotes.append(CoteLineaire((xb - dx, -rb), (xb - dx, rb), "v", f"Ø{fmt(t.diametre_fin)}", None, position=xb - dx))
        else:
            texte = t.filetage if t.filetage else f"Ø{fmt(t.diametre)}"
            vp.cotes.append(CoteLineaire((xm, -ra), (xm, ra), "v", texte, None if t.filetage else tl, position=xm))
        for cote_ch, c in (("g", t.chanfrein_gauche), ("d", t.chanfrein_droite)):
            if not c:
                continue
            extremite = (cote_ch == "g" and i == 0) or (cote_ch == "d" and i == len(places) - 1)
            px = xa + c / 2 if cote_ch == "g" else xb - c / 2
            py = -((ra if cote_ch == "g" else rb) - c / 2)
            if extremite:
                vp.cotes.append(Fleche(px, py, f"{fmt(c)}x45°", -160 if cote_ch == "g" else -20, 7))
            else:
                chanfreins_inter.setdefault(c, []).append((px, py))

    for c, pts in chanfreins_inter.items():
        rep = lettre()
        for (px, py) in pts:
            vp.cotes.append(Repere(px, py, rep, 0.01, -90))
        elements.append(LigneTable(rep, str(len(pts)), f"Chanfrein {fmt(c)}x45°"))

    # longueurs
    r_first = places[0][3]
    r_last = places[-1][4]
    vp.cotes.append(CoteLineaire((0, r_first), (L, r_last), "h", fmt(L), None, bord="haut", rang=0))
    tol_chaine = any(t.tolerance_longueur for t, *_ in places)
    if rv.cotation_longueurs == "chaine" or tol_chaine:
        for i, (t, xa, xb, ra, rb) in enumerate(places):
            if len(places) == 1:
                break
            tll = tol_depuis(t.tolerance_longueur, t.longueur, None)
            vp.cotes.append(CoteLineaire((xa, -ra), (xb, -rb), "h", fmt(t.longueur), tll, bord="bas", rang=0))
    else:
        items = {0.0: (0.0, 0.0, (0.0, -r_first))}
        for (t, xa, xb, ra, rb) in places[:-1]:
            items[round(xb, 3)] = (xb, xb, (xb, -max(rb, _rayon_en(places, xb + 1e-3))))
        for g in rv.gorges:
            for xg in (g.position, g.position + g.largeur):
                items.setdefault(round(xg, 3), (xg, xg, (xg, -g.diametre_fond / 2)))
        for pr_, d, f in radiaux:
            items.setdefault(round(pr_.position, 3), (pr_.position, pr_.position, (pr_.position, -d / 2)))
        for m in rv.meplats:
            for xm_ in (m.position, m.position + m.longueur):
                items.setdefault(round(xm_, 3), (xm_, xm_, (xm_, -_rayon_en(places, xm_))))
        for rc in rv.rainures_clavette:
            for xm_ in (rc.position, rc.position + rc.longueur):
                items.setdefault(round(xm_, 3), (xm_, xm_, (xm_, -rc.largeur / 2)))
        for (t, xa, xb, ra, rb) in places:
            if t.filetage and t.longueur_filetage and t.longueur_filetage < t.longueur - EPS:
                xl = xb - t.longueur_filetage if t.filetage_depuis == "droite" else xa + t.longueur_filetage
                items.setdefault(round(xl, 3), (xl, xl, (xl, -ra)))
        items.pop(round(L, 3), None)
        if len(items) > 1:
            vp.cotes.append(CoteOrdonnee("x", "bas", 0.0, sorted(items.values())))

    vues = [vp]

    # ---------------------------------------------------------------- vue de droite (depuis la gauche)
    if rv.percages_axiaux or rv.meplats:
        vr = Vue("droite", "droite")
        vr.bbox = (-rmax, -rmax, rmax, rmax)
        rayons = {}
        for (x, y) in _sommets(ext):
            vis = _visible_depuis_gauche(solide, x, y)
            rayons[round(y, 4)] = rayons.get(round(y, 4), False) or vis
        for (x, y) in _sommets(alez):
            vis = _visible_depuis_gauche(solide, x, y)
            rayons[round(y, 4)] = rayons.get(round(y, 4), False) or vis
        for r_, vis in rayons.items():
            vr.geom.append(Cercle(0, 0, r_, "visible" if vis else "cache"))
        vr.geom.append(Axes(0, 0, rmax, 3))
        for m in rv.meplats:
            r_loc = _rayon_en(places, m.position + m.longueur / 2)
            if m.distance_axe < r_loc:
                w = math.sqrt(r_loc ** 2 - m.distance_axe ** 2)
                vr.geom.append(Ligne(m.distance_axe, -w, m.distance_axe, w))
                if m.nombre == 2:
                    vr.geom.append(Ligne(-m.distance_axe, -w, -m.distance_axe, w))
        for pa in rv.percages_axiaux:
            rep = lettre(pa.repere)
            filet = None
            if pa.taraudage:
                try:
                    filet = info_filetage(pa.taraudage)
                except ValueError as ex:
                    avert.append(str(ex))
            d = filet["percage"] if filet else pa.diametre
            trait = "visible" if pa.face == "gauche" else "cache"
            n = max(1, pa.nombre)
            if pa.rayon > 0 and n > 1:
                vr.geom.append(Cercle(0, 0, pa.rayon, "axe"))
            for k in range(n):
                ang = math.radians(pa.angle_depart + k * 360 / n)
                cx, cy = pa.rayon * math.cos(ang), pa.rayon * math.sin(ang)
                vr.geom.append(Cercle(cx, cy, d / 2, trait))
                if filet:
                    vr.geom.append(Arc(cx, cy, filet["diametre"] / 2, 100, 370, "fin" if trait == "visible" else "cache"))
                vr.geom.append(Axes(cx, cy, (filet["diametre"] if filet else d) / 2))
                vr.cotes.append(Repere(cx, cy, rep, (filet["diametre"] if filet else d) / 2))
            prof_txt = "débouchant" if pa.profondeur is None else f"prof. {fmt(pa.profondeur)}"
            if filet:
                pf = pa.profondeur_filet or pa.profondeur
                txt = f"{pa.taraudage} " + (f"prof. {fmt(pf)}" if pf else "débouchant")
                if pa.profondeur is None and pf:
                    txt += f" (perçage Ø{fmt(filet['percage'])} prof. {fmt(profondeur_percage_borgne(pf, filet['pas']))})"
                else:
                    txt += f" (perçage Ø{fmt(filet['percage'])} {prof_txt})"
            else:
                tl = texte_tol(tol_depuis(pa.tolerance, pa.diametre, avert))
                txt = f"Ø{fmt(pa.diametre)}" + (f" {tl}" if tl else "") + " " + prof_txt
            if pa.rayon > 0:
                txt += f", sur Ø{fmt(2 * pa.rayon)}" + (f" à {fmt(360 / n)}°" if n > 1 else "") + f" (1er à {fmt(pa.angle_depart)}°)"
            txt += f", face {pa.face}"
            elements.append(LigneTable(rep, str(n), txt))
        vues.append(vr)
    else:
        for pa in rv.percages_axiaux:
            pass

    # ---------------------------------------------------------------- volume (Pappus)
    def vol_rev(g):
        return sum(2 * math.pi * p.area * p.centroid.y for p in _polys(g))

    vol = vol_rev(solide)
    for pr_, d, f in radiaux:
        r_loc = _rayon_en(places, pr_.position)
        lg = 2 * r_loc if pr_.traversant else (pr_.profondeur or 0)
        vol -= math.pi * (d / 2) ** 2 * lg
    for pa in rv.percages_axiaux:
        d = pa.diametre * 0.85 if pa.taraudage else pa.diametre
        lg = pa.profondeur or L
        vol -= max(1, pa.nombre) * math.pi * (d / 2) ** 2 * lg
    for rc in rv.rainures_clavette:
        vol -= rc.largeur * rc.longueur * rc.profondeur * (0.95 if rc.forme == "fermee" else 1.0)
    for m in rv.meplats:
        r_loc = _rayon_en(places, m.position + m.longueur / 2)
        if m.distance_axe < r_loc:
            th = 2 * math.acos(m.distance_axe / r_loc)
            seg = r_loc ** 2 / 2 * (th - math.sin(th))
            vol -= m.nombre * seg * m.longueur
    return Dessin(vues, elements, ajust, None, max(vol, 0), avert)


def _rayon_en(places, x):
    for (t, xa, xb, ra, rb) in places:
        if xa - EPS <= x <= xb + EPS:
            if xb - xa < EPS:
                return ra
            return ra + (rb - ra) * (x - xa) / (xb - xa)
    return places[-1][4]


def _visible_depuis_gauche(solide, x, y):
    if x <= EPS:
        return True
    for dy in (1e-3, -1e-3):
        ray = LineString([(x - 1e-3, y + dy), (-1, y + dy)])
        inter = ray.intersection(solide.buffer(-1e-5))
        if inter.is_empty or inter.length < 1e-4:
            return True
    return False
