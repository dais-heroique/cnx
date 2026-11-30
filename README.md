# CNX — reprise automatique de plans clients pour l'usinage

CNX remplace le travail de reprise de plan : on lui donne le **PDF 2D du client**, l'IA (Claude) lit
toutes les informations (cotes, tolérances, ajustements, filetages, matière, traitements, états de
surface, tolérances géométriques, notes, cartouche) et CNX **régénère automatiquement** :

| Livrable | Contenu |
|---|---|
| `…_plan.pdf` | Plan de fabrication A4/A3 : vues en projection européenne, cotation (ordonnées, diamètres, tolérances), repères + tableau des éléments, tableau des cotes tolérancées (mini/maxi calculés ISO 286), tolérances géométriques, notes, traitements, cartouche complet, vue isométrique, masse |
| `….step` / `….stl` | Modèle 3D (OpenCascade via CadQuery, gratuit) pour la FAO ou SolidWorks |
| `…_vues.dxf` | Vues à l'échelle 1 (calques CONTOUR / CACHE / AXE) pour esquisse CAO ou FAO |
| `…_import_solidworks.swb` | Macro SolidWorks : import du STEP, propriétés du cartouche, matière, sauvegarde `.SLDPRT` + mise en plan 3 vues |
| `…_rapport.md` | Ce que l'humain doit vérifier (doutes de l'IA, hypothèses), points d'attention traitements / matière |
| `…_spec.json` | La description structurée de la pièce (rejouable, modifiable) |

Tout est **gratuit côté logiciel** (Python, CadQuery/OpenCascade, ReportLab). Seuls les appels à
Claude sont payants (clé API Anthropic) — ou inclus dans votre abonnement si vous passez par
Claude Desktop + MCP.

```
PDF client ──► Claude lit le plan ──► spécification JSON ──► moteur CNX ──► plan PDF + STEP + DXF + macro
                     ▲                         │                                   │
                     └──── contrôle croisé : Claude compare plan client / plan généré et corrige
```

## Trois façons de l'utiliser

### 1. Application web (Vercel) — le plus simple pour l'atelier
Glisser le PDF → « Analyser avec l'IA » → vérifier le résumé et les points signalés → « Générer le plan »
→ télécharger le PDF ou le dossier complet (.zip). Bouton « Contrôle croisé IA » pour faire comparer
les deux plans par Claude et appliquer ses corrections.

**Déploiement** : importer ce dépôt GitHub dans Vercel (aucune configuration de build), puis dans
*Settings → Environment Variables* :

