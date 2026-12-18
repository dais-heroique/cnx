"""Mise en page du plan de fabrication : format, échelle, vues, cotation, cartouche, tableaux."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..normes.matieres import trouver_matiere
from ..normes.tolerances import parse_classe_iso2768
from ..spec import SpecPiece
from .entites import (
    Arc, Axes, CoteLineaire, CoteOrdonnee, Cercle, Dessin, Fleche, Hachure, Ligne, Polyligne, Repere, TexteVue, Tol, Vue,
)
from .format import fmt, fmt_ecart, texte_tol
from .toile import Toile, couper, largeur_texte

FORMATS = {"A4": (297.0, 210.0), "A3": (420.0, 297.0)}
ECHELLES = [(10, "10:1"), (5, "5:1"), (2, "2:1"), (1, "1:1"), (0.5, "1:2"), (0.2, "1:5"), (0.1, "1:10"),
            (0.05, "1:20"), (0.02, "1:50"), (0.01, "1:100")]
H_TXT = 3.0  # hauteur des textes de cote
H_ORD = 2.7  # hauteur des textes d'ordonnées
ECART_COTE = 8.0
PAS_RANG = 7.0
CARTOUCHE_L, CARTOUCHE_H = 180.0, 56.0


# ============================================================================ outils
@dataclass
class Placee:
    vue: Vue
    s: float
    ox: float = 0.0
    oy: float = 0.0
    bbox: tuple = (0, 0, 1, 1)

    def T(self, x, y):
        b = self.bbox
        return (self.ox + (x - b[0]) * self.s, self.oy + (y - b[1]) * self.s)

    @property
    def x0(self):
        return self.ox

    @property
    def y0(self):
        return self.oy

    @property
    def x1(self):
        return self.ox + (self.bbox[2] - self.bbox[0]) * self.s

    @property
    def y1(self):
        return self.oy + (self.bbox[3] - self.bbox[1]) * self.s


def _texte_cote(texte: str, tol: Tol | None) -> tuple[str, str | None, str | None]:
    """(texte principal, écart sup, écart inf) — écarts None si inline."""
    if tol is None:
        return texte, None, None
    if tol.iso:
        return f"{texte} {tol.iso}", None, None
    if abs(tol.sup + tol.inf) < 1e-9 and tol.sup > 0:
        return f"{texte} ±{fmt(tol.sup)}", None, None
    return texte, fmt_ecart(tol.sup), fmt_ecart(tol.inf)


def _largeur_cote(texte, tol, h=H_TXT):
    main, up, lo = _texte_cote(texte, tol)
    w = largeur_texte(main, h)
    if up is not None:
        w += 0.6 + max(largeur_texte(up, h * 0.65), largeur_texte(lo, h * 0.65))
    return w


def _debord_haut(vue: Vue, s: float) -> float:
    """Hauteur (mm feuille) dont les textes de cotes verticales internes dépassent au-dessus de la vue."""
    bx0, by0, bx1, by1 = vue.calc_bbox()
    deb = 0.0
    for c in vue.cotes:
        if isinstance(c, CoteLineaire) and not c.bord and c.orientation == "v":
            ya, yb = sorted((c.p1[1], c.p2[1]))
            span = (yb - ya) * s
            if c.demi:
                span = span / 2 + 4
            w = _largeur_cote(c.texte, c.tol)
            limite = span - 3 if c.demi else span
            if w + 2 > limite:
                deb = max(deb, (yb - by1) * s + w + 4.5)
    return deb


def _marges(vue: Vue, s: float) -> dict:
    m = {"haut": 3.0, "bas": 3.0, "gauche": 3.0, "droite": 3.0}
    bx0, by0, bx1, by1 = vue.calc_bbox()
    deb = _debord_haut(vue, s)
    m["haut"] = max(m["haut"], deb + 2)
    for c in vue.cotes:
        if isinstance(c, CoteLineaire) and c.bord:
            extra = deb if c.bord == "haut" else 0.0
            m[c.bord] = max(m[c.bord], extra + ECART_COTE + PAS_RANG * c.rang + H_TXT + 2.5)
            # texte d'une petite cote rejeté à l'extérieur
            span = (abs(c.p2[0] - c.p1[0]) if c.orientation == "h" else abs(c.p2[1] - c.p1[1])) * s
            if span < _largeur_cote(c.texte, c.tol) + 3:
                cote = "droite" if c.orientation == "h" else "haut"
                m[cote] = max(m[cote], _largeur_cote(c.texte, c.tol) + 6)
        elif isinstance(c, CoteLineaire):
            if c.orientation == "v":
                span = abs(c.p2[1] - c.p1[1]) * s
                if c.demi:
                    span = span / 2 + 4
                w = _largeur_cote(c.texte, c.tol)
                if w + 2 > span:
                    m["haut"] = max(m["haut"], (w + 4) - span / 2 + 2)
        elif isinstance(c, CoteOrdonnee):
            wmax = max((largeur_texte(fmt(v), H_ORD) for v, _, _ in c.items), default=5)
            m[c.bord] = max(m[c.bord], 3 + 3 + wmax + 2)
        elif isinstance(c, Fleche):
            a = math.radians(c.angle)
            ex = (c.x - bx0) * s + c.longueur * math.cos(a)
            ey = (c.y - by0) * s + c.longueur * math.sin(a)
            w = largeur_texte(c.texte, H_TXT) + 4
            if math.cos(a) >= 0:
                m["droite"] = max(m["droite"], ex + w - (bx1 - bx0) * s)
            else:
                m["gauche"] = max(m["gauche"], -(ex - w))
            m["haut"] = max(m["haut"], ey + H_TXT + 1.5 - (by1 - by0) * s)
            m["bas"] = max(m["bas"], -(ey - 1.5))
        elif isinstance(c, Repere):
            m = {k: max(v, 6.0) for k, v in m.items()}
    return m


# ============================================================================ rendu des annotations
def _dessiner_geom(t: Toile, p: Placee):
    s = p.s
    for e in p.vue.geom:
        if isinstance(e, Hachure):
            t.hachures([p.T(*q) for q in e.contour], [[p.T(*q) for q in r] for r in e.trous], e.angle, e.pas)
    for e in p.vue.geom:
        if isinstance(e, Ligne):
            (x1, y1), (x2, y2) = p.T(e.x1, e.y1), p.T(e.x2, e.y2)
            if e.trait == "axe":
                d = math.hypot(x2 - x1, y2 - y1) or 1
                ux, uy = (x2 - x1) / d, (y2 - y1) / d
                x1, y1, x2, y2 = x1 - ux * 2.5, y1 - uy * 2.5, x2 + ux * 2.5, y2 + uy * 2.5
            t.ligne(x1, y1, x2, y2, e.trait)
        elif isinstance(e, Cercle):
            cx, cy = p.T(e.cx, e.cy)
            r = e.r * s
            if r < 0.05:
                continue
            trait = e.trait
            if trait == "axe" and r < 4:
                trait = "fin"
            t.cercle(cx, cy, r, trait)
        elif isinstance(e, Arc):
            cx, cy = p.T(e.cx, e.cy)
            t.arc(cx, cy, e.r * s, e.a0, e.a1, e.trait)
        elif isinstance(e, Polyligne):
            t.polyligne([p.T(*q) for q in e.pts], e.ferme, e.trait)
        elif isinstance(e, Axes):
            cx, cy = p.T(e.cx, e.cy)
            r = e.r * s + e.depasse
            trait = "axe" if e.r * s > 3 else "fin"
            t.ligne(cx - r, cy, cx + r, cy, trait)
            t.ligne(cx, cy - r, cx, cy + r, trait)


def _texte_groupe(t: Toile, x, y, angle, texte, tol, ancre="c", h=H_TXT):
    """Texte de cote avec écarts superposés, ligne de base en (x,y), orienté selon angle (0 ou 90)."""
    main, up, lo = _texte_cote(texte, tol)
    wm = largeur_texte(main, h)
    wt = _largeur_cote(texte, tol, h)
    if ancre == "c":
        start = -wt / 2
    elif ancre == "d":
        start = -wt
    else:
        start = 0.0
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)

    def P(u, v):
        return (x + u * ca - v * sa, y + u * sa + v * ca)

    t.remplir([P(start - 0.4, -h * 0.32), P(start + wt + 0.4, -h * 0.32), P(start + wt + 0.4, h * 1.12),
               P(start - 0.4, h * 1.12)], gris=1.0)
    t.c.setFillGray(0)
    t.texte(*P(start, 0), main, h, "g", angle)
    if up is not None:
        hs = h * 0.65
        t.texte(*P(start + wm + 0.6, h * 0.5), up, hs, "g", angle)
        t.texte(*P(start + wm + 0.6, -h * 0.15), lo, hs, "g", angle)


def _cote_lineaire(t: Toile, p: Placee, c: CoteLineaire):
    (x1, y1), (x2, y2) = p.T(*c.p1), p.T(*c.p2)
    wtxt = _largeur_cote(c.texte, c.tol)
    if c.orientation == "h":
        if c.bord == "haut":
            yd = p.y1 + _debord_haut(p.vue, p.s) + ECART_COTE + PAS_RANG * c.rang
        elif c.bord == "bas":
            yd = p.y0 - ECART_COTE - PAS_RANG * c.rang
        else:
            yd = p.T(0, c.position if c.position is not None else c.p1[1])[1]
        for (xe, ye) in ((x1, y1), (x2, y2)):
            if abs(ye - yd) > 0.5:
                sg = 1 if yd > ye else -1
                t.ligne(xe, ye + 0.8 * sg, xe, yd + 2.0 * sg, "fin")
        xa, xb = min(x1, x2), max(x1, x2)
        span = xb - xa
        if span >= 7:
            t.ligne(xa, yd, xb, yd, "fin")
            t.fleche(xa, yd, 180)
            t.fleche(xb, yd, 0)
        else:
            t.ligne(xa - 5, yd, xb + 5, yd, "fin")
            t.fleche(xa, yd, 0)
            t.fleche(xb, yd, 180)
        if wtxt + 2 <= span:
            _texte_groupe(t, (xa + xb) / 2, yd + 0.9, 0, c.texte, c.tol)
        else:
            _texte_groupe(t, xb + 6, yd + 0.9, 0, c.texte, c.tol, ancre="g")
    else:
        if c.bord == "droite":
            xd = p.x1 + ECART_COTE + PAS_RANG * c.rang
        elif c.bord == "gauche":
            xd = p.x0 - ECART_COTE - PAS_RANG * c.rang
        else:
            xd = p.T(c.position if c.position is not None else c.p1[0], 0)[0]
        ya, yb = min(y1, y2), max(y1, y2)
        if c.demi:
            ym = (ya + yb) / 2
            t.ligne(xd, ym - 4, xd, yb, "fin")
            t.fleche(xd, yb, 90)
            span = yb - ym + 4
            if wtxt + 2 <= span - 3:
                _texte_groupe(t, xd - 0.9, (ym + yb) / 2 + 1, 90, c.texte, c.tol)
            else:
                t.ligne(xd, yb, xd, yb + wtxt + 3, "fin")
                _texte_groupe(t, xd - 0.9, yb + 1.5, 90, c.texte, c.tol, ancre="g")
            return
        for (xe, ye) in ((x1, y1), (x2, y2)):
            if abs(xe - xd) > 0.5:
                sg = 1 if xd > xe else -1
                t.ligne(xe + 0.8 * sg, ye, xd + 2.0 * sg, ye, "fin")
        span = yb - ya
        if span >= 7:
            t.ligne(xd, ya, xd, yb, "fin")
            t.fleche(xd, ya, 270)
            t.fleche(xd, yb, 90)
        else:
            t.ligne(xd, ya - 5, xd, yb + 5, "fin")
            t.fleche(xd, ya, 90)
            t.fleche(xd, yb, 270)
        if wtxt + 2 <= span:
            _texte_groupe(t, xd - 0.9, (ya + yb) / 2, 90, c.texte, c.tol)
        else:
            t.ligne(xd, yb, xd, yb + wtxt + 4, "fin")
            _texte_groupe(t, xd - 0.9, yb + 2, 90, c.texte, c.tol, ancre="g")


def _etaler(pos: list[float], ecart: float) -> list[float]:
    """Écarte des positions 1D triées pour garantir un écart minimal (relaxation)."""
    out = list(pos)
    for _ in range(200):
        bouge = False
        for i in range(1, len(out)):
            d = out[i] - out[i - 1]
            if d < ecart - 1e-6:
                corr = (ecart - d) / 2
                out[i - 1] -= corr
                out[i] += corr
                bouge = True
        if not bouge:
            break
    return out


def _cote_ordonnee(t: Toile, p: Placee, c: CoteOrdonnee):
    items = sorted(c.items, key=lambda it: it[1])
    if not items:
        return
    gap = H_ORD + 0.9
    if c.axe == "x":
        xs = [p.T(it[1], 0)[0] for it in items]
        xt = _etaler(xs, gap)
        if c.bord == "bas":
            yb = p.y0 - 3.0
            sg = -1
        else:
            yb = p.y1 + 3.0
            sg = 1
        for (val, coord, att), x, xtx in zip(items, xs, xt):
            ax, ay = p.T(*att)
            t.ligne(x, ay + 0.8 * sg, x, yb, "fin")
            t.ligne(x, yb, xtx, yb + 2.5 * sg, "fin")
            t.ligne(xtx, yb + 2.5 * sg, xtx, yb + 3.5 * sg, "fin")
            if c.bord == "bas":
                t.texte(xtx + H_ORD * 0.36, yb - 4.2, fmt(val), H_ORD, "d", 90)
            else:
                t.texte(xtx + H_ORD * 0.36, yb + 4.2, fmt(val), H_ORD, "g", 90)
        # repère d'origine
        ox, _ = p.T(items[0][1], 0)
        t.cercle(ox, yb, 0.8, "fin")
    else:
        ys = [p.T(0, it[1])[1] for it in items]
        yt = _etaler(ys, gap)
        if c.bord == "gauche":
            xb = p.x0 - 3.0
            sg = -1
        else:
            xb = p.x1 + 3.0
            sg = 1
        for (val, coord, att), y, ytx in zip(items, ys, yt):
            ax, ay = p.T(*att)
            t.ligne(ax + 0.8 * sg, y, xb, y, "fin")
            t.ligne(xb, y, xb + 2.5 * sg, ytx, "fin")
            t.ligne(xb + 2.5 * sg, ytx, xb + 3.5 * sg, ytx, "fin")
            if c.bord == "gauche":
                t.texte(xb - 4.2, ytx - H_ORD * 0.36, fmt(val), H_ORD, "d")
            else:
                t.texte(xb + 4.2, ytx - H_ORD * 0.36, fmt(val), H_ORD, "g")
        _, oy = p.T(0, items[0][1])
        t.cercle(xb, oy, 0.8, "fin")


def _obstacles(p: Placee):
    obs = []
    for e in p.vue.geom:
        if isinstance(e, Cercle) and e.trait != "axe":
            cx, cy = p.T(e.cx, e.cy)
            obs.append((cx, cy, e.r * p.s))
    return obs


def _repere(t: Toile, p: Placee, r: Repere, places: list, obstacles: list):
    x, y = p.T(r.x, r.y)
    if r.r <= 0:
        cx, cy = x, y
    else:
        d = r.r * p.s + 3.2
        meilleur = None
        for k, ang in enumerate([r.angle, 45, 135, -45, -135, 90, -90, 0, 180]):
            a = math.radians(ang)
            qx, qy = x + d * math.cos(a), y + d * math.sin(a)
            score = k * 0.05
            for (ox, oy, orr) in obstacles:
                if abs(ox - x) < 1e-6 and abs(oy - y) < 1e-6:
                    continue
                dd = math.hypot(qx - ox, qy - oy) - (orr + 2.3)
                if dd < 0:
                    score += 10 - dd
            for (ox, oy) in places:
                dd = math.hypot(qx - ox, qy - oy) - 4.6
                if dd < 0:
                    score += 20 - dd
            if not (p.x0 - 1 <= qx <= p.x1 + 1 and p.y0 - 1 <= qy <= p.y1 + 1):
                score += 3
            if meilleur is None or score < meilleur[0]:
                meilleur = (score, qx, qy)
        _, cx, cy = meilleur
    places.append((cx, cy))
    t.c.setFillGray(1)
    t.c.circle(cx * 72 / 25.4, cy * 72 / 25.4, 2.1 * 72 / 25.4, stroke=0, fill=1)
    t.c.setFillGray(0)
    t.cercle(cx, cy, 2.1, "fin")
    t.texte(cx, cy - 1.05, r.texte, 2.2 if len(r.texte) < 2 else 1.7, "c", gras=True)


def _fleche(t: Toile, p: Placee, f: Fleche):
    x, y = p.T(f.x, f.y)
    a = math.radians(f.angle)
    ex, ey = x + f.longueur * math.cos(a), y + f.longueur * math.sin(a)
    t.ligne(x, y, ex, ey, "fin")
    t.fleche(x, y, f.angle + 180)
    sens = 1 if math.cos(a) >= 0 else -1
    w = largeur_texte(f.texte, H_TXT)
    t.ligne(ex, ey, ex + sens * (w + 1.5), ey, "fin")
    t.texte(ex + sens * 0.75, ey + 0.8, f.texte, H_TXT, "g" if sens > 0 else "d")


def _annotations(t: Toile, p: Placee):
    for c in p.vue.cotes:
        if isinstance(c, CoteLineaire):
            _cote_lineaire(t, p, c)
        elif isinstance(c, CoteOrdonnee):
            _cote_ordonnee(t, p, c)
        elif isinstance(c, Fleche):
            _fleche(t, p, c)
        elif isinstance(c, TexteVue):
            x, y = p.T(c.x, c.y)
            t.texte(x, y, c.texte, c.taille, c.ancre)
    places, obstacles = [], _obstacles(p)
    for c in p.vue.cotes:  # repères au-dessus du reste
        if isinstance(c, Repere):
            _repere(t, p, c, places, obstacles)


# ============================================================================ symboles
def symbole_rugosite(t: Toile, x, y, ra_txt: str, h=3.0):
    """Symbole d'état de surface « enlèvement de matière exigé » + valeur, pointe en (x,y)."""
    h1 = h * 1.4
    xa, ya = x - h1 * math.tan(math.radians(30)), y + h1
    xb, yb = x + 2 * h1 * math.tan(math.radians(30)), y + 2 * h1
    t.ligne(xa, ya, x, y, "fin")
    t.ligne(x, y, xb, yb, "fin")
    t.ligne(xa, ya, x + h1 * math.tan(math.radians(30)), ya, "fin")
    w = largeur_texte(ra_txt, h * 0.9)
    t.ligne(xb, yb, xb + w + 1.5, yb, "fin")
    t.texte(xb + 0.8, yb - h * 0.9 - 0.7, ra_txt, h * 0.9)
    return xb + w + 2


