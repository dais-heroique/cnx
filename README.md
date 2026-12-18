# CNX — reprise automatique de plans clients pour l'usinage

Tu donnes le **PDF 2D du client** à Claude (Claude Desktop ou Claude Code, avec ton abonnement habituel).
Grâce au serveur MCP CNX, Claude lit tout le plan (cotes, tolérances, ajustements, filetages, matière,
traitements, états de surface, tolérances géométriques, notes, cartouche) et CNX **régénère le dossier
de fabrication** :

| Fichier | Contenu |
|---|---|
| `…_plan.pdf` | Plan de fabrication A4/A3 : vues en projection européenne, cotation, repères + tableau des éléments, cotes tolérancées avec mini/maxi (ISO 286), tolérances géométriques, notes, traitements, cartouche complet, vue isométrique, masse |
| `….FCStd` | **FreeCAD** (gratuit, remplace SolidWorks) : pièce 3D + mise en plan TechDraw (cartouche rempli, vues, iso) + feuille d'infos |
| `….step` / `….stl` | Modèle 3D (moteur OpenCascade gratuit) pour la FAO, FreeCAD ou SolidWorks |
| `…_vues.dxf` | Vues à l'échelle 1 (calques CONTOUR / CACHE / AXE) |
| `…_rapport.md` | Ce que l'humain doit vérifier (doutes de l'IA, hypothèses), points d'attention traitements / matière |
| `…_freecad.FCMacro` | Macro qui recrée le `.FCStd` (si FreeCAD a été installé après coup) |

**Aucune clé API, aucune licence, rien à payer en plus** : Claude utilise ton abonnement (les traitements
comptent dans ses limites d'utilisation normales) ; FreeCAD, Python et CNX sont gratuits.

## Installation : un seul PC, un double-clic
Tout tourne sur le PC où Claude est installé ; **SolidWorks n'est pas nécessaire** (FreeCAD le remplace),
le PC qui porte la licence SolidWorks peut rester éteint.

Extraire `CNX_Kit_Installation.zip`, double-cliquer sur `INSTALLER_CNX.bat`. Il installe (winget) Python 3.12,
Claude Code, FreeCAD et, si tu veux, Claude Desktop ; puis CNX, sa déclaration dans Claude Code et Claude
Desktop, les raccourcis du Bureau, la connexion à ton compte Claude et une pièce d'essai.

Le kit et le guide PDF se fabriquent avec `python kit/construire_kit.py` (sortie dans `kit/dist/`).
Tout le détail (étapes, utilisation, FreeCAD, dépannage) est dans
`Guide_installation_CNX.pdf`, inclus dans le kit.

Installation à la main, dans PowerShell :
```powershell
winget install -e --id Python.Python.3.12 --scope user
winget install -e --id Anthropic.ClaudeCode      # ou : irm https://claude.ai/install.ps1 | iex
winget install -e --id FreeCAD.FreeCAD
# fermer et rouvrir PowerShell, puis :
claude                                            # connexion à ton compte Claude (une fois), puis /exit
cd C:\CNX\programme                              # code CNX (dossier cnx-source du kit)
py -3.12 scripts\installer.py --dossier C:\CNX --societe "Mon atelier"
claude mcp list                                   # doit afficher : cnx ... Connected
C:\CNX\programme\cnx_interface.bat               # ouvre l'interface
```
À tout moment : raccourci **CNX - Diagnostic** (ou `python -m cnx.cli diagnostic`).

## Mise à jour (une commande, sur le PC Windows)
Raccourci **CNX - Mettre à jour** sur le Bureau, ou `C:\CNX\programme\METTRE_A_JOUR_CNX.bat`. Il télécharge la
dernière version depuis GitHub, met à jour les composants et vérifie avec une pièce d'essai ; tes plans, dossiers,
`noms_a_masquer.txt` et ta connexion à Claude sont conservés. Installation ancienne sans raccourci, une seule fois,
dans PowerShell :
```powershell
irm https://raw.githubusercontent.com/dais-heroique/cnx/claude/charming-dirac-3kf7nl/scripts/mettre_a_jour.ps1 -OutFile $env:TEMP\cnx_maj.ps1; powershell -NoProfile -ExecutionPolicy Bypass -File $env:TEMP\cnx_maj.ps1
```
Branche suivie : `claude/charming-dirac-3kf7nl` (changeable avec `-Branche main` une fois fusionnée).

## Utilisation

### L'interface : tu déposes, Claude fait tout (recommandé)
Raccourci **CNX - Interface (déposer les plans)** : une page s'ouvre (http://127.0.0.1:8765, accessible
uniquement depuis ce PC). Glisse un ou plusieurs PDF clients dedans : chaque plan est traité par Claude Code
(ton abonnement), l'avancement s'affiche en direct (lecture du plan, zoom, génération…), puis
**Voir le plan PDF**, **Ouvrir dans FreeCAD**, **Ouvrir le dossier** et la liste des points à vérifier.
Tous les dossiers déjà générés restent listés. En ligne de commande : `python -m cnx.cli interface`.

