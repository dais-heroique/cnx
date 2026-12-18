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


# --------------------------------------------------------------------------- cercles (perçages) dessinés
ECHELLES_CAND = [10, 5, 4, 3, 2, 1.5, 1, 0.75, 0.5, 0.4, 0.25, 0.2, 0.1, 0.05, 0.04, 0.02]


def cercles_page(page) -> list[dict]:
    """Tous les cercles complets du dessin (courbes de Bézier ou polygones réguliers), en mm de page."""
    mots = page.get_text("words")
    res = []
    try:
        dessins = page.get_drawings()
    except Exception:
        return res
    for d in dessins:
        items = d.get("items", [])
        if not items:
            continue
        r = d.get("rect")
        centre = diametre = None
        if all(it[0] == "c" for it in items) and len(items) in (4, 8):
            w, h = r.width * MM, r.height * MM
            if min(w, h) >= 0.8 and abs(w - h) <= 0.08 * max(w, h):
                diametre, centre = (w + h) / 2, ((r.x0 + r.x1) / 2 * MM, (r.y0 + r.y1) / 2 * MM)
        elif len(items) >= 12 and all(it[0] == "l" for it in items):
            pts = [(it[1].x * MM, it[1].y * MM) for it in items]
            fin = items[-1][2]
            if abs(fin.x * MM - pts[0][0]) < 0.2 and abs(fin.y * MM - pts[0][1]) < 0.2:
                cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
                rayons = [math.hypot(x - cx, y - cy) for x, y in pts]
                moy = sum(rayons) / len(rayons)
                if moy * 2 >= 0.8 and max(abs(x - moy) for x in rayons) <= 0.03 * moy:
                    diametre, centre = 2 * moy, (cx, cy)
        if diametre is None:
            continue
        dedans = [m for m in mots if r.x0 <= (m[0] + m[2]) / 2 <= r.x1 and r.y0 <= (m[1] + m[3]) / 2 <= r.y1]
        bulle = bool(dedans) and sum(len(m[4]) for m in dedans) <= 3
        pointille = str(d.get("dashes", "")).strip() not in ("", "[] 0", "[ ] 0")
        res.append({"diametre_page": _arr(diametre), "centre": (_arr(centre[0]), _arr(centre[1])),
                    "cache": pointille, "bulle": bulle})
    return res


def _echelle(cercles: list[dict], texte: str, ecrits: list[float]) -> float | None:
    """Échelle du dessin (dimension page / dimension réelle), déduite des Ø écrits ou de « ÉCHELLE 1:2 »."""
    cand = list(ECHELLES_CAND)
    m = re.search(r"(?:[ée]chelle|scale)\s*:?\s*(\d+(?:[.,]\d+)?)\s*[:/]\s*(\d+(?:[.,]\d+)?)", texte, re.I)
    if m:
        e = _f(m.group(1)) / _f(m.group(2))
        cand.insert(0, e)
    diams = sorted({c["diametre_page"] for c in cercles if not c["bulle"]})
    meilleur, score_max = None, 0
    for e in cand:
        score = sum(1 for d in diams if any(abs(d / e - w) <= max(0.12, 0.03 * w) for w in ecrits))
        if score > score_max or (score == score_max and meilleur is not None and abs(math.log(e)) < abs(math.log(meilleur))
                                  and score > 0):
            meilleur, score_max = e, score
    return meilleur if score_max >= 1 and (score_max >= 2 or len(diams) <= 2) else None


def groupes_cercles(cercles: list[dict], echelle: float | None) -> list[dict]:
    """Regroupe les cercles concentriques (un trou taraudé ou lamé = un seul groupe)."""
    groupes: list[dict] = []
    for c in sorted((c for c in cercles if not c["bulle"]), key=lambda c: -c["diametre_page"]):
        for g in groupes:
            if math.hypot(c["centre"][0] - g["centre"][0], c["centre"][1] - g["centre"][1]) <= 0.8 + 0.03 * g["diametre_max_page"]:
                g["diametres_page"].append(c["diametre_page"])
                g["cache"] = g["cache"] and c["cache"]
                break
        else:
            groupes.append({"centre": c["centre"], "diametres_page": [c["diametre_page"]], "cache": c["cache"],
                            "diametre_max_page": c["diametre_page"]})
    for g in groupes:
        g["diametres_reels"] = sorted({_arr(d / echelle) for d in g["diametres_page"]}) if echelle else []
    return groupes


def tableaux_page(page, maxi: int = 4) -> list[list[list[str]]]:
    try:
        out = []
        for t in page.find_tables().tables[:maxi]:
            lignes = [[(c or "").replace("\n", " ").strip() for c in ligne] for ligne in t.extract()]
            if len(lignes) >= 2 and len(lignes[0]) >= 2:
                out.append(lignes[:60])
        return out
    except Exception:
        return []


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
        cercles = cercles_page(page)
        ech = _echelle(cercles, texte, v["diametres"] + [_f(a) for a, _ in RE_FILET.findall(texte)])
        pages.append({"page": i, "largeur_mm": _arr(page.rect.width * MM), "hauteur_mm": _arr(page.rect.height * MM),
                      "texte": v, "geometrie": geo, "scanne": len(texte.strip()) < 20,
                      "cercles": {"echelle": ech, "nb_cercles": len(cercles), "groupes": groupes_cercles(cercles, ech)},
                      "tableaux": tableaux_page(page)})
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
    manque = {"angles_ecrits": [], "angles_dessines": [], "diametres": [], "rayons": [], "filetages": [], "ajustements": [],
              "trous_non_decrits": [], "trous_en_trop_sur_plan": []}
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
    _couverture_trous(spec, inventaire, nombres, manque)
    manque["notes"] = list(dict.fromkeys(manque.get("notes", [])))
    for k in [k for k in manque if k != "notes"]:  # dédoublonnage
        vus, uniques = set(), []
        for e in manque[k]:
            cle = repr(sorted(e.items()))
            if cle not in vus:
                vus.add(cle)
                uniques.append(e)
        manque[k] = uniques
    manque["complet"] = not any(manque[k] for k in manque if k not in ("complet", "notes"))
    return manque


