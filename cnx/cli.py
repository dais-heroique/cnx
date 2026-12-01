"""Ligne de commande CNX.

  cnx generer spec.json [-o dossier] [--sans-3d]   dossier de fabrication depuis une spécification
  cnx analyser plan.pdf                            pré-analyse du PDF client (textes, détections), sans IA
  cnx auto plan.pdf [-o dossier] [--consignes ...] chaîne complète : Claude Code (ton abonnement) lit le plan
                                                   via le serveur MCP et génère le dossier — aucune clé API
  cnx surveiller [dossier_entrees] [-o sorties]    idem pour chaque nouveau PDF déposé dans le dossier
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
def trouver_claude() -> str | None:
    """Chemin de l'exécutable Claude Code (variable CNX_CLAUDE prioritaire)."""
    exe = os.environ.get("CNX_CLAUDE") or shutil.which("claude")
    if not exe and os.name == "nt":
        for cand in (Path.home() / ".local" / "bin" / "claude.exe",
                     Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "claude.exe",
                     Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"):
            if cand.exists():
                exe = str(cand)
                break
    return exe


def config_mcp(entrees: Path, sorties: Path) -> dict:
    env = {"CNX_ENTREES": str(entrees), "CNX_SORTIES": str(sorties), "PYTHONPATH": str(RACINE), "PYTHONIOENCODING": "utf-8"}
    for k in ("CNX_SOCIETE", "CNX_FREECAD", "CNX_SOLIDWORKS"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return {"mcpServers": {"cnx": {"command": sys.executable, "args": ["-m", "cnx.serveur_mcp"], "env": env}}}


def _auto_claude(pdf_path: Path, sortie: Path, consignes: str = "", max_tours: int = 80, delai_s: int = 1800) -> dict:
    """Fait traiter le plan par Claude Code (claude -p) avec le serveur MCP CNX. Aucune clé API : utilise la
    connexion Claude du poste (abonnement)."""
    from .consignes import PROCEDURE
    exe = trouver_claude()
    if not exe:
        raise RuntimeError("Claude Code introuvable : installer Claude Code (version terminal) puis se connecter "
                           "une fois avec la commande « claude », ou définir CNX_CLAUDE=chemin\\vers\\claude.exe")
    pdf_path = pdf_path.resolve()
    sortie = sortie.resolve()
    sortie.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(config_mcp(pdf_path.parent, sortie), f)
        cfg = f.name
    prompt = (
        f"Reprends le plan client {pdf_path} et génère son dossier de fabrication avec les outils du serveur MCP "
        f"cnx (laisser le dossier de sortie par défaut).\n{PROCEDURE}\n"
        + (f"Consignes de l'atelier : {consignes}\n" if consignes else "")
        + "Tu travailles seul, sans pouvoir poser de question : prends les hypothèses les plus plausibles et "
        "inscris-les dans points_a_verifier. Ta toute dernière ligne doit être exactement : "
        "DOSSIER: <chemin absolu du dossier généré>"
    )
    args = ["-p", "--mcp-config", cfg, "--strict-mcp-config", "--allowedTools", "mcp__cnx__*",
            "--output-format", "json", "--max-turns", str(max_tours)]
    if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
        cmd, entree = ["cmd.exe", "/c", exe] + args, prompt  # prompt via l'entrée standard (pas d'échappement cmd)
    else:
        cmd, entree = [exe] + args + [prompt], None
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=entree, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=delai_s, cwd=str(sortie))
    finally:
        try:
            os.unlink(cfg)
        except OSError:
            pass
    texte = r.stdout.strip()
    resultat, erreur = texte, None
    for ligne in reversed(texte.splitlines()):
        try:
            d = json.loads(ligne)
        except ValueError:
            continue
        if isinstance(d, dict) and "result" in d:
            resultat = d.get("result") or ""
            if d.get("is_error"):
                erreur = d.get("subtype") or "erreur"
        break
    m = re.findall(r"DOSSIER:\s*(.+)", resultat or "")
    dossier = Path(m[-1].strip().strip("`*\"' ")) if m else None
    if not dossier or not dossier.is_dir():
        recents = [p for p in sortie.iterdir() if p.is_dir() and p.stat().st_mtime >= t0 - 1]
        dossier = max(recents, key=lambda p: p.stat().st_mtime) if recents else None
    if dossier is None:
        detail = (resultat or r.stderr or "")[-1500:]
        raise RuntimeError(f"Claude Code n'a pas produit de dossier (code {r.returncode}, {erreur or 'pas d erreur signalée'}) :\n{detail}")
    shutil.copy2(pdf_path, dossier / ("plan_client_" + pdf_path.name))
    (dossier / "compte_rendu_claude.md").write_text(resultat or "", encoding="utf-8")
    points = []
    for spec_f in dossier.glob("*_spec.json"):
        try:
            points = json.loads(spec_f.read_text(encoding="utf-8")).get("points_a_verifier", [])
        except ValueError:
            pass
    return {"dossier": str(dossier), "duree_s": round(time.time() - t0), "points_a_verifier": points,
            "compte_rendu": resultat, "fichiers": sorted(p.name for p in dossier.iterdir())}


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