def symbole_projection_e(t: Toile, x, y, h=6.0):
    """Symbole de projection européenne (méthode E), coin inférieur gauche en (x,y)."""
    d1, d2, lg = h * 0.5, h, h * 1.1
    cy = y + h / 2
    t.polyligne([(x, cy - d1 / 2), (x + lg, cy - d2 / 2), (x + lg, cy + d2 / 2), (x, cy + d1 / 2)], True, "fin")
    t.ligne(x - 1, cy, x + lg + 1, cy, "axe")
    cx = x + lg + 2.5 + d2 / 2
    t.cercle(cx, cy, d2 / 2, "fin")
    t.cercle(cx, cy, d1 / 2, "fin")
    t.ligne(cx - d2 / 2 - 1, cy, cx + d2 / 2 + 1, cy, "axe")
    t.ligne(cx, cy - d2 / 2 - 1, cx, cy + d2 / 2 + 1, "axe")


def symbole_gdt(t: Toile, typ: str, cx, cy, h=4.0):
    r = h / 2
    if typ == "rectitude":
        t.ligne(cx - r, cy, cx + r, cy, "fin")
    elif typ == "planeite":
        t.polyligne([(cx - r, cy - r * 0.5), (cx + r * 0.5, cy - r * 0.5), (cx + r, cy + r * 0.5), (cx - r * 0.5, cy + r * 0.5)], True, "fin")
    elif typ == "circularite":
        t.cercle(cx, cy, r * 0.75, "fin")
    elif typ == "cylindricite":
        t.cercle(cx, cy, r * 0.55, "fin")
        t.ligne(cx - r * 0.95, cy - r * 0.9, cx - r * 0.15, cy + r * 0.9, "fin")
        t.ligne(cx + r * 0.15, cy - r * 0.9, cx + r * 0.95, cy + r * 0.9, "fin")
    elif typ == "forme_ligne":
        t.arc(cx, cy - r * 0.4, r * 0.8, 0, 180, "fin")
    elif typ == "forme_surface":
        t.arc(cx, cy - r * 0.4, r * 0.8, 0, 180, "fin")
        t.ligne(cx - r * 0.8, cy - r * 0.4, cx + r * 0.8, cy - r * 0.4, "fin")
    elif typ == "parallelisme":
        t.ligne(cx - r * 0.8, cy - r * 0.8, cx - r * 0.1, cy + r * 0.8, "fin")
        t.ligne(cx + r * 0.1, cy - r * 0.8, cx + r * 0.8, cy + r * 0.8, "fin")
    elif typ == "perpendicularite":
        t.ligne(cx - r * 0.8, cy - r * 0.7, cx + r * 0.8, cy - r * 0.7, "fin")
        t.ligne(cx, cy - r * 0.7, cx, cy + r * 0.8, "fin")
    elif typ == "inclinaison":
        t.ligne(cx - r * 0.8, cy - r * 0.7, cx + r * 0.8, cy - r * 0.7, "fin")
        t.ligne(cx - r * 0.8, cy - r * 0.7, cx + r * 0.6, cy + r * 0.8, "fin")
    elif typ == "position":
        t.cercle(cx, cy, r * 0.5, "fin")
        t.ligne(cx - r * 0.85, cy, cx + r * 0.85, cy, "fin")
        t.ligne(cx, cy - r * 0.85, cx, cy + r * 0.85, "fin")
    elif typ in ("coaxialite", "concentricite"):
        t.cercle(cx, cy, r * 0.75, "fin")
        t.cercle(cx, cy, r * 0.4, "fin")
    elif typ == "symetrie":
        t.ligne(cx - r * 0.85, cy, cx + r * 0.85, cy, "fin")
        t.ligne(cx - r * 0.5, cy + r * 0.5, cx + r * 0.5, cy + r * 0.5, "fin")
        t.ligne(cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy - r * 0.5, "fin")
    elif typ == "battement_simple":
        t.ligne(cx - r * 0.5, cy - r * 0.8, cx + r * 0.4, cy + r * 0.7, "fin")
        t.fleche(cx + r * 0.5, cy + r * 0.85, 59, 1.5, 0.45)
    elif typ == "battement_total":
        t.ligne(cx - r * 0.8, cy - r * 0.8, cx - r * 0.1, cy + r * 0.6, "fin")
        t.ligne(cx + r * 0.1, cy - r * 0.8, cx + r * 0.8, cy + r * 0.6, "fin")
        t.ligne(cx - r * 0.8, cy - r * 0.8, cx + r * 0.1, cy - r * 0.8, "fin")
        t.fleche(cx - r * 0.05, cy + r * 0.75, 63, 1.4, 0.4)
        t.fleche(cx + r * 0.85, cy + r * 0.75, 63, 1.4, 0.4)


