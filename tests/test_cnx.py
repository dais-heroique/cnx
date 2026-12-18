"""Tests de non-régression : normes, spec, génération du dossier, logique IA (modèle simulé)."""

import json
import os
import sys
import types
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from cnx.normes.tolerances import ajustement_iso286, parse_tolerance  # noqa: E402
from cnx.pipeline import generer_dossier, generer_en_memoire, valider_spec  # noqa: E402
from cnx.spec import SpecPiece  # noqa: E402

EXEMPLES = sorted((RACINE / "exemples").glob("*.json"))


def _pdf_test(chemin, lignes=("PART No. 4471-02", "CLIENT : ACME ROBOTICS INC.", "Contact : j.martin@acme-robotics.com",
                              "Tel. 01 23 45 67 89", "MATERIAL: AL 6082-T6", "100 x 60 x 12")):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(chemin))
    c.setAuthor("Jean Martin - ACME Robotics")
    for i, t in enumerate(lignes):
        c.drawString(72, 750 - 22 * i, t)
    c.showPage()
    c.save()
    return Path(chemin)


@pytest.mark.parametrize("nominal,code,attendu", [
    (10, "H7", (0.015, 0)), (20, "g6", (-0.007, -0.020)), (15, "K7", (0.006, -0.012)), (15, "N7", (-0.005, -0.023)),
    (25, "f7", (-0.020, -0.041)), (30, "k6", (0.015, 0.002)), (60, "r6", (0.060, 0.041)), (8, "P9", (-0.015, -0.051)),
])
def test_iso286(nominal, code, attendu):
    assert ajustement_iso286(nominal, code) == pytest.approx(attendu, abs=1e-6)


def test_parse_tolerance():
    assert parse_tolerance("±0,05").sup == pytest.approx(0.05)
    t = parse_tolerance("0/-0.02")
    assert (t.sup, t.inf) == (0.0, -0.02)


@pytest.mark.parametrize("chemin", EXEMPLES, ids=lambda p: p.stem)
def test_exemples_generent_un_dossier(chemin, tmp_path):
    spec, err = valider_spec(chemin.read_text(encoding="utf-8"))
    assert not err
    res = generer_dossier(spec, str(tmp_path))
    assert Path(res["plan_pdf"]).stat().st_size > 10_000
    noms = [Path(f).name for f in res["fichiers"]]
    assert any(n.endswith("_vues.dxf") for n in noms)
    assert res["masse_kg"] and res["masse_kg"] > 0


def test_generation_en_memoire_sans_3d():
    spec, _ = valider_spec(EXEMPLES[0].read_text(encoding="utf-8"))
    pdf, zip_, res = generer_en_memoire(spec, avec_3d=False)
    assert pdf[:4] == b"%PDF" and zip_[:2] == b"PK"


def test_erreurs_lisibles():
    spec, err = valider_spec({"type_piece": "revolution", "matiere": {"designation": "C45"}})
    assert spec is None and any("revolution" in e for e in err)


def test_extraction_ia_avec_modele_simule(monkeypatch):
    import cnx.ia as ia
    spec_ok = json.loads(EXEMPLES[0].read_text(encoding="utf-8"))
    reponses = [
        "<analyse>essai</analyse><spec>{\"type_piece\": \"prismatique\"}</spec>",  # invalide -> correction
        f"<analyse>ok</analyse><spec>{json.dumps(spec_ok)}</spec>",
    ]

    class Msg:
        def __init__(self, txt):
            self.content = [types.SimpleNamespace(type="text", text=txt)]
            self.usage = types.SimpleNamespace(model_dump=lambda: {"input_tokens": 1})
            self.stop_reason = "end_turn"

    monkeypatch.setattr(ia, "_client", lambda: object())
    monkeypatch.setattr(ia, "_appel", lambda client, messages, max_tokens=48000: Msg(reponses.pop(0)))
    res = ia.extraire_spec(b"%PDF-1.4 faux")
    assert res["valide"] and res["spec"]["type_piece"] in ("prismatique", "revolution")
    assert len(res["usage"]) == 2


