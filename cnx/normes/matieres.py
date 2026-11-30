"""Matières courantes en usinage, avec équivalences (AFNOR ancienne, EN, AISI, W.Nr)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Matiere:
    designation: str  # désignation EN normalisée affichée sur le plan
    famille: str  # aluminium, acier, inox, laiton, bronze, cuivre, fonte, titane, plastique
    densite: float  # g/cm3
    alias: list[str] = field(default_factory=list)
    nom_solidworks: str = ""  # nom dans la bibliothèque « SOLIDWORKS Materials »
    remarques: str = ""

    def to_dict(self):
        return {
            "designation": self.designation, "famille": self.famille, "densite": self.densite,
            "alias": self.alias, "nom_solidworks": self.nom_solidworks, "remarques": self.remarques,
        }


MATIERES: list[Matiere] = [
    # --- Aluminium
    Matiere("EN AW-2017A", "aluminium", 2.79, ["AU4G", "2017", "2017A", "AlCu4MgSi", "3.1325"], "2014 Alloy",
            "Anodisation dure déconseillée (aspect), anodisation classique possible."),
    Matiere("EN AW-2024", "aluminium", 2.78, ["AU4G1", "2024", "AlCu4Mg1", "3.1355"], "2024 Alloy"),
    Matiere("EN AW-5083", "aluminium", 2.66, ["AG4.5MC", "5083", "AlMg4.5Mn0.7", "3.3547"], "5083-H116",
            "Très bonne aptitude à l'anodisation."),
    Matiere("EN AW-5754", "aluminium", 2.67, ["AG3", "5754", "AlMg3", "3.3535"], "5754"),
    Matiere("EN AW-6060", "aluminium", 2.70, ["AGS", "6060", "AlMgSi", "3.3206"], "6063-T6"),
    Matiere("EN AW-6061", "aluminium", 2.70, ["AGSUC", "6061", "AlMg1SiCu", "3.3211"], "6061 Alloy"),
    Matiere("EN AW-6082", "aluminium", 2.70, ["AS1GSU", "ASGM0.7", "6082", "AlSi1MgMn", "3.2315"], "6061 Alloy",
            "Bonne aptitude à l'anodisation."),
    Matiere("EN AW-7075", "aluminium", 2.81, ["AZ5GU", "7075", "AlZn5.5MgCu", "3.4365", "Fortal", "Zicral"],
            "7075-T6 (SN)", "Anodisation dure possible ; sensible à la corrosion sous tension."),
    Matiere("EN AW-5086", "aluminium", 2.66, ["AG4MC", "5086"], "5086"),
    # --- Aciers de construction / traitement
    Matiere("S235JR", "acier", 7.85, ["E24", "S235", "1.0038", "St37"], "Plain Carbon Steel"),
    Matiere("S355J2", "acier", 7.85, ["E36", "S355", "1.0570", "St52"], "Plain Carbon Steel"),
    Matiere("C35", "acier", 7.85, ["XC38", "XC35", "1.0501", "AISI 1035"], "AISI 1035 Steel (SS)"),
    Matiere("C45", "acier", 7.85, ["XC48", "XC45", "1.0503", "AISI 1045", "CK45", "C45E"], "AISI 1045 Steel, cold drawn"),
    Matiere("11SMnPb30", "acier", 7.85, ["S300Pb", "1.0718", "11SMnPb30", "acier de décolletage"], "Plain Carbon Steel"),
    Matiere("42CrMo4", "acier", 7.85, ["42CD4", "1.7225", "AISI 4140", "4140"], "AISI 4340 Steel, normalized",
            "Livré souvent traité (≈ 28-34 HRC). Trempe + revenu jusqu'à ~ 54 HRC en surface."),
    Matiere("34CrMo4", "acier", 7.85, ["35CD4", "1.7220"], "AISI 4130 Steel, normalized"),
    Matiere("34CrNiMo6", "acier", 7.85, ["35NCD6", "1.6582", "AISI 4340"], "AISI 4340 Steel, normalized"),
    Matiere("16MnCr5", "acier", 7.85, ["16MC5", "1.7131"], "Plain Carbon Steel", "Acier de cémentation."),
    Matiere("100Cr6", "acier", 7.83, ["100C6", "1.3505", "AISI 52100"], "Plain Carbon Steel"),
    Matiere("X153CrMoV12", "acier", 7.70, ["Z160CDV12", "1.2379", "D2"], "Tool Steel", "Acier à outils."),
    Matiere("40CrMnMo7", "acier", 7.85, ["1.2311", "P20", "40CMD8"], "Tool Steel"),
    # --- Inox
    Matiere("X2CrNi18-9 (304L)", "inox", 7.90, ["304L", "Z2CN18-10", "1.4307", "1.4306"], "AISI 304"),
    Matiere("X5CrNi18-10 (304)", "inox", 7.90, ["304", "Z6CN18-09", "Z7CN18-09", "1.4301"], "AISI 304"),
    Matiere("X2CrNiMo17-12-2 (316L)", "inox", 8.00, ["316L", "Z2CND17-12", "Z3CND17-12", "1.4404", "316", "1.4401"],
            "AISI 316L Stainless Steel"),
    Matiere("X8CrNiS18-9 (303)", "inox", 7.90, ["303", "Z8CNF18-09", "Z10CNF18-09", "1.4305"], "AISI 303"),
    Matiere("X17CrNi16-2 (431)", "inox", 7.70, ["431", "Z15CN16-02", "1.4057"], "AISI 431"),
    Matiere("X39CrMo17-1", "inox", 7.70, ["Z38CD16-01", "1.4122"], "AISI 440C"),
    Matiere("X5CrNiCuNb16-4 (17-4PH)", "inox", 7.80, ["17-4PH", "Z6CNU17-04", "1.4542"], "17-4PH (H900)"),
    # --- Cuivreux
    Matiere("CuZn39Pb3", "laiton", 8.47, ["CW614N", "laiton", "UZ39Pb3", "CuZn39Pb3"], "Brass"),
    Matiere("CuZn40Pb2", "laiton", 8.43, ["CW617N"], "Brass"),
    Matiere("CuSn8", "bronze", 8.80, ["CW453K", "bronze phosphoreux", "UE9P"], "Bronze"),
    Matiere("CuAl10Ni5Fe4", "bronze", 7.60, ["CW307G", "cupro-aluminium", "UA10N5Fe"], "Aluminum Bronze"),
    Matiere("Cu-ETP", "cuivre", 8.93, ["CW004A", "Cu-a1", "cuivre"], "Copper"),
    # --- Fontes / titane
    Matiere("EN-GJL-250", "fonte", 7.20, ["FGL250", "Ft25"], "Gray Cast Iron"),
    Matiere("EN-GJS-400-15", "fonte", 7.10, ["FGS400-15"], "Ductile Iron"),
    Matiere("Ti-6Al-4V (grade 5)", "titane", 4.43, ["TA6V", "grade 5", "3.7165"], "Ti-6Al-4V Solution treated and aged (SS)"),
    Matiere("Titane grade 2", "titane", 4.51, ["T40", "3.7035"], "Commercially Pure CP-Ti"),
    # --- Plastiques techniques
    Matiere("POM-C", "plastique", 1.41, ["POM", "Delrin", "Ertacetal", "acétal", "polyacétal"], "Acetal (Delrin)"),
    Matiere("PA6", "plastique", 1.14, ["Nylon 6", "polyamide 6", "PA 6"], "Nylon 6/10"),
    Matiere("PA6-G", "plastique", 1.15, ["PA6G", "Ertalon 6PLA", "polyamide coulé"], "Nylon 6/10"),
    Matiere("PEEK", "plastique", 1.31, ["Ketron", "PEEK 450G"], "PEEK"),
    Matiere("PTFE", "plastique", 2.17, ["Téflon", "Teflon"], "PTFE"),
    Matiere("PE-UHMW", "plastique", 0.93, ["PE1000", "PEHD 1000", "UHMW"], "PE High Density"),
    Matiere("PMMA", "plastique", 1.19, ["Plexiglas", "Altuglas", "acrylique"], "Acrylic (Medium-high impact)"),
    Matiere("PVC", "plastique", 1.40, ["PVC-U"], "PVC Rigid"),
    Matiere("PET", "plastique", 1.39, ["Ertalyte", "PET-P"], "PET"),
]


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_.()]", "", s.lower())


def trouver_matiere(texte: str | None) -> Matiere | None:
    """Recherche une matière par désignation ou alias (insensible à la casse/espaces)."""
    if not texte:
        return None
    t = _norm(texte)
    if not t:
        return None
    # correspondance exacte
    for m in MATIERES:
        for a in [m.designation] + m.alias:
            if _norm(a) == t:
                return m
    # inclusion (plus long alias d'abord pour éviter 304 vs 304L)
    candidats = []
    for m in MATIERES:
        for a in [m.designation] + m.alias:
            na = _norm(a)
            if len(na) >= 3 and na in t:
                candidats.append((len(na), m))
    if candidats:
        candidats.sort(key=lambda x: -x[0])
        return candidats[0][1]
    return None


def chercher_matieres_dans_texte(texte: str) -> list[Matiere]:
    """Détecte toutes les matières citées dans un texte libre (extraction PDF)."""
    trouvees: dict[str, tuple[int, Matiere]] = {}
    tn = " " + texte + " "
    for m in MATIERES:
        for a in [m.designation] + m.alias:
            if len(a) < 3:
                continue
            motif = r"(?<![A-Za-z0-9])" + re.escape(a).replace(r"\ ", r"\s?") + r"(?![A-Za-z0-9])"
            if re.search(motif, tn, re.I):
                prev = trouvees.get(m.designation)
                if prev is None or len(a) > prev[0]:
                    trouvees[m.designation] = (len(a), m)
    return [m for _, m in sorted(trouvees.values(), key=lambda x: -x[0])]
