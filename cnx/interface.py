"""Interface glisser-déposer locale : tu déposes les PDF clients, Claude Code fait tout.

Serveur web local (http://127.0.0.1:8765, accessible uniquement depuis ce PC). Chaque PDF déposé est mis en
file d'attente et traité par Claude Code (abonnement Claude, aucune clé API) via le serveur MCP CNX ;
l'avancement s'affiche en direct et les résultats s'ouvrent en un clic (plan PDF, FreeCAD, dossier).
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from . import __version__
from .moteur_claude import ErreurClaude, traiter_plan, trouver_claude


@dataclass
class Travail:
    id: str
    fichier: str
    chemin: str
    consignes: str = ""
    etat: str = "attente"  # attente | en_cours | termine | erreur
    etape: str = "En attente"
    journal: list = field(default_factory=list)
    depot: float = field(default_factory=time.time)
    debut: float | None = None
    fin: float | None = None
    dossier: str | None = None
    points: list = field(default_factory=list)
    compte_rendu: str = ""
    erreur: str = ""
    fichiers: list = field(default_factory=list)
    nom_client: str = ""  # reste sur le PC : masqué avant envoi à Claude
    autoriser_scan: bool = False
    masques: list = field(default_factory=list)  # textes remplacés par des codes (affichage local)
    logos_retires: int = 0
    fuite: list = field(default_factory=list)
    couverture: str = ""


class Gestionnaire:
    """File de traitement : un plan à la fois (plus sûr pour les limites d'utilisation)."""

    def __init__(self, entrees: Path, sorties: Path):
        self.entrees = Path(entrees)
        self.sorties = Path(sorties)
        self.depot = self.entrees / "interface"
        for d in (self.depot, self.sorties, self.entrees / "traites"):
            d.mkdir(parents=True, exist_ok=True)
        self.travaux: dict[str, Travail] = {}
        self.verrou = threading.Lock()
        self.file: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._boucle, daemon=True).start()

    # ------------------------------------------------------------------ dépôt
    def deposer(self, nom: str, contenu: bytes, consignes: str = "", nom_client: str = "",
                autoriser_scan: bool = False) -> Travail:
        base = re.sub(r"[^\w.\- ()àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ]+", "_", Path(nom).name).strip() or "plan.pdf"
        if not base.lower().endswith(".pdf"):
            base += ".pdf"
        cible = self.depot / base
        k = 2
        while cible.exists():
            cible = self.depot / f"{Path(base).stem} ({k}).pdf"
            k += 1
        cible.write_bytes(contenu)
        t = Travail(id=uuid.uuid4().hex[:10], fichier=cible.name, chemin=str(cible), consignes=consignes,
                    nom_client=nom_client.strip(), autoriser_scan=autoriser_scan)
        with self.verrou:
            self.travaux[t.id] = t
        self.file.put(t.id)
        return t

    def relancer(self, tid: str) -> Travail | None:
        with self.verrou:
            t = self.travaux.get(tid)
            if not t or t.etat not in ("erreur",) or not Path(t.chemin).exists():
                return None
            t.etat, t.etape, t.erreur, t.journal, t.debut, t.fin = "attente", "En attente", "", [], None, None
        self.file.put(tid)
        return t

    def liste(self) -> list[dict]:
        with self.verrou:
            return [asdict(t) for t in sorted(self.travaux.values(), key=lambda t: t.depot, reverse=True)]

    # ------------------------------------------------------------------ traitement
    def _boucle(self):
        while True:
            tid = self.file.get()
            with self.verrou:
                t = self.travaux.get(tid)
                if not t:
                    continue
                t.etat, t.debut, t.etape = "en_cours", time.time(), "Démarrage de Claude"

            def rappel(etape, t=t):
                with self.verrou:
                    t.etape = etape
                    if not t.journal or t.journal[-1] != etape:
                        t.journal.append(etape)

            try:
                noms = [n.strip() for n in re.split(r"[;\n]", t.nom_client) if n.strip()]
                res = traiter_plan(Path(t.chemin), self.sorties, t.consignes, rappel=rappel, noms_masques=noms,
                                   autoriser_scan=t.autoriser_scan)
                with self.verrou:
                    t.etat, t.etape = "termine", "Terminé"
                    t.masques = res.get("masques", [])
                    t.logos_retires = res.get("logos_retires", 0)
                    t.fuite = res.get("fuite", [])
                    t.couverture = res.get("couverture", "")
                    t.dossier = Path(res["dossier"]).name
                    t.points = res.get("points_a_verifier", [])
                    t.compte_rendu = res.get("compte_rendu", "")
                    t.fichiers = res.get("fichiers", [])
                try:
                    dest = self.entrees / "traites" / Path(t.chemin).name
                    shutil.move(t.chemin, dest)
                    t.chemin = str(dest)
                except OSError:
                    pass
            except ErreurClaude as e:
                with self.verrou:
                    t.etat, t.etape, t.erreur = "erreur", "Erreur", str(e)
            except Exception as e:  # noqa: BLE001
                with self.verrou:
                    t.etat, t.etape, t.erreur = "erreur", "Erreur", f"{type(e).__name__} : {e}"
            finally:
                with self.verrou:
                    t.fin = time.time()

    # ------------------------------------------------------------------ historique
    def historique(self, limite: int = 60) -> list[dict]:
        res = []
        if not self.sorties.exists():
            return res
        dossiers = [d for d in self.sorties.iterdir() if d.is_dir() and any(d.glob("*_plan.pdf"))]
        for d in sorted(dossiers, key=lambda p: p.stat().st_mtime, reverse=True)[:limite]:
            info = {"nom": d.name, "date": d.stat().st_mtime, "fichiers": sorted(p.name for p in d.iterdir()),
                    "designation": "", "client": "", "reference": "", "points": []}
            for f in d.glob("*_spec.json"):
                try:
                    sp = json.loads(f.read_text(encoding="utf-8"))
                    ca = sp.get("cartouche", {})
                    info.update(designation=ca.get("designation", ""), client=ca.get("client", ""),
                                reference=ca.get("reference_client", ""), points=sp.get("points_a_verifier", []))
                except ValueError:
                    pass
                break
            res.append(info)
        return res

    def chemin_sur(self, dossier: str, nom: str | None = None) -> Path:
        """Chemin dans le dossier de sortie, protégé contre les remontées de répertoire."""
        base = self.sorties.resolve()
        p = (base / dossier / nom) if nom else (base / dossier)
        p = p.resolve()
        if base not in p.parents and p != base:
            raise PermissionError("chemin refusé")
        if not p.exists():
            raise FileNotFoundError(str(p))
        return p