# ============================================================================ blocs de texte
@dataclass
class Bloc:
    titre: str
    hauteur: float
    dessiner: object  # fn(t, x, y_haut, largeur)


def _bloc_table(titre, entetes, ratios, lignes, largeur, h=2.3) -> Bloc:
    cols = [largeur * r / sum(ratios) for r in ratios]
    lh = h * 1.45
    rows = []
    for ligne in lignes:
        cells = []
        for v, cw in zip(ligne, cols):
            hc = h
            mots = str(v).split() or [""]
            while max(largeur_texte(m, hc) for m in mots) > cw - 1.6 and hc > 1.4:
                hc -= 0.1
            cells.append((couper(str(v), hc, cw - 1.6), hc))
        n = max(len(c[0]) for c in cells)
        rows.append((cells, n * lh + 1.2))
    h_titre = h * 1.9
    h_ent = (lh + 1.0) if entetes else 0
    total = h_titre + h_ent + sum(r[1] for r in rows)

    def dessiner(t: Toile, x, ytop, larg):
        y = ytop
        t.rect_plein(x, y - h_titre, larg, h_titre, 0.85)
        t.rect(x, y - h_titre, larg, h_titre)
        t.texte(x + 1.5, y - h_titre + (h_titre - h) / 2, titre, h, gras=True)
        y -= h_titre
        if entetes:
            xc = x
            t.rect_plein(x, y - h_ent, larg, h_ent, 0.95)
            for e_, cw in zip(entetes, cols):
                t.rect(xc, y - h_ent, cw, h_ent)
                t.texte(xc + 0.8, y - h_ent + 1.1, e_, h * 0.9, gras=True)
                xc += cw
            y -= h_ent
        for cells, rh in rows:
            xc = x
            for (lines_, hc), cw in zip(cells, cols):
                t.rect(xc, y - rh, cw, rh)
                for k, ln in enumerate(lines_):
                    t.texte(xc + 0.8, y - 0.6 - h - k * lh, ln, hc)
                xc += cw
            y -= rh

    return Bloc(titre, total, dessiner)