def _types_trous(spec: dict) -> list[dict]:
    """Types de perçages décrits : {diametres (Ø possibles d'un cercle), n (nombre de trous)}."""
    try:
        from .spec import SpecPiece
        from .dessin.vues_prismatique import _positions
        from .normes.filetages import info_filetage
        sp = SpecPiece.model_validate(spec)
    except Exception:
        return []
    types = []
    if sp.prismatique:
        for p in sp.prismatique.percages:
            d = {p.diametre}
            if p.taraudage:
                try:
                    f = info_filetage(p.taraudage)
                    d |= {f["diametre"], f["percage"]}
                except ValueError:
                    pass
            if p.lamage:
                d.add(p.lamage.diametre)
            if p.fraisure:
                d.add(p.fraisure.diametre)
            types.append({"diametres": d, "n": len(_positions(p)), "nom": f"Ø{p.diametre:g}" + (f" {p.taraudage}" if p.taraudage else "")})
        for pc in sp.prismatique.poches:
            if pc.forme == "circulaire":
                types.append({"diametres": {pc.diametre}, "n": 1, "nom": f"poche Ø{pc.diametre:g}"})
    return types


def _couverture_trous(spec: dict, inventaire: dict, nombres: set, manque: dict):
    types = _types_trous(spec)
    est_revolution = spec.get("type_piece") == "revolution"
    vus_par_type = defaultdict(int)
    for p in inventaire["pages"]:
        c = p["cercles"]
        if not c["echelle"]:
            if c["nb_cercles"] and not p["scanne"]:
                manque.setdefault("notes", []).append(
                    f"Page {p['page']} : {c['nb_cercles']} cercle(s) dessiné(s) mais échelle du dessin non déterminée (aucun Ø "
                    "écrit reconnaissable) : le décompte des trous n'a PAS pu être vérifié automatiquement ; compter à la main.")
            elif p["scanne"]:
                manque.setdefault("notes", []).append(
                    f"Page {p['page']} : plan scanné (image), aucun contrôle automatique des trous, angles ni cotes possible : "
                    "tout vérifier visuellement.")
            continue
        for g in c["groupes"]:
            reels = g["diametres_reels"]
            if not reels or max(reels) >= 0.6 * min(p["largeur_mm"], p["hauteur_mm"]) / c["echelle"] and not est_revolution:
                continue  # contour de la pièce / cartouche
            def _score(t, reels=reels):
                return (sum(1 for d in reels if _proche(d, t["diametres"], max(0.1, 0.02 * d))), -len(t["diametres"]))
            correspond = sorted((t for t in types if _score(t)[0] > 0), key=_score, reverse=True)  # type le plus précis d'abord
            if correspond:
                vus_par_type[correspond[0]["nom"]] += 1
            elif not any(_proche(d, nombres, max(0.11, 0.02 * d)) for d in reels):
                manque["trous_non_decrits"].append({"diametres": reels, "cache": g["cache"], "position_page_mm": list(g["centre"]),
                                                    "page": p["page"]})
    for t in types:
        n_plan = vus_par_type.get(t["nom"], 0)
        if n_plan > t["n"]:
            manque["trous_en_trop_sur_plan"].append({"type": t["nom"], "sur_plan": n_plan, "decrits": t["n"]})


def resume_texte(manque: dict) -> str:
    """Rapport lisible (pour Claude ou pour l'utilisateur)."""
    notes = manque.get("notes", [])
    if manque.get("complet"):
        return ("Contrôle de couverture : tout ce qui est lisible dans le plan figure dans la description."
                + ("".join("\nATTENTION - " + n for n in notes)))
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
    for t in manque.get("trous_non_decrits", []):
        L.append(f"- Cercle dessiné Ø{', Ø'.join(f'{d:g}' for d in t['diametres'])}{' (en pointillés : trou caché)' if t['cache'] else ''} "
                 f"vers x,y = {t['position_page_mm']} mm (page {t['page']}) : aucun perçage de ce diamètre dans la description.")
    for t in manque.get("trous_en_trop_sur_plan", []):
        L.append(f"- Perçage {t['type']} : {t['sur_plan']} trou(s) dessiné(s) sur le plan, mais {t['decrits']} décrit(s). "
                 "Compter à nouveau les trous de ce diamètre (un trou dessiné dans deux vues compte deux fois : à vérifier).")
    if manque["diametres"]:
        L.append("- Diamètres du plan absents de la description : " + ", ".join(f"Ø{d['diametre']:g}" for d in manque["diametres"]))
    if manque["rayons"]:
        L.append("- Rayons du plan absents : " + ", ".join(f"R{d['rayon']:g}" for d in manque["rayons"]))
    if manque["filetages"]:
        L.append("- Filetages du plan absents : " + ", ".join(d["filetage"] for d in manque["filetages"]))
    if manque["ajustements"]:
        L.append("- Ajustements / tolérances ISO du plan absents : " + ", ".join(d["ajustement"] for d in manque["ajustements"]))
    L += ["ATTENTION - " + n for n in notes]
    L.append("Pour chaque ligne : soit l'ajouter à la description (angle dans le champ « angle » de l'élément, sinon dans "
             "« angles »), soit expliquer pourquoi c'est sans objet dans points_a_verifier. Puis régénérer.")
    return "\n".join(L)
