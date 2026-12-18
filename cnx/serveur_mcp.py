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
from .consignes import CONVENTIONS, PROCEDURE
from .pipeline import controles_metier, generer_dossier, valider_spec
from .spec import SpecPiece

ENTREES = Path(os.environ.get("CNX_ENTREES", Path.home() / "CNX" / "entrees")).expanduser()
SORTIES = Path(os.environ.get("CNX_SORTIES", Path.home() / "CNX" / "sorties")).expanduser()
EXEMPLES = Path(__file__).resolve().parent.parent / "exemples"

INSTRUCTIONS = "Serveur CNX : reprise de plans clients 2D (PDF) pour l'usinage.\n" + PROCEDURE

mcp = _Serveur("cnx-plans", instructions=INSTRUCTIONS)


def _id_plan(p: Path) -> str:
    import hashlib
    return "plan:" + hashlib.sha1(str(p.resolve()).encode()).hexdigest()[:8]


def _chemin_pdf(chemin: str) -> Path:
    if chemin.startswith("plan:"):
        for d in (ENTREES, SORTIES):
            for f in d.glob("**/*.pdf"):
                if _id_plan(f) == chemin:
                    return f
        raise FileNotFoundError(f"Plan {chemin} introuvable")
    p = Path(chemin).expanduser()
    if not p.is_absolute() and not p.exists():
        p = ENTREES / chemin
    if not p.exists():
        raise FileNotFoundError(f"PDF introuvable : {p}")
    if p.suffix.lower() != ".pdf":
        raise ValueError("Le fichier doit être un PDF")
    return p


_dernier_plan: dict = {"chemin": None}
_pages_balayees: dict = {}  # plan -> pages balayées en tuiles


def _png(octets: bytes):
    return Image(data=octets, format="png")


def _pour_claude(p: Path) -> Path:
    """Copie masquée du PDF (nom du client, contacts, logos…) : c'est la seule version que Claude voit."""
    from . import masquage as mq
    if not mq.masquage_actif():
        return p
    try:  # copie déjà masquée par CNX (mode automatique) : ne pas la retraiter
        if mq.dossier_masquage().resolve() in p.resolve().parents:
            return p
    except OSError:
        pass
    noms = mq.lire_noms() + list(mq.toutes_les_tables().values())
    import hashlib
    cle = hashlib.sha1(f"{p.resolve()}|{p.stat().st_mtime_ns}|{'|'.join(sorted(noms))}".encode()).hexdigest()[:12]
    dossier = mq.dossier_masquage() / cle
    copie = dossier / "plan.pdf"
    if copie.exists() and (dossier / "masquage.json").exists():
        return copie
    res = mq.masquer_pdf(p, dossier, noms=noms)
    if res.scanne and os.environ.get("CNX_AUTORISER_SCAN") != "1":
        raise PermissionError("PDF scanné (image sans texte) : le nom du client ne peut pas être masqué automatiquement. "
                              "Réglage de confidentialité : ce plan n'est pas montré. Le traiter dans l'interface CNX "
                              "en cochant « Autoriser les PDF scannés », ou définir CNX_AUTORISER_SCAN=1.")
    if any("encore présent" in a for a in res.avertissements):
        raise PermissionError("Masquage incomplet : ce plan n'est pas montré (réglage de confidentialité).")
    return copie


