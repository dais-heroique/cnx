"""Formatage des nombres et des tolérances pour le plan."""

from __future__ import annotations

from ..normes.tolerances import ToleranceInconnue, parse_tolerance
from .entites import Tol

SEP = {"dec": ","}


def fmt(v: float, nd: int = 3) -> str:
    s = f"{round(v, nd):.{nd}f}".rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s.replace(".", SEP["dec"])


def fmt_ecart(v: float) -> str:
    if abs(v) < 1e-9:
        return "0"
    return ("+" if v > 0 else "-") + fmt(abs(v))


def tol_depuis(texte: str, nominal: float, avert: list[str] | None = None, libelle: str = "") -> Tol | None:
    if not texte:
        return None
    try:
        t = parse_tolerance(texte, nominal)
    except (ToleranceInconnue, ValueError) as e:
        if avert is not None:
            avert.append(f"Tolérance ignorée ({libelle or nominal}) : {e}")
        return None
    return Tol(t.sup, t.inf, t.iso) if t else None


def texte_tol(t: Tol | None) -> str:
    if t is None:
        return ""
    if t.iso:
        return t.iso
    if abs(t.sup + t.inf) < 1e-9 and t.sup > 0:
        return "±" + fmt(t.sup)
    return f"{fmt_ecart(t.sup)}/{fmt_ecart(t.inf)}"
