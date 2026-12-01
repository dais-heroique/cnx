"""OPTIONNEL ET PAYANT (clé API Anthropic) — non utilisé par le flux normal.

Le flux normal passe par l'abonnement Claude (Claude Desktop / Claude Code + serveur MCP) : aucune clé.
Ce module ne sert qu'à l'app web hébergée ou au moteur « api » de la ligne de commande.

Lecture du plan client par Claude (API Anthropic) -> SpecPiece, et contrôle croisé plan client / plan généré.

Variables d'environnement :
  ANTHROPIC_API_KEY   clé API (obligatoire pour ce module)
  CNX_MODELE          modèle (défaut : claude-opus-5-5)
  CNX_EFFORT          low | medium | high | xhigh | max (défaut : high)
"""

from __future__ import annotations

import base64
import json
import os
import re
import time

from .consignes import CONVENTIONS
from .pipeline import controles_metier, valider_spec
from .spec import SpecPiece

MODELE = os.environ.get("CNX_MODELE", "claude-opus-5-5")
EFFORT = os.environ.get("CNX_EFFORT", "high")



SYSTEME = f"""Tu es technicien méthodes / dessinateur projeteur senior dans un atelier d'usinage (fraisage, tournage).
Ton travail : lire le plan 2D d'un client et le retranscrire fidèlement dans une spécification JSON structurée
qui sert à régénérer automatiquement le plan de fabrication de l'atelier (vues, cotes, cartouche, traitements),
le modèle 3D STEP et la macro SolidWorks. La fidélité aux cotes et tolérances du client est l'objectif n°1.
{CONVENTIONS}
SCHÉMA JSON DE LA SPÉCIFICATION (SpecPiece) :
{json.dumps(SpecPiece.model_json_schema(), ensure_ascii=False, separators=(",", ":"))}

FORMAT DE RÉPONSE :
<analyse>
Compte rendu bref : type de pièce, vues lues, repère choisi, calculs de positions, éléments relevés,
doutes. (10 à 30 lignes)
</analyse>
<spec>
{{ ... JSON valide conforme au schéma, sans commentaire ... }}
</spec>
"""


class ErreurIA(RuntimeError):
    pass


def _client():
    try:
        import anthropic
    except ImportError as e:
        raise ErreurIA("Le paquet 'anthropic' n'est pas installé (pip install anthropic)") from e
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        raise ErreurIA("ANTHROPIC_API_KEY non définie : impossible d'appeler Claude")
    return anthropic.Anthropic(timeout=600, max_retries=2)


def _appel(client, messages: list, max_tokens: int = 48000):
    """Appel streamé avec repli serveur en cas de refus ; retourne le message final."""
    import anthropic
    params = dict(
        model=MODELE,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": SYSTEME, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT},
    )
    try:
        with client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params) as stream:
            msg = stream.get_final_message()
    except anthropic.BadRequestError as e:
        if "fallback" not in str(e).lower():
            raise
        with client.beta.messages.stream(**params) as stream:  # compte sans accès au repli serveur
            msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        det = getattr(msg, "stop_details", None)
        raise ErreurIA(f"Requête refusée par le modèle ({getattr(det, 'category', None)})")
    if msg.stop_reason == "max_tokens":
        raise ErreurIA("Réponse tronquée (max_tokens atteint)")
    return msg


def _texte(msg) -> str:
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _extraire_balise(texte: str, balise: str) -> str | None:
    m = re.search(rf"<{balise}>\s*(.*?)\s*</{balise}>", texte, re.S)
    if not m:
        return None
    contenu = m.group(1).strip()
    contenu = re.sub(r"^```(?:json)?\s*|\s*```$", "", contenu)
    return contenu


def _bloc_pdf(pdf: bytes, titre: str) -> dict:
    return {
        "type": "document",
        "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(pdf).decode()},
        "title": titre,
    }