def _bloc_notes(titre, notes: list[str], largeur, h=2.5) -> Bloc:
    lh = h * 1.45
    lignes = []
    for i, n in enumerate(notes, 1):
        prefixe = f"{i}. "
        wpre = largeur_texte(prefixe, h)
        sous = couper(n, h, largeur - wpre - 2)
        for k, s in enumerate(sous):
            lignes.append((prefixe if k == 0 else "", s, wpre))
    h_titre = h * 1.8
    total = h_titre + len(lignes) * lh + 1.5

    def dessiner(t: Toile, x, ytop, larg):
        t.texte(x, ytop - h_titre + 0.8, titre, h, gras=True)
        y = ytop - h_titre - h
        for pre, s, wpre in lignes:
            if pre:
                t.texte(x, y, pre, h)
            t.texte(x + wpre, y, s, h)
            y -= lh

    return Bloc(titre, total, dessiner)


def _bloc_gdt(spec: SpecPiece, largeur, h=2.5) -> Bloc | None:
    if not spec.tolerances_geometriques and not spec.references:
        return None
    ch = 5.0
    lignes_h = []
    for tg in spec.tolerances_geometriques:
        lignes_h.append(len(couper("-> " + tg.element, h, largeur * 0.45)) * h * 1.45)
    total = h * 1.9 + sum(max(ch + 1.5, lh + 1) for lh in lignes_h) + len(spec.references) * h * 1.6 + 2

    def dessiner(t: Toile, x, ytop, larg):
        h_titre = h * 1.9
        t.rect_plein(x, ytop - h_titre, larg, h_titre, 0.85)
        t.rect(x, ytop - h_titre, larg, h_titre)
        t.texte(x + 1.5, ytop - h_titre + (h_titre - h) / 2, "TOLÉRANCES GÉOMÉTRIQUES", h, gras=True)
        y = ytop - h_titre - 1.5
        for tg, lh in zip(spec.tolerances_geometriques, lignes_h):
            rowh = max(ch + 1.5, lh + 1)
            yb = y - ch
            xc = x + 1
            t.rect(xc, yb, ch, ch, "fin")
            symbole_gdt(t, tg.type, xc + ch / 2, yb + ch / 2, 3.6)
            xc += ch
            val = ("Ø" if tg.diametrale else "") + fmt(tg.valeur)
            wv = largeur_texte(val, 2.6) + 2.4
            t.rect(xc, yb, wv, ch, "fin")
            t.texte(xc + 1.2, yb + 1.3, val, 2.6)
            xc += wv
            for ref in tg.references:
                wr = max(ch, largeur_texte(ref, 2.6) + 2.4)
                t.rect(xc, yb, wr, ch, "fin")
                t.texte(xc + wr / 2, yb + 1.3, ref, 2.6, "c")
                xc += wr
            for k, ln in enumerate(couper("-> " + tg.element, h, larg - (xc - x) - 3)):
                t.texte(xc + 2, yb + 1.3 - k * h * 1.45, ln, h)
            y -= rowh
        for ref in spec.references:
            y -= h * 1.6
            t.rect(x + 1, y - 0.6, 4.2, 4.2, "fin")
            t.texte(x + 3.1, y + 0.4, ref.lettre, 2.6, "c", gras=True)
            t.texte(x + 7, y + 0.4, f": {ref.element}", h)

    return Bloc("gdt", total, dessiner)


