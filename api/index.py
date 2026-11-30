"""Application web CNX (FastAPI) — déployable sur Vercel (fonction Python) ou en local / Docker.

Variables d'environnement :
  ANTHROPIC_API_KEY   clé API Anthropic (lecture du plan par Claude)
  CNX_MOT_DE_PASSE    mot de passe d'accès à l'API (OBLIGATOIRE en ligne : sinon n'importe qui consomme vos crédits)
  CNX_SOCIETE         nom de l'atelier dans le cartouche
  CNX_MODELE / CNX_EFFORT   modèle Claude et niveau d'effort (défaut claude-opus-5-5 / high)
  CNX_WORKER_URL      (option) URL d'une instance Docker CNX avec CadQuery, pour obtenir STEP/STL depuis Vercel
  CNX_WORKER_CLE      (option) mot de passe de cette instance
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import sys
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from cnx import __version__, cad3d  # noqa: E402
from cnx.pipeline import generer_en_memoire, valider_spec  # noqa: E402

app = FastAPI(title="CNX - reprise de plans clients", version=__version__)
TAILLE_MAX = 25 * 1024 * 1024


def _autoriser(cle: str | None):
    attendu = os.environ.get("CNX_MOT_DE_PASSE", "")
    if not attendu:
        if os.environ.get("CNX_PUBLIC") == "1" or not os.environ.get("VERCEL"):
            return  # usage local
        raise HTTPException(503, "CNX_MOT_DE_PASSE n'est pas configuré sur le serveur (protection des crédits API).")
    if not cle or not hmac.compare_digest(cle.encode(), attendu.encode()):
        raise HTTPException(401, "Clé d'accès invalide")


def _societe(spec):
    if not spec.cartouche.societe and os.environ.get("CNX_SOCIETE"):
        spec.cartouche.societe = os.environ["CNX_SOCIETE"]
    return spec


@app.get("/api/sante")
def sante():
    return {
        "version": __version__,
        "ia": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "modele": os.environ.get("CNX_MODELE", "claude-opus-5-5"),
        "cadquery": cad3d.disponible(),
        "worker_3d": bool(os.environ.get("CNX_WORKER_URL")),
        "protege": bool(os.environ.get("CNX_MOT_DE_PASSE")),
    }


@app.get("/api/exemple")
def exemple(type: str = "prismatique"):
    nom = "axe_entrainement" if type.startswith("rev") else "plaque_support"
    return json.loads((RACINE / "exemples" / f"{nom}.json").read_text(encoding="utf-8"))


@app.get("/api/schema")
def schema():
    from cnx.spec import SpecPiece
    return SpecPiece.model_json_schema()


async def _lire_pdf(fichier: UploadFile) -> bytes:
    data = await fichier.read()
    if len(data) > TAILLE_MAX:
        raise HTTPException(413, "PDF trop volumineux")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Le fichier n'est pas un PDF")
    return data


@app.post("/api/analyser")
async def analyser(fichier: UploadFile = File(...), consignes: str = Form(""), x_cnx_cle: str | None = Header(None)):
    _autoriser(x_cnx_cle)
    from cnx.ia import ErreurIA, extraire_spec
    pdf = await _lire_pdf(fichier)
    try:
        res = extraire_spec(pdf, consignes, budget_s=float(os.environ.get("CNX_BUDGET_S", "280")))
    except ErreurIA as e:
        raise HTTPException(502, str(e))
    except Exception as e:  # erreurs API (quota, réseau...)
        raise HTTPException(502, f"Erreur lors de l'appel à Claude : {type(e).__name__}: {e}")
    return res


class DemandeGeneration(BaseModel):
    spec: dict
    avec_3d: bool = True


def _generer_via_worker(spec_dict: dict) -> dict | None:
    url = os.environ.get("CNX_WORKER_URL", "").rstrip("/")
    if not url:
        return None
    req = urllib.request.Request(
        url + "/api/generer", data=json.dumps({"spec": spec_dict, "avec_3d": True}).encode(),
        headers={"Content-Type": "application/json", "X-Cnx-Cle": os.environ.get("CNX_WORKER_CLE", "")}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


@app.post("/api/generer")
def generer(demande: DemandeGeneration, x_cnx_cle: str | None = Header(None)):
    _autoriser(x_cnx_cle)
    spec, erreurs = valider_spec(demande.spec)
    if spec is None:
        return JSONResponse({"erreurs": erreurs}, status_code=422)
    spec = _societe(spec)
    if demande.avec_3d and not cad3d.disponible() and os.environ.get("CNX_WORKER_URL"):
        try:
            res = _generer_via_worker(spec.model_dump())
            if res:
                return res
        except Exception as e:  # repli : génération locale sans 3D
            erreur_worker = str(e)
        else:
            erreur_worker = ""
    else:
        erreur_worker = ""
    try:
        pdf, zip_, resume = generer_en_memoire(spec, avec_3d=demande.avec_3d)
    except Exception as e:
        raise HTTPException(500, f"Génération impossible : {type(e).__name__}: {e}")
    if erreur_worker:
        resume.setdefault("avertissements", []).append(f"Service 3D injoignable : {erreur_worker}")
    return {
        "pdf_b64": base64.b64encode(pdf).decode(),
        "zip_b64": base64.b64encode(zip_).decode(),
        "nom": spec.reference_fichier(),
        "resume": resume,
    }


@app.post("/api/verifier")
async def verifier_route(fichier: UploadFile = File(...), spec: str = Form(...), x_cnx_cle: str | None = Header(None)):
    _autoriser(x_cnx_cle)
    from cnx.ia import ErreurIA, verifier
    pdf_client = await _lire_pdf(fichier)
    s, erreurs = valider_spec(spec)
    if s is None:
        return JSONResponse({"erreurs": erreurs}, status_code=422)
    s = _societe(s)
    pdf_genere, _, _ = generer_en_memoire(s, avec_3d=False)
    try:
        return verifier(pdf_client, pdf_genere, s)
    except ErreurIA as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        raise HTTPException(502, f"Erreur lors de l'appel à Claude : {type(e).__name__}: {e}")


# --- interface (en local / Docker ; sur Vercel, public/ est servi directement)
@app.get("/")
def accueil():
    return FileResponse(RACINE / "public" / "index.html")
