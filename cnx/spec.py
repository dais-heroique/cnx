"""Spécification structurée d'une pièce usinée (remplie par l'IA à partir du plan client).

Conventions (à respecter impérativement) :
- Unités : millimètres et degrés.
- Pièce PRISMATIQUE : la vue principale est la vue de la face « dessus » (plan XY).
  Origine = coin inférieur gauche de l'encombrement du contour (ou centre pour un contour
  « disque »). X vers la droite, Y vers le haut de la vue, Z = épaisseur (0 = face dessous,
  epaisseur = face dessus).
  Faces : dessus (Z+), dessous (Z-), gauche (X-), droite (X+), bas (Y-), haut (Y+).
- Pièce de RÉVOLUTION : axe horizontal X, origine sur la face gauche ; les tronçons se
  succèdent de gauche à droite.
- Projection européenne (ISO E, premier dièdre).
"""

from __future__ import annotations

import datetime as _dt
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# Informations générales
# --------------------------------------------------------------------------
class Cartouche(_M):
    client: str = Field("", description="Nom du client")
    reference_client: str = Field("", description="N° de plan / référence pièce du client")
    indice_client: str = Field("", description="Indice de révision du plan client")
    designation: str = Field("", description="Désignation de la pièce (ex. 'Bride de fixation')")
    reference_interne: str = Field("", description="Référence interne atelier (laisser vide si inconnue)")
    indice: str = Field("A", description="Indice du plan de fabrication généré")
    quantite: Optional[int] = Field(None, description="Quantité à fabriquer si indiquée")
    commande: str = Field("", description="N° de commande / OF si indiqué")
    societe: str = Field("", description="Nom de l'atelier qui fabrique (affiché dans le cartouche)")
    dessine_par: str = Field("CNX (IA)", description="Auteur du plan généré")
    verifie_par: str = Field("", description="Vérificateur (à remplir par l'humain)")
    date: str = Field("", description="Date AAAA-MM-JJ (vide = aujourd'hui)")


class Matiere(_M):
    designation: str = Field(..., description="Matière telle qu'indiquée (ex. 'EN AW-2017A', 'AU4G', 'C45', '316L', 'POM-C')")
    etat: str = Field("", description="État métallurgique / livraison (ex. 'T651', 'trempé revenu', 'étiré')")
    brut: str = Field("", description="Brut conseillé (ex. 'Plat 60x20', 'Rond Ø35') si connu")
    certificat: str = Field("", description="Exigence de certificat (ex. '3.1 selon EN 10204')")


class Traitement(_M):
    type: str = Field(..., description=(
        "Clé du traitement : anodisation, anodisation_dure, chromatation, zingage, nickelage_chimique, "
        "nickelage, chromage_dur, brunissage, phosphatation, passivation, galvanisation, peinture, sablage, "
        "trempe_revenu, cementation, nitruration, recuit_detensionnement, autre"))
    description: str = Field(..., description="Texte exact à faire figurer sur le plan (ex. 'Anodisation noire 15 µm')")
    norme: str = Field("", description="Norme citée (ex. 'ISO 7599')")
    epaisseur_um: Optional[float] = Field(None, description="Épaisseur de couche en µm si indiquée")
    couleur: str = ""
    durete: str = Field("", description="Dureté visée (ex. '52 ± 2 HRC')")
    zone: str = Field("", description="Zone concernée / épargnes (ex. 'Sauf alésage Ø10H7')")


class EtatSurface(_M):
    ra_general: Optional[float] = Field(3.2, description="Ra général en µm (symbole principal du cartouche)")
    ra_specifiques: list[float] = Field(default_factory=list, description="Autres valeurs de Ra présentes sur le plan (affichées entre parenthèses)")


class Repetition(_M):
    type: Literal["grille", "circulaire", "lineaire"] = Field(..., description=(
        "grille : nx × ny à partir de (x,y) avec pas_x/pas_y ; circulaire : nombre trous sur un cercle de "
        "rayon 'rayon' centré en (centre_x, centre_y), premier trou à angle_depart ; lineaire : nombre trous "
        "à partir de (x,y), espacés de 'pas' selon 'angle'"))
    nx: int = 1
    ny: int = 1
    pas_x: float = 0
    pas_y: float = 0
    nombre: int = 1
    rayon: float = Field(0, description="Rayon du cercle de perçage (= Ø entraxe / 2)")
    centre_x: float = 0
    centre_y: float = 0
    angle_depart: float = Field(0, description="Angle du premier trou (degrés, 0 = axe X+, sens trigo)")
    angle_total: float = Field(360, description="Secteur angulaire occupé (360 = répartition complète)")
    pas: float = 0
    angle: float = 0