### Confidentialité : Claude ne voit pas le nom du client
Avant tout envoi, CNX crée **sur le PC** une copie masquée du plan : nom du client (champ de l'interface ou liste
`C:\CNX\noms_a_masquer.txt`), libellé « Client : … », raisons sociales (SAS, SARL, Inc., GmbH…), e-mails,
téléphones, sites web, logos, métadonnées et nom de fichier sont remplacés par des codes (`CLIENT-7F3A-1`…).
Claude ne travaille qu'avec ces codes ; CNX remet les vrais noms dans les fichiers à la fin, localement
(la table des codes ne quitte jamais le PC). Pendant le traitement automatique, Claude n'a **aucun outil
intégré** (`--tools ""` : ni fichiers, ni commandes, ni internet), seulement les outils CNX, et chaque échange
est contrôlé pour qu'aucun nom masqué n'y apparaisse. Vérifié en réel : zéro occurrence du client dans le
journal complet de la session Claude. Les PDF scannés (sans texte) sont bloqués par défaut. Désactivation :
`CNX_MASQUAGE=0`.

### Rien ne doit être oublié : angles, petits détails
Claude ne se fie pas à ses yeux seuls. CNX lui fournit, calculé sur le PC :
- **`inventaire_plan`** : tous les angles écrits (60°, 15°…) **et tous les segments obliques réellement tracés**
  dans le dessin (un creux à 60° est détecté même si l'angle n'est écrit nulle part), avec leur position, les angles
  entre deux faces voisines, tous les Ø, R, filetages, ajustements ;
- **`balayage_plan`** : le plan entier en tuiles agrandies (3 x 3) lues l'une après l'autre ;
- **`verifier_couverture`** : compare le plan à la description et liste tout ce qui manque. Le même contrôle est
  rejoué automatiquement à la génération, puis une dernière fois sur ton PC à la fin (écrit dans le rapport et
  affiché en orange dans l'interface). La description a une liste **`angles`** (tout angle y figure, imprimé dans le
  tableau ANGLES du plan) et des **rainures en V** (angle inclus, profondeur/ouverture, position) dessinées dans les
  vues, le STEP et le fichier FreeCAD. Les autres formes inclinées (pan coupé, flancs de poche inclinés, perçage
  incliné) sont consignées dans les angles et les points à vérifier, mais pas encore dessinées.

### Perçages et plans de plusieurs pages
- **Recensement de tous les cercles dessinés** (donc de tous les perçages, même non cotés) sur **chaque page**, avec
  l'échelle du dessin déduite des Ø écrits, regroupés par trou (un trou taraudé ou lamé = cercles concentriques).
  Le contrôle de couverture compare ce décompte à la description : « 4 trous Ø6,6 dessinés, 2 décrits », « cercle Ø5
  sur la page 2 : aucun perçage de ce diamètre décrit ». Si l'échelle ne peut pas être déduite, ou si le plan est un
  scan, il le dit explicitement au lieu de laisser croire que tout est vérifié.
- Les **tableaux** du PDF (tableaux de perçage, nomenclatures) sont extraits tels quels.
- **Toutes les pages** : analyse et inventaire couvrent chaque page ; `balayage_plan(page=N)` est exigé pour chaque
  page et le contrôle signale les pages jamais balayées. Un PDF de plusieurs pages = une seule pièce (vues, coupes,
  détails) ; des références différentes sont signalées dans les points à vérifier.

