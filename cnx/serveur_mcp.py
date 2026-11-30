"""Serveur MCP « CNX » : outils pour qu'une IA reprenne un plan client PDF et génère le dossier de fabrication.

Lancement :
  python -m cnx.serveur_mcp                 (stdio : Claude Desktop, Claude Code, autres clients MCP)
  python -m cnx.serveur_mcp --http 8765     (HTTP « streamable » : client distant)

Variables d'environnement :
  CNX_ENTREES   dossier des plans clients à traiter (défaut ~/CNX/entrees)
  CNX_SORTIES   dossier des dossiers de fabrication générés (défaut ~/CNX/sorties)
  CNX_SOCIETE   nom de l'atelier affiché dans le cartouche
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:  # SDK MCP 2.x
    from mcp.server.mcpserver import Image, MCPServer as _Serveur
except ImportError:  # SDK MCP 1.x
    from mcp.server.fastmcp import FastMCP as _Serveur, Image

from . import cad3d
from .normes import filetages as _fil
from .normes.matieres import trouver_matiere
from .normes.tolerances import ajustement_iso286, parse_classe_iso2768, tolerance_generale_iso2768, tolerances_geometriques_iso2768
from .normes.traitements import TRAITEMENTS, trouver_traitement
from .pipeline import controles_metier, generer_dossier, valider_spec
from .spec import SpecPiece

ENTREES = Path(os.environ.get("CNX_ENTREES", Path.home() / "CNX" / "entrees")).expanduser()
SORTIES = Path(os.environ.get("CNX_SORTIES", Path.home() / "CNX" / "sorties")).expanduser()
EXEMPLES = Path(__file__).resolve().parent.parent / "exemples"

INSTRUCTIONS = """Serveur CNX : reprise de plans clients 2D (PDF) pour l'usinage.
Méthode recommandée :
1. lister_plans -> choisir le PDF ; analyser_plan_pdf -> textes exacts + images des pages.
2. zoomer_plan sur les zones denses (cartouche, cotes, notes, tolérances) jusqu'à tout lire.
3. obtenir_schema_spec -> écrire la spécification JSON (conventions de repère : voir le schéma).
4. valider_specification -> corriger jusqu'à 0 erreur.
5. generer_dossier_fabrication -> plan PDF + STEP + DXF + macro SolidWorks + rapport ; examiner l'aperçu
   renvoyé et le comparer au plan client (comparer_plans), corriger la spec et régénérer si besoin.
6. Restituer les 'points à vérifier' à l'humain. Ne jamais inventer une cote sans la signaler."""

mcp = _Serveur("cnx-plans", instructions=INSTRUCTIONS)


def _chemin_pdf(chemin: str) -> Path:
    p = Path(chemin).expanduser()
    if not p.is_absolute() and not p.exists():
        p = ENTREES / chemin
    if not p.exists():
        raise FileNotFoundError(f"PDF introuvable : {p}")
    if p.suffix.lower() != ".pdf":
        raise ValueError("Le fichier doit être un PDF")
    return p


def _png(octets: bytes):
    return Image(data=octets, format="png")