class Lamage(_M):
    diametre: float
    profondeur: float


class Fraisure(_M):
    diametre: float = Field(..., description="Ø extérieur de la fraisure")
    angle: float = Field(90, description="Angle de la fraisure (90° vis tête fraisée ISO 10642)")


# --------------------------------------------------------------------------
# Pièce prismatique
# --------------------------------------------------------------------------
class Point(_M):
    x: float
    y: float
    rayon: float = Field(0, description="Rayon de congé au sommet (0 = angle vif)")


class Contour(_M):
    type: Literal["rectangle", "disque", "polygone"] = "rectangle"
    longueur: float = Field(0, description="Rectangle : dimension selon X")
    largeur: float = Field(0, description="Rectangle : dimension selon Y")
    diametre: float = Field(0, description="Disque : diamètre extérieur (origine au centre)")
    rayon_angles: float = Field(0, description="Rectangle : rayon des 4 angles")
    chanfrein_angles: float = Field(0, description="Rectangle : chanfrein à 45° des 4 angles (vue de dessus)")
    points: list[Point] = Field(default_factory=list, description="Polygone : sommets dans le sens trigo")
    tolerance_longueur: str = ""
    tolerance_largeur: str = ""
    tolerance_diametre: str = ""


class Percage(_M):
    repere: str = Field("", description="Repère (laisser vide = attribution automatique A, B, C…)")
    face: Literal["dessus", "dessous", "gauche", "droite", "bas", "haut"] = "dessus"
    x: float = Field(0, description="Position X (faces dessus/dessous/bas/haut)")
    y: float = Field(0, description="Position Y (faces dessus/dessous/gauche/droite)")
    z: float = Field(0, description="Hauteur Z depuis la face dessous (faces gauche/droite/bas/haut)")
    diametre: float = Field(..., description="Ø du trou ; pour un taraudage : Ø nominal du filet (8 pour M8)")
    tolerance: str = Field("", description="Tolérance du Ø (ex. 'H7', '+0.02/0')")
    profondeur: Optional[float] = Field(None, description="Profondeur utile du perçage ; null = débouchant")
    taraudage: str = Field("", description="Désignation du taraudage (ex. 'M8', 'M8x1-6H', 'G1/4')")
    profondeur_filet: Optional[float] = Field(None, description="Longueur filetée ; null = toute la profondeur")
    lamage: Optional[Lamage] = None
    fraisure: Optional[Fraisure] = None
    chanfrein: Optional[float] = Field(None, description="Chanfrein d'entrée à 45° (mm)")
    tolerance_position: str = Field("", description="Tolérance des cotes de position (ex. '±0.02')")
    repetition: Optional[Repetition] = None
    note: str = ""


class Poche(_M):
    repere: str = ""
    face: Literal["dessus", "dessous"] = "dessus"
    forme: Literal["rectangle", "oblong", "circulaire"] = "rectangle"
    x: float = Field(..., description="Centre X")
    y: float = Field(..., description="Centre Y")
    longueur: float = Field(0, description="Rectangle/oblong : longueur hors tout")
    largeur: float = Field(0, description="Rectangle/oblong : largeur")
    diametre: float = Field(0, description="Circulaire : diamètre")
    angle: float = Field(0, description="Orientation de la longueur (degrés)")
    profondeur: Optional[float] = Field(None, description="null = débouchante (lumière)")
    rayon_angles: float = Field(0, description="Rayon des angles intérieurs (rectangle)")
    tolerance_longueur: str = ""
    tolerance_largeur: str = ""
    tolerance_profondeur: str = ""
    note: str = Field("", description="Peut dépasser du contour : épaulement/feuillure ouvert(e)")


class RainureV(_M):
    repere: str = ""
    face: Literal["dessus", "dessous"] = "dessus"
    direction: Literal["Y", "X"] = Field("Y", description="Axe le long duquel court la rainure (Y : rainure verticale sur la vue de dessus, profil visible dans la vue de face)")
    position: float = Field(..., description="Position de l'arête du fond : X si direction Y, Y si direction X")
    angle: float = Field(..., description="Angle INCLUS entre les deux flancs (ex. 60 pour une rainure en V à 60°)")
    profondeur: Optional[float] = Field(None, description="Profondeur du fond de la rainure ; sinon calculée avec l'ouverture")
    ouverture: Optional[float] = Field(None, description="Largeur en surface ; sinon calculée avec la profondeur")
    debut: Optional[float] = Field(None, description="Début le long de la direction (null = depuis le bord)")
    fin: Optional[float] = Field(None, description="Fin le long de la direction (null = jusqu'au bord opposé)")
    tolerance_angle: str = ""
    note: str = ""