def ouvrir_systeme(p: Path):
    if os.name == "nt":
        os.startfile(str(p))  # noqa: S606 - ouverture locale par l'application associée
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def creer_app(entrees: Path, sorties: Path, port: int = 8765):
    from .freecad import trouver_freecadcmd
    from .interface_page import PAGE

    g = Gestionnaire(entrees, sorties)
    app = FastAPI(title="CNX - interface", version=__version__)
    hotes = {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost", "testserver"}

    @app.middleware("http")
    async def seulement_local(request: Request, call_next):
        # protège contre l'accès depuis un autre site (DNS rebinding) : l'interface peut ouvrir des fichiers
        if request.headers.get("host", "") not in hotes:
            return JSONResponse({"detail": "accès refusé"}, status_code=403)
        return await call_next(request)

    @app.get("/", response_class=HTMLResponse)
    def accueil():
        return PAGE

    @app.get("/api/etat")
    def etat():
        return {"version": __version__, "claude": trouver_claude(), "freecad": trouver_freecadcmd(),
                "entrees": str(g.entrees), "sorties": str(g.sorties), "societe": os.environ.get("CNX_SOCIETE", "")}

    @app.post("/api/deposer")
    async def deposer(fichiers: list[UploadFile] = File(...), consignes: str = Form(""), nom_client: str = Form(""),
                      autoriser_scan: str = Form("")):
        crees = []
        for f in fichiers:
            contenu = await f.read()
            if not contenu.startswith(b"%PDF"):
                raise HTTPException(400, f"« {f.filename} » n'est pas un PDF")
            crees.append(asdict(g.deposer(f.filename or "plan.pdf", contenu, consignes, nom_client,
                                          autoriser_scan in ("1", "true", "on"))))
        return crees

    @app.get("/api/noms")
    def noms_get():
        from .masquage import fichier_noms, lire_noms, masquage_actif
        return {"noms": lire_noms(), "fichier": str(fichier_noms()), "actif": masquage_actif()}

    @app.post("/api/noms")
    async def noms_post(request: Request):
        from .masquage import ecrire_noms, lire_noms
        d = await request.json()
        ecrire_noms([n for n in d.get("noms", []) if isinstance(n, str)])
        return {"noms": lire_noms()}

    @app.get("/api/travaux")
    def travaux():
        return g.liste()

    @app.post("/api/travaux/{tid}/relancer")
    def relancer(tid: str):
        t = g.relancer(tid)
        if not t:
            raise HTTPException(404, "Travail introuvable ou non relançable")
        return asdict(t)

    @app.get("/api/historique")
    def historique():
        return g.historique()

    @app.get("/api/fichier")
    def fichier(dossier: str, nom: str):
        try:
            p = g.chemin_sur(dossier, nom)
        except (PermissionError, FileNotFoundError):
            raise HTTPException(404, "Fichier introuvable")
        if p.suffix.lower() in (".pdf",):
            return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename=\"{p.name}\""})
        if p.suffix.lower() in (".md", ".txt", ".json"):
            return FileResponse(p, media_type="text/plain; charset=utf-8")
        return FileResponse(p, filename=p.name)

    @app.post("/api/ouvrir")
    async def ouvrir(request: Request):
        d = await request.json()
        try:
            p = g.chemin_sur(d.get("dossier", ""), d.get("nom") or None)
        except (PermissionError, FileNotFoundError):
            raise HTTPException(404, "Introuvable")
        try:
            ouvrir_systeme(p)
        except OSError as e:
            raise HTTPException(500, f"Impossible d'ouvrir : {e}")
        return {"ok": True}

    app.state.gestionnaire = g
    return app


def _port_occupe(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def lancer(entrees: Path, sorties: Path, port: int = 8765, ouvrir_navigateur: bool = True):
    url = f"http://127.0.0.1:{port}/"
    if _port_occupe(port):
        print(f"L'interface CNX tourne déjà : {url}")
        if ouvrir_navigateur:
            webbrowser.open(url)
        return
    import uvicorn
    app = creer_app(entrees, sorties, port)
    print(f"Interface CNX : {url}  (laisser cette fenêtre ouverte ; la fermer arrête l'interface)")
    print(f"Plans déposés -> {Path(entrees) / 'interface'}   Dossiers générés -> {sorties}")
    if ouvrir_navigateur:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