# ============================================================================ cartouche
def _cartouche(t: Toile, spec: SpecPiece, x, y, echelle_txt, format_txt, masse_kg):
    ca = spec.cartouche
    W = CARTOUCHE_L
    rows = [  # (hauteur, [(largeur, libellé, valeur, taille)])
        (8, [(40, "Dessiné par", ca.dessine_par, 2.5), (28, "Date", ca.date, 2.5), (34, "Vérifié par", ca.verifie_par, 2.5),
             (22, "Échelle", echelle_txt, 3.0), (16, "Format", format_txt, 2.8), (14, "Feuille", "1/1", 2.6), (26, "", "", 0)]),
        (8, [(72, "Matière", (spec.matiere.designation + (f" {spec.matiere.etat}" if spec.matiere.etat else "")), 2.8),
             (30, "Masse", (f"~ {fmt(masse_kg, 3)} kg" if masse_kg else "-"), 2.6),
             (22, "Quantité", str(ca.quantite) if ca.quantite else "-", 2.6),
             (56, "Tolérances générales", spec.tolerance_generale or "-", 2.6)]),
        (8, [(124, "Traitement(s)", " + ".join(tr.description for tr in spec.traitements) or "Aucun", 2.6),
             (56, "État de surface général", "", 0)]),
        (8, [(60, "Client", ca.client, 2.8), (82, "Réf. plan client", ca.reference_client, 2.8), (38, "Indice client", ca.indice_client, 2.8)]),
        (12, [(124, "Désignation", ca.designation, 4.2), (38, "Réf. interne", ca.reference_interne, 3.0), (18, "Indice", ca.indice, 4.0)]),
        (12, [(60, "", ca.societe or "", 3.5),
              (120, "", "PLAN DE FABRICATION - repris du plan client " + (ca.reference_client or "") +
               (f" ind. {ca.indice_client}" if ca.indice_client else ""), 2.6)]),
    ]
    yc = y
    t.rect(x, y, W, CARTOUCHE_H, "cadre")
    for hrow, cells in rows:
        xc = x
        for (w, lib, val, taille) in cells:
            t.rect(xc, yc, w, hrow, "table")
            if lib:
                t.texte(xc + 0.8, yc + hrow - 2.0, lib, 1.6, gris=0.35)
            if val and taille:
                v = str(val)
                tl = taille
                gras = lib == "Désignation"
                while largeur_texte(v, tl, gras) > w - 2 and tl > 1.6:
                    tl -= 0.2
                if largeur_texte(v, tl, gras) > w - 2:
                    lignes = couper(v, tl, w - 2, gras)[:2]
                    for k, ln in enumerate(lignes):
                        t.texte(xc + 1, yc + hrow - 4.0 - k * tl * 1.3, ln, tl, gras=gras)
                else:
                    ybase = yc + (hrow - tl) / 2 - (0.6 if lib else 0)
                    t.texte(xc + 1, ybase, v, tl, gras=(lib == "Désignation"))
            xc += w
        yc += hrow
    # symbole de projection
    symbole_projection_e(t, x + W - 22, y + 1.2, 5.6)
    # état de surface
    ra = spec.etat_surface.ra_general
    xs, ys = x + 124 + 3, y + 16 + 0.6
    if ra:
        xe = symbole_rugosite(t, xs + 2, ys, f"Ra {fmt(ra)}", 1.5)
        if spec.etat_surface.ra_specifiques:
            autres = " ".join(f"Ra {fmt(v)}" for v in sorted(set(spec.etat_surface.ra_specifiques)))
            t.texte(xe + 0.8, ys + 1.0, f"( {autres} )", 1.9)
    else:
        t.texte(xs, ys + 1.2, "-", 2.6)


