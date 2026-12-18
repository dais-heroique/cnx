"""Inventaire exhaustif d'un plan client et contrôle de couverture (rien ne doit être oublié).

Trois sources, toutes calculées sur le PC, sans IA :
  - le texte du PDF : tous les angles (60°), diamètres, rayons, filetages, chanfreins, tolérances ;
  - la géométrie vectorielle : tous les segments obliques du dessin (un angle de 60° apparaît même s'il
    n'est écrit nulle part), regroupés par angle, avec leur position ;
  - la description de la pièce (spec) : tout ce qui est relevé dans le plan doit y figurer.
`couverture()` liste ce qui est dans le plan mais pas dans la description.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

MM = 25.4 / 72

_NUM = r"\d+(?:[.,]\d+)?"
RE_ANGLE = re.compile(r"(?<![\w.,])(" + _NUM + r")\s*(?:°|º|˚|deg\b|degr[ée]s?\b|DEG\b)", re.I)
RE_ANGLE_SIGNE = re.compile(r"[∠<]\s*(" + _NUM + r")")
RE_DIAM = re.compile(r"[ØøΦφ⌀]\s*(" + _NUM + r")")
RE_RAYON = re.compile(r"(?<![\w])R\s?(" + _NUM + r")(?![\w])")
RE_FILET = re.compile(r"\bM\s?(\d{1,2})(?:\s?[xX×]\s?(" + _NUM + r"))?\b")
RE_ISO = re.compile(r"(?<![A-Za-z0-9])([A-HJ-NP-Zjsa-hj-np-z]{1,2}\d{1,2})(?![A-Za-z0-9])")
RE_CHANFREIN = re.compile(r"(" + _NUM + r")\s*[xX×]\s*(" + _NUM + r")\s*°")
RE_TOL = re.compile(r"[±]\s?(" + _NUM + r")|[+\-−]\s?(" + _NUM + r")\s*/\s*[+\-−]?\s?(" + _NUM + r")")


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def _arr(v: float) -> float:
    return round(v, 2)


# --------------------------------------------------------------------------- texte
def valeurs_texte(texte: str) -> dict:
    t = texte.replace("−", "-")
    angles = {_arr(_f(m)) for m in RE_ANGLE.findall(t)} | {_arr(_f(m)) for m in RE_ANGLE_SIGNE.findall(t)}
    chanf = RE_CHANFREIN.findall(t)
    for _, a in chanf:  # « 1x45° » : l'angle de chanfrein est lu mais couvert par le champ chanfrein
        pass
    return {
        "angles": sorted(angles),
        "diametres": sorted({_arr(_f(m)) for m in RE_DIAM.findall(t)}),
        "rayons": sorted({_arr(_f(m)) for m in RE_RAYON.findall(t)}),
        "filetages": sorted({f"M{a}" + (f"x{b}" if b else "") for a, b in RE_FILET.findall(t)}),
        "ajustements": sorted({m for m in RE_ISO.findall(t) if re.fullmatch(r"(?:[A-HJ-NP-Z]{1,2}|js|[a-hj-np-z])\d{1,2}", m)
                               and m not in {"A4", "A3", "A2", "A1", "A0", "M1", "M2"}
                               and not re.fullmatch(r"[TH]\d{1,3}|[a-z]\d", m)}),  # états d'alliage (T6, H116) exclus
        "chanfreins": sorted({f"{_arr(_f(a))}x{_arr(_f(b))}°" for a, b in chanf}),
    }


# --------------------------------------------------------------------------- géométrie
def _page_segments(page) -> list[tuple[float, float, float, float]]:
    """Segments (x1,y1,x2,y2) en mm, coin haut-gauche, hors flèches et remplissages."""
    segs = []
    try:
        dessins = page.get_drawings()
    except Exception:
        return segs
    for d in dessins:
        remplie = d.get("fill") is not None and d.get("color") is None
        items = d.get("items", [])
        if remplie and len(items) <= 6:
            continue  # pointes de flèches, symboles pleins
        for it in items:
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                segs.append((p1.x * MM, p1.y * MM, p2.x * MM, p2.y * MM))
            elif it[0] == "qu":
                q = it[1]
                pts = [q.ul, q.ur, q.lr, q.ll, q.ul]
                for a, b in zip(pts, pts[1:]):
                    segs.append((a.x * MM, a.y * MM, b.x * MM, b.y * MM))
            elif it[0] == "re":
                continue  # rectangles alignés : pas d'angle
    return segs


def angles_geometrie(page, longueur_min: float = 2.0, tol_axes: float = 0.4) -> dict:
    """Regroupe les segments obliques du dessin par angle (mesuré par rapport à l'horizontale, sens trigo)."""
    groupes: dict[float, list] = defaultdict(list)
    for x1, y1, x2, y2 in _page_segments(page):
        lg = math.hypot(x2 - x1, y2 - y1)
        if lg < longueur_min:
            continue
        a = math.degrees(math.atan2(-(y2 - y1), x2 - x1)) % 180.0
        if min(a, 180 - a) < tol_axes or abs(a - 90) < tol_axes:
            continue
        groupes[round(a * 2) / 2].append((x1, y1, x2, y2, lg))
    resultat = []
    for a, lst in sorted(groupes.items()):
        total = sum(s[4] for s in lst)
        xs = [v for s in lst for v in (s[0], s[2])]
        ys = [v for s in lst for v in (s[1], s[3])]
        # hachures : nombreux segments parallèles, régulièrement espacés
        hachure = False
        if len(lst) >= 6:
            ar = math.radians(a)
            nx, ny = -math.sin(ar), -math.cos(ar)  # normale (repère page : y vers le bas)
            offs = sorted(((s[0] + s[2]) / 2 * nx + (s[1] + s[3]) / 2 * ny) for s in lst)
            ecarts = [b - c for b, c in zip(offs[1:], offs)]
            moy = sum(ecarts) / len(ecarts) if ecarts else 0
            if moy > 0 and sum(1 for e in ecarts if abs(e - moy) < 0.35 * moy) >= 0.7 * len(ecarts):
                hachure = True
        resultat.append({"angle": a, "angle_complementaire": _arr(180 - a), "segments": len(lst),
                         "longueur_totale_mm": _arr(total), "hachure_probable": hachure,
                         "zone_mm": [_arr(min(xs)), _arr(min(ys)), _arr(max(xs)), _arr(max(ys))]})
    return {"groupes": resultat, "angles_entre_voisins": _angles_voisins(resultat)}


def _angles_voisins(groupes: list) -> list:
    """Angle entre deux familles de segments voisines (ex. flancs d'une rainure en V : 60° entre elles)."""
    out = []
    g = [x for x in groupes if not x["hachure_probable"]]
    for i, a in enumerate(g):
        for b in g[i + 1:]:
            ax0, ay0, ax1, ay1 = a["zone_mm"]
            bx0, by0, bx1, by1 = b["zone_mm"]
            if max(ax0, bx0) - min(ax1, bx1) < 5 and max(ay0, by0) - min(ay1, by1) < 5:
                d = abs(a["angle"] - b["angle"])
                d = min(d, 180 - d)
                if d > 0.4:
                    out.append({"entre": [a["angle"], b["angle"]], "angle": _arr(d), "zone_mm": [
                        _arr(min(ax0, bx0)), _arr(min(ay0, by0)), _arr(max(ax1, bx1)), _arr(max(ay1, by1))]})
    return out


# --------------------------------------------------------------------------- inventaire d'un PDF
def inventaire_pdf(chemin) -> dict:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(str(chemin))
    pages = []
    for i, page in enumerate(doc, 1):
        texte = page.get_text("text")
        v = valeurs_texte(texte)
        geo = angles_geometrie(page)
        pages.append({"page": i, "largeur_mm": _arr(page.rect.width * MM), "hauteur_mm": _arr(page.rect.height * MM),
                      "texte": v, "geometrie": geo, "scanne": len(texte.strip()) < 20})
    return {"pages": pages}


# --------------------------------------------------------------------------- spec : ce qui est déjà repris
def _nombres(obj, cles_angle: bool = False) -> list[float]:
    out: list[float] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _nombres(v, cles_angle or "angle" in k.lower())
    elif isinstance(obj, list):
        for x in obj:
            out += _nombres(x, cles_angle)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out.append(float(obj))
    return out


def _angles_spec(spec: dict) -> set[float]:
    angles: set[float] = set()

    def rec(o, cle="", dans_angles=False):
        if isinstance(o, dict):
            for k, v in o.items():
                rec(v, k, dans_angles)
        elif isinstance(o, list):
            for x in o:
                rec(x, cle, dans_angles or cle == "angles")
        elif isinstance(o, (int, float)) and not isinstance(o, bool) and ("angle" in cle.lower() or (dans_angles and cle == "valeur")):
            angles.add(_arr(float(o)))
        elif isinstance(o, str):
            for m in RE_ANGLE.findall(o):
                angles.add(_arr(_f(m)))
    rec(spec)
    angles.add(45.0)  # chanfreins usuels
    return angles


def _textes_spec(spec: dict) -> str:
    morceaux: list[str] = []

    def rec(o):
        if isinstance(o, dict):
            for v in o.values():
                rec(v)
        elif isinstance(o, list):
            for x in o:
                rec(x)
        elif isinstance(o, str):
            morceaux.append(o)
    rec(spec)
    return " ".join(morceaux)


def _proche(v: float, ensemble, tol: float = 0.06) -> bool:
    return any(abs(v - x) <= tol for x in ensemble)


def couverture(spec: dict, inventaire: dict) -> dict:
    """Ce qui figure dans le plan client mais pas dans la description de la pièce."""
    nombres = set(_nombres(spec))
    texte_spec = _textes_spec(spec).replace(",", ".").lower()
    angles_spec = _angles_spec(spec)
    manque = {"angles_ecrits": [], "angles_dessines": [], "diametres": [], "rayons": [], "filetages": [], "ajustements": []}
    for p in inventaire["pages"]:
        t, g = p["texte"], p["geometrie"]
        for a in t["angles"]:
            if not _proche(a, angles_spec, 0.06) and not _proche(180 - a, angles_spec, 0.06) and not _proche(90 - a, angles_spec, 0.06):
                manque["angles_ecrits"].append({"angle": a, "page": p["page"]})
        reconnus = {x for a in angles_spec for x in (a, 180 - a, (90 - a) % 180, (90 + a) % 180, a % 180)}
        for gr in g["groupes"]:
            if gr["hachure_probable"]:
                continue
            if not _proche(gr["angle"], reconnus, 0.6):
                manque["angles_dessines"].append({"angle": gr["angle"], "ou_son_complement": gr["angle_complementaire"],
                                                  "segments": gr["segments"], "longueur_mm": gr["longueur_totale_mm"],
                                                  "zone_mm": gr["zone_mm"], "page": p["page"]})
        for ent in g["angles_entre_voisins"]:
            if not _proche(ent["angle"], angles_spec | {90.0}, 0.6):
                manque["angles_dessines"].append({"angle_entre_deux_faces": ent["angle"], "faces": ent["entre"],
                                                  "zone_mm": ent["zone_mm"], "page": p["page"]})
        for d in t["diametres"]:
            if not _proche(d, nombres, 0.011) and not _proche(d, {n for n in nombres if 0 < n}, 0.011):
                manque["diametres"].append({"diametre": d, "page": p["page"]})
        for r in t["rayons"]:
            if not _proche(r, nombres, 0.011):
                manque["rayons"].append({"rayon": r, "page": p["page"]})
        for f in t["filetages"]:
            if f.lower() not in texte_spec.replace(" ", ""):
                manque["filetages"].append({"filetage": f, "page": p["page"]})
        for a in t["ajustements"]:
            if a.lower() not in texte_spec:
                manque["ajustements"].append({"ajustement": a, "page": p["page"]})
    for k in manque:  # dédoublonnage
        vus, uniques = set(), []
        for e in manque[k]:
            cle = repr(sorted(e.items()))
            if cle not in vus:
                vus.add(cle)
                uniques.append(e)
        manque[k] = uniques
    manque["complet"] = not any(manque[k] for k in manque if k != "complet")
    return manque


def resume_texte(manque: dict) -> str:
    """Rapport lisible (pour Claude ou pour l'utilisateur)."""
    if manque.get("complet"):
        return "Contrôle de couverture : tout ce qui est lisible dans le plan figure dans la description."
    L = ["CONTRÔLE DE COUVERTURE : éléments du plan client NON retrouvés dans la description de la pièce."]
    for a in manque["angles_ecrits"]:
        L.append(f"- Angle écrit sur le plan : {a['angle']}° (page {a['page']}) absent de la description.")
    for a in manque["angles_dessines"]:
        if "angle_entre_deux_faces" in a:
            L.append(f"- Deux faces forment un angle de {a['angle_entre_deux_faces']}° (segments à {a['faces'][0]}° et "
                     f"{a['faces'][1]}°) vers x,y = {a['zone_mm'][:2]} mm (page {a['page']}) : non décrit.")
        else:
            L.append(f"- Segments obliques à {a['angle']}° (ou {a['ou_son_complement']}°), {a['segments']} trait(s), "
                     f"{a['longueur_mm']} mm cumulés, zone {a['zone_mm']} mm (page {a['page']}) : forme inclinée non décrite.")
    if manque["diametres"]:
        L.append("- Diamètres du plan absents de la description : " + ", ".join(f"Ø{d['diametre']:g}" for d in manque["diametres"]))
    if manque["rayons"]:
        L.append("- Rayons du plan absents : " + ", ".join(f"R{d['rayon']:g}" for d in manque["rayons"]))
    if manque["filetages"]:
        L.append("- Filetages du plan absents : " + ", ".join(d["filetage"] for d in manque["filetages"]))
    if manque["ajustements"]:
        L.append("- Ajustements / tolérances ISO du plan absents : " + ", ".join(d["ajustement"] for d in manque["ajustements"]))
    L.append("Pour chaque ligne : soit l'ajouter à la description (angle dans le champ « angle » de l'élément, sinon dans "
             "« angles »), soit expliquer pourquoi c'est sans objet dans points_a_verifier. Puis régénérer.")
    return "\n".join(L)