class Prismatique(_M):
    contour: Contour
    epaisseur: float
    tolerance_epaisseur: str = ""
    percages: list[Percage] = Field(default_factory=list)
    poches: list[Poche] = Field(default_factory=list)
    rainures_v: list[RainureV] = Field(default_factory=list, description="Rainures en V (flancs inclinés, ex. 60°) : creux à flancs inclinés")


# --------------------------------------------------------------------------
# Pièce de révolution
# --------------------------------------------------------------------------
class Troncon(_M):
    diametre: float
    longueur: float
    diametre_fin: Optional[float] = Field(None, description="Si renseigné : tronçon conique de diametre à diametre_fin")
    tolerance_diametre: str = ""
    tolerance_longueur: str = ""
    ra: Optional[float] = None
    filetage: str = Field("", description="Filetage extérieur (ex. 'M20x1.5-6g')")
    longueur_filetage: Optional[float] = Field(None, description="null = tout le tronçon")
    filetage_depuis: Literal["gauche", "droite"] = Field("droite", description="Extrémité du tronçon où commence le filet")
    chanfrein_gauche: Optional[float] = Field(None, description="Chanfrein 45° sur l'arête gauche du tronçon")
    chanfrein_droite: Optional[float] = None


class Alesage(_M):
    cote: Literal["gauche", "droite"] = "gauche"
    diametre: float
    profondeur: Optional[float] = Field(None, description="Depuis la face ; null = débouchant")
    tolerance_diametre: str = ""
    tolerance_profondeur: str = ""
    taraudage: str = ""
    chanfrein_entree: Optional[float] = None
    ra: Optional[float] = None
    fond_conique: bool = Field(False, description="Fond de perçage à 118°")


class Gorge(_M):
    repere: str = ""
    position: float = Field(..., description="X du flanc gauche de la gorge depuis la face gauche")
    largeur: float
    diametre_fond: float
    tolerance_diametre: str = ""
    tolerance_largeur: str = ""


class PercageRadial(_M):
    repere: str = ""
    position: float = Field(..., description="X de l'axe du trou depuis la face gauche")
    diametre: float
    traversant: bool = True
    profondeur: Optional[float] = None
    taraudage: str = ""
    tolerance: str = ""


class PercageAxial(_M):
    repere: str = ""
    face: Literal["gauche", "droite"] = "gauche"
    nombre: int = 1
    rayon: float = Field(0, description="Rayon du cercle de perçage (0 = trou centré)")
    angle_depart: float = 90
    diametre: float
    profondeur: Optional[float] = None
    taraudage: str = ""
    profondeur_filet: Optional[float] = None
    tolerance: str = ""


class Meplat(_M):
    repere: str = ""
    position: float = Field(..., description="X de début du méplat")
    longueur: float
    distance_axe: float = Field(..., description="Distance de l'axe au plat (surplat / 2 si deux plats)")
    nombre: Literal[1, 2] = 1


class RainureClavette(_M):
    repere: str = ""
    position: float = Field(..., description="X du début de la rainure depuis la face gauche")
    longueur: float
    largeur: float = Field(..., description="Largeur b de la rainure (ex. 8)")
    profondeur: float = Field(..., description="Profondeur t1 dans l'arbre")
    tolerance_largeur: str = Field("", description="ex. 'P9', 'N9'")
    forme: Literal["fermee", "debouchante"] = Field("fermee", description="fermee = extrémités arrondies (fraise 2 tailles)")


class Revolution(_M):
    troncons: list[Troncon]
    alesages: list[Alesage] = Field(default_factory=list)
    gorges: list[Gorge] = Field(default_factory=list)
    percages_radiaux: list[PercageRadial] = Field(default_factory=list)
    percages_axiaux: list[PercageAxial] = Field(default_factory=list)
    meplats: list[Meplat] = Field(default_factory=list)
    rainures_clavette: list[RainureClavette] = Field(default_factory=list, description="Rainures de clavette, face tournée vers l'observateur")
    cotation_longueurs: Literal["origine", "chaine"] = Field("origine", description="Cotes de longueur depuis la face gauche ou en chaîne")