# ============================================================================ mise en page
def _notes_generales(spec: SpecPiece, dessin: Dessin) -> list[str]:
    notes = []
    tg = spec.tolerance_generale or "ISO 2768-mK"
    notes.append(f"Tolérances générales non indiquées : {tg}. Cotes en mm.")
    if spec.aretes:
        notes.append(spec.aretes)
    for tr in spec.traitements:
        n = f"Traitement : {tr.description}"
        details = []
        if tr.norme:
            details.append(f"selon {tr.norme}")
        if tr.epaisseur_um:
            details.append(f"épaisseur {fmt(tr.epaisseur_um)} µm")
        if tr.couleur and tr.couleur.lower() not in tr.description.lower():
            details.append(f"teinte {tr.couleur}")
        if tr.durete and tr.durete not in tr.description:
            details.append(f"dureté {tr.durete}")
        if tr.zone:
            details.append(tr.zone)
        if details:
            n += " (" + ", ".join(details) + ")"
        notes.append(n)
    if spec.matiere.certificat:
        notes.append(f"Matière : certificat {spec.matiere.certificat}.")
    if spec.matiere.brut:
        notes.append(f"Brut conseillé : {spec.matiere.brut}.")
    notes += spec.notes
    return notes


def _tableaux(spec: SpecPiece, dessin: Dessin, largeur: float) -> list[Bloc]:
    blocs = []
    if dessin.elements:
        blocs.append(_bloc_table("ÉLÉMENTS", ["Rep.", "Qté", "Désignation"], [1.1, 1.0, 9],
                                 [(e.repere, e.quantite, e.designation) for e in dessin.elements], largeur))
    if dessin.ajustements:
        lignes = []
        for lib, tol, sup, inf, nom in dessin.ajustements:
            ecarts = f"{fmt_ecart(sup)} / {fmt_ecart(inf)}"
            tt = tol if tol.startswith(("±", "+", "-", "0")) else f"{tol} ({ecarts})"
            lignes.append((lib, tt, fmt(nom + inf), fmt(nom + sup)))
        blocs.append(_bloc_table("COTES TOLÉRANCÉES", ["Cote", "Tolérance", "Mini", "Maxi"],
                                 [3.6, 3.4, 1.5, 1.5], lignes, largeur))
    g = _bloc_gdt(spec, largeur)
    if g:
        blocs.append(g)
    if spec.angles:
        lignes = [(a.libelle, fmt(a.valeur) + "°", a.tolerance or "-", a.mesure or "-") for a in spec.angles]
        blocs.append(_bloc_table("ANGLES", ["Où", "Valeur", "Tol.", "Entre"], [4.2, 1.5, 1.4, 3.6], lignes, largeur))
    if spec.cotes_particulieres:
        from .format import tol_depuis
        lignes = []
        for cp in spec.cotes_particulieres:
            tl = tol_depuis(cp.tolerance, cp.valeur, None)
            mini = fmt(cp.valeur + tl.inf) if tl else "-"
            maxi = fmt(cp.valeur + tl.sup) if tl else "-"
            lignes.append((cp.libelle, fmt(cp.valeur), cp.tolerance or "-", mini, maxi))
        blocs.append(_bloc_table("COTES PARTICULIÈRES", ["Désignation", "Nominal", "Tol.", "Mini", "Maxi"],
                                 [5, 1.6, 1.6, 1.6, 1.6], lignes, largeur))
    return blocs