| Variable | Rôle |
|---|---|
| `ANTHROPIC_API_KEY` | clé API Anthropic (console.anthropic.com) |
| `CNX_MOT_DE_PASSE` | **obligatoire** : clé d'accès à saisir dans l'interface (sans elle l'API refuse tout, pour protéger vos crédits) |
| `CNX_SOCIETE` | nom de votre atelier dans le cartouche |
| `CNX_MODELE` | modèle Claude (défaut `claude-opus-5-5`) |
| `CNX_EFFORT` | `medium` pour aller plus vite, `high` par défaut, `xhigh` pour les plans difficiles |
| `CNX_WORKER_URL` / `CNX_WORKER_CLE` | facultatif : URL d'une instance Docker CNX pour obtenir aussi le STEP depuis Vercel |

Limites Vercel : PDF de 4,5 Mo maximum, durée 300 s par requête, pas de STEP (CadQuery est trop
lourd pour une fonction Vercel : le plan PDF, le DXF et le rapport sont produits ; pour le STEP,
utiliser l'instance locale/Docker ou renseigner `CNX_WORKER_URL`).

### 2. Serveur MCP — Claude Desktop / Claude Code fait le travail
Le serveur MCP donne à l'IA des outils : lire le PDF (textes exacts + images + zoom), obtenir le schéma,
valider la spécification, générer le dossier, comparer visuellement les plans, calculer les ajustements
ISO 286 / ISO 2768, filetages, matières, traitements.

Installation (PC Windows, macOS ou Linux, **pas sur le PC SolidWorks**) :
```bash
git clone https://github.com/dais-heroique/cnx && cd cnx
python -m venv .venv && .venv\Scripts\activate        # (Linux/macOS : source .venv/bin/activate)
pip install -e ".[tout]"
python -m pytest -q tests                               # 14 tests doivent passer
```
Configuration de Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`) :
```json
{
  "mcpServers": {
    "cnx": {
      "command": "C:\\chemin\\cnx\\.venv\\Scripts\\cnx-mcp.exe",
      "env": {
        "CNX_ENTREES": "C:\\CNX\\entrees",
        "CNX_SORTIES": "C:\\CNX\\sorties",
        "CNX_SOCIETE": "Mon atelier"
      }
    }
  }
}
```
Puis dans Claude : « Reprends le plan `C:\CNX\entrees\plan_client.pdf` » (ou utiliser l'invite
`reprise_plan_client`). Claude Code : `claude mcp add cnx -- cnx-mcp`.
Mode HTTP (serveur distant) : `cnx-mcp --http 8765` (variable `CNX_HOTE=0.0.0.0` pour écouter sur le réseau).

### 3. Automatique (dossier surveillé) — sans personne
```bash
set ANTHROPIC_API_KEY=...            # (Linux/macOS : export)
cnx surveiller C:\CNX\entrees -o C:\CNX\sorties
```
Chaque PDF déposé dans `entrees` est lu par Claude, le dossier est généré, contrôlé par Claude
(comparaison des deux plans, correction automatique), puis le PDF est déplacé dans `entrees\traites`.
Un dossier partagé (OneDrive, Google Drive, Syncthing…) permet de récupérer les résultats sur le PC
SolidWorks.

Autres commandes : `cnx auto plan.pdf`, `cnx generer spec.json`, `cnx analyser plan.pdf`,
`cnx web --port 8000` (interface web en local, avec STEP).

## Le PC SolidWorks (sans Claude dessus)
Claude n'est jamais installé sur ce poste. Depuis votre accès à distance (RustDesk — gratuit —,
AnyDesk, Chrome Remote Desktop…) :
1. récupérer le dossier généré (téléchargement depuis l'app web, ou dossier synchronisé) ;
2. dans SolidWorks : *Outils → Macro → Exécuter…* → choisir `…_import_solidworks.swb` (même dossier que le `.step`) ;
3. la macro importe le STEP, remplit les propriétés personnalisées (Designation, Client, RefClient, Matiere,
   Traitement, ToleranceGenerale…), affecte la matière si elle existe dans la bibliothèque, enregistre le
   `.SLDPRT` et crée une mise en plan 3 vues avec votre gabarit par défaut.

> La macro n'a pas pu être testée ici (pas de SolidWorks dans l'environnement de développement) :
> la valider sur une première pièce. Le plan PDF généré par CNX est autonome et ne dépend pas de SolidWorks.

## Docker (tout compris, avec STEP)
```bash
docker build -t cnx .
docker run -p 8000:8000 -e ANTHROPIC_API_KEY=... -e CNX_MOT_DE_PASSE=... cnx
```

## Ce que sait représenter la spécification
- **Pièces prismatiques** (plaques, blocs, brides plates) : contour rectangle (congés/chanfreins d'angle),
  disque ou polygone (congés par sommet) ; perçages débouchants/borgnes, ajustés, taraudés (M, M fin, G),
  lamages, fraisures, chanfreins, sur les 6 faces ; motifs en grille, circulaires, linéaires ; poches
  rectangulaires, oblongues, circulaires, ouvertes (épaulements/feuillures).
- **Pièces de révolution** (axes, bagues, entretoises) : tronçons cylindriques/coniques, chanfreins,
  filetages extérieurs, alésages et taraudages depuis chaque face, gorges, perçages radiaux et axiaux,
  méplats, rainures de clavette ; demi-coupe automatique dès qu'il y a un alésage.
- Annotations : tolérances (ISO 286 ou chiffrées), tolérance générale ISO 2768, états de surface,
  tolérances géométriques avec références, cotes particulières, traitements, notes, cartouche.

Ce qui n'entre pas dans ce modèle (surfaces gauches, pièces mécano-soudées, tôlerie pliée…) est
signalé par l'IA dans les points à vérifier. Exemples complets : `exemples/*.json`.

## Fiabilité : ce qu'il faut savoir
- L'IA lit très bien les PDF vectoriels (exportés d'une CAO) ; sur un scan de mauvaise qualité, elle
  peut se tromper sur une cote : elle doit alors le signaler dans « points à vérifier ».
- Chaque doute, hypothèse (ex. profondeur de perçage non cotée) et incohérence (matière / traitement)
  apparaît dans le rapport et dans l'interface. **Un contrôle humain reste nécessaire avant lancement**,
  comme pour un plan repris par un dessinateur ; le plan porte la mention « à vérifier ».
- Le tableau des cotes tolérancées est calculé (ISO 286 vérifié par les tests), pas lu par l'IA.

## Structure du code
```
cnx/spec.py            modèle de la spécification (Pydantic) = contrat entre l'IA et le moteur
cnx/normes/            ISO 286, ISO 2768, filetages, matières (équivalences AFNOR/EN/AISI), traitements
cnx/dessin/            construction des vues, cotation, mise en page, cartouche (ReportLab)
cnx/cad3d.py           modèle 3D, STEP/STL, vue isométrique (CadQuery, optionnel)
cnx/pdf_client.py      lecture du PDF client (PyMuPDF, optionnel)
cnx/ia.py              appels à Claude : lecture du plan, contrôle croisé
cnx/serveur_mcp.py     serveur MCP
cnx/pipeline.py        génération du dossier complet
api/index.py, public/  application web (FastAPI + page HTML), déployable sur Vercel
```
