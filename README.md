# CNX — reprise automatique de plans clients pour l'usinage

Tu donnes le **PDF 2D du client** à Claude (Claude Desktop ou Claude Code, avec ton abonnement habituel).
Grâce au serveur MCP CNX, Claude lit tout le plan (cotes, tolérances, ajustements, filetages, matière,
traitements, états de surface, tolérances géométriques, notes, cartouche) et CNX **régénère le dossier
de fabrication** :

| Fichier | Contenu |
|---|---|
| `…_plan.pdf` | Plan de fabrication A4/A3 : vues en projection européenne, cotation, repères + tableau des éléments, cotes tolérancées avec mini/maxi (ISO 286), tolérances géométriques, notes, traitements, cartouche complet, vue isométrique, masse |
| `….step` / `….stl` | Modèle 3D (moteur OpenCascade gratuit) pour la FAO ou SolidWorks |
| `…_vues.dxf` | Vues à l'échelle 1 (calques CONTOUR / CACHE / AXE) |
| `…_import_solidworks.swb` | Macro SolidWorks : import du STEP, propriétés du cartouche, matière, `.SLDPRT` + mise en plan 3 vues |
| `…_rapport.md` | Ce que l'humain doit vérifier (doutes de l'IA, hypothèses), points d'attention traitements / matière |
| `compte_rendu_claude.md` | (mode automatique) le compte rendu de lecture de Claude |

**Aucune clé API, rien à payer en plus** : tout passe par ton compte Claude (les traitements comptent
simplement dans les limites d'utilisation de ton abonnement). Les logiciels utilisés sont gratuits.

## Installation (Windows) — 10 minutes, une seule fois
Sur ton PC habituel, **pas sur le PC SolidWorks**.

1. **Python 3.12** : https://www.python.org/downloads/ — pendant l'installation, cocher
   *« Add python.exe to PATH »*.
2. **Claude Code (version terminal)** : l'installer, puis taper `claude` une fois dans un terminal pour
   te connecter avec ton compte Claude. Claude Desktop est facultatif (il marche aussi).
3. **CNX** : sur GitHub, *Code → Download ZIP*, dézipper par exemple dans `C:\cnx`
   (ou `git clone https://github.com/dais-heroique/cnx C:\cnx`).
4. Double-cliquer **`installer_windows.bat`**. Il :
   - crée un environnement Python isolé et installe CNX (moteur 3D compris) ;
   - crée `C:\CNX\entrees` et `C:\CNX\sorties` ;
   - déclare le serveur MCP `cnx` dans Claude Code et dans Claude Desktop (sauvegarde de l'ancienne config) ;
   - installe la commande `/reprendre-plan` dans Claude Code ;
   - crée `cnx_surveiller.bat` (mode automatique) et vérifie le tout.
5. Si tu utilises Claude Desktop : le quitter complètement (icône près de l'horloge → Quitter) puis le relancer.

À tout moment : `.venv\Scripts\python -m cnx.cli diagnostic` vérifie l'installation.
macOS / Linux : `./installer.sh` fait la même chose.

## Utilisation

### Avec Claude Code (recommandé)
Dans un terminal :
```
claude
> /reprendre-plan C:\CNX\entrees\plan_client.pdf
```
Claude lit le plan (textes exacts + images, zoom sur le cartouche et les cotes), écrit la spécification,
génère le dossier dans `C:\CNX\sorties\<référence>\`, compare le résultat au plan client, corrige si besoin
et te donne la liste des points à vérifier. Tu peux ajouter des consignes après le chemin
(« origine des cotes au centre de l'alésage », « garder l'orientation du client »…).

### Avec Claude Desktop
Nouvelle conversation : « Reprends le plan `C:\CNX\entrees\plan_client.pdf` » (ou menu **+** → *cnx* →
*reprise_plan_client*). Même résultat.

### Automatique, sans personne : dossier surveillé
Double-cliquer **`cnx_surveiller.bat`** et laisser la fenêtre ouverte. Chaque PDF déposé dans
`C:\CNX\entrees` est traité par Claude Code en arrière-plan (environ 1 minute par plan simple). Le dossier
de fabrication arrive dans `C:\CNX\sorties`, le PDF client est rangé dans `entrees\traites` (ou
`entrees\erreurs` en cas d'échec). Un dossier synchronisé (OneDrive, Google Drive, Syncthing…) permet
de récupérer les résultats sur le PC SolidWorks.

Un seul plan en ligne de commande : `.venv\Scripts\python -m cnx.cli auto C:\CNX\entrees\plan.pdf`.

## Le PC SolidWorks (sans Claude dessus)
Depuis ton accès à distance (RustDesk — gratuit —, AnyDesk, Chrome Remote Desktop…) :
1. récupérer le dossier généré (dossier synchronisé ou copie) ;
2. SolidWorks : *Outils → Macro → Exécuter…* → `…_import_solidworks.swb` (dans le même dossier que le `.step`) ;
3. la macro importe le STEP, remplit les propriétés personnalisées (Designation, Client, RefClient, Matiere,
   Traitement, ToleranceGenerale…), affecte la matière si elle existe dans la bibliothèque, enregistre le
   `.SLDPRT` et crée une mise en plan 3 vues avec ton gabarit par défaut.

> La macro n'a pas pu être testée (pas de SolidWorks dans l'environnement de développement) : la valider
> sur une première pièce. Le plan PDF généré par CNX est autonome et ne dépend pas de SolidWorks.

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