@dataclass
class Zone:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return self.y1 - self.y0


def _zones(fmt_nom: str, colonne: float):
    W, H = FORMATS[fmt_nom]
    cadre = Zone(20, 10, W - 10, H - 10)
    cart = Zone(cadre.x1 - CARTOUCHE_L, cadre.y0, cadre.x1, cadre.y0 + CARTOUCHE_H)
    haut_bas = cart.y1 + 2
    col = Zone(cadre.x1 - colonne, haut_bas, cadre.x1 - 1, cadre.y1 - 1) if colonne else None
    vues = Zone(cadre.x0 + 1, haut_bas, (col.x0 - 3) if col else cadre.x1 - 1, cadre.y1 - 1)
    notes = Zone(cadre.x0 + 2, cadre.y0 + 1, cart.x0 - 3, cart.y1)
    return cadre, cart, col, vues, notes


def _essai_echelle(vues: dict[str, Vue], s: float, zone: Zone, gap=7.0):
    vp, vd, vr = vues.get("principale"), vues.get("dessous"), vues.get("droite")
    mp = _marges(vp, s)
    md = _marges(vd, s) if vd else None
    mr = _marges(vr, s) if vr else None
    b = vp.calc_bbox()
    wp, hp = (b[2] - b[0]) * s, (b[3] - b[1]) * s
    gauche = max(mp["gauche"], md["gauche"] if md else 0)
    droite = max(mp["droite"], md["droite"] if md else 0)
    haut = max(mp["haut"], mr["haut"] if mr else 0)
    bas = max(mp["bas"], mr["bas"] if mr else 0)
    tw = gauche + wp + droite
    th = haut + hp + bas
    if vr:
        br = vr.calc_bbox()
        tw += gap + mr["gauche"] + (br[2] - br[0]) * s + mr["droite"]
    if vd:
        bd = vd.calc_bbox()
        th += gap + md["haut"] + (bd[3] - bd[1]) * s + md["bas"]
    ok = tw <= zone.w and th <= zone.h
    return ok, dict(mp=mp, md=md, mr=mr, gauche=gauche, droite=droite, haut=haut, bas=bas, tw=tw, th=th, wp=wp, hp=hp)


def _meilleure_echelle(vues, zone):
    for s, lib in ECHELLES:
        ok, info = _essai_echelle(vues, s, zone)
        if ok:
            return s, lib, info
    s, lib = ECHELLES[-1]
    return s, lib, _essai_echelle(vues, s, zone)[1]