def _pre_analyse(pdf: bytes) -> str:
    """Textes extraits du PDF (si PyMuPDF est disponible) pour fiabiliser la lecture des cotes."""
    try:
        from .pdf_client import analyser_pdf
    except Exception:
        return ""
    try:
        a = analyser_pdf(pdf, max_spans=900)
    except Exception:
        return ""
    lignes = [f"PRÉ-ANALYSE AUTOMATIQUE ({a['remarque']})", "Détections : " + json.dumps(a["detections"], ensure_ascii=False)[:6000]]
    for p in a["pages"][:3]:
        lignes.append(f"Page {p['page']} - {p['format']} - textes (x,y en mm depuis le coin haut-gauche, angle) :")
        lignes.append("; ".join(f"{s['texte']}@({s['x_mm']},{s['y_mm']}{',' + str(s['angle']) + '°' if s['angle'] else ''})" for s in p["textes"]))
    return "\n".join(lignes)[:40000]


def extraire_spec(pdf: bytes, consignes: str = "", budget_s: float = 280.0) -> dict:
    """Envoie le plan client à Claude et retourne {spec, analyse, erreurs, controles, usage}."""
    t0 = time.time()
    client = _client()
    pre = _pre_analyse(pdf)
    contenu = [_bloc_pdf(pdf, "Plan client")]
    texte = "Retranscris ce plan client dans la spécification JSON."
    if pre:
        texte += "\n\n" + pre
    if consignes:
        texte += "\n\nCONSIGNES DE L'ATELIER : " + consignes
    contenu.append({"type": "text", "text": texte})
    messages = [{"role": "user", "content": contenu}]
    msg = _appel(client, messages)
    usage = [msg.usage.model_dump() if hasattr(msg.usage, "model_dump") else str(msg.usage)]
    rep = _texte(msg)
    analyse = _extraire_balise(rep, "analyse") or ""
    brut = _extraire_balise(rep, "spec") or rep
    spec, erreurs = valider_spec(brut)
    # une passe de correction si le JSON n'est pas conforme (et s'il reste du temps)
    if spec is None and time.time() - t0 < budget_s * 0.55:
        messages.append({"role": "assistant", "content": msg.content})
        messages.append({"role": "user", "content": "La spécification n'est pas valide :\n- " + "\n- ".join(erreurs[:30]) +
                         "\nRenvoie la spécification complète corrigée dans <spec></spec>."})
        msg = _appel(client, messages)
        usage.append(msg.usage.model_dump() if hasattr(msg.usage, "model_dump") else str(msg.usage))
        brut = _extraire_balise(_texte(msg), "spec") or _texte(msg)
        spec, erreurs = valider_spec(brut)
    try:
        spec_dict = spec.model_dump() if spec else json.loads(brut)
    except Exception:
        spec_dict = None
    return {
        "spec": spec_dict,
        "valide": spec is not None,
        "analyse": analyse,
        "erreurs": erreurs,
        "controles": controles_metier(spec) if spec else [],
        "modele": MODELE,
        "duree_s": round(time.time() - t0, 1),
        "usage": usage,
    }


def verifier(pdf_client: bytes, pdf_genere: bytes, spec: SpecPiece) -> dict:
    """Fait comparer par Claude le plan client et le plan généré ; retourne écarts + spec corrigée."""
    t0 = time.time()
    client = _client()
    contenu = [
        _bloc_pdf(pdf_client, "Plan client (référence)"),
        _bloc_pdf(pdf_genere, "Plan de fabrication généré"),
        {"type": "text", "text": (
            "Compare le plan généré au plan client, élément par élément : cotes, positions, diamètres, profondeurs, "
            "tolérances, filetages, chanfreins, matière, traitements, états de surface, tolérances géométriques, notes. "
            "Spécification utilisée pour générer le plan :\n" + spec.model_dump_json() +
            "\n\nRéponds avec :\n<ecarts>liste à puces des écarts constatés (vide s'il n'y en a pas)</ecarts>\n"
            "<spec>spécification complète corrigée (identique si aucun écart)</spec>")},
    ]
    msg = _appel(client, [{"role": "user", "content": contenu}])
    rep = _texte(msg)
    ecarts_txt = _extraire_balise(rep, "ecarts") or ""
    ecarts = [l.strip(" -•*\t") for l in ecarts_txt.splitlines() if l.strip(" -•*\t")]
    brut = _extraire_balise(rep, "spec")
    spec2, erreurs = valider_spec(brut) if brut else (None, ["Pas de spécification corrigée dans la réponse"])
    return {
        "ecarts": ecarts,
        "spec_corrigee": spec2.model_dump() if spec2 else None,
        "erreurs": erreurs,
        "duree_s": round(time.time() - t0, 1),
    }