def test_moteur_claude_code_simule(tmp_path, monkeypatch):
    """cnx auto avec un faux exécutable « claude » : vérifie la config MCP passée et la lecture du résultat."""
    from cnx import cli
    faux = tmp_path / "claude"
    trace = tmp_path / "args.json"
    faux.write_text(
        "#!" + sys.executable + "\n"
        "import json, sys, os, pathlib\n"
        f"pathlib.Path({str(trace)!r}).write_text(json.dumps(sys.argv[1:]))\n"
        "cfg = json.load(open(sys.argv[sys.argv.index('--mcp-config') + 1]))\n"
        "sortie = pathlib.Path(cfg['mcpServers']['cnx']['env']['CNX_SORTIES']) / 'REF-1'\n"
        "sortie.mkdir(parents=True)\n"
        "(sortie / 'REF-1_spec.json').write_text(json.dumps({'points_a_verifier': ['cote X']}))\n"
        "print(json.dumps({'type': 'result', 'is_error': False, 'result': 'Fini.\\nDOSSIER: ' + str(sortie)}))\n",
        encoding="utf-8")
    faux.chmod(0o755)
    monkeypatch.setenv("CNX_CLAUDE", str(faux))
    pdf = _pdf_test(tmp_path / "plan.pdf")
    res = cli._auto(pdf, tmp_path / "sorties")
    args = json.loads(trace.read_text())
    assert "-p" in args and "mcp__cnx__*" in args and "--strict-mcp-config" in args
    assert res["points_a_verifier"] == ["cote X"]
    assert (Path(res["dossier"]) / "plan_client_plan.pdf").exists()


def test_macro_freecad_valide(tmp_path):
    """La macro FreeCAD générée est du Python valide ; si FreeCAD est installé, le .FCStd est produit."""
    from cnx import freecad
    spec, _ = valider_spec(EXEMPLES[0].read_text(encoding="utf-8"))
    code = freecad.generer_macro(spec, str(tmp_path), "PIECE", "A3", 1.0, "1:1", 0.5, (0, 0, 0, 100, 60, 20))
    compile(code, "macro.FCMacro", "exec")
    assert '"step": "PIECE.step"' in code
    if freecad.trouver_freecadcmd():
        res = generer_dossier(spec, str(tmp_path / "dossier"))
        assert any(f.endswith(".FCStd") for f in res["fichiers"]), res["avertissements"]


def _faux_claude(tmp_path):
    """Faux exécutable claude émettant des événements stream-json comme Claude Code."""
    faux = tmp_path / "claude"
    faux.write_text(
        "#!" + sys.executable + "\n"
        "import json, sys, pathlib, time\n"
        "cfg = json.load(open(sys.argv[sys.argv.index('--mcp-config') + 1]))\n"
        "env = cfg['mcpServers']['cnx']['env']\n"
        "for outil in ('mcp__cnx__analyser_plan_pdf', 'mcp__cnx__zoomer_plan', 'mcp__cnx__generer_dossier_fabrication'):\n"
        "    print(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': outil, 'input': {}}]}}), flush=True)\n"
        "    time.sleep(0.05)\n"
        "d = pathlib.Path(env['CNX_SORTIES']) / 'REF-9'\n"
        "d.mkdir(parents=True, exist_ok=True)\n"
        "(d / 'REF-9_plan.pdf').write_bytes(b'%PDF-1.4')\n"
        "(d / 'REF-9_spec.json').write_text(json.dumps({'cartouche': {'designation': 'Bride'}, 'points_a_verifier': ['p1']}))\n"
        "print(json.dumps({'type': 'result', 'is_error': False, 'result': 'Ok.\\nDOSSIER: ' + str(d)}), flush=True)\n",
        encoding="utf-8")
    faux.chmod(0o755)
    return faux


def test_moteur_claude_etapes(tmp_path, monkeypatch):
    from cnx.moteur_claude import traiter_plan
    monkeypatch.setenv("CNX_CLAUDE", str(_faux_claude(tmp_path)))
    pdf = _pdf_test(tmp_path / "plan.pdf")
    etapes = []
    res = traiter_plan(pdf, tmp_path / "sorties", rappel=etapes.append)
    assert "Lecture du plan client" in etapes and any("Génération" in e for e in etapes)
    assert res["points_a_verifier"] == ["p1"] and res["etapes"] == 3


