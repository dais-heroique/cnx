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


def config_mcp(entrees: Path, sorties: Path, extra: dict | None = None) -> dict:
    env = {"CNX_ENTREES": str(entrees), "CNX_SORTIES": str(sorties), "PYTHONPATH": str(RACINE), "PYTHONIOENCODING": "utf-8"}
    for k in ("CNX_SOCIETE", "CNX_FREECAD", "CNX_SOLIDWORKS", "CNX_MASQUAGE", "CNX_MASQUAGE_DIR", "CNX_NOMS_MASQUES"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    env.update(extra or {})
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
                 max_tours: int = 200, delai_s: int = 2700, noms_masques: list[str] | None = None,
                 masquer: bool | None = None, autoriser_scan: bool = False) -> dict:
    """Fait traiter un plan client par Claude Code. `rappel(texte)` reçoit l'étape en cours.

    Confidentialité (par défaut) : Claude ne reçoit qu'une copie masquée du PDF (nom du client, e-mails,
    téléphones, sites, raisons sociales, logos, métadonnées remplacés par des codes) ; les vrais noms sont
    remis à la fin, sur le PC, dans les fichiers générés. Claude n'a aucun outil intégré (fichiers, commandes,
    internet) : seulement les outils CNX.

    Retourne {dossier, duree_s, points_a_verifier, compte_rendu, fichiers, masques, fuite}. Lève ErreurClaude.
    """
    from . import masquage as mq
    from .consignes import PROCEDURE
    exe = trouver_claude()
    if not exe:
        raise ErreurClaude("Claude Code introuvable : l'installer (version terminal) puis se connecter une fois avec "
                           "la commande « claude ».")
    pdf_path = Path(pdf_path).resolve()
    sortie = Path(sortie).resolve()
    sortie.mkdir(parents=True, exist_ok=True)
    masquer = mq.masquage_actif() if masquer is None else masquer
    session = Path(tempfile.mkdtemp(prefix="cnx_session_"))
    vide = session / "vide"  # répertoire de travail vide pour Claude
    vide.mkdir()
    jetons: dict = {}
    infos_masque = {"masques": [], "logos": 0}
    if masquer:
        if rappel:
            rappel("Masquage des informations confidentielles")
        travail = mq.dossier_masquage() / f"envoi_{int(time.time())}_{os.getpid()}"
        noms = mq.lire_noms() + list(noms_masques or [])
        try:
            res_m = mq.masquer_pdf(pdf_path, travail, noms=noms)
        except Exception as e:  # noqa: BLE001
            raise ErreurClaude(f"Masquage impossible ({type(e).__name__} : {e}) : plan NON envoyé à Claude.")
        if res_m.scanne and not autoriser_scan:
            raise ErreurClaude("PDF scanné (image sans texte) : CNX ne peut pas repérer et masquer le nom du client. "
                               "Plan NON envoyé. Pour le traiter quand même, cocher « Autoriser les PDF scannés ».")
        restes = [a for a in res_m.avertissements if "encore présent" in a]
        if restes:
            raise ErreurClaude("Masquage incomplet (" + "; ".join(restes) + ") : plan NON envoyé à Claude.")
        jetons = res_m.jetons
        infos_masque = {"masques": sorted(set(jetons.values())), "logos": res_m.logos_retires}
        pdf_envoye = Path(res_m.chemin)
        for j, original in jetons.items():  # les consignes passent aussi par le masquage
            consignes = re.sub(re.escape(original), j, consignes, flags=re.I) if consignes else consignes
        for n in noms:
            if consignes and n.strip():
                consignes = re.sub(re.escape(n.strip()), "[MASQUÉ]", consignes, flags=re.I)
        entrees_claude = pdf_envoye.parent
        extra_env = {"CNX_MASQUAGE": "1", "CNX_REINJECTION_DIFFEREE": "1",
                     "CNX_MASQUAGE_DIR": str(mq.dossier_masquage()), "CNX_NOMS_MASQUES": str(mq.fichier_noms())}
    else:
        pdf_envoye = pdf_path
        entrees_claude = pdf_path.parent
        extra_env = {"CNX_MASQUAGE": "0"}
    cfg = session / "mcp.json"
    cfg.write_text(json.dumps(config_mcp(entrees_claude, sortie, extra_env)), encoding="utf-8")
    regle_jetons = ("Certaines informations du plan sont masquées pour confidentialité et remplacées par des codes "
                    "(ex. CLIENT-1A2B-1, SOCIETE-1A2B-1, EMAIL-…). Recopie ces codes tels quels dans la spécification "
                    "(par exemple cartouche.client = le code du client) et ne cherche jamais à deviner le vrai nom.\n"
                    if masquer else "")
    prompt = (
        f"Reprends le plan client {pdf_envoye} et génère son dossier de fabrication avec les outils du serveur MCP "
        f"cnx (laisser le dossier de sortie par défaut).\n{regle_jetons}{PROCEDURE}\n"
        + (f"Consignes de l'atelier : {consignes}\n" if consignes else "")
        + "Tu travailles seul, sans pouvoir poser de question : prends les hypothèses les plus plausibles et "
        "inscris-les dans points_a_verifier. Ta toute dernière ligne doit être exactement : "
        "DOSSIER: <chemin absolu du dossier généré>"
    )
    args = ["-p", "--mcp-config", str(cfg), "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__cnx__*",
            "--output-format", "stream-json", "--verbose", "--max-turns", str(max_tours)]
    if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
        cmd, entree = ["cmd.exe", "/c", exe] + args, prompt  # prompt via l'entrée standard (pas d'échappement cmd)
    else:
        cmd, entree = [exe] + args + [prompt], None
    if rappel:
        rappel("Démarrage de Claude")
    surveilles = [mq._norm(v) for v in jetons.values() if len(mq._norm(v)) >= 3]
    fuite: set[str] = set()
    t0 = time.time()
    resultat, erreur, nb_outils = "", None, 0
    stderr_morceaux: list[str] = []
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if entree else subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=str(vide),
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
                if surveilles:  # contrôle : un texte masqué ne doit jamais apparaître dans l'échange avec Claude
                    bas = mq._norm(ligne)
                    for v in surveilles:
                        if v in bas:
                            fuite.add(v)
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
        shutil.rmtree(session, ignore_errors=True)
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
    # --- remise des vrais noms, sur le PC uniquement (Claude ne voit pas ce résultat)
    if jetons:
        if rappel:
            rappel("Remise des vrais noms dans les fichiers (sur ton PC)")
        tous = {**mq.toutes_les_tables(), **jetons}
        _reinjecter_dossier(dossier, tous)
        resultat = mq.reinjecter(resultat, tous)
        try:
            shutil.copy2(pdf_envoye, dossier / "plan_envoye_a_claude.pdf")
            shutil.rmtree(pdf_envoye.parent, ignore_errors=True)  # table des codes inutile désormais
        except OSError:
            pass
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
    # --- contrôle final de couverture, sur le PC (plan d'origine contre description finale), sans Claude
    couv_txt, couv = "", {}
    try:
        from .inventaire import couverture, inventaire_pdf, resume_texte
        spec_f = next(dossier.glob("*_spec.json"), None)
        if spec_f:
            couv = couverture(json.loads(spec_f.read_text(encoding="utf-8")), inventaire_pdf(pdf_path))
            if not couv.get("complet"):
                couv_txt = resume_texte(couv)
                for rap in dossier.glob("*_rapport.md"):
                    rap.write_text(rap.read_text(encoding="utf-8") + "\n## Contrôle de couverture (automatique)\n"
                                   + couv_txt.replace("\n- ", "\n- [ ] ") + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001 - un contrôle ne doit jamais faire échouer le traitement
        pass
    originaux = {mq._norm(v): v for v in jetons.values()}
    return {"dossier": str(dossier), "duree_s": round(time.time() - t0), "points_a_verifier": points,
            "compte_rendu": resultat, "fichiers": sorted(p.name for p in dossier.iterdir()), "etapes": nb_outils,
            "couverture": couv_txt, "couverture_ok": bool(couv.get("complet", True)),
            "masques": infos_masque["masques"], "logos_retires": infos_masque["logos"],
            "fuite": sorted(originaux.get(v, v) for v in fuite)}


def _reinjecter_dossier(dossier: Path, jetons: dict):
    """Remplace les codes par les vrais noms et régénère le dossier localement (sans Claude)."""
    from . import masquage as mq
    from .pipeline import generer_dossier, valider_spec
    for spec_f in dossier.glob("*_spec.json"):
        try:
            donnees = json.loads(spec_f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if not mq.contient_jetons(donnees):
            continue
        spec, erreurs = valider_spec(mq.reinjecter(donnees, jetons))
        if spec is None:
            continue
        generer_dossier(spec, str(dossier))
    for f in list(dossier.glob("*_rapport.md")) + list(dossier.glob("*.md")):
        try:
            t = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if mq.JETON_RE.search(t):
            f.write_text(mq.reinjecter(t, jetons), encoding="utf-8")
