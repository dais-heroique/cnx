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
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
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
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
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
    r = c.post("/api/deposer", files=[("fichiers", ("mon plan.pdf", b"%PDF-1.4 x", "application/pdf"))], data={"consignes": ""})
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
