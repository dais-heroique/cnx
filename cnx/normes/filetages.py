"""Filetages métriques ISO, gaz (G), trous de passage ISO 273, lamages CHC."""

from __future__ import annotations

import re

# diamètre nominal -> (pas gros, Ø perçage avant taraudage)
METRIQUE_GROS = {
    1.6: (0.35, 1.25), 2: (0.4, 1.6), 2.5: (0.45, 2.05), 3: (0.5, 2.5), 4: (0.7, 3.3),
    5: (0.8, 4.2), 6: (1.0, 5.0), 8: (1.25, 6.8), 10: (1.5, 8.5), 12: (1.75, 10.2),
    14: (2.0, 12.0), 16: (2.0, 14.0), 18: (2.5, 15.5), 20: (2.5, 17.5), 22: (2.5, 19.5),
    24: (3.0, 21.0), 27: (3.0, 24.0), 30: (3.5, 26.5), 33: (3.5, 29.5), 36: (4.0, 32.0),
    42: (4.5, 37.5), 48: (5.0, 43.0),
}

# Gaz cylindrique ISO 228 / ISO 7 : désignation -> (Ø extérieur, pas, Ø perçage)
GAZ = {
    "1/8": (9.728, 0.907, 8.8), "1/4": (13.157, 1.337, 11.8), "3/8": (16.662, 1.337, 15.25),
    "1/2": (20.955, 1.814, 19.0), "3/4": (26.441, 1.814, 24.5), "1": (33.249, 2.309, 30.75),
    "1 1/4": (41.910, 2.309, 39.5), "1 1/2": (47.803, 2.309, 45.25), "2": (59.614, 2.309, 57.0),
}

# ISO 273 : Ø nominal vis -> (fin, moyen, large)
PASSAGE = {
    2: (2.2, 2.4, 2.6), 2.5: (2.7, 2.9, 3.1), 3: (3.2, 3.4, 3.6), 4: (4.3, 4.5, 4.8),
    5: (5.3, 5.5, 5.8), 6: (6.4, 6.6, 7.0), 8: (8.4, 9.0, 10.0), 10: (10.5, 11.0, 12.0),
    12: (13.0, 13.5, 14.5), 14: (15.0, 15.5, 16.5), 16: (17.0, 17.5, 18.5),
    20: (21.0, 22.0, 24.0), 24: (25.0, 26.0, 28.0), 30: (31.0, 33.0, 35.0),
}

# Lamage pour vis CHC ISO 4762 (DIN 974-1) : Ø vis -> (Ø lamage, profondeur)
LAMAGE_CHC = {
    3: (6.5, 3.4), 4: (8.0, 4.4), 5: (10.0, 5.4), 6: (11.0, 6.4), 8: (15.0, 8.6),
    10: (18.0, 10.6), 12: (20.0, 12.6), 14: (24.0, 14.6), 16: (26.0, 16.6), 20: (33.0, 20.6),
    24: (40.0, 24.8),
}


def info_filetage(designation: str) -> dict:
    """Analyse 'M8', 'M8x1', 'M10x1.25-6H', 'G1/4', 'M6-6g'.

    Retourne : type, diametre, pas, percage, classe, interieur (bool|None), designation_normalisee.
    """
    d = designation.strip().replace(",", ".").replace("×", "x").replace("X", "x")
    m = re.fullmatch(r"M\s*(\d+(?:\.\d+)?)(?:\s*x\s*(\d+(?:\.\d+)?))?\s*(?:-\s*(\d[A-Ha-h]{1,2}(?:\d[A-Ha-h])?))?", d, re.I)
    if m:
        dn = float(m.group(1))
        dn_key = int(dn) if dn.is_integer() else dn
        gros = METRIQUE_GROS.get(dn_key)
        pas = float(m.group(2)) if m.group(2) else (gros[0] if gros else None)
        if pas is None:
            raise ValueError(f"Pas inconnu pour {designation}, préciser 'M{dn:g}xPAS'")
        percage = round(dn - pas, 2) if not (gros and pas == gros[0]) else gros[1]
        classe = m.group(3) or ""
        interieur = None
        if classe:
            interieur = classe[-1].isupper()
        pas_fin = not (gros and abs(pas - gros[0]) < 1e-9)
        norm = f"M{dn:g}" + (f"x{pas:g}" if pas_fin else "") + (f"-{classe}" if classe else "")
        return {
            "type": "metrique", "diametre": dn, "pas": pas, "percage": percage,
            "classe": classe, "interieur": interieur, "designation_normalisee": norm,
            "pas_fin": pas_fin,
        }
    m = re.fullmatch(r"G\s*(\d+(?:\s\d/\d)?(?:/\d+)?)\s*([AB])?", d, re.I)
    if m:
        cle = m.group(1).strip()
        if cle not in GAZ:
            raise ValueError(f"Filetage gaz inconnu : {designation}")
        de, pas, perc = GAZ[cle]
        return {
            "type": "gaz", "diametre": de, "pas": pas, "percage": perc, "classe": m.group(2) or "",
            "interieur": None, "designation_normalisee": f"G{cle}" + (m.group(2) or ""), "pas_fin": False,
        }
    raise ValueError(f"Filetage non reconnu : {designation!r} (formats : M8, M8x1, M8-6H, G1/4)")


def passage_vis(diametre_vis: float, serie: str = "moyen") -> float | None:
    i = {"fin": 0, "moyen": 1, "large": 2}[serie]
    v = PASSAGE.get(int(diametre_vis) if float(diametre_vis).is_integer() else diametre_vis)
    return v[i] if v else None


def lamage_chc(diametre_vis: float) -> tuple[float, float] | None:
    return LAMAGE_CHC.get(int(diametre_vis) if float(diametre_vis).is_integer() else diametre_vis)


def profondeur_percage_borgne(prof_filet: float, pas: float) -> float:
    """Profondeur de perçage conseillée pour un taraudage borgne (≈ filet + 3 pas, arrondi 0.5)."""
    v = prof_filet + 3 * pas
    return round(v * 2 + 0.4999) / 2