# =========================================================================== lecture du plan client
@mcp.tool()
def lister_plans(dossier: str = "") -> str:
    """Liste les plans PDF à traiter (dossier d'entrée CNX_ENTREES par défaut)."""
    d = Path(dossier).expanduser() if dossier else ENTREES
    d.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(d.glob("**/*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not pdfs:
        return f"Aucun PDF dans {d}. Déposer les plans clients dans ce dossier."
    from . import masquage as mq
    if mq.masquage_actif():
        table = mq._Table("0000", mq.toutes_les_tables())
        noms = mq.lire_noms() + list(table.jetons.values())
        return "Utiliser l'identifiant comme chemin (noms de fichiers masqués pour confidentialité) :\n" + "\n".join(
            f"{_id_plan(p)}  {mq.masquer_texte(p.name, table, noms)} ({p.stat().st_size // 1024} Ko)" for p in pdfs[:200])
    return "\n".join(f"{p} ({p.stat().st_size // 1024} Ko)" for p in pdfs[:200])


@mcp.tool()
def analyser_plan_pdf(chemin: str, avec_images: bool = True, dpi: int = 110) -> list:
    """Analyse un plan client PDF : détections automatiques (matière, traitements, tolérance générale,
    ajustements, filetages, rugosités...), tous les textes avec leur position (cotes exactes si le PDF vient
    d'une CAO) et l'image de chaque page. Positions : x,y en mm depuis le coin haut-gauche ; angle si texte tourné."""
    from .pdf_client import analyser_pdf, rendre_page_png
    from . import masquage as mq
    p = _pour_claude(_chemin_pdf(chemin))
    _dernier_plan["chemin"] = str(p)
    a = analyser_pdf(str(p), max_spans=1200)
    nom_affiche = "plan (version masquée : nom du client et coordonnées remplacés par des codes)" if mq.masquage_actif() else str(p)
    n = a["nb_pages"]
    lignes = [f"Fichier : {nom_affiche}", f"{n} PAGE(S) : lire CHAQUE page (chaque page peut contenir d'autres vues, des coupes, "
              f"des détails, des tableaux de perçages, des notes). {a['remarque']}",
              "DÉTECTIONS : " + json.dumps({k: v for k, v in a["detections"].items() if v}, ensure_ascii=False)]
    budget = max(6000, 45000 // max(n, 1))
    for pg in a["pages"]:
        bloc = [f"\n--- PAGE {pg['page']}/{n} ({pg['format']}, {pg['largeur_mm']} x {pg['hauteur_mm']} mm) ---"]
        if pg["textes_zone_cartouche_probable"]:
            bloc.append("Zone cartouche probable : " + " | ".join(t["texte"] for t in pg["textes_zone_cartouche_probable"]))
        bloc.append("Textes (texte@x,y[,angle]) :")
        bloc.append("; ".join(f"{t['texte']}@{t['x_mm']:g},{t['y_mm']:g}" + (f",{t['angle']}°" if t["angle"] else "")
                              for t in pg["textes"]))
        texte_bloc = "\n".join(bloc)
        if len(texte_bloc) > budget:
            texte_bloc = texte_bloc[:budget] + f"\n[... textes de la page {pg['page']} tronqués : utiliser zoomer_plan / balayage_plan]"
        lignes.append(texte_bloc)
    texte = "\n".join(lignes)
    sortie = [texte]
    if avec_images:
        dpi_pages = dpi if n <= 3 else max(60, int(dpi * 0.7))
        for i in range(min(n, 10)):
            sortie.append(f"Page {i + 1}/{n} :")
            sortie.append(_png(rendre_page_png(str(p), i + 1, dpi=dpi_pages)))
        if n > 10:
            sortie.append(f"(images des pages 11 à {n} non jointes : utiliser balayage_plan(page=N) pour chacune)")
    return sortie


@mcp.tool()
def inventaire_plan(chemin: str) -> str:
    """Inventaire AUTOMATIQUE et exhaustif du plan client : tous les angles écrits (60°, 30°…), tous les segments
    obliques réellement tracés dans le dessin (un angle apparaît même s'il n'est écrit nulle part), les angles entre
    deux faces voisines, tous les Ø, R, filetages, ajustements et chanfreins. À lire AVANT d'écrire la description :
    chaque ligne doit finir dans la spécification. Positions en mm depuis le coin haut-gauche de la page."""
    from .inventaire import inventaire_pdf
    p = _pour_claude(_chemin_pdf(chemin))
    _dernier_plan["chemin"] = str(p)
    inv = inventaire_pdf(p)
    L = [f"INVENTAIRE AUTOMATIQUE (calculé sur le plan, sans interprétation) - {len(inv['pages'])} page(s) : TOUTES les pages sont inventoriées ci-dessous"]
    for pg in inv["pages"]:
        t, g = pg["texte"], pg["geometrie"]
        L.append(f"\n--- Page {pg['page']} ({pg['largeur_mm']} x {pg['hauteur_mm']} mm){' - SCANNÉE : géométrie non analysable' if pg['scanne'] else ''} ---")
        L.append(f"Angles écrits : {', '.join(f'{a:g}°' for a in t['angles']) or 'aucun'}")
        L.append(f"Diamètres : {', '.join(f'Ø{d:g}' for d in t['diametres']) or 'aucun'}")
        L.append(f"Rayons : {', '.join(f'R{d:g}' for d in t['rayons']) or 'aucun'}")
        L.append(f"Filetages : {', '.join(t['filetages']) or 'aucun'}")
        L.append(f"Ajustements/tolérances ISO : {', '.join(t['ajustements']) or 'aucun'}")
        L.append(f"Chanfreins : {', '.join(t['chanfreins']) or 'aucun'}")
        c = pg["cercles"]
        L.append(f"PERÇAGES / CERCLES DESSINÉS : {c['nb_cercles']} cercle(s)" + (f", échelle du dessin estimée 1:{1 / c['echelle']:g}" if c["echelle"] and c["echelle"] < 1
                 else (f", échelle estimée {c['echelle']:g}:1" if c["echelle"] else ", échelle non déterminée (Ø réels non estimés)")))
        regroupes: dict = {}
        for gc in c["groupes"]:
            cle = (tuple(gc["diametres_reels"]) if gc["diametres_reels"] else tuple(gc["diametres_page"]), gc["cache"])
            regroupes.setdefault(cle, []).append(gc["centre"])
        for (diams, cache), centres in sorted(regroupes.items()):
            unite = "Ø réels" if c["echelle"] else "Ø sur la page"
            L.append(f"  {len(centres)} trou(x)/cercle(s) {'(cachés, pointillés) ' if cache else ''}{unite} {', '.join(f'{d:g}' for d in diams)} "
                     f"en (x,y mm page) : {', '.join(f'({x:g};{y:g})' for x, y in centres[:12])}{' …' if len(centres) > 12 else ''}")
        if not c["groupes"]:
            L.append("  aucun cercle vectoriel (plan scanné, ou perçages absents de cette page)")
        for k, tab in enumerate(pg.get("tableaux", []), 1):
            L.append(f"TABLEAU {k} de la page {pg['page']} (à reprendre en entier, ligne par ligne) :")
            for ligne in tab[:40]:
                L.append("  | " + " | ".join(ligne))
        L.append("Segments obliques dessinés (angle par rapport à l'horizontale) :")
        if not g["groupes"]:
            L.append("  aucun (le dessin ne contient que des traits horizontaux/verticaux et des cercles)")
        for gr in g["groupes"]:
            etiquette = " [hachures probables : ignorer]" if gr["hachure_probable"] else ""
            L.append(f"  {gr['angle']:g}° (ou {gr['angle_complementaire']:g}°) : {gr['segments']} trait(s), "
                     f"{gr['longueur_totale_mm']} mm, zone x0,y0,x1,y1 = {gr['zone_mm']}{etiquette}")
        for e in g["angles_entre_voisins"]:
            L.append(f"  ANGLE ENTRE DEUX FACES : {e['angle']:g}° (segments à {e['entre'][0]:g}° et {e['entre'][1]:g}°) zone {e['zone_mm']}")
    L.append("\nDÉCOMPTE OBLIGATOIRE : chaque ligne « trou(x)/cercle(s) » ci-dessus doit correspondre à un perçage de la "
             "description (même diamètre, même nombre ; un trou visible dans deux vues apparaît deux fois). Un cercle non "
             "décrit est presque toujours un perçage oublié.")
    L.append("\nÀ faire : zoomer sur chaque zone listée ci-dessus (zoomer_plan, % de la page = mm / taille de la page) pour "
             "comprendre quelle forme elle représente (rainure en V, pan coupé, poche inclinée, cône…).")
    return "\n".join(L)


@mcp.tool()
def balayage_plan(chemin: str, page: int = 1, colonnes: int = 3, lignes: int = 3, dpi: int = 200) -> list:
    """Balaye UNE PAGE en tuiles agrandies : à appeler pour CHAQUE page du PDF (page=1, page=2…) qui se recouvrent un peu (3 x 3 par défaut) : permet de ne rien rater,
    même les petits angles, petites cotes et notes en marge. Lire chaque tuile l'une après l'autre."""
    from .pdf_client import rendre_page_png
    p = _pour_claude(_chemin_pdf(chemin))
    _dernier_plan["chemin"] = str(p)
    _pages_balayees.setdefault(str(p), set()).add(page)
    colonnes, lignes = max(1, min(colonnes, 5)), max(1, min(lignes, 5))
    rec = 6.0  # recouvrement en % de la page
    sortie = [f"Page {page} : balayage en {colonnes} x {lignes} tuiles (recouvrement {rec:g} %). Ordre : de gauche à droite, de haut en bas."]
    for j in range(lignes):
        for i in range(colonnes):
            x0, x1 = max(0, 100 * i / colonnes - rec), min(100, 100 * (i + 1) / colonnes + rec)
            y0, y1 = max(0, 100 * j / lignes - rec), min(100, 100 * (j + 1) / lignes + rec)
            sortie.append(f"Tuile colonne {i + 1}/{colonnes}, ligne {j + 1}/{lignes} (x {x0:.0f}-{x1:.0f} %, y {y0:.0f}-{y1:.0f} %) :")
            sortie.append(_png(rendre_page_png(str(p), page, dpi=dpi, zone=(x0, y0, x1, y1))))
    return sortie


def _controle_couverture(spec: dict, plan: str | None = None) -> str:
    from .inventaire import couverture, inventaire_pdf, resume_texte
    chemin = plan or _dernier_plan["chemin"]
    if not chemin:
        return "Contrôle de couverture impossible : aucun plan lu (appeler d'abord analyser_plan_pdf)."
    try:
        txt = resume_texte(couverture(spec, inventaire_pdf(chemin)))
        try:
            import pymupdf as _fz
        except ImportError:
            import fitz as _fz
        n = _fz.open(chemin).page_count
        non_vues = [i for i in range(1, n + 1) if i not in _pages_balayees.get(chemin, set())]
        if non_vues and n > 0:
            txt += (f"\nPAGES NON BALAYÉES EN TUILES : {', '.join(map(str, non_vues))} sur {n}. Appeler balayage_plan(page=N) "
                    "pour chacune avant de conclure : elles peuvent contenir des perçages, coupes, tableaux ou notes.")
        return txt
    except Exception as e:  # noqa: BLE001
        return f"Contrôle de couverture indisponible : {type(e).__name__} : {e}"


@mcp.tool()
def verifier_couverture(spec_json: str, plan: str = "") -> str:
    """Compare la description de la pièce au plan client et liste tout ce qui est dans le plan mais PAS dans la
    description : angles écrits, angles dessinés (segments obliques), diamètres, rayons, filetages, ajustements.
    À appeler avant de générer, et à répéter jusqu'à ce que tout soit repris ou justifié dans points_a_verifier."""
    spec, erreurs = valider_spec(spec_json)
    if spec is None:
        return "Spécification invalide : " + "; ".join(erreurs[:10])
    return _controle_couverture(spec.model_dump(), _pour_claude(_chemin_pdf(plan)).as_posix() if plan else None)


@mcp.tool()
def zoomer_plan(chemin: str, page: int = 1, x0: float = 0, y0: float = 0, x1: float = 100, y1: float = 100, dpi: int = 220):
    """Image zoomée d'une zone du plan. x0,y0,x1,y1 en POURCENTAGE de la page (0 = gauche/haut, 100 = droite/bas).
    Ex. cartouche en bas à droite : x0=55, y0=70, x1=100, y1=100."""
    from .pdf_client import rendre_page_png
    return _png(rendre_page_png(str(_pour_claude(_chemin_pdf(chemin))), page, dpi=dpi, zone=(x0, y0, x1, y1)))


# =========================================================================== spécification
@mcp.tool()
def obtenir_schema_spec() -> str:
    """Schéma JSON de la spécification de pièce + conventions de repère + deux exemples complets."""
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
    STEP + STL, fichier FreeCAD .FCStd (pièce + mise en plan, si FreeCAD est installé) et sa macro,
    DXF des vues, spec JSON et rapport.
    Renvoie le résumé + un aperçu PNG du plan généré à comparer au plan client."""
    spec, erreurs = valider_spec(spec_json)
    if spec is None:
        return [json.dumps({"erreur": "Spécification invalide", "erreurs": erreurs}, ensure_ascii=False)]
    if not spec.cartouche.societe and os.environ.get("CNX_SOCIETE"):
        spec.cartouche.societe = os.environ["CNX_SOCIETE"]
    from . import masquage as mq
    dossier = Path(dossier_sortie).expanduser() if dossier_sortie else SORTIES / spec.reference_fichier()
    res = generer_dossier(spec, str(dossier), avec_3d=avec_3d)
    apercu = None
    try:
        from .pdf_client import rendre_page_png
        apercu = _png(rendre_page_png(str(_pour_claude(Path(res["plan_pdf"]))), 1, dpi=apercu_dpi))
    except Exception as e:
        apercu = f"(aperçu indisponible : {e})"
    # remise des vrais noms à la place des codes, sur le PC (Claude ne voit pas ce résultat)
    if mq.masquage_actif() and os.environ.get("CNX_REINJECTION_DIFFEREE") != "1":
        donnees = spec.model_dump()
        jetons = mq.toutes_les_tables()
        if jetons and mq.contient_jetons(donnees):
            spec_finale, _ = valider_spec(mq.reinjecter(donnees, jetons))
            if spec_finale is not None:
                generer_dossier(spec_finale, str(dossier), avec_3d=avec_3d)
                res["noms_reinjectes"] = "les codes masqués ont été remplacés par les vrais noms sur le PC"
    couv = _controle_couverture(spec.model_dump())
    return [json.dumps(res, ensure_ascii=False, indent=1), couv, apercu]


@mcp.tool()
def comparer_plans(chemin_plan_client: str, chemin_plan_genere: str, page_client: int = 1, dpi: int = 90) -> list:
    """Renvoie côte à côte l'image du plan client et celle du plan généré pour contrôle visuel."""
    from .pdf_client import rendre_page_png
    return ["Plan client :", _png(rendre_page_png(str(_pour_claude(_chemin_pdf(chemin_plan_client))), page_client, dpi=dpi)),
            "Plan généré :", _png(rendre_page_png(str(_pour_claude(_chemin_pdf(chemin_plan_genere))), 1, dpi=dpi))]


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
def etat_serveur() -> str:
    """Configuration du serveur : dossiers d'entrée/sortie, disponibilité du modèle 3D (CadQuery)."""
    return json.dumps({
        "entrees": str(ENTREES), "sorties": str(SORTIES), "modele_3d_cadquery": cad3d.disponible(),
        "societe": os.environ.get("CNX_SOCIETE", ""),
    }, ensure_ascii=False)


@mcp.prompt()
def reprise_plan_client(chemin_pdf: str) -> str:
    """Procédure complète de reprise d'un plan client."""
    return f"Reprends le plan client {chemin_pdf} pour l'atelier et génère le dossier de fabrication.\n{PROCEDURE}"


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
