"""CNX — reprise automatique de plans clients 2D pour l'usinage.

Le paquet lit un plan client (PDF), décrit la pièce dans une spécification
structurée (`SpecPiece`), puis produit un dossier de fabrication : plan PDF
coté avec cartouche / traitements / tolérances, DXF des vues, modèle 3D STEP
(si CadQuery est installé) et une macro SolidWorks d'import.
"""

__version__ = "0.1.0"

from .spec import SpecPiece  # noqa: E402,F401
