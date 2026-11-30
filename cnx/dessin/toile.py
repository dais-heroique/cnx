"""Surcouche reportlab travaillant en millimètres (origine en bas à gauche)."""

from __future__ import annotations

import math
import os

import reportlab
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

MM = 72.0 / 25.4

_FONTS_DIR = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
POLICE, POLICE_GRAS = "Helvetica", "Helvetica-Bold"
try:
    pdfmetrics.registerFont(TTFont("CnxSans", os.path.join(_FONTS_DIR, "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("CnxSans-Bold", os.path.join(_FONTS_DIR, "VeraBd.ttf")))
    POLICE, POLICE_GRAS = "CnxSans", "CnxSans-Bold"
except Exception:  # pragma: no cover - repli sur Helvetica
    pass

_GLYPHES = None
_REMPLACEMENTS = {
    "−": "-", "–": "-", "—": "-", "≥": ">=", "≤": "<=", "→": "->", "←": "<-", "≈": "~", "⌀": "Ø",
    "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...", "•": "-", " ": " ", " ": " ", "✓": "v",
}


def san(s: str) -> str:
    """Remplace les caractères absents de la police."""
    global _GLYPHES
    if _GLYPHES is None:
        try:
            face = pdfmetrics.getFont(POLICE).face
            _GLYPHES = set(face.charToGlyph.keys())
        except Exception:
            _GLYPHES = set(range(32, 256))
    out = []
    for ch in str(s):
        if ord(ch) in _GLYPHES:
            out.append(ch)
        else:
            out.append(_REMPLACEMENTS.get(ch, "?" if ord(ch) > 255 else ch))
    return "".join(out)


STYLES = {
    "visible": (0.5, None),
    "fin": (0.25, None),
    "cache": (0.3, (2.5, 1.0)),
    "axe": (0.25, (7.0, 1.0, 1.0, 1.0)),
    "cadre": (0.7, None),
    "table": (0.35, None),
    "fort": (0.5, None),
}


def _pt(taille: float) -> float:
    """Corps (points) donnant une hauteur de majuscule de 'taille' mm."""
    return taille * MM / 0.72


def largeur_texte(s: str, taille: float, gras: bool = False) -> float:
    return pdfmetrics.stringWidth(san(s), POLICE_GRAS if gras else POLICE, _pt(taille)) / MM


def couper(s: str, taille: float, largeur: float, gras: bool = False) -> list[str]:
    lignes = []
    for para in str(s).split("\n"):
        lignes += simpleSplit(san(para), POLICE_GRAS if gras else POLICE, _pt(taille), largeur * MM) or [""]
    return lignes


class Toile:
    def __init__(self, sortie, largeur_mm: float, hauteur_mm: float, titre: str = "", auteur: str = "", sujet: str = ""):
        self.c = rl_canvas.Canvas(sortie, pagesize=(largeur_mm * MM, hauteur_mm * MM), pageCompression=1)
        self.c.setTitle(san(titre))
        self.c.setAuthor(san(auteur))
        self.c.setSubject(san(sujet))
        self.c.setCreator("CNX - reprise de plans")
        self.c.setLineCap(1)
        self.c.setLineJoin(1)
        self._style = None

    # ------------------------------------------------------------ style
    def style(self, trait: str):
        if self._style == trait:
            return
        w, dash = STYLES.get(trait, STYLES["visible"])
        self.c.setLineWidth(w * MM)
        if dash:
            self.c.setDash([d * MM for d in dash], 0)
        else:
            self.c.setDash([], 0)
        self._style = trait

    # ------------------------------------------------------------ primitives
    def ligne(self, x1, y1, x2, y2, trait="visible"):
        self.style(trait)
        self.c.line(x1 * MM, y1 * MM, x2 * MM, y2 * MM)

    def polyligne(self, pts, ferme=False, trait="visible"):
        if len(pts) < 2:
            return
        self.style(trait)
        p = self.c.beginPath()
        p.moveTo(pts[0][0] * MM, pts[0][1] * MM)
        for x, y in pts[1:]:
            p.lineTo(x * MM, y * MM)
        if ferme:
            p.close()
        self.c.drawPath(p, stroke=1, fill=0)

    def cercle(self, cx, cy, r, trait="visible"):
        self.style(trait)
        self.c.circle(cx * MM, cy * MM, r * MM, stroke=1, fill=0)

    def arc(self, cx, cy, r, a0, a1, trait="visible"):
        self.style(trait)
        ext = (a1 - a0) % 360 or 360
        p = self.c.beginPath()
        p.arc((cx - r) * MM, (cy - r) * MM, (cx + r) * MM, (cy + r) * MM, startAng=a0, extent=ext)
        self.c.drawPath(p, stroke=1, fill=0)

    def rect(self, x, y, w, h, trait="table"):
        self.style(trait)
        self.c.rect(x * MM, y * MM, w * MM, h * MM, stroke=1, fill=0)

    def remplir(self, pts, gris=0.0):
        self.c.setFillGray(gris)
        p = self.c.beginPath()
        p.moveTo(pts[0][0] * MM, pts[0][1] * MM)
        for x, y in pts[1:]:
            p.lineTo(x * MM, y * MM)
        p.close()
        self.c.drawPath(p, stroke=0, fill=1)

    def rect_plein(self, x, y, w, h, gris=0.9):
        self.c.setFillGray(gris)
        self.c.rect(x * MM, y * MM, w * MM, h * MM, stroke=0, fill=1)
        self.c.setFillGray(0)

    def fleche(self, x, y, ang_deg, longueur=2.6, demi_largeur=0.5):
        """Pointe de flèche pleine dont la pointe est en (x,y), orientée selon ang_deg."""
        a = math.radians(ang_deg)
        bx, by = x - longueur * math.cos(a), y - longueur * math.sin(a)
        nx, ny = -math.sin(a) * demi_largeur, math.cos(a) * demi_largeur
        self.remplir([(x, y), (bx + nx, by + ny), (bx - nx, by - ny)])

    def texte(self, x, y, s, taille=3.0, ancre="g", angle=0.0, gras=False, gris=0.0):
        s = san(s)
        self.c.setFillGray(gris)
        self.c.setFont(POLICE_GRAS if gras else POLICE, _pt(taille))
        if angle:
            self.c.saveState()
            self.c.translate(x * MM, y * MM)
            self.c.rotate(angle)
            x0, y0 = 0, 0
        else:
            x0, y0 = x * MM, y * MM
        if ancre == "c":
            self.c.drawCentredString(x0, y0, s)
        elif ancre == "d":
            self.c.drawRightString(x0, y0, s)
        else:
            self.c.drawString(x0, y0, s)
        if angle:
            self.c.restoreState()
        self.c.setFillGray(0)

    def hachures(self, contour, trous, angle=45.0, pas=2.5):
        if len(contour) < 3:
            return
        self.c.saveState()
        p = self.c.beginPath()
        for ring in [contour] + list(trous):
            p.moveTo(ring[0][0] * MM, ring[0][1] * MM)
            for x, y in ring[1:]:
                p.lineTo(x * MM, y * MM)
            p.close()
        self.c.clipPath(p, stroke=0, fill=0, fillMode=rl_canvas.FILL_EVEN_ODD)
        self._style = None
        self.style("fin")
        xs = [q[0] for q in contour]
        ys = [q[1] for q in contour]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        a = math.radians(angle)
        d = (x1 - x0) + (y1 - y0)
        # lignes de direction (cos a, sin a), espacées perpendiculairement de 'pas'
        nx, ny = -math.sin(a), math.cos(a)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        k = int(d / pas) + 2
        for i in range(-k, k + 1):
            ox, oy = cx + nx * i * pas, cy + ny * i * pas
            self.c.line((ox - math.cos(a) * d) * MM, (oy - math.sin(a) * d) * MM,
                        (ox + math.cos(a) * d) * MM, (oy + math.sin(a) * d) * MM)
        self.c.restoreState()
        self._style = None

    def enregistrer(self):
        self.c.showPage()
        self.c.save()
