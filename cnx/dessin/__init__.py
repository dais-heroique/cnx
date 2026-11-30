"""Génération du plan de fabrication (vues, cotation, cartouche)."""

from __future__ import annotations

from ..spec import SpecPiece
from .entites import Dessin
from .rendu import calculer_masse, rendre_pdf


def construire_dessin(spec: SpecPiece) -> Dessin:
    if spec.type_piece == "prismatique":
        from .vues_prismatique import construire
    else:
        from .vues_revolution import construire
    d = construire(spec)
    d.masse_kg = calculer_masse(spec, d)
    if d.masse_kg is None:
        d.avertissements.append(f"Matière « {spec.matiere.designation} » non reconnue : masse non calculée")
    return d


__all__ = ["construire_dessin", "rendre_pdf", "Dessin"]
