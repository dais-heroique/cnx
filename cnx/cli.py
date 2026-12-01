"""Ligne de commande CNX.

  cnx generer spec.json [-o dossier] [--sans-3d]   dossier de fabrication depuis une spécification
  cnx analyser plan.pdf                            pré-analyse du PDF client (textes, détections), sans IA
  cnx auto plan.pdf [-o dossier] [--consignes ...] chaîne complète : Claude Code (ton abonnement) lit le plan
                                                   via le serveur MCP et génère le dossier — aucune clé API
  cnx surveiller [dossier_entrees] [-o sorties]    idem pour chaque nouveau PDF déposé dans le dossier
  cnx interface [--port 8765]                      interface glisser-déposer : dépose tes PDF, Claude fait tout
  cnx diagnostic                                   vérifie l'installation (Python, 3D, Claude Code, Claude Desktop)
  cnx web [--port 8000]                            interface web locale (génération depuis une spécification)
  cnx mcp [--http PORT]                            lance le serveur MCP

Moteur IA : par défaut « claude » = Claude Code en mode non interactif (claude -p), connecté à ton compte
Claude (abonnement, rien à payer en plus). « --moteur api » (clé ANTHROPIC_API_KEY, payant) reste possible.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


# =========================================================================== moteur « claude » (abonnement)
from .moteur_claude import ErreurClaude, config_mcp, traiter_plan, trouver_claude  # noqa: E402,F401


def _auto_claude(pdf_path: Path, sortie: Path, consignes: str = "", max_tours: int = 80, delai_s: int = 1800) -> dict:
    """Fait traiter le plan par Claude Code (claude -p) avec le serveur MCP CNX (abonnement, aucune clé API)."""
    def afficher(etape):
        print(f"   ... {etape}", flush=True)
    try:
        return traiter_plan(pdf_path, sortie, consignes, rappel=afficher, max_tours=max_tours, delai_s=delai_s)
    except ErreurClaude as e:
        raise RuntimeError(str(e)) from e


# =========================================================================== moteur « api » (optionnel, payant)
def _auto_api(pdf_path: Path, sortie: Path, consignes: str = "", verifier: bool = True) -> dict:
    from .ia import extraire_spec, verifier as verif
    from .pipeline import generer_dossier
    from .spec import SpecPiece
    pdf = pdf_path.read_bytes()
    ext = extraire_spec(pdf, consignes)
    if not ext["valide"]:
        raise SystemExit("Spécification non valide :\n- " + "\n- ".join(ext["erreurs"]))
    spec = SpecPiece.model_validate(ext["spec"])
    if os.environ.get("CNX_SOCIETE") and not spec.cartouche.societe:
        spec.cartouche.societe = os.environ["CNX_SOCIETE"]
    dossier = sortie / spec.reference_fichier()
    res = generer_dossier(spec, str(dossier))
    if verifier:
        v = verif(pdf, Path(res["plan_pdf"]).read_bytes(), spec)
        res["ecarts"] = v.get("ecarts", [])
        if v.get("spec_corrigee") and v.get("ecarts"):
            spec = SpecPiece.model_validate(v["spec_corrigee"])
            res = generer_dossier(spec, str(dossier))
            res["ecarts_corriges"] = v["ecarts"]
    shutil.copy2(pdf_path, dossier / ("plan_client_" + pdf_path.name))
    (dossier / "analyse_ia.md").write_text(ext.get("analyse", ""), encoding="utf-8")
    return res


def _auto(pdf_path: Path, sortie: Path, consignes: str = "", moteur: str = "claude") -> dict:
    if moteur == "api":
        return _auto_api(pdf_path, sortie, consignes)
    return _auto_claude(pdf_path, sortie, consignes)


# =========================================================================== diagnostic
def diagnostic() -> list[tuple[str, bool, str]]:
    res = []
    v = sys.version_info
    res.append(("Python >= 3.10", v >= (3, 10), f"{v.major}.{v.minor} ({sys.executable})"))
    for mod, role in (("reportlab", "plan PDF"), ("shapely", "géométrie"), ("ezdxf", "DXF"), ("mcp", "serveur MCP"),
                      ("pymupdf", "lecture des PDF clients"), ("cadquery", "STEP / vue 3D (facultatif)")):
        try:
            __import__(mod)
            res.append((f"Module {mod}", True, role))
        except Exception as e:  # noqa: BLE001
            res.append((f"Module {mod}", False, f"{role} — {type(e).__name__}"))
    from .freecad import trouver_freecadcmd
    fc = trouver_freecadcmd()
    res.append(("FreeCAD (CAO gratuite)", bool(fc), fc or "non trouvé : pas de fichier .FCStd automatique (macro fournie)"))
    exe = trouver_claude()
    res.append(("Claude Code (terminal)", bool(exe), exe or "non trouvé : nécessaire pour cnx auto / surveiller"))
    if exe:
        try:
            r = subprocess.run(["cmd.exe", "/c", exe, "mcp", "list"] if exe.lower().endswith((".cmd", ".bat")) else [exe, "mcp", "list"],
                               capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
            ok = "cnx" in r.stdout
            res.append(("Serveur cnx déclaré dans Claude Code", ok, "oui" if ok else "non : relancer l'installateur"))
        except Exception as e:  # noqa: BLE001
            res.append(("Serveur cnx déclaré dans Claude Code", False, str(e)))
    cfg = chemin_config_claude_desktop()
    ok = False
    if cfg and cfg.exists():
        try:
            ok = "cnx" in json.loads(cfg.read_text(encoding="utf-8")).get("mcpServers", {})
        except ValueError:
            pass
    res.append(("Serveur cnx déclaré dans Claude Desktop", ok, str(cfg) if cfg else "Claude Desktop non détecté"))
    return res


def chemin_config_claude_desktop() -> Path | None:
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        return Path(base) / "Claude" / "claude_desktop_config.json" if base else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cnx", description="Reprise de plans clients pour l'usinage")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generer")
    g.add_argument("spec")
    g.add_argument("-o", "--sortie", default="")
    g.add_argument("--sans-3d", action="store_true")
    a = sub.add_parser("analyser")
    a.add_argument("pdf")
    au = sub.add_parser("auto")
    au.add_argument("pdf")
    au.add_argument("-o", "--sortie", default=os.environ.get("CNX_SORTIES", str(Path.home() / "CNX" / "sorties")))
    au.add_argument("--consignes", default="")
    au.add_argument("--moteur", choices=["claude", "api"], default=os.environ.get("CNX_MOTEUR", "claude"))
    s = sub.add_parser("surveiller")
    s.add_argument("entrees", nargs="?", default=os.environ.get("CNX_ENTREES", str(Path.home() / "CNX" / "entrees")))
    s.add_argument("-o", "--sortie", default=os.environ.get("CNX_SORTIES", str(Path.home() / "CNX" / "sorties")))
    s.add_argument("--intervalle", type=float, default=10)
    s.add_argument("--consignes", default="")
    s.add_argument("--moteur", choices=["claude", "api"], default=os.environ.get("CNX_MOTEUR", "claude"))
    sub.add_parser("diagnostic")
    it = sub.add_parser("interface")
    it.add_argument("--port", type=int, default=int(os.environ.get("CNX_PORT", "8765")))
    it.add_argument("--entrees", default=os.environ.get("CNX_ENTREES", str(Path.home() / "CNX" / "entrees")))
    it.add_argument("-o", "--sortie", default=os.environ.get("CNX_SORTIES", str(Path.home() / "CNX" / "sorties")))
    it.add_argument("--sans-navigateur", action="store_true")
    w = sub.add_parser("web")
    w.add_argument("--port", type=int, default=8000)
    w.add_argument("--hote", default="127.0.0.1")
    m = sub.add_parser("mcp")
    m.add_argument("--http", type=int, default=0)
    args = ap.parse_args(argv)

    if args.cmd == "generer":
        from .pipeline import generer_dossier, valider_spec
        spec, err = valider_spec(Path(args.spec).read_text(encoding="utf-8"))
        if spec is None:
            raise SystemExit("Spécification invalide :\n- " + "\n- ".join(err))
        sortie = args.sortie or str(Path(args.spec).resolve().parent / spec.reference_fichier())
        print(json.dumps(generer_dossier(spec, sortie, avec_3d=not args.sans_3d), ensure_ascii=False, indent=1))
    elif args.cmd == "analyser":
        from .pdf_client import analyser_pdf
        res = analyser_pdf(args.pdf)
        for p in res["pages"]:
            p.pop("texte_brut", None)
        print(json.dumps(res, ensure_ascii=False, indent=1))
    elif args.cmd == "auto":
        try:
            res = _auto(Path(args.pdf), Path(args.sortie), args.consignes, args.moteur)
        except RuntimeError as e:
            raise SystemExit(str(e))
        print(json.dumps({k: v for k, v in res.items() if k != "compte_rendu"}, ensure_ascii=False, indent=1))
        if res.get("compte_rendu"):
            print("\n" + res["compte_rendu"])
    elif args.cmd == "diagnostic":
        for nom, ok, detail in diagnostic():
            print(f"[{'OK' if ok else '--'}] {nom} : {detail}")
    elif args.cmd == "surveiller":
        entrees, sortie = Path(args.entrees), Path(args.sortie)
        traites = entrees / "traites"
        erreurs = entrees / "erreurs"
        for d in (entrees, sortie, traites, erreurs):
            d.mkdir(parents=True, exist_ok=True)
        print(f"Surveillance de {entrees} -> {sortie} (Ctrl+C pour arrêter)")
        while True:
            for pdf in sorted(entrees.glob("*.pdf")):
                taille = pdf.stat().st_size
                time.sleep(1)
                if pdf.stat().st_size != taille:
                    continue  # copie en cours
                print(f"[{time.strftime('%H:%M:%S')}] {pdf.name} ...", flush=True)
                try:
                    res = _auto(pdf, sortie, args.consignes, args.moteur)
                    print(f"   -> {res['dossier']} ({len(res['points_a_verifier'])} point(s) à vérifier)", flush=True)
                    shutil.move(str(pdf), traites / pdf.name)
                except BaseException as e:  # noqa: BLE001
                    if isinstance(e, KeyboardInterrupt):
                        raise
                    print(f"   !! échec : {e}", flush=True)
                    shutil.move(str(pdf), erreurs / pdf.name)
            time.sleep(args.intervalle)
    elif args.cmd == "interface":
        from .interface import lancer
        lancer(Path(args.entrees), Path(args.sortie), args.port, ouvrir_navigateur=not args.sans_navigateur)
    elif args.cmd == "web":
        import uvicorn
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        uvicorn.run("api.index:app", host=args.hote, port=args.port)
    elif args.cmd == "mcp":
        from . import serveur_mcp
        sys.argv = ["cnx-mcp"] + (["--http", str(args.http)] if args.http else [])
        serveur_mcp.main()


if __name__ == "__main__":
    main()