def rendre_pdf(spec: SpecPiece, dessin: Dessin, sortie, iso: list | None = None) -> dict:
    """Met en page et écrit le PDF. 'iso' : liste de polylignes 2D (vue isométrique) optionnelle."""
    from . import format as F
    F.SEP["dec"] = spec.separateur_decimal
    vues = {v.role: v for v in dessin.vues}
    notes = _notes_generales(spec, dessin)

    choix = []
    formats = [spec.format_plan] if spec.format_plan != "auto" else ["A4", "A3"]
    for nom in formats:
        colw = {"A4": 90.0, "A3": 116.0}[nom]
        _, _, col, zv, zn = _zones(nom, colw)
        blocs = _tableaux(spec, dessin, colw - 1)
        bloc_notes = _bloc_notes("NOTES", notes, zn.w)
        h_col = sum(b.hauteur + 3 for b in blocs)
        notes_dans_col = bloc_notes.hauteur > zn.h
        if notes_dans_col:
            bloc_notes = _bloc_notes("NOTES", notes, colw - 1)
            h_col += bloc_notes.hauteur + 3
        if not blocs and not notes_dans_col:
            col = None
            _, _, col, zv, zn = _zones(nom, 0)
        tient_col = (col is None) or h_col <= col.h
        s, lib, info = _meilleure_echelle(vues, zv)
        choix.append(dict(nom=nom, colw=colw if col else 0, s=s, lib=lib, info=info, tient_col=tient_col,
                          blocs=blocs, bloc_notes=bloc_notes, notes_dans_col=notes_dans_col))
    retenu = choix[0]
    if len(choix) == 2:
        a4, a3 = choix
        b = vues["principale"].calc_bbox()
        taille_a4 = max(b[2] - b[0], b[3] - b[1]) * a4["s"]
        if not a4["tient_col"] or not a4["info"] or (a3["s"] > a4["s"] and taille_a4 < 120) or a4["s"] < a3["s"] / 2.1:
            retenu = a3
        else:
            retenu = a4
    nom = retenu["nom"]
    W, H = FORMATS[nom]
    cadre, cart, col, zv, zn = _zones(nom, retenu["colw"])
    s, lib, info = retenu["s"], retenu["lib"], retenu["info"]

    t = Toile(sortie, W, H, titre=f"{spec.cartouche.designation} - {spec.cartouche.reference_client}",
              auteur=spec.cartouche.dessine_par, sujet="Plan de fabrication")
    # cadre + repères de centrage
    t.rect(cadre.x0, cadre.y0, cadre.w, cadre.h, "cadre")
    for (xa, ya, xb, yb) in ((W / 2, cadre.y0, W / 2, cadre.y0 - 5), (W / 2, cadre.y1, W / 2, cadre.y1 + 5),
                             (cadre.x0, H / 2, cadre.x0 - 5, H / 2), (cadre.x1, H / 2, cadre.x1 + 5, H / 2)):
        t.ligne(xa, ya, xb, yb, "cadre")

    # --------------------------------------------------------------- placement des vues
    vp, vd, vr = vues.get("principale"), vues.get("dessous"), vues.get("droite")
    a_iso = bool(iso)
    off_x = 0 if a_iso else max(0, (zv.w - info["tw"]) / 2)
    off_y = 0 if a_iso else max(0, (zv.h - info["th"]) / 2) * 0.6
    P = {}
    bp = vp.calc_bbox()
    pp = Placee(vp, s, bbox=bp)
    pp.ox = zv.x0 + off_x + info["gauche"]
    pp.oy = zv.y1 - off_y - info["haut"] - info["hp"]
    P["principale"] = pp
    bas_bloc_principal = pp.oy - info["bas"]
    droite_col1 = pp.x1 + info["droite"]
    if vd:
        bd = vd.calc_bbox()
        pd = Placee(vd, s, bbox=bd)
        pd.ox = pp.ox + (bd[0] - bp[0]) * s
        pd.oy = bas_bloc_principal - 7.0 - info["md"]["haut"] - (bd[3] - bd[1]) * s
        P["dessous"] = pd
    if vr:
        br = vr.calc_bbox()
        pr = Placee(vr, s, bbox=br)
        pr.ox = droite_col1 + 7.0 + info["mr"]["gauche"]
        pr.oy = pp.oy + (br[1] - bp[1]) * s
        P["droite"] = pr
    for p in P.values():
        _dessiner_geom(t, p)
    for p in P.values():
        _annotations(t, p)
    if vp.titre:
        t.texte((pp.x0 + pp.x1) / 2, pp.y1 + info["haut"] - 3, vp.titre, 2.5, "c")

    # --------------------------------------------------------------- vue isométrique
    if a_iso:
        bloc_droite = (P["droite"].x1 + info["mr"]["droite"]) if vr else droite_col1
        bloc_bas = (P["dessous"].y0 - info["md"]["bas"]) if vd else bas_bloc_principal
        candidats = [
            Zone(droite_col1 + 6, zv.y0, zv.x1, (P["droite"].y0 - info["mr"]["bas"] - 4) if vr else bas_bloc_principal - 4),
            Zone(bloc_droite + 6, zv.y0, zv.x1, zv.y1),
            Zone(zv.x0, zv.y0, zv.x1, bloc_bas - 4),
        ]
        if col:  # place libre sous les tableaux de la colonne de droite
            blocs_c = ([retenu["bloc_notes"]] if retenu["notes_dans_col"] else []) + retenu["blocs"]
            bas_tableaux = col.y1 - sum(b.hauteur + 3 for b in blocs_c)
            haut_iso = min(bas_tableaux - 4, (P["droite"].y0 - info["mr"]["bas"] - 4) if vr else bas_tableaux - 4)
            candidats.append(Zone(max(droite_col1, bloc_droite if vr else droite_col1) + 6, zv.y0, col.x1, haut_iso))
        candidats = [z for z in candidats if z.w > 30 and z.h > 30]
        if candidats:
            z = max(candidats, key=lambda z: min(z.w, z.h * 1.2))
            xs = [q[0] for pl in iso for q in pl]
            ys = [q[1] for pl in iso for q in pl]
            if xs:
                bw, bh = (max(xs) - min(xs)) or 1, (max(ys) - min(ys)) or 1
                si = min((z.w - 8) / bw, (z.h - 10) / bh, s * 1.2)
                cx = z.x0 + (z.w - bw * si) / 2
                cy = z.y0 + (z.h - 6 - bh * si) / 2
                for pl in iso:
                    t.polyligne([(cx + (q[0] - min(xs)) * si, cy + (q[1] - min(ys)) * si) for q in pl], False, "fin")
                t.texte(cx + bw * si / 2, cy + bh * si + 3, "Vue isométrique (échelle libre)", 2.2, "c", gris=0.3)

    # --------------------------------------------------------------- notes et tableaux
    if retenu["notes_dans_col"]:
        blocs_col = [retenu["bloc_notes"]] + retenu["blocs"]
    else:
        blocs_col = retenu["blocs"]
        retenu["bloc_notes"].dessiner(t, zn.x0, zn.y1 - 1, zn.w)
    if col:
        y = col.y1
        for b in blocs_col:
            b.dessiner(t, col.x0, y, col.w)
            y -= b.hauteur + 3

    # --------------------------------------------------------------- cartouche
    masse = dessin.masse_kg
    _cartouche(t, spec, cart.x0, cart.y0, lib, nom, masse)
    t.texte(cadre.x0 + 1, cadre.y0 - 4.5, "Document généré automatiquement - à vérifier avant lancement en fabrication.", 1.8, gris=0.4)
    t.enregistrer()
    return {"format": nom, "echelle": lib, "facteur_echelle": s, "masse_kg": masse}


def calculer_masse(spec: SpecPiece, dessin: Dessin) -> float | None:
    m = trouver_matiere(spec.matiere.designation)
    if not m or not dessin.volume_mm3:
        return None
    return dessin.volume_mm3 * m.densite / 1e6


__all__ = ["rendre_pdf", "calculer_masse", "parse_classe_iso2768", "texte_tol"]