### Avec Claude Code
Déposer le PDF dans **CNX - 1 Déposer les plans clients** (Bureau), ouvrir **CNX - Claude Code**, puis :
```
/reprendre-plan entrees\plan_client.pdf
```
Claude lit le plan (textes exacts + images, zoom sur le cartouche et les cotes), écrit la spécification,
génère le dossier dans `C:\CNX\sorties\<référence>\`, compare le résultat au plan client, corrige si besoin
et te donne la liste des points à vérifier. Tu peux ajouter des consignes après le chemin
(« origine des cotes au centre de l'alésage », « garder l'orientation du client »…).

### Avec Claude Desktop
Nouvelle conversation : « Reprends le plan `C:\CNX\entrees\plan_client.pdf` » (ou menu **+** → *cnx* →
*reprise_plan_client*). Même résultat.

### Automatique, sans personne : dossier surveillé
Lancer le raccourci **CNX - Mode automatique** et laisser la fenêtre ouverte. Chaque PDF déposé dans
`C:\CNX\entrees` est traité par Claude Code en arrière-plan (environ 1 minute par plan simple). Le dossier
de fabrication arrive dans `C:\CNX\sorties`, le PDF client est rangé dans `entrees\traites` (ou
`entrees\erreurs` en cas d'échec).

Un seul plan en ligne de commande : `.venv\Scripts\python -m cnx.cli auto C:\CNX\entrees\plan.pdf`.

## FreeCAD à la place de SolidWorks
Double-cliquer sur le `.FCStd` : la pièce 3D s'ouvre ; `Mise_en_plan` contient la mise en plan (projection
européenne, iso, cartouche FreeCAD rempli) à compléter avec l'atelier TechDraw et à exporter en PDF/DXF ;
`Infos` contient client, références, matière, traitements et points à vérifier. Testé avec FreeCAD
(génération sans interface + ouverture et export de la mise en plan).

Option : si un jour tu veux aussi importer les pièces dans SolidWorks, `CNX_SOLIDWORKS=1` ajoute une macro
d'import `.swb` dans chaque dossier (non testée faute de SolidWorks).

## Fiabilité : ce qu'il faut savoir
- Testé de bout en bout avec Claude Code sur un plan client fictif (style anglais, cotes depuis le bord
  droit, OAD avec épargne) : cotes, positions recalculées, matière, traitement, tolérances, quantité justes ;
  Claude a signalé de lui-même une incohérence du plan (taraudage plus profond que la plaque) et une cote
  manquante. Un vrai plan client reste le meilleur test.
- Sur un scan de mauvaise qualité, une cote peut être mal lue : l'IA doit alors l'inscrire dans les
  « points à vérifier ». **Un contrôle humain reste nécessaire avant lancement**, comme pour un plan repris
  par un dessinateur ; le plan porte la mention « à vérifier ».
- Le tableau des cotes tolérancées est calculé (ISO 286 vérifié par les tests), pas lu par l'IA.

## Ce que sait représenter CNX
- **Pièces prismatiques** (plaques, blocs, brides plates) : contour rectangle (congés/chanfreins d'angle),
  disque ou polygone ; perçages débouchants/borgnes, ajustés, taraudés (M, M fin, G), lamages, fraisures,
  chanfreins, sur les 6 faces ; motifs en grille, circulaires, linéaires ; poches rectangulaires, oblongues,
  circulaires, ouvertes (épaulements).
- **Pièces de révolution** (axes, bagues, entretoises) : tronçons cylindriques/coniques, chanfreins,
  filetages, alésages et taraudages depuis chaque face, gorges, perçages radiaux et axiaux, méplats,
  rainures de clavette ; demi-coupe automatique.
- Ce qui sort de ce modèle (surfaces gauches, mécano-soudé, tôlerie pliée…) est signalé dans les points à
  vérifier. Exemples : `exemples/*.json` et `exemples/resultats/*.pdf`.

## Outils du serveur MCP
`lister_plans`, `analyser_plan_pdf`, `zoomer_plan`, `obtenir_schema_spec`, `valider_specification`,
`generer_dossier_fabrication`, `comparer_plans`, `calculer_ajustement`, `tolerance_generale`,
`info_filetage`, `rechercher_matiere`, `info_traitement`, `etat_serveur` ; invite `reprise_plan_client`.

## Structure du code
```
cnx/spec.py            description structurée de la pièce = contrat entre Claude et le moteur
cnx/consignes.py       conventions de repère et procédure suivie par Claude
cnx/normes/            ISO 286, ISO 2768, filetages, matières (équivalences AFNOR/EN/AISI), traitements
cnx/dessin/            vues, cotation, mise en page, cartouche (ReportLab)
cnx/cad3d.py           modèle 3D, STEP/STL, vue isométrique (CadQuery)
cnx/pdf_client.py      lecture du PDF client (PyMuPDF)
cnx/serveur_mcp.py     serveur MCP
cnx/cli.py             ligne de commande : auto / surveiller (via Claude Code), generer, diagnostic
scripts/installer.py   installateur (appelé par installer_windows.bat / installer.sh)
```

Optionnel, non nécessaire : `api/` + `public/` contiennent une interface web et `cnx/ia.py` un mode
« clé API » (payant). Ils ne servent pas dans l'utilisation décrite ci-dessus.