def test_interface_depot_et_resultat(tmp_path, monkeypatch):
    import time as _t
    from fastapi.testclient import TestClient
    from cnx.interface import creer_app
    monkeypatch.setenv("CNX_CLAUDE", str(_faux_claude(tmp_path)))
    app = creer_app(tmp_path / "entrees", tmp_path / "sorties")
    c = TestClient(app)
    assert "Glisse ici" in c.get("/").text
    contenu = _pdf_test(tmp_path / "x.pdf").read_bytes()
    r = c.post("/api/deposer", files=[("fichiers", ("mon plan.pdf", contenu, "application/pdf"))], data={"consignes": ""})
    assert r.status_code == 200
    for _ in range(100):
        t = c.get("/api/travaux").json()[0]
        if t["etat"] in ("termine", "erreur"):
            break
        _t.sleep(0.1)
    assert t["etat"] == "termine", t
    assert t["points"] == ["p1"] and t["dossier"] == "REF-9"
    h = c.get("/api/historique").json()
    assert h[0]["designation"] == "Bride"
    assert c.get("/api/fichier", params={"dossier": "REF-9", "nom": "REF-9_plan.pdf"}).status_code == 200
    assert c.get("/api/fichier", params={"dossier": "..", "nom": "x"}).status_code == 404
    assert c.post("/api/deposer", files=[("fichiers", ("x.pdf", b"pas un pdf", "application/pdf"))]).status_code == 400
    assert TestClient(app, base_url="http://evil.example").get("/api/etat").status_code == 403



def test_masquage_pdf(tmp_path):
    import pymupdf
    from cnx.masquage import masquer_pdf, reinjecter
    src = _pdf_test(tmp_path / "ACME_confidentiel.pdf")
    res = masquer_pdf(src, tmp_path / "copie", noms=["Acme Robotics"])
    doc = pymupdf.open(res.chemin)
    texte = doc[0].get_text().lower()
    for interdit in ("acme", "martin", "01 23 45 67 89", "@"):
        assert interdit not in texte, interdit
    assert "acme" not in str(doc.metadata).lower()
    assert "4471-02" in texte and "6082" in texte  # le reste du plan est intact
    codes_client = [j for j, v in res.jetons.items() if "ACME" in v.upper() and j.lower() in texte]
    assert codes_client, "le code du client doit apparaître à la place du nom"
    assert "ACME" in reinjecter(f"Client : {codes_client[0]}", res.jetons).upper()
    assert not res.avertissements


