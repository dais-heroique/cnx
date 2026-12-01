"""Conventions de la spécification et procédure de reprise d'un plan (partagées par le serveur MCP,
la commande Claude Code et le module API optionnel)."""

CONVENTIONS = """
CONVENTIONS DE LA SPÉCIFICATION (à respecter strictement)
- Unités : mm et degrés. Point décimal dans le JSON (0.05), jamais de virgule.
- type_piece = "revolution" pour une pièce tournée (axe, bague, entretoise, goupille, poulie, bride épaulée...)
  dès qu'elle a des diamètres étagés ; "prismatique" pour une plaque, un bloc, une équerre plate, une bride
  d'épaisseur constante (contour "disque" pour une bride ronde plate).
- PRISMATIQUE : la vue principale est la face « dessus » (plan XY). Origine = coin inférieur gauche de
  l'encombrement (contour rectangle/polygone) ou CENTRE du disque. X vers la droite, Y vers le haut, Z = épaisseur
  (0 = dessous). Les positions des trous/poches sont les coordonnées de leur CENTRE dans ce repère : recalcule-les
  si le client cote en chaîne ou depuis un autre bord (ex. cote 15 depuis le bord droit d'une plaque de 120 -> x = 105).
  Faces : dessus (Z+), dessous (Z-), gauche (X-), droite (X+), bas (Y-), haut (Y+) par rapport à la vue principale.
  Trou latéral face gauche/droite : renseigner y et z ; face bas/haut : x et z.
  Motifs : utiliser "repetition" (grille, circulaire, lineaire) au lieu de répéter les trous.
  Taraudage : "diametre" = Ø nominal (8 pour M8), "taraudage" = "M8" (ou "M8x1-6H"), "profondeur_filet" = longueur
  filetée, "profondeur" = profondeur du perçage si indiquée (sinon null : calculée automatiquement).
  Débouchant = "profondeur": null.
- RÉVOLUTION : axe horizontal, origine sur la face gauche ; "troncons" de gauche à droite (Ø et longueur).
  Les alésages sont comptés depuis leur face (gauche/droite). Gorges, perçages radiaux, perçages axiaux, méplats,
  rainures de clavette sont positionnés en X depuis la face gauche. Choisir l'orientation gauche/droite comme sur
  le plan client.
- Tolérances : recopier EXACTEMENT celles du plan ("H7", "g6", "±0.05", "+0.1/0", "0/-0.02"). Laisser "" quand la
  cote relève de la tolérance générale.
- tolerance_generale : celle du cartouche (ex. "ISO 2768-mK"). Si absente : "ISO 2768-mK" + point_a_verifier.
- Traitements : un objet par traitement, "description" = texte exact du plan ; type parmi la liste de la clé "type".
- etat_surface.ra_general = Ra général du cartouche ; ra_specifiques = les autres Ra présents sur les vues.
- Recopier dans "notes" les notes du plan client utiles à la fabrication (sauf celles déjà portées ailleurs).
- cotes_particulieres : toute cote tolérancée importante qui n'est pas portée par un élément de la spec.
- tolerances_geometriques / references : recopier les cadres de tolérance et les lettres de référence.
- cartouche.reference_interne et cartouche.societe : laisser "" (remplis par l'atelier). dessine_par : "CNX (IA)".
- NE JAMAIS INVENTER SANS LE DIRE : si une cote est absente, illisible ou ambiguë, choisis la valeur la plus
  plausible ET ajoute une entrée claire dans "points_a_verifier" (ex. "Profondeur du lamage A non cotée : 6,4 prise
  (vis CHC M6)"). Idem si un élément du plan n'est pas représentable dans la spec (décris-le dans notes +
  points_a_verifier).
- Plan en pouces : convertir en mm et le signaler dans points_a_verifier.
"""

PROCEDURE = """PROCÉDURE DE REPRISE D'UN PLAN CLIENT (outils du serveur MCP « cnx »)
1. analyser_plan_pdf : textes exacts (cotes, cartouche, notes) + image de chaque page.
2. zoomer_plan sur chaque zone dense (cartouche, notes, vues, cadres de tolérance) jusqu'à avoir tout lu :
   matière, traitements, tolérance générale, états de surface, toutes les cotes, ajustements, filetages,
   chanfreins, rayons, tolérances géométriques, indice, client, n° de plan.
3. obtenir_schema_spec (une fois) puis écrire la spécification JSON en respectant les conventions de repère.
4. valider_specification : corriger jusqu'à « valide »: true ; lire les avertissements.
5. generer_dossier_fabrication : examiner l'aperçu renvoyé et le comparer au plan client (zoomer_plan sur le
   plan généré si besoin). Corriger la spécification et régénérer tant qu'il reste un écart.
6. Terminer par un compte rendu court : dossier généré, hypothèses prises, points à vérifier par l'humain.
Règle absolue : ne jamais inventer une cote sans l'inscrire dans points_a_verifier."""
