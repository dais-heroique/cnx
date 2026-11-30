"""Tolérances dimensionnelles : ISO 286 (ajustements), ISO 2768 (générales).

Toutes les valeurs internes sont en mm, les tables ISO en µm.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------
# ISO 286-1 : intervalles de tolérance IT (µm)
# Tranches de dimensions : « au-dessus de a jusqu'à b inclus »
# --------------------------------------------------------------------------
TRANCHES = [3, 6, 10, 18, 30, 50, 80, 120, 180, 250, 315, 400, 500]

IT = {
    3: [2, 2.5, 2.5, 3, 4, 4, 5, 6, 8, 10, 12, 13, 15],
    4: [3, 4, 4, 5, 6, 7, 8, 10, 12, 14, 16, 18, 20],
    5: [4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27],
    6: [6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40],
    7: [10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63],
    8: [14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97],
    9: [25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155],
    10: [40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250],
    11: [60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400],
    12: [100, 120, 150, 180, 210, 250, 300, 350, 400, 460, 520, 570, 630],
    13: [140, 180, 220, 270, 330, 390, 460, 540, 630, 720, 810, 890, 970],
    14: [250, 300, 360, 430, 520, 620, 740, 870, 1000, 1150, 1300, 1400, 1550],
    15: [400, 480, 580, 700, 840, 1000, 1200, 1400, 1600, 1850, 2100, 2300, 2500],
    16: [600, 750, 900, 1100, 1300, 1600, 1900, 2200, 2500, 2900, 3200, 3600, 4000],
}

# Écarts fondamentaux des arbres (µm)
# a..h : écart supérieur es ; k..s : écart inférieur ei
ARBRE_ES = {
    "d": [-20, -30, -40, -50, -65, -80, -100, -120, -145, -170, -190, -210, -230],
    "e": [-14, -20, -25, -32, -40, -50, -60, -72, -85, -100, -110, -125, -135],
    "f": [-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68],
    "g": [-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20],
    "h": [0] * 13,
}
ARBRE_EI = {
    # k : valeurs valables pour IT4 à IT7 (0 sinon)
    "k": [0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5],
    "m": [2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23],
    "n": [4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40],
    "p": [6, 12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68],
}
# r et s ont des sous-tranches au-delà de 50 mm (jusqu'à 180 mm ici)
SOUS_TRANCHES = [3, 6, 10, 18, 30, 50, 65, 80, 100, 120, 140, 160, 180]
ARBRE_EI_SOUS = {
    "r": [10, 15, 19, 23, 28, 34, 41, 43, 51, 54, 63, 65, 68],
    "s": [14, 19, 23, 28, 35, 43, 53, 59, 71, 79, 92, 100, 108],
}


class ToleranceInconnue(ValueError):
    pass


def _index_tranche(d: float) -> int:
    if d <= 0:
        raise ToleranceInconnue(f"Dimension nominale invalide : {d}")
    for i, borne in enumerate(TRANCHES):
        if d <= borne:
            return i
    raise ToleranceInconnue(f"Dimension {d} mm hors tables ISO 286 (> 500 mm)")


def _index_sous_tranche(d: float) -> int:
    for i, borne in enumerate(SOUS_TRANCHES):
        if d <= borne:
            return i
    raise ToleranceInconnue(f"Écarts r/s non tabulés au-delà de 180 mm ({d} mm)")


def valeur_it(d: float, qualite: int) -> float:
    if qualite not in IT:
        raise ToleranceInconnue(f"Qualité IT{qualite} non tabulée (IT3 à IT16)")
    return IT[qualite][_index_tranche(d)]


def _ei_arbre(lettre: str, d: float, qualite: int) -> float:
    i = _index_tranche(d)
    if lettre == "k":
        return ARBRE_EI["k"][i] if 4 <= qualite <= 7 else 0
    if lettre in ARBRE_EI:
        return ARBRE_EI[lettre][i]
    if lettre in ARBRE_EI_SOUS:
        return ARBRE_EI_SOUS[lettre][_index_sous_tranche(d)]
    raise ToleranceInconnue(f"Écart d'arbre « {lettre} » non géré")


def ajustement_iso286(nominal: float, code: str) -> tuple[float, float]:
    """Retourne (écart supérieur, écart inférieur) en mm pour un code ISO 286.

    Exemples : ajustement_iso286(10, "H7") -> (0.015, 0.0)
               ajustement_iso286(20, "g6") -> (-0.007, -0.020)
    """
    m = re.fullmatch(r"\s*([A-Za-z]{1,2})\s*(\d{1,2})\s*", code)
    if not m:
        raise ToleranceInconnue(f"Code d'ajustement illisible : {code!r}")
    lettre, qualite = m.group(1), int(m.group(2))
    it = valeur_it(nominal, qualite)
    alesage = lettre[0].isupper()
    l = lettre.lower()

    if l == "js":
        sup, inf = it / 2, -it / 2
    elif not alesage:
        if l in ARBRE_ES:
            es = ARBRE_ES[l][_index_tranche(nominal)]
            sup, inf = es, es - it
        else:
            ei = _ei_arbre(l, nominal, qualite)
            sup, inf = ei + it, ei
    else:
        i = _index_tranche(nominal)
        delta = 0.0 if i == 0 or qualite <= 3 else IT[qualite][i] - IT[qualite - 1][i]
        if l in ARBRE_ES:  # D, E, F, G, H : EI = -es
            ei_al = -ARBRE_ES[l][i]
            sup, inf = ei_al + it, ei_al
        elif l == "k":
            es_al = (-_ei_arbre("k", nominal, 6) + delta) if qualite <= 8 else 0.0
            sup, inf = es_al, es_al - it
        elif l == "m":
            es_al = -_ei_arbre("m", nominal, qualite) + (delta if qualite <= 8 else 0)
            sup, inf = es_al, es_al - it
        elif l == "n":
            if qualite <= 8:
                es_al = -_ei_arbre("n", nominal, qualite) + delta
            else:
                es_al = -4.0 if i == 0 else 0.0
            sup, inf = es_al, es_al - it
        elif l in ("p", "r", "s"):
            es_al = -_ei_arbre(l, nominal, qualite) + (delta if qualite <= 7 else 0)
            sup, inf = es_al, es_al - it
        else:
            raise ToleranceInconnue(f"Écart d'alésage « {lettre} » non géré")
    return round(sup / 1000, 4), round(inf / 1000, 4)


# --------------------------------------------------------------------------
# Tolérance générique (chaîne libre du plan client)
# --------------------------------------------------------------------------
@dataclass
class Tolerance:
    texte: str  # tel que saisi
    sup: float  # écart supérieur (mm)
    inf: float  # écart inférieur (mm)
    iso: str | None = None  # "H7", "g6"...

    @property
    def symetrique(self) -> bool:
        return abs(self.sup + self.inf) < 1e-9 and self.sup > 0

    def limites(self, nominal: float) -> tuple[float, float]:
        return nominal + self.sup, nominal + self.inf

    def cote_moyenne(self, nominal: float) -> float:
        return nominal + (self.sup + self.inf) / 2


_NUM = r"[+\-−]?\s*\d+(?:[.,]\d+)?|[+\-−]?\s*[.,]\d+"


def _f(s: str) -> float:
    return float(s.replace(" ", "").replace(",", ".").replace("−", "-"))


def parse_tolerance(texte: str | None, nominal: float | None = None) -> Tolerance | None:
    """Interprète une tolérance de plan : 'H7', '±0.05', '+0.1/0', '0/-0,05'..."""
    if texte is None:
        return None
    t = str(texte).strip()
    if not t:
        return None
    # Code ISO éventuellement suivi des écarts entre parenthèses : "H7 (+0.015/0)"
    m = re.match(r"^([A-Za-z]{1,2}\d{1,2})\b", t)
    if m and not re.match(r"^(?i:ra|rz)", t):
        code = m.group(1)
        if nominal is None:
            raise ToleranceInconnue(f"Cote nominale requise pour {code}")
        sup, inf = ajustement_iso286(nominal, code)
        return Tolerance(t, sup, inf, iso=code)
    tt = t.replace("+/-", "±").replace("+-", "±")
    m = re.fullmatch(r"±\s*(" + _NUM + r")", tt)
    if m:
        v = abs(_f(m.group(1)))
        return Tolerance(t, v, -v)
    nums = re.findall(_NUM, tt)
    if len(nums) == 2:
        a, b = _f(nums[0]), _f(nums[1])
        return Tolerance(t, max(a, b), min(a, b))
    if len(nums) == 1:
        v = _f(nums[0])
        s = nums[0].strip()
        if s.startswith(("-", "−")):
            return Tolerance(t, 0.0, v)
        return Tolerance(t, v, 0.0)
    raise ToleranceInconnue(f"Tolérance illisible : {texte!r}")


# --------------------------------------------------------------------------
# ISO 2768-1 (linéaires, rayons/chanfreins, angles) et ISO 2768-2 (géométriques)
# --------------------------------------------------------------------------
_LIN_BORNES = [3, 6, 30, 120, 400, 1000, 2000, 4000]  # 0.5 < d <= ...
_LIN = {
    "f": [0.05, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, None],
    "m": [0.1, 0.1, 0.2, 0.3, 0.5, 0.8, 1.2, 2.0],
    "c": [0.2, 0.3, 0.5, 0.8, 1.2, 2.0, 3.0, 4.0],
    "v": [None, 0.5, 1.0, 1.5, 2.5, 4.0, 6.0, 8.0],
}
_RAYON_BORNES = [3, 6, float("inf")]
_RAYON = {"f": [0.2, 0.5, 1.0], "m": [0.2, 0.5, 1.0], "c": [0.4, 1.0, 2.0], "v": [0.4, 1.0, 2.0]}
_ANGLE_BORNES = [10, 50, 120, 400, float("inf")]
_ANGLE = {  # en minutes d'angle
    "f": [60, 30, 20, 10, 5],
    "m": [60, 30, 20, 10, 5],
    "c": [90, 60, 30, 15, 10],
    "v": [180, 120, 60, 30, 20],
}
_GEO_BORNES = [10, 30, 100, 300, 1000, 3000]
_RECTITUDE_PLANEITE = {
    "H": [0.02, 0.05, 0.1, 0.2, 0.3, 0.4],
    "K": [0.05, 0.1, 0.2, 0.4, 0.6, 0.8],
    "L": [0.1, 0.2, 0.4, 0.8, 1.2, 1.6],
}
_PERP_BORNES = [100, 300, 1000, 3000]
_PERPENDICULARITE = {"H": [0.2, 0.3, 0.4, 0.5], "K": [0.4, 0.6, 0.8, 1.0], "L": [0.6, 1.0, 1.5, 2.0]}
_SYMETRIE = {"H": [0.5, 0.5, 0.5, 0.5], "K": [0.6, 0.6, 0.8, 1.0], "L": [0.6, 1.0, 1.5, 2.0]}
_BATTEMENT = {"H": 0.1, "K": 0.2, "L": 0.5}


def parse_classe_iso2768(texte: str | None) -> tuple[str, str | None]:
    """'ISO 2768-mK' -> ('m', 'K'). Classe par défaut : 'm'."""
    if not texte:
        return "m", None
    t = texte.replace(" ", "")
    m = re.search(r"2768-?1?-?([fmcvFMCV])([HKLhkl])?\b", t)
    if not m:
        m = re.search(r"2768.*?\b([fmcv])([HKL])?\b", texte)
    if m:
        return m.group(1).lower(), (m.group(2).upper() if m.group(2) else None)
    return "m", None


def _dans(bornes, d):
    for i, b in enumerate(bornes):
        if d <= b:
            return i
    return None


def tolerance_generale_iso2768(nominal: float, classe: str = "m", nature: str = "lineaire") -> float | None:
    """Écart ± applicable (mm, ou minutes d'angle pour nature='angle')."""
    classe = classe.lower()
    if nature == "lineaire":
        if nominal < 0.5:
            return None
        i = _dans(_LIN_BORNES, nominal)
        return None if i is None else _LIN[classe][i]
    if nature == "rayon":
        if nominal < 0.5:
            return None
        return _RAYON[classe][_dans(_RAYON_BORNES, nominal)]
    if nature == "angle":
        return _ANGLE[classe][_dans(_ANGLE_BORNES, nominal)]
    raise ValueError(nature)


def tolerances_geometriques_iso2768(longueur: float, classe: str = "K") -> dict:
    classe = classe.upper()
    ig = _dans(_GEO_BORNES, longueur)
    ip = _dans(_PERP_BORNES, longueur)
    return {
        "rectitude_planeite": None if ig is None else _RECTITUDE_PLANEITE[classe][ig],
        "perpendicularite": None if ip is None else _PERPENDICULARITE[classe][ip],
        "symetrie": None if ip is None else _SYMETRIE[classe][ip],
        "battement": _BATTEMENT[classe],
    }


def tableau_iso2768(classe: str = "m") -> list[tuple[str, str]]:
    """Lignes (tranche, écart) pour affichage dans le cartouche."""
    c = classe.lower()
    lignes = []
    bas = 0.5
    for borne, v in zip(_LIN_BORNES, _LIN[c]):
        if v is not None:
            lignes.append((f"{bas:g}-{borne:g}", f"±{v:g}"))
        bas = borne
    return lignes