# --------------------------------------------------------------------------
# Annotations
# --------------------------------------------------------------------------
class CoteParticuliere(_M):
    libelle: str = Field(..., description="Ce que mesure la cote (ex. 'Entraxe alésages A')")
    valeur: float
    tolerance: str = ""


class CoteAngulaire(_M):
    libelle: str = Field(..., description="Où est l'angle (ex. 'Flancs de la rainure en V', 'Poche inclinée', 'Pan coupé côté droit')")
    valeur: float = Field(..., description="Valeur de l'angle en degrés, exactement comme sur le plan")
    tolerance: str = Field("", description="ex. '±0.5°', '+0.2/0'")
    mesure: str = Field("", description="Entre quoi et quoi (ex. 'entre les deux flancs', 'par rapport à la face dessus')")


class Reference(_M):
    lettre: str
    element: str = Field(..., description="Élément de référence (ex. 'Face dessous', 'Axe alésage Ø20H7')")


class ToleranceGeometrique(_M):
    type: Literal[
        "rectitude", "planeite", "circularite", "cylindricite", "forme_ligne", "forme_surface",
        "parallelisme", "perpendicularite", "inclinaison", "position", "coaxialite", "concentricite",
        "symetrie", "battement_simple", "battement_total",
    ]
    valeur: float
    diametrale: bool = Field(False, description="Zone de tolérance cylindrique (Ø)")
    references: list[str] = Field(default_factory=list, description="Lettres de référence dans l'ordre (ex. ['A','B'])")
    element: str = Field(..., description="Élément tolérancé (ex. 'Face dessus', 'Alésages A')")


class SpecPiece(_M):
    cartouche: Cartouche = Field(default_factory=Cartouche)
    matiere: Matiere
    traitements: list[Traitement] = Field(default_factory=list)
    tolerance_generale: str = Field("ISO 2768-mK", description="Tolérance générale du plan client")
    etat_surface: EtatSurface = Field(default_factory=EtatSurface)
    aretes: str = Field("Arêtes cassées 0,2 x 45° maxi", description="Exigence sur les arêtes (texte du plan client si présent)")
    type_piece: Literal["prismatique", "revolution"]
    prismatique: Optional[Prismatique] = None
    revolution: Optional[Revolution] = None
    angles: list[CoteAngulaire] = Field(default_factory=list, description=(
        "TOUS les angles du plan client (60°, 30°, 15°… y compris les petits angles et ceux qui ne sont pas cotés mais "
        "visibles dans le dessin). Imprimés dans le tableau ANGLES du plan. À renseigner EN PLUS du champ « angle » de "
        "l'élément quand il existe (poche, fraisure, motif)"))
    cotes_particulieres: list[CoteParticuliere] = Field(default_factory=list, description="Cotes tolérancées non portées par les éléments ci-dessus")
    references: list[Reference] = Field(default_factory=list)
    tolerances_geometriques: list[ToleranceGeometrique] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list, description="Notes du plan client à reprendre telles quelles")
    points_a_verifier: list[str] = Field(default_factory=list, description="Doutes / hypothèses de l'IA à valider par un humain (non imprimés sur le plan)")
    format_plan: Literal["auto", "A4", "A3"] = "auto"
    separateur_decimal: Literal[",", "."] = ","

    @model_validator(mode="after")
    def _coherence(self):
        if self.type_piece == "prismatique" and self.prismatique is None:
            raise ValueError("type_piece='prismatique' mais le bloc 'prismatique' est absent")
        if self.type_piece == "revolution" and self.revolution is None:
            raise ValueError("type_piece='revolution' mais le bloc 'revolution' est absent")
        if not self.cartouche.date:
            self.cartouche.date = _dt.date.today().isoformat()
        return self

    # ------------------------------------------------------------------
    def reference_fichier(self) -> str:
        import re
        base = self.cartouche.reference_interne or self.cartouche.reference_client or self.cartouche.designation or "piece"
        if self.cartouche.indice and self.cartouche.reference_interne:
            base += f"_ind{self.cartouche.indice}"
        elif self.cartouche.indice_client and not self.cartouche.reference_interne:
            base += f"_ind{self.cartouche.indice_client}"
        return re.sub(r"[^A-Za-z0-9_.-]+", "_", base).strip("_") or "piece"


def schema_json() -> dict:
    return SpecPiece.model_json_schema()
