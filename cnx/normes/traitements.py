"""Traitements de surface et thermiques : détection et points d'attention."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class TypeTraitement:
    cle: str
    libelle: str
    categorie: str  # surface | thermique | finition | peinture
    motifs: list[str]  # regex de détection (insensibles à la casse)
    familles: list[str] = field(default_factory=list)  # matières compatibles ([] = toutes)
    normes: list[str] = field(default_factory=list)
    epaisseur_typique: str = ""
    attention: list[str] = field(default_factory=list)  # points pour le rapport (pas sur le plan)

    def to_dict(self):
        return self.__dict__.copy()


TRAITEMENTS: list[TypeTraitement] = [
    TypeTraitement(
        "anodisation_dure", "Oxydation anodique dure (OAD)", "surface",
        [r"anodisation\s+dure", r"\bOAD\b", r"hard\s*anodi[sz]", r"oxydation\s+anodique\s+dure", r"\bhardcoat"],
        ["aluminium"], ["ISO 10074", "MIL-A-8625 type III"], "25 à 60 µm",
        ["Croissance ≈ 50 % vers l'extérieur : cotes fonctionnelles à corriger avant traitement.",
         "Arêtes vives à arrondir (R ≥ 0.5) pour éviter les brûlures de couche.",
         "Préciser les zones à épargner (alésages, taraudages, contacts électriques).",
         "Alliages 2xxx : aspect et dureté dégradés."],
    ),
    TypeTraitement(
        "anodisation", "Anodisation (oxydation anodique)", "surface",
        [r"anodis", r"oxydation\s+anodique", r"\bOAS\b", r"\bOAC\b", r"anodi[sz]ed", r"\bMIL-A-8625\b"],
        ["aluminium"], ["ISO 7599", "MIL-A-8625 type II"], "5 à 25 µm",
        ["Préciser la couleur (incolore/naturelle, noire...) et l'épaisseur.",
         "Taraudages : prévoir protection ou repassage après traitement.",
         "Point de contact (accroche) visible : préciser la zone admise."],
    ),
    TypeTraitement(
        "chromatation", "Chromatation / conversion chimique", "surface",
        [r"chromat", r"alodine", r"surtec\s*650", r"conversion\s+chimique", r"\biridite\b", r"MIL-DTL-5541"],
        ["aluminium"], ["MIL-DTL-5541", "EN 12487"], "< 1 µm",
        ["Exiger chrome trivalent (RoHS / REACH : Cr VI interdit sauf dérogation)."],
    ),
    TypeTraitement(
        "zingage", "Zingage électrolytique", "surface",
        [r"zingu", r"zinga", r"\bzinc\b", r"\bFe/Zn", r"\bZnNi\b", r"zinc[-\s]nickel"],
        ["acier", "fonte"], ["ISO 2081", "ISO 19598"], "8 à 12 µm",
        ["Préciser passivation (blanche/bleue, irisée, noire) — trivalente.",
         "Aciers > 1000 MPa / > 32 HRC : dégazage obligatoire (fragilisation par l'hydrogène).",
         "Taraudages : prévoir tolérance 6H/6g avant traitement ou repassage."],
    ),
    TypeTraitement(
        "nickelage_chimique", "Nickel chimique", "surface",
        [r"nickel(age)?\s+chimique", r"\bNi\s*chim", r"electroless\s+nickel", r"\bNiP\b", r"\bKanigen"],
        [], ["ISO 4527"], "5 à 25 µm",
        ["Dépôt uniforme y compris dans les alésages : corriger les cotes ajustées.",
         "Préciser la teneur en phosphore et un éventuel traitement de durcissement."],
    ),
    TypeTraitement(
        "nickelage", "Nickelage électrolytique", "surface",
        [r"nickelage(?!\s+chimique)", r"nickel\s+électrolytique"], [], ["ISO 1456"], "5 à 20 µm", [],
    ),
    TypeTraitement(
        "chromage_dur", "Chromage dur", "surface",
        [r"chromage\s+dur", r"chrome\s+dur", r"hard\s+chrom"], ["acier", "inox"], ["ISO 6158"], "20 à 100 µm",
        ["Cr VI : vérifier dérogation REACH ou alternative.", "Rectification après dépôt souvent nécessaire."],
    ),
    TypeTraitement(
        "brunissage", "Brunissage (oxydation noire)", "surface",
        [r"brunis", r"bruni\b", r"black\s+oxide", r"noircissement"], ["acier", "inox"], ["ISO 11408"], "≈ 1 µm",
        ["Protection anticorrosion faible : préciser huilage."],
    ),
    TypeTraitement(
        "phosphatation", "Phosphatation", "surface",
        [r"phosphat", r"parkeris", r"\bbonderis"], ["acier"], ["ISO 9717"], "2 à 15 µm", [],
    ),
    TypeTraitement(
        "passivation", "Passivation inox", "surface",
        [r"passivat", r"décapage[-\s]passivation"], ["inox"], ["ASTM A967", "NF EN 2516"], "-", [],
    ),
    TypeTraitement(
        "galvanisation", "Galvanisation à chaud", "surface",
        [r"galvanis", r"hot[-\s]dip"], ["acier"], ["ISO 1461"], "45 à 85 µm",
        ["Taraudages à repasser après galvanisation."],
    ),
    TypeTraitement(
        "peinture", "Peinture / thermolaquage", "peinture",
        [r"peint", r"thermolaqu", r"laquage", r"poudr", r"\bRAL\s*\d{4}", r"époxy"], [], [], "60 à 120 µm",
        ["Préciser RAL, brillance et zones à épargner (portées, taraudages, masses électriques)."],
    ),
    TypeTraitement(
        "sablage", "Sablage / microbillage", "finition",
        [r"sabl", r"microbill", r"grenaill", r"bead\s*blast", r"shot\s*peen"], [], [], "-",
        ["Protéger les portées ajustées et les taraudages."],
    ),
    TypeTraitement(
        "trempe_revenu", "Trempe + revenu", "thermique",
        [r"tremp", r"revenu", r"\bHRC\b", r"durcissement", r"quench", r"harden"],
        ["acier", "inox"], ["NF EN 10083", "ISO 6508 (dureté)"], "-",
        ["Prévoir surépaisseur de rectification si tolérances < IT7 après traitement.",
         "Indiquer la dureté visée (ex. 52 ± 2 HRC) et les zones si trempe locale (induction).",
         "Cotes : préciser si elles s'entendent avant ou après traitement."],
    ),
    TypeTraitement(
        "cementation", "Cémentation (+ trempe)", "thermique",
        [r"cément", r"carburi[sz]", r"carbonitrur"], ["acier"], ["ISO 2639"], "0.3 à 1.5 mm",
        ["Préciser profondeur conventionnelle (CHD) et dureté de surface.",
         "Épargne des zones à usiner après traitement (cuivrage ou surépaisseur)."],
    ),
    TypeTraitement(
        "nitruration", "Nitruration", "thermique",
        [r"nitrur", r"nitrid", r"\bQPQ\b", r"tenifer", r"nitrocarbur"], ["acier", "inox", "fonte"], [], "0.1 à 0.6 mm",
        ["Faible déformation : usinage de finition possible avant traitement.", "Préciser profondeur et dureté."],
    ),
    TypeTraitement(
        "recuit_detensionnement", "Recuit de détensionnement", "thermique",
        [r"détension", r"detension", r"stress\s+reliev", r"recuit"], [], [], "-",
        ["À placer entre ébauche et finition pour les pièces de grande longueur / précision."],
    ),
]


def trouver_traitement(texte: str | None) -> TypeTraitement | None:
    if not texte:
        return None
    t = texte.lower()
    for tt in TRAITEMENTS:
        if tt.cle == t.strip().replace(" ", "_"):
            return tt
    for tt in TRAITEMENTS:
        if any(re.search(m, texte, re.I) for m in tt.motifs):
            return tt
    return None


def detecter_traitements(texte: str) -> list[dict]:
    """Détecte les traitements cités dans un texte (extraction du plan client)."""
    res = []
    vus = set()
    for tt in TRAITEMENTS:
        for m in tt.motifs:
            r = re.search(m, texte, re.I)
            if r and tt.cle not in vus:
                # l'anodisation simple est englobée si OAD détectée
                if tt.cle == "anodisation" and "anodisation_dure" in vus:
                    continue
                vus.add(tt.cle)
                debut = max(0, r.start() - 40)
                res.append({"cle": tt.cle, "libelle": tt.libelle, "extrait": texte[debut:r.end() + 60].replace("\n", " ")})
                break
    return res
