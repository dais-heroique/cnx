"""Pilotage de Claude Code (abonnement Claude, aucune clé API) pour traiter un plan client de bout en bout.

Claude Code est lancé en mode non interactif (`claude -p`) avec le serveur MCP CNX ; ses actions sont suivies
en direct (sortie stream-json) pour afficher l'avancement (« Lecture du plan », « Génération »…).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

RACINE = Path(__file__).resolve().parent.parent

ETAPES = {
    "lister_plans": "Recherche du plan",
    "analyser_plan_pdf": "Lecture du plan client",
    "zoomer_plan": "Lecture des détails (zoom sur les cotes et le cartouche)",
    "obtenir_schema_spec": "Préparation de la description de la pièce",
    "valider_specification": "Vérification de la description de la pièce",
    "generer_dossier_fabrication": "Génération du plan, du modèle 3D et du fichier FreeCAD",
    "comparer_plans": "Comparaison avec le plan client",
    "calculer_ajustement": "Calcul des ajustements",
    "tolerance_generale": "Calcul des tolérances générales",
    "info_filetage": "Vérification des filetages",
    "rechercher_matiere": "Identification de la matière",
    "info_traitement": "Vérification des traitements",
    "etat_serveur": "Vérification de l'installation",
}


class ErreurClaude(RuntimeError):
    pass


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


def _libelle(nom_outil: str) -> str:
    court = nom_outil.split("__")[-1]
    return ETAPES.get(court, "Travail en cours")


def _message_erreur(resultat: str, stderr: str, code: int) -> str:
    texte = (resultat or "") + "\n" + (stderr or "")
    bas = texte.lower()
    if any(k in bas for k in ("/login", "not logged in", "invalid api key", "authentication", "please run", "oauth")):
        return ("Claude Code n'est pas connecté à ton compte. Ouvre « CNX - Claude Code » (ou tape « claude » dans un "
                "terminal), connecte-toi avec ton compte Claude, puis relance.")
    if "usage limit" in bas or "rate limit" in bas or "limit reached" in bas:
        return "Limite d'utilisation de ton abonnement Claude atteinte : réessayer plus tard."
    return f"Claude Code s'est arrêté (code {code}) : {texte.strip()[-1200:]}"


def traiter_plan(pdf_path: Path, sortie: Path, consignes: str = "", rappel: Callable[[str], None] | None = None,
                 max_tours: int = 80, delai_s: int = 1800) -> dict:
    """Fait traiter un plan client par Claude Code. `rappel(texte)` reçoit l'étape en cours.

    Retourne {dossier, duree_s, points_a_verifier, compte_rendu, fichiers}. Lève ErreurClaude en cas d'échec.
    """
    from .consignes import PROCEDURE
    exe = trouver_claude()
    if not exe:
        raise ErreurClaude("Claude Code introuvable : l'installer (version terminal) puis se connecter une fois avec "
                           "la commande « claude ».")
    pdf_path = Path(pdf_path).resolve()
    sortie = Path(sortie).resolve()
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
            "--output-format", "stream-json", "--verbose", "--max-turns", str(max_tours)]
    if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
        cmd, entree = ["cmd.exe", "/c", exe] + args, prompt  # prompt via l'entrée standard (pas d'échappement cmd)
    else:
        cmd, entree = [exe] + args + [prompt], None
    if rappel:
        rappel("Démarrage de Claude")
    t0 = time.time()
    resultat, erreur, nb_outils = "", None, 0
    stderr_morceaux: list[str] = []
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if entree else subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=str(sortie),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if entree:
            proc.stdin.write(entree)
            proc.stdin.close()
        lecteur_err = threading.Thread(target=lambda: stderr_morceaux.append(proc.stderr.read()), daemon=True)
        lecteur_err.start()
        minuteur = threading.Timer(delai_s, proc.kill)
        minuteur.start()
        try:
            for ligne in proc.stdout:
                ligne = ligne.strip()
                if not ligne:
                    continue
                try:
                    ev = json.loads(ligne)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                if ev.get("type") == "assistant":
                    for bloc in (ev.get("message") or {}).get("content") or []:
                        if isinstance(bloc, dict) and bloc.get("type") == "tool_use":
                            nom = bloc.get("name", "")
                            if not nom.startswith("mcp__cnx__"):
                                continue  # outils internes de Claude Code : pas affichés
                            nb_outils += 1
                            if rappel:
                                rappel(_libelle(nom))
                elif ev.get("type") == "result" or "result" in ev:
                    resultat = ev.get("result") or ""
                    if ev.get("is_error"):
                        erreur = ev.get("subtype") or "erreur"
            proc.wait()
        finally:
            minuteur.cancel()
        lecteur_err.join(timeout=5)
    finally:
        try:
            os.unlink(cfg)
        except OSError:
            pass
    stderr = "".join(stderr_morceaux)
    m = re.findall(r"DOSSIER:\s*(.+)", resultat or "")
    dossier = Path(m[-1].strip().strip("`*\"' ")) if m else None
    if not dossier or not dossier.is_dir():
        recents = [p for p in sortie.iterdir() if p.is_dir() and p.stat().st_mtime >= t0 - 1 and any(p.glob("*_plan.pdf"))]
        dossier = max(recents, key=lambda p: p.stat().st_mtime) if recents else None
    if dossier is None:
        if time.time() - t0 >= delai_s:
            raise ErreurClaude(f"Délai dépassé ({delai_s // 60} min) : traitement interrompu.")
        raise ErreurClaude(_message_erreur(resultat, stderr, proc.returncode if erreur is None else -1))
    try:
        shutil.copy2(pdf_path, dossier / ("plan_client_" + pdf_path.name))
    except shutil.SameFileError:
        pass
    (dossier / "compte_rendu_claude.md").write_text(resultat or "", encoding="utf-8")
    points = []
    for spec_f in dossier.glob("*_spec.json"):
        try:
            points = json.loads(spec_f.read_text(encoding="utf-8")).get("points_a_verifier", [])
        except ValueError:
            pass
    return {"dossier": str(dossier), "duree_s": round(time.time() - t0), "points_a_verifier": points,
            "compte_rendu": resultat, "fichiers": sorted(p.name for p in dossier.iterdir()), "etapes": nb_outils}