# =========================================================================== lecture du plan client
@mcp.tool()
def lister_plans(dossier: str = "") -> str:
    """Liste les plans PDF à traiter (dossier d'entrée CNX_ENTREES par défaut)."""
    d = Path(dossier).expanduser() if dossier else ENTREES
    d.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(d.glob("**/*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not pdfs:
        return f"Aucun PDF dans {d}. Déposer les plans clients dans ce dossier."
    return "\n".join(f"{p} ({p.stat().st_size // 1024} Ko)" for p in pdfs[:200])


@mcp.tool()
def analyser_plan_pdf(chemin: str, avec_images: bool = True, dpi: int = 110) -> list:
    """Analyse un plan client PDF : textes positionnés (cotes exactes si PDF vectoriel), détections
    (matière, traitements, ajustements, filetages, rugosités, tolérance générale) et image de chaque page.
    Les positions sont en mm depuis le coin haut-gauche de la page."""
    from .pdf_client import analyser_pdf, rendre_page_png
    p = _chemin_pdf(chemin)
    a = analyser_pdf(str(p))
    resume = {k: v for k, v in a.items() if k != "pages"}
    resume["pages"] = []
    for pg in a["pages"]:
        resume["pages"].append({k: v for k, v in pg.items() if k not in ("texte_brut",)})
    sortie = [json.dumps(resume, ensure_ascii=False)[:90000]]
    if avec_images:
        for i in range(min(a["nb_pages"], 4)):
            sortie.append(_png(rendre_page_png(str(p), i + 1, dpi=dpi)))
    return sortie


@mcp.tool()
def zoomer_plan(chemin: str, page: int = 1, x0: float = 0, y0: float = 0, x1: float = 100, y1: float = 100, dpi: int = 220):
    """Image zoomée d'une zone du plan. x0,y0,x1,y1 en POURCENTAGE de la page (0 = gauche/haut, 100 = droite/bas).
    Ex. cartouche en bas à droite : x0=55, y0=70, x1=100, y1=100."""
    from .pdf_client import rendre_page_png
    return _png(rendre_page_png(str(_chemin_pdf(chemin)), page, dpi=dpi, zone=(x0, y0, x1, y1)))


# =========================================================================== spécification
@mcp.tool()
def obtenir_schema_spec() -> str:
    """Schéma JSON de la spécification de pièce + conventions de repère + deux exemples complets."""
    from .ia import CONVENTIONS
    ex = {}
    for nom in ("plaque_support", "axe_entrainement"):
        f = EXEMPLES / f"{nom}.json"
        if f.exists():
            ex[nom] = json.loads(f.read_text(encoding="utf-8"))
    return (CONVENTIONS + "\n\nSCHÉMA :\n" + json.dumps(SpecPiece.model_json_schema(), ensure_ascii=False) +
            "\n\nEXEMPLES :\n" + json.dumps(ex, ensure_ascii=False))


@mcp.tool()
def valider_specification(spec_json: str) -> str:
    """Valide une spécification JSON. Renvoie les erreurs de structure, les contrôles métier, la masse,
    les cotes tolérancées calculées (mini/maxi) et les avertissements de construction."""
    spec, erreurs = valider_spec(spec_json)
    if spec is None:
        return json.dumps({"valide": False, "erreurs": erreurs}, ensure_ascii=False, indent=1)
    from .dessin import construire_dessin
    try:
        d = construire_dessin(spec)
    except Exception as e:
        return json.dumps({"valide": False, "erreurs": [f"Construction impossible : {e}"]}, ensure_ascii=False)
    return json.dumps({
        "valide": True,
        "controles_metier": controles_metier(spec),
        "avertissements": d.avertissements,
        "masse_kg": round(d.masse_kg, 4) if d.masse_kg else None,
        "elements": [f"{e.repere} x{e.quantite} : {e.designation}" for e in d.elements],
        "cotes_tolerancees": [{"cote": a[0], "tol": a[1], "mini": round(a[4] + a[3], 4), "maxi": round(a[4] + a[2], 4)} for a in d.ajustements],
    }, ensure_ascii=False, indent=1)


@mcp.tool()
def generer_dossier_fabrication(spec_json: str, dossier_sortie: str = "", avec_3d: bool = True, apercu_dpi: int = 100) -> list:
    """Génère le dossier de fabrication : plan PDF (vues, cotes, cartouche, traitements, tableaux),
    STEP + STL (si CadQuery installé), DXF des vues, macro SolidWorks d'import, spec JSON et rapport.
    Renvoie le résumé + un aperçu PNG du plan généré à comparer au plan client."""
    spec, erreurs = valider_spec(spec_json)
    if spec is None:
        return [json.dumps({"erreur": "Spécification invalide", "erreurs": erreurs}, ensure_ascii=False)]
    if not spec.cartouche.societe and os.environ.get("CNX_SOCIETE"):
        spec.cartouche.societe = os.environ["CNX_SOCIETE"]
    dossier = Path(dossier_sortie).expanduser() if dossier_sortie else SORTIES / spec.reference_fichier()
    res = generer_dossier(spec, str(dossier), avec_3d=avec_3d)
    sortie = [json.dumps(res, ensure_ascii=False, indent=1)]
    try:
        from .pdf_client import rendre_page_png
        sortie.append(_png(rendre_page_png(res["plan_pdf"], 1, dpi=apercu_dpi)))
    except Exception as e:
        sortie.append(f"(aperçu indisponible : {e})")
    return sortie


@mcp.tool()
def comparer_plans(chemin_plan_client: str, chemin_plan_genere: str, page_client: int = 1, dpi: int = 90) -> list:
    """Renvoie côte à côte l'image du plan client et celle du plan généré pour contrôle visuel."""
    from .pdf_client import rendre_page_png
    return ["Plan client :", _png(rendre_page_png(str(_chemin_pdf(chemin_plan_client)), page_client, dpi=dpi)),
            "Plan généré :", _png(rendre_page_png(str(_chemin_pdf(chemin_plan_genere)), 1, dpi=dpi))]


# =========================================================================== normes
@mcp.tool()
def calculer_ajustement(nominal: float, code: str) -> str:
    """Écarts ISO 286 d'un ajustement (ex. 22, 'H7' -> +0.021/0 ; 25, 'g6')."""
    sup, inf = ajustement_iso286(nominal, code)
    return json.dumps({"nominal": nominal, "code": code, "ecart_sup": sup, "ecart_inf": inf,
                       "mini": round(nominal + inf, 4), "maxi": round(nominal + sup, 4)})


@mcp.tool()
def tolerance_generale(nominal: float, classe: str = "ISO 2768-mK", nature: str = "lineaire") -> str:
    """Tolérance générale ISO 2768 applicable à une cote (nature : lineaire, rayon, angle)."""
    c, g = parse_classe_iso2768(classe)
    v = tolerance_generale_iso2768(nominal, c, nature)
    res = {"classe": c, "nominal": nominal, "nature": nature, "ecart": v, "unite": "minutes d'angle" if nature == "angle" else "mm"}
    if g:
        res["geometrique_" + g] = tolerances_geometriques_iso2768(nominal, g)
    return json.dumps(res, ensure_ascii=False)


@mcp.tool()
def info_filetage(designation: str) -> str:
    """Pas, Ø de perçage avant taraudage, passage de vis et lamage CHC d'un filetage (M8, M10x1, G1/4)."""
    f = _fil.info_filetage(designation)
    if f["type"] == "metrique":
        f["passage_vis_fin_moyen_large"] = _fil.PASSAGE.get(int(f["diametre"]) if f["diametre"].is_integer() else f["diametre"])
        f["lamage_chc"] = _fil.lamage_chc(f["diametre"])
    return json.dumps(f, ensure_ascii=False)


@mcp.tool()
def rechercher_matiere(texte: str) -> str:
    """Identifie une matière (désignations anciennes AFNOR, EN, AISI, W.Nr, noms commerciaux)."""
    m = trouver_matiere(texte)
    return json.dumps(m.to_dict() if m else {"trouve": False, "texte": texte}, ensure_ascii=False)


@mcp.tool()
def info_traitement(texte: str = "") -> str:
    """Informations sur un traitement (normes, épaisseurs, points d'attention). Vide = liste des traitements."""
    if not texte:
        return json.dumps([{"cle": t.cle, "libelle": t.libelle} for t in TRAITEMENTS], ensure_ascii=False)
    t = trouver_traitement(texte)
    return json.dumps(t.to_dict() if t else {"trouve": False}, ensure_ascii=False)


@mcp.tool()
def traiter_plan_automatiquement(chemin: str, consignes: str = "") -> list:
    """Chaîne complète sans intervention : lecture du plan par Claude via l'API (ANTHROPIC_API_KEY requise sur
    la machine du serveur), génération du dossier, contrôle croisé par Claude et correction éventuelle."""
    from .ia import extraire_spec, verifier
    from .pdf_client import rendre_page_png
    p = _chemin_pdf(chemin)
    pdf = p.read_bytes()
    ext = extraire_spec(pdf, consignes)
    if not ext["valide"]:
        return [json.dumps({"erreur": "Spécification non valide", **ext}, ensure_ascii=False)]
    spec = SpecPiece.model_validate(ext["spec"])
    if os.environ.get("CNX_SOCIETE"):
        spec.cartouche.societe = spec.cartouche.societe or os.environ["CNX_SOCIETE"]
    dossier = SORTIES / spec.reference_fichier()
    res = generer_dossier(spec, str(dossier))
    ver = verifier(pdf, Path(res["plan_pdf"]).read_bytes(), spec)
    if ver.get("spec_corrigee") and ver.get("ecarts"):
        spec = SpecPiece.model_validate(ver["spec_corrigee"])
        res = generer_dossier(spec, str(dossier))
    res["analyse_ia"] = ext["analyse"]
    res["ecarts_corriges"] = ver.get("ecarts", [])
    return [json.dumps(res, ensure_ascii=False, indent=1), _png(rendre_page_png(res["plan_pdf"], 1, dpi=100))]


@mcp.tool()
def etat_serveur() -> str:
    """Configuration du serveur : dossiers, disponibilité du modèle 3D (CadQuery), clé API."""
    return json.dumps({
        "entrees": str(ENTREES), "sorties": str(SORTIES), "cadquery": cad3d.disponible(),
        "cle_api_anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")), "societe": os.environ.get("CNX_SOCIETE", ""),
    }, ensure_ascii=False)


@mcp.prompt()
def reprise_plan_client(chemin_pdf: str) -> str:
    """Procédure complète de reprise d'un plan client."""
    return (f"Reprends le plan client {chemin_pdf} pour l'atelier.\n{INSTRUCTIONS}\n"
            "Lis absolument tout : cartouche (client, n° de plan, indice, désignation, matière, traitement, tolérance "
            "générale, état de surface), toutes les vues et cotes, tolérances et ajustements, filetages, chanfreins, "
            "notes. Termine par un résumé : fichiers générés, hypothèses prises, points à vérifier.")


def main():
    args = sys.argv[1:]
    if "--http" in args:
        i = args.index("--http")
        port = int(args[i + 1]) if len(args) > i + 1 else 8765
        hote = os.environ.get("CNX_HOTE", "127.0.0.1")
        try:
            mcp.run("streamable-http", host=hote, port=port)
        except TypeError:
            mcp.settings.host, mcp.settings.port = hote, port
            mcp.run("streamable-http")
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