def test_claude_ne_voit_pas_le_client(tmp_path, monkeypatch):
    """Parcours complet avec un faux Claude : il ne reçoit qu'une copie masquée, sans outils intégrés,
    recopie le code du client ; CNX remet le vrai nom dans les fichiers à la fin."""
    import pymupdf
    from cnx.moteur_claude import traiter_plan
    faux = tmp_path / "claude"
    trace = tmp_path / "trace.json"
    faux.write_text(
        "#!" + sys.executable + "\n"
        f"import sys, json, re, pathlib; sys.path.insert(0, {str(RACINE)!r})\n"
        "import pymupdf\n"
        "from cnx.pipeline import generer_dossier, valider_spec\n"
        "args = sys.argv[1:]\n"
        "cfg = json.load(open(args[args.index('--mcp-config') + 1]))\n"
        "env = cfg['mcpServers']['cnx']['env']\n"
        "entrees = pathlib.Path(env['CNX_ENTREES'])\n"
        "pdfs = sorted(p.name for p in entrees.glob('*.pdf'))\n"
        "texte = pymupdf.open(str(entrees / 'plan.pdf'))[0].get_text()\n"
        "jeton = re.search(r'(?:CLIENT|SOCIETE)-[0-9A-F]{4}-\\d+', texte).group(0)\n"
        f"pathlib.Path({str(trace)!r}).write_text(json.dumps({{'args': args, 'pdfs': pdfs, 'texte': texte, 'prompt': args[-1]}}))\n"
        f"spec = json.load(open({str(EXEMPLES[0])!r}, encoding='utf-8'))\n"
        "spec['cartouche']['client'] = jeton\n"
        "s, e = valider_spec(spec)\n"
        "d = pathlib.Path(env['CNX_SORTIES']) / s.reference_fichier()\n"
        "generer_dossier(s, str(d), avec_3d=False)\n"
        "print(json.dumps({'type': 'result', 'is_error': False, 'result': 'Client ' + jeton + '\\nDOSSIER: ' + str(d)}))\n",
        encoding="utf-8")
    faux.chmod(0o755)
    monkeypatch.setenv("CNX_CLAUDE", str(faux))
    monkeypatch.setenv("CNX_MASQUAGE_DIR", str(tmp_path / "masquage"))
    monkeypatch.setenv("CNX_NOMS_MASQUES", str(tmp_path / "noms.txt"))
    pdf = _pdf_test(tmp_path / "ACME_4471-02.pdf")
    res = traiter_plan(pdf, tmp_path / "sorties", consignes="Plan du client ACME Robotics", noms_masques=["ACME Robotics"])
    t = json.loads(trace.read_text())
    vu = (t["texte"] + t["prompt"] + " ".join(t["args"]) + " ".join(t["pdfs"])).lower()
    assert "acme" not in vu and "martin" not in vu, "Claude a vu le nom du client"
    assert t["pdfs"] == ["plan.pdf"]
    i = t["args"].index("--tools")
    assert t["args"][i + 1] == ""  # aucun outil intégré (fichiers, commandes, internet)
    assert not res["fuite"]
    dossier = Path(res["dossier"])
    spec = json.loads(next(dossier.glob("*_spec.json")).read_text(encoding="utf-8"))
    assert "ACME" in spec["cartouche"]["client"].upper()  # vrai nom remis sur le PC
    plan = pymupdf.open(str(next(dossier.glob("*_plan.pdf"))))[0].get_text().upper()
    assert "ACME" in plan
    assert "ACME" in res["compte_rendu"].upper()
    envoye = pymupdf.open(str(dossier / "plan_envoye_a_claude.pdf"))[0].get_text().lower()
    assert "acme" not in envoye


def _plan_v60(chemin):
    """Plan avec un creux en V à 60° tracé mais jamais écrit, et un petit « 15° » écrit."""
    import math
    from reportlab.pdfgen import canvas
    mm = 72 / 25.4
    c = canvas.Canvas(str(chemin))
    c.setFont("Helvetica", 9)
    ox, oy, h = 50, 120, 10
    d = h * math.tan(math.radians(30))
    pts = [(ox, oy), (ox + 100, oy), (ox + 100, oy + 40), (ox + 50 + d, oy + 40), (ox + 50, oy + 40 - h),
           (ox + 50 - d, oy + 40), (ox, oy + 40), (ox, oy)]
    for a, b in zip(pts, pts[1:]):
        c.line(a[0] * mm, a[1] * mm, b[0] * mm, b[1] * mm)
    c.drawString(60 * mm, 60 * mm, "15\u00b0")
    c.drawString(60 * mm, 40 * mm, "MATERIAL: AL 7075-T6")
    c.showPage()
    c.save()
    return Path(chemin)


def test_inventaire_trouve_les_angles_traces(tmp_path):
    from cnx.inventaire import couverture, inventaire_pdf
    inv = inventaire_pdf(_plan_v60(tmp_path / "v60.pdf"))
    p = inv["pages"][0]
    assert p["texte"]["angles"] == [15.0]
    assert {g["angle"] for g in p["geometrie"]["groupes"]} == {60.0, 120.0}
    assert any(e["angle"] == 60.0 for e in p["geometrie"]["angles_entre_voisins"])
    vide = {"type_piece": "prismatique"}
    manque = couverture(vide, inv)
    assert not manque["complet"] and manque["angles_ecrits"] and manque["angles_dessines"]
    assert not manque["ajustements"], "T6 (état de l'alliage) n'est pas un ajustement"
    rempli = dict(vide, angles=[{"libelle": "V", "valeur": 60}, {"libelle": "x", "valeur": 15}])
    assert couverture(rempli, inv)["complet"]


