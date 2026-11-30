"""Entités géométriques et annotations des vues.

Les coordonnées géométriques sont exprimées dans le repère local de la vue, en mm
« pièce » (échelle 1). Les tailles typographiques et décalages de cotation sont en
mm « feuille » (indépendants de l'échelle).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

Trait = Literal["visible", "cache", "axe", "fin"]


@dataclass
class Ligne:
    x1: float
    y1: float
    x2: float
    y2: float
    trait: Trait = "visible"


@dataclass
class Cercle:
    cx: float
    cy: float
    r: float
    trait: Trait = "visible"


@dataclass
class Arc:
    cx: float
    cy: float
    r: float
    a0: float  # degrés, sens trigo
    a1: float
    trait: Trait = "visible"


@dataclass
class Polyligne:
    pts: list[tuple[float, float]]
    ferme: bool = False
    trait: Trait = "visible"


@dataclass
class Hachure:
    contour: list[tuple[float, float]]
    trous: list[list[tuple[float, float]]] = field(default_factory=list)
    angle: float = 45.0
    pas: float = 2.5  # mm feuille


@dataclass
class Axes:
    """Croix d'axes d'un trou (traits mixtes dépassant de 'depasse' mm feuille)."""
    cx: float
    cy: float
    r: float
    depasse: float = 2.5


# ------------------------------------------------------------------ annotations
@dataclass
class Tol:
    sup: float
    inf: float
    iso: Optional[str] = None


@dataclass
class CoteLineaire:
    p1: tuple[float, float]
    p2: tuple[float, float]
    orientation: Literal["h", "v"]
    texte: str  # texte principal (ex. "Ø10", "120", "M8")
    tol: Optional[Tol] = None
    bord: Optional[Literal["haut", "bas", "gauche", "droite"]] = None  # placement hors vue
    rang: int = 0
    position: Optional[float] = None  # coordonnée pièce de la ligne de cote (si pas de bord)
    demi: bool = False  # demi-cote (une seule flèche, côté p2)
    texte_cote: Literal["auto", "gauche", "droite"] = "auto"


@dataclass
class CoteOrdonnee:
    axe: Literal["x", "y"]
    bord: Literal["haut", "bas", "gauche", "droite"]
    origine: float  # coordonnée pièce de l'origine (0)
    # (valeur affichée, coordonnée pièce le long de l'axe, point d'attache de la ligne d'attache)
    items: list[tuple[float, float, tuple[float, float]]] = field(default_factory=list)


@dataclass
class Repere:
    x: float
    y: float
    texte: str
    r: float = 0.0  # rayon pièce de l'élément repéré (pour décaler l'étiquette)
    angle: float = 45.0


@dataclass
class Fleche:
    """Ligne de repère avec texte (chanfrein, rayon...)."""
    x: float
    y: float
    texte: str
    angle: float = 45.0  # direction de sortie
    longueur: float = 8.0  # mm feuille


@dataclass
class TexteVue:
    x: float
    y: float
    texte: str
    taille: float = 3.0
    ancre: Literal["g", "c", "d"] = "c"


@dataclass
class Vue:
    nom: str
    role: Literal["principale", "dessous", "droite", "iso"]
    geom: list = field(default_factory=list)
    cotes: list = field(default_factory=list)
    titre: str = ""
    bbox: Optional[tuple[float, float, float, float]] = None  # imposé, sinon calculé
    echelle_libre: bool = False

    def calc_bbox(self) -> tuple[float, float, float, float]:
        if self.bbox:
            return self.bbox
        xs, ys = [], []
        for e in self.geom:
            if isinstance(e, Ligne):
                xs += [e.x1, e.x2]
                ys += [e.y1, e.y2]
            elif isinstance(e, (Cercle, Arc)):
                xs += [e.cx - e.r, e.cx + e.r]
                ys += [e.cy - e.r, e.cy + e.r]
            elif isinstance(e, Polyligne):
                xs += [p[0] for p in e.pts]
                ys += [p[1] for p in e.pts]
            elif isinstance(e, Hachure):
                xs += [p[0] for p in e.contour]
                ys += [p[1] for p in e.contour]
        if not xs:
            return (0, 0, 1, 1)
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class LigneTable:
    repere: str
    quantite: str
    designation: str


@dataclass
class Dessin:
    """Résultat de la construction géométrique, prêt pour la mise en page."""
    vues: list[Vue]
    elements: list[LigneTable] = field(default_factory=list)
    ajustements: list[tuple[str, str, float, float, float]] = field(default_factory=list)  # (libellé, tol, sup, inf, nominal)
    masse_kg: Optional[float] = None
    volume_mm3: Optional[float] = None
    avertissements: list[str] = field(default_factory=list)
