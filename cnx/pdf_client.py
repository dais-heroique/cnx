"""Lecture d'un plan client PDF : texte positionné, rendu en images, détections automatiques."""

from __future__ import annotations

import re

from .normes.matieres import chercher_matieres_dans_texte
from .normes.traitements import detecter_traitements

FORMATS_ISO = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "A1": (594, 841), "A0": (841, 1189)}

MOTS_CARTOUCHE = [
    "désignation", "designation", "matière", "matiere", "material", "client", "plan", "drawing", "dwg", "n°",
    "rev", "indice", "échelle", "echelle", "scale", "date", "dessiné", "drawn", "vérifié", "checked", "masse",
    "weight", "traitement", "treatment", "finish", "finition", "tolérance", "tolerance", "format", "quantité", "qty",
]


def _pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:  # anciennes versions
        import fitz
        return fitz


def _format_page(w_mm, h_mm):
    a, b = sorted((w_mm, h_mm))
    for nom, (fa, fb) in FORMATS_ISO.items():
        if abs(a - fa) < 8 and abs(b - fb) < 8:
            return nom + (" paysage" if w_mm > h_mm else " portrait")
    return f"{w_mm:.0f}x{h_mm:.0f} mm"


def detecter(texte: str) -> dict:
    """Détections par expressions régulières sur le texte brut du plan."""
    t = texte.replace("⌀", "Ø").replace("⌀", "Ø")
    res = {}
    res["matieres"] = [m.to_dict() for m in chercher_matieres_dans_texte(t)]
    res["traitements"] = detecter_traitements(t)
    m = re.findall(r"(?:ISO|NF\s*EN|EN)\s*2?2?768[-\s]*1?\s*[-:]?\s*([fmcvFMCV])\s*([HKL])?", t)
    res["tolerance_generale"] = sorted({f"ISO 2768-{a.lower()}{b.upper()}" for a, b in m})
    res["ajustements"] = sorted(set(re.findall(r"Ø?\s?\d+(?:[.,]\d+)?\s?(?:[A-HJ-NP-Z]|JS|js|[a-hj-np-z])\d{1,2}\b", t)))[:60]
    res["filetages"] = sorted(set(re.findall(r"\bM\s?\d{1,2}(?:[.,]\d)?(?:\s?[xX×]\s?\d(?:[.,]\d{1,2})?)?(?:\s?-\s?\d[gGhH])?\b", t)
                                  + re.findall(r"\bG\s?\d(?:/\d)?\"?\b", t)))
    res["rugosites"] = sorted(set(re.findall(r"R[az]\s?\d+(?:[.,]\d+)?", t)))
    res["diametres"] = sorted(set(re.findall(r"Ø\s?\d+(?:[.,]\d+)?", t)), key=lambda s: float(re.sub(r"[^\d.]", "", s.replace(",", ".")) or 0))
    res["rayons"] = sorted(set(re.findall(r"\bR\s?\d+(?:[.,]\d+)?\b", t)))
    res["chanfreins"] = sorted(set(re.findall(r"\d+(?:[.,]\d+)?\s?[xX×]\s?\d{2}\s?°", t)))
    res["tolerances_symetriques"] = sorted(set(re.findall(r"±\s?\d+(?:[.,]\d+)?", t)))
    res["echelle"] = sorted(set(re.findall(r"(?:[ée]chelle|scale)\s*:?\s*(\d+\s?[:/]\s?\d+)", t, re.I)))
    res["durete"] = sorted(set(re.findall(r"\d{2}\s?(?:[-à]\s?\d{2}\s?)?HRC|\d{3}\s?HB|\d{3}\s?HV", t)))
    res["couleurs_ral"] = sorted(set(re.findall(r"RAL\s?\d{4}", t)))
    return res


def analyser_pdf(chemin_ou_octets, max_spans: int = 1500) -> dict:
    """Analyse structurée du PDF client (sans IA)."""
    fitz = _pymupdf()
    doc = fitz.open(stream=chemin_ou_octets, filetype="pdf") if isinstance(chemin_ou_octets, (bytes, bytearray)) else fitz.open(chemin_ou_octets)
    pages = []
    texte_total = []
    for i, page in enumerate(doc):
        w_mm, h_mm = page.rect.width * 25.4 / 72, page.rect.height * 25.4 / 72
        spans = []
        d = page.get_text("dict")
        for bloc in d.get("blocks", []):
            for ligne in bloc.get("lines", []):
                dx, dy = ligne.get("dir", (1, 0))
                angle = round(-__import__("math").degrees(__import__("math").atan2(dy, dx)))
                for sp in ligne.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if not txt:
                        continue
                    x0, y0, x1, y1 = sp["bbox"]
                    spans.append({
                        "texte": txt,
                        "x_mm": round(x0 * 25.4 / 72, 1), "y_mm": round(y0 * 25.4 / 72, 1),
                        "l_mm": round((x1 - x0) * 25.4 / 72, 1), "h_mm": round((y1 - y0) * 25.4 / 72, 1),
                        "taille": round(sp.get("size", 0), 1), "angle": angle,
                    })
        texte = page.get_text("text")
        texte_total.append(texte)
        n_traits = len(page.get_drawings()) if hasattr(page, "get_drawings") else None
        zone_cartouche = [s for s in spans if s["x_mm"] > w_mm * 0.5 and s["y_mm"] > h_mm * 0.65]
        pages.append({
            "page": i + 1, "largeur_mm": round(w_mm, 1), "hauteur_mm": round(h_mm, 1),
            "format": _format_page(w_mm, h_mm), "nb_textes": len(spans), "nb_traces_vectoriels": n_traits,
            "textes": spans[:max_spans], "textes_zone_cartouche_probable": zone_cartouche[:200],
            "texte_brut": texte[:20000],
        })
    tout = "\n".join(texte_total)
    vectoriel = sum(p["nb_textes"] for p in pages) > 5
    return {
        "nb_pages": len(pages),
        "pdf_vectoriel": vectoriel,
        "remarque": ("PDF vectoriel : les textes et cotes sont extraits exactement." if vectoriel else
                     "PDF scanné (pas de texte) : lire les cotes sur les images (outil zoom) et signaler les doutes."),
        "detections": detecter(tout),
        "pages": pages,
    }


def rendre_page_png(chemin_ou_octets, page: int = 1, dpi: int = 130, zone: tuple | None = None) -> bytes:
    """Image PNG d'une page ; zone = (x0, y0, x1, y1) en % de la page (0-100) pour zoomer."""
    fitz = _pymupdf()
    doc = fitz.open(stream=chemin_ou_octets, filetype="pdf") if isinstance(chemin_ou_octets, (bytes, bytearray)) else fitz.open(chemin_ou_octets)
    p = doc[page - 1]
    clip = None
    if zone:
        r = p.rect
        x0, y0, x1, y1 = zone
        clip = fitz.Rect(r.x0 + r.width * x0 / 100, r.y0 + r.height * y0 / 100, r.x0 + r.width * x1 / 100, r.y0 + r.height * y1 / 100)
    # limite la taille de l'image (~ 2000 px de large) pour rester lisible par un modèle
    larg_pts = (clip.width if clip else p.rect.width)
    dpi = min(dpi, int(2000 / (larg_pts / 72)))
    pix = p.get_pixmap(dpi=max(dpi, 40), clip=clip)
    return pix.tobytes("png")
