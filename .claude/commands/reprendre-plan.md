---
description: Reprendre un plan client PDF et générer le dossier de fabrication (plan PDF, STEP, fichier FreeCAD, DXF)
argument-hint: <chemin du PDF client> [consignes]
allowed-tools: mcp__cnx__*
---

Reprends le plan client suivant pour l'atelier et génère son dossier de fabrication avec les outils du serveur MCP `cnx` :

$ARGUMENTS

Procédure :
1. `analyser_plan_pdf` sur le PDF (si seul un nom de fichier est donné, il est cherché dans le dossier d'entrée ; `lister_plans` pour voir les plans disponibles).
2. `zoomer_plan` sur chaque zone dense (cartouche, notes, vues, cadres de tolérance) jusqu'à avoir tout lu : client, n° de plan, indice, désignation, matière, traitements, tolérance générale, états de surface, toutes les cotes, ajustements, filetages, chanfreins, rayons, tolérances géométriques, quantité.
3. `obtenir_schema_spec` puis rédiger la spécification JSON en respectant les conventions de repère (positions recalculées depuis l'origine imposée si le client cote depuis un autre bord).
4. `valider_specification` jusqu'à « valide »: true ; lire les avertissements.
5. `generer_dossier_fabrication`, puis comparer l'aperçu renvoyé au plan client (`zoomer_plan` sur les deux fichiers si besoin). Corriger et régénérer tant qu'il reste un écart.
6. Terminer par un compte rendu court en français : dossier généré, hypothèses prises, liste des points à vérifier par un humain.

Ne jamais inventer une cote sans l'inscrire dans `points_a_verifier`.