def test_rainure_en_v_plan_et_3d(tmp_path):
    spec_d = json.loads((RACINE / "exemples" / "plaque_support.json").read_text(encoding="utf-8"))
    spec_d["prismatique"]["rainures_v"] = [{"face": "dessus", "direction": "Y", "position": 60, "angle": 60, "profondeur": 8}]
    spec, err = valider_spec(spec_d)
    assert not err
    res = generer_dossier(spec, str(tmp_path))
    assert res["masse_kg"] and not [a for a in res["avertissements"] if "Rainure" in a]
    from cnx.dessin import construire_dessin
    d = construire_dessin(spec)
    assert any("Rainure en V 60°" in e.designation for e in d.elements)
    spec_d["prismatique"]["rainures_v"][0]["profondeur"] = 25  # plus profonde que la pièce : signalé
    assert any("épaisseur" in a for a in construire_dessin(valider_spec(spec_d)[0]).avertissements)


def _plan_2_pages(chemin):
    """2 pages : 3 perçages Ø6 page 1 ; 2 perçages Ø5 seulement page 2."""
    from reportlab.pdfgen import canvas
    mm = 72 / 25.4
    c = canvas.Canvas(str(chemin))
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, 280 * mm, "PLAQUE 100 x 60 - SCALE 1:1 - 3x \xd86")
    c.rect(20 * mm, 200 * mm, 100 * mm, 60 * mm)
    for x in (30, 60, 90):
        c.circle((20 + x) * mm, 230 * mm, 3 * mm)
    c.showPage()
    c.drawString(20 * mm, 280 * mm, "DETAIL B 2x \xd85")
    for x in (40, 70):
        c.circle(x * mm, 200 * mm, 2.5 * mm)
    c.showPage()
    c.save()
    return Path(chemin)


def test_inventaire_perçages_toutes_pages(tmp_path, monkeypatch):
    import cnx.serveur_mcp as mcp
    from cnx.inventaire import couverture, inventaire_pdf, resume_texte
    pdf = _plan_2_pages(tmp_path / "p.pdf")
    monkeypatch.setenv("CNX_MASQUAGE", "0")
    sortie = mcp.inventaire_plan(str(pdf))  # l'outil lui-même (régression : variable écrasée)
    assert "2 page(s)" in sortie and "PERÇAGES / CERCLES DESSINÉS" in sortie and "DÉCOMPTE OBLIGATOIRE" in sortie
    inv = inventaire_pdf(pdf)
    assert [len(p["cercles"]["groupes"]) for p in inv["pages"]] == [3, 2]
    spec = {"type_piece": "prismatique", "matiere": {"designation": "C45"}, "prismatique": {
        "contour": {"type": "rectangle", "longueur": 100, "largeur": 60}, "epaisseur": 10,
        "percages": [{"x": 10, "y": 30, "diametre": 6, "repetition": {"type": "lineaire", "nombre": 3, "pas": 30, "angle": 0}}]}}
    m = couverture(spec, inv)
    assert not m["complet"] and any(5.0 in t["diametres"] for t in m["trous_non_decrits"])
    spec["prismatique"]["percages"].append({"x": 20, "y": 10, "diametre": 5, "repetition": {"type": "lineaire", "nombre": 2, "pas": 30, "angle": 0}})
    assert couverture(spec, inv)["complet"], resume_texte(couverture(spec, inv))
    spec["prismatique"]["percages"][0]["repetition"]["nombre"] = 2  # un Ø6 oublié
    assert couverture(spec, inv)["trous_en_trop_sur_plan"]


def test_echelle_inconnue_est_signalee(tmp_path):
    """Sans Ø écrit, le décompte des trous ne peut pas être vérifié : il doit le dire, pas passer en silence."""
    from reportlab.pdfgen import canvas
    from cnx.inventaire import couverture, inventaire_pdf, resume_texte
    c = canvas.Canvas(str(tmp_path / "s.pdf"))
    c.drawString(50, 780, "PLAQUE EN ACIER - VUE DE DESSUS - SANS DIAMETRE ECRIT")
    for x in (100, 200, 300):
        c.circle(x, 600, 9)
    c.showPage()
    c.save()
    m = couverture({"type_piece": "prismatique"}, inventaire_pdf(tmp_path / "s.pdf"))
    assert "n'a PAS pu être vérifié" in resume_texte(m)
