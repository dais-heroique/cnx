"""Installateur CNX (Windows, macOS, Linux) — sans clé API : tout passe par ton compte Claude.

Ce que fait le script :
  1. crée un environnement Python isolé (.venv) dans le dossier du projet et installe CNX ;
  2. crée les dossiers de travail (entrées / sorties) ;
  3. déclare le serveur MCP « cnx » dans Claude Desktop (fichier de config, avec sauvegarde) ;
  4. déclare le serveur MCP « cnx » dans Claude Code (claude mcp add, portée utilisateur) si Claude Code est installé ;
  5. installe la commande /reprendre-plan pour Claude Code.

Usage : python scripts/installer.py [--dossier C:\\CNX] [--societe "Mon atelier"] [--sans-3d]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"


def etape(msg):
    print(f"\n==> {msg}", flush=True)


def lancer(cmd, **kw):
    print("    $ " + " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], **kw)


def python_venv() -> Path:
    return RACINE / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def exe_mcp() -> Path:
    return RACINE / ".venv" / ("Scripts/cnx-mcp.exe" if WINDOWS else "bin/cnx-mcp")


def config_desktop() -> Path | None:
    if WINDOWS:
        return Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json" if os.environ.get("APPDATA") else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def trouver_claude() -> str | None:
    exe = shutil.which("claude")
    if not exe and WINDOWS:
        for cand in (Path.home() / ".local" / "bin" / "claude.exe",
                     Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "claude.exe",
                     Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"):
            if cand.exists():
                return str(cand)
    return exe


def cmd_claude(exe: str, args: list[str]) -> list[str]:
    if WINDOWS and exe.lower().endswith((".cmd", ".bat")):
        return ["cmd.exe", "/c", exe] + args
    return [exe] + args


def main():
    defaut = Path("C:/CNX") if WINDOWS else Path.home() / "CNX"
    ap = argparse.ArgumentParser(description="Installation de CNX (serveur MCP pour Claude Desktop / Claude Code)")
    ap.add_argument("--dossier", default=str(defaut), help=f"dossier de travail (défaut {defaut})")
    ap.add_argument("--societe", default="", help="nom de l'atelier affiché dans le cartouche")
    ap.add_argument("--entrees", default="", help="dossier des plans clients (défaut <dossier>/entrees)")
    ap.add_argument("--sorties", default="", help="dossier des dossiers générés (défaut <dossier>/sorties ; peut être dans OneDrive)")
    ap.add_argument("--freecad", default="", help="chemin de FreeCADCmd (détecté automatiquement sinon)")
    ap.add_argument("--sans-3d", action="store_true", help="ne pas installer CadQuery (pas de STEP ni de vue 3D)")
    ap.add_argument("--sans-test", action="store_true", help="ne pas générer la pièce d'essai")
    args = ap.parse_args()

    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 ou plus récent est nécessaire (3.12 conseillé) : https://www.python.org/downloads/")

    etape("Environnement Python isolé (.venv)")
    if not python_venv().exists():
        lancer([sys.executable, "-m", "venv", RACINE / ".venv"], check=True)
    py = python_venv()
    lancer([py, "-m", "pip", "install", "--upgrade", "pip"], check=False)
    extras = "mcp" if args.sans_3d else "mcp,cad"
    r = lancer([py, "-m", "pip", "install", "-e", f"{RACINE}[{extras}]"])
    if r.returncode != 0 and not args.sans_3d:
        print("    !! Installation du moteur 3D impossible : on continue sans STEP (plan PDF + DXF quand même).")
        lancer([py, "-m", "pip", "install", "-e", f"{RACINE}[mcp]"], check=True)
    if not exe_mcp().exists():
        sys.exit(f"Échec : {exe_mcp()} introuvable après installation.")

    etape("Dossiers de travail")
    base = Path(args.dossier)
    entrees = Path(args.entrees) if args.entrees else base / "entrees"
    sorties = Path(args.sorties) if args.sorties else base / "sorties"
    for d in (entrees, sorties):
        d.mkdir(parents=True, exist_ok=True)
        print(f"    {d}")
    env = {"CNX_ENTREES": str(entrees), "CNX_SORTIES": str(sorties), "PYTHONIOENCODING": "utf-8",
           "CNX_MASQUAGE": "1", "CNX_NOMS_MASQUES": str(base / "noms_a_masquer.txt"),
           "CNX_MASQUAGE_DIR": str(base / ".masquage")}
    if args.societe:
        env["CNX_SOCIETE"] = args.societe
    noms_f = base / "noms_a_masquer.txt"
    if not noms_f.exists():
        noms_f.write_text("# Noms toujours masqués avant envoi à Claude (un par ligne) : clients, contacts...\n", encoding="utf-8")
    print(f"    Noms à masquer : {noms_f}")
    sys.path.insert(0, str(RACINE))
    from cnx.freecad import trouver_freecadcmd  # noqa: E402
    fc = args.freecad or (os.environ.get("CNX_FREECAD") or trouver_freecadcmd() or "")
    if fc and Path(fc).exists():
        env["CNX_FREECAD"] = str(fc)
        print(f"    FreeCAD : {fc}")
    else:
        print("    FreeCAD non trouvé : les fichiers .FCStd ne seront pas créés automatiquement (macro fournie).")

    etape("Claude Desktop")
    cfg = config_desktop()
    if cfg is None:
        print("    Emplacement de la configuration inconnu : étape ignorée.")
    else:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        donnees = {}
        if cfg.exists():
            try:
                donnees = json.loads(cfg.read_text(encoding="utf-8") or "{}")
            except ValueError:
                print(f"    !! {cfg} illisible : non modifié. Ajouter le serveur à la main (voir README).")
                donnees = None
            if donnees is not None:
                sauvegarde = cfg.with_name(cfg.stem + f".avant-cnx-{time.strftime('%Y%m%d-%H%M%S')}.json")
                shutil.copy2(cfg, sauvegarde)
                print(f"    Sauvegarde : {sauvegarde}")
        if donnees is not None:
            donnees.setdefault("mcpServers", {})["cnx"] = {"command": str(exe_mcp()), "args": [], "env": env}
            cfg.write_text(json.dumps(donnees, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"    Serveur « cnx » déclaré dans {cfg}")
            print("    -> Quitter complètement Claude Desktop (icône de la barre des tâches) puis le relancer.")

    etape("Claude Code")
    claude = trouver_claude()
    if not claude:
        print("    Claude Code non trouvé : étape ignorée (relancer l'installateur après l'avoir installé).")
    else:
        lancer(cmd_claude(claude, ["mcp", "remove", "--scope", "user", "cnx"]), capture_output=True)
        # --env est variadique : il doit être suivi d'une autre option (--transport) avant le nom du serveur
        arguments = ["mcp", "add", "--scope", "user"]
        for k, v in env.items():
            arguments += ["--env", f"{k}={v}"]
        arguments += ["--transport", "stdio", "cnx", "--", str(exe_mcp())]
        r = lancer(cmd_claude(claude, arguments))
        print("    Serveur « cnx » déclaré dans Claude Code." if r.returncode == 0 else "    !! Échec de « claude mcp add » (voir README).")
        dest = Path.home() / ".claude" / "commands"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RACINE / ".claude" / "commands" / "reprendre-plan.md", dest / "reprendre-plan.md")
        print(f"    Commande /reprendre-plan installée dans {dest}")

    etape("Lanceur du mode automatique (dossier surveillé)")
    if WINDOWS:
        lanceur = RACINE / "cnx_surveiller.bat"
        lignes = ["@echo off", "chcp 65001 >nul", "title CNX - mode automatique", f'cd /d "{RACINE}"']
        for k, v in env.items():
            lignes.append(f'set "{k}={v}"')
        lignes += ["echo Mode automatique CNX : deposer les plans PDF dans le dossier d'entree. Fermer cette fenetre pour arreter.",
                   f'"{py}" -m cnx.cli surveiller "{entrees}" -o "{sorties}"', "pause"]
        lanceur.write_text("\r\n".join(lignes) + "\r\n", encoding="utf-8")
    else:
        lanceur = RACINE / "cnx_surveiller.sh"
        lignes = ["#!/bin/sh", f'cd "{RACINE}"']
        for k, v in env.items():
            lignes.append(f'export {k}="{v}"')
        lignes.append(f'exec "{py}" -m cnx.cli surveiller "{entrees}" -o "{sorties}"')
        lanceur.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        lanceur.chmod(0o755)
    print(f"    {lanceur}")

    etape("Lanceur de l'interface glisser-déposer")
    if WINDOWS:
        lanceur_i = RACINE / "cnx_interface.bat"
        lignes = ["@echo off", "chcp 65001 >nul", "title CNX - interface (laisser ouvert)", f'cd /d "{RACINE}"']
        for k, v in env.items():
            lignes.append(f'set "{k}={v}"')
        lignes += [f'"{py}" -m cnx.cli interface --entrees "{entrees}" -o "{sorties}" %*', "if errorlevel 1 pause"]
        lanceur_i.write_text("\r\n".join(lignes) + "\r\n", encoding="utf-8")
    else:
        lanceur_i = RACINE / "cnx_interface.sh"
        lignes = ["#!/bin/sh", f'cd "{RACINE}"']
        for k, v in env.items():
            lignes.append(f'export {k}="{v}"')
        lignes.append(f'exec "{py}" -m cnx.cli interface --entrees "{entrees}" -o "{sorties}" "$@"')
        lanceur_i.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        lanceur_i.chmod(0o755)
    print(f"    {lanceur_i}")

    etape("Vérification")
    lancer([py, "-m", "cnx.cli", "diagnostic"], env=dict(os.environ, **env))
    if not args.sans_test:
        etape("Pièce d'essai (exemple fourni)")
        essai = sorties / "_ESSAI_CNX"
        r = lancer([py, "-m", "cnx.cli", "generer", RACINE / "exemples" / "plaque_support.json", "-o", essai],
                   env=dict(os.environ, **env), capture_output=True, text=True, encoding="utf-8", errors="replace")
        produits = sorted(p.name for p in essai.glob("*")) if essai.exists() else []
        if r.returncode == 0 and any(n.endswith("_plan.pdf") for n in produits):
            print("    [OK] Dossier d'essai généré : " + str(essai))
            for n in produits:
                print("         - " + n)
        else:
            print("    [!] Échec de la pièce d'essai :\n" + (r.stderr or r.stdout)[-1500:])
    print(f"""
Installation terminée.
  - Déposer les plans clients (PDF) dans : {entrees}
  - Les dossiers de fabrication arrivent dans : {sorties}
  - Interface      : {RACINE / ('cnx_interface.bat' if WINDOWS else 'cnx_interface.sh')}  (glisser-déposer les PDF, Claude fait tout)
  - Claude Desktop : « Reprends le plan {entrees / 'mon_plan.pdf'} » (ou le menu + > cnx > reprise_plan_client)
  - Claude Code    : /reprendre-plan {entrees / 'mon_plan.pdf'}
  - Automatique    : {RACINE / ('cnx_surveiller.bat' if WINDOWS else 'cnx_surveiller.sh')}  (traite chaque PDF déposé)
Aucune clé API : tout utilise ton compte Claude.""")


if __name__ == "__main__":
    main()
