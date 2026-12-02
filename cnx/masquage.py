"""Masquage des informations confidentielles (nom du client…) AVANT que Claude voie le plan.

Principe :
  1. CNX fabrique sur le PC une copie du PDF où le nom du client (et les e-mails, téléphones, sites web,
     raisons sociales, logos, métadonnées) est remplacé par un code, par exemple « CLIENT-7F3A-1 ».
  2. Claude ne reçoit que cette copie : il recopie le code dans la description de la pièce.
  3. À la fin, CNX remplace le code par le vrai nom, sur le PC, dans les fichiers générés.
La table « code -> vrai nom » reste sur le PC (dossier de masquage), elle n'est jamais envoyée.

Limite : sur un PDF scanné (image sans texte), CNX ne peut pas repérer le nom automatiquement ; le
traitement est alors bloqué sauf autorisation explicite.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

JETON_RE = re.compile(r"\b(?:CLIENT|SOCIETE|EMAIL|TEL|WEB)-[0-9A-F]{4}-\d+\b")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_WEB = re.compile(r"\b(?:https?://\S+|www\.[\w.-]+\.[a-z]{2,}\S*|[\w-]+\.(?:com|fr|net|org|eu|de|it|es|be|ch|io|co\.uk)\b\S*)", re.I)
_TEL = re.compile(r"(?:(?:\+|00)\d{2,3}[\s.-]?\(?0?\)?[\s.-]?\d{1,3}|\b0\d)(?:[\s.-]?\d{2}){4}\b")
_SUFFIXES = r"(?:S\.?A\.?S\.?U?|S\.?A\.?R\.?L\.?|E\.?U\.?R\.?L\.?|S\.?N\.?C\.?|S\.?A\.?|GmbH|AG|Inc\.?|INC\.?|Ltd\.?|LTD\.?|LLC|PLC|S\.?p\.?A\.?|S\.?r\.?l\.?|B\.?V\.?|N\.?V\.?|Corp\.?|CORP\.?)"
# raison sociale : 1 à 5 mots commençant par une lettre, suivis d'une forme juridique (SAS, SARL, Inc., GmbH…)
_SOCIETE = re.compile(r"((?:[A-ZÀ-Ý][\w&'’.-]*\s+){0,4}[A-ZÀ-Ý][\w&'’.-]*,?\s+" + _SUFFIXES + r")(?![\w])")
_LIBELLE = re.compile(r"^\s*(client|customer|donneur\s+d'ordre|donneur\s+d’ordre|destinataire|soci[ée]t[ée]\s+cliente)\s*[:\-–]?\s*(.*)$", re.I)


@dataclass
class ResultatMasquage:
    source: str
    chemin: str  # copie masquée envoyée à Claude
    jetons: dict = field(default_factory=dict)  # jeton -> texte d'origine
    nb_occurrences: int = 0
    logos_retires: int = 0
    pages_sans_texte: int = 0
    nb_pages: int = 0
    avertissements: list = field(default_factory=list)

    @property
    def scanne(self) -> bool:
        return self.nb_pages > 0 and self.pages_sans_texte == self.nb_pages


def _pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


# --------------------------------------------------------------------------- liste des noms
def fichier_noms() -> Path:
    env = os.environ.get("CNX_NOMS_MASQUES")
    if env:
        return Path(env)
    base = os.environ.get("CNX_ENTREES")
    racine = Path(base).parent if base else Path.home() / "CNX"
    return racine / "noms_a_masquer.txt"


def lire_noms() -> list[str]:
    f = fichier_noms()
    if not f.exists():
        return []
    noms = []
    for ligne in f.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and len(ligne) >= 2:
            noms.append(ligne)
    return noms


def ecrire_noms(noms: list[str]):
    f = fichier_noms()
    f.parent.mkdir(parents=True, exist_ok=True)
    propres = []
    for n in noms:
        n = n.strip()
        if n and n not in propres:
            propres.append(n)
    f.write_text("# Noms toujours masqués avant envoi à Claude (un par ligne)\n" + "\n".join(propres) + "\n", encoding="utf-8")


def dossier_masquage() -> Path:
    env = os.environ.get("CNX_MASQUAGE_DIR")
    if env:
        d = Path(env)
    else:
        base = os.environ.get("CNX_SORTIES") or os.environ.get("CNX_ENTREES")
        d = (Path(base).parent if base else Path.home() / "CNX") / ".masquage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def masquage_actif() -> bool:
    return os.environ.get("CNX_MASQUAGE", "1") != "0"


# --------------------------------------------------------------------------- masquage d'un texte
class _Table:
    def __init__(self, ident: str, existants: dict | None = None):
        self.ident = ident
        self.jetons: dict[str, str] = dict(existants or {})  # jeton -> original
        self.inverse: dict[str, str] = {_norm(v): k for k, v in self.jetons.items()}

    def jeton(self, original: str, categorie: str) -> str:
        cle = _norm(original)
        if cle in self.inverse:
            return self.inverse[cle]
        n = sum(1 for j in self.jetons if j.startswith(categorie + "-")) + 1
        j = f"{categorie}-{self.ident}-{n}"
        self.jetons[j] = original.strip()
        self.inverse[cle] = j
        return j


def _cibles_texte(texte: str, noms: list[str], auto: bool) -> list[tuple[str, str]]:
    """(sous-chaîne à masquer, catégorie) trouvées dans un texte."""
    cibles = []
    bas = _norm(texte)
    for n in sorted(noms, key=len, reverse=True):
        if _norm(n) and _norm(n) in bas:
            # retrouve la sous-chaîne exacte (insensible à la casse / aux espaces)
            motif = re.compile(r"\s+".join(re.escape(p) for p in n.split()), re.I)
            for m in motif.finditer(texte):
                cibles.append((m.group(0), "CLIENT"))
    if auto:
        for m in _EMAIL.finditer(texte):
            cibles.append((m.group(0), "EMAIL"))
        for m in _WEB.finditer(texte):
            if "@" not in m.group(0):
                cibles.append((m.group(0).rstrip(".,;)"), "WEB"))
        for m in _TEL.finditer(texte):
            cibles.append((m.group(0).strip(), "TEL"))
        for m in _SOCIETE.finditer(texte):
            cibles.append((m.group(1).strip(" ,"), "SOCIETE"))
        lib = _LIBELLE.match(texte)
        if lib and lib.group(2).strip(" :-–"):
            cibles.append((lib.group(2).strip(" :-–"), "CLIENT"))
    # ne jamais re-masquer un code déjà posé (ni un morceau de code)
    codes = JETON_RE.findall(texte)
    propres = []
    for c, k in cibles:
        c = c.strip()
        if len(c) < 2 or JETON_RE.search(c) or re.search(r"\b(?:CLIENT|SOCIETE|EMAIL|TEL|WEB)-", c):
            continue
        if any(c in code for code in codes):
            continue
        propres.append((c, k))
    return propres


def masquer_texte(texte: str, table: _Table, noms: list[str], auto: bool = True) -> str:
    for cible, cat in sorted(_cibles_texte(texte, noms, auto), key=lambda x: -len(x[0])):
        texte = texte.replace(cible, table.jeton(cible, cat))
    return texte


# --------------------------------------------------------------------------- masquage d'un PDF
def masquer_pdf(source: str | Path, dossier: str | Path | None = None, noms: list[str] | None = None,
                auto: bool = True, retirer_logos: bool = True) -> ResultatMasquage:
    """Crée une copie masquée du PDF. Retourne le chemin de la copie et la table des jetons (locale)."""
    fitz = _pymupdf()
    source = Path(source)
    octets = source.read_bytes()
    ident = hashlib.sha1(octets).hexdigest()[:4].upper()
    noms = [n for n in (noms or []) if n and n.strip()]
    dossier = Path(dossier) if dossier else dossier_masquage() / hashlib.sha1(str(source.resolve()).encode()).hexdigest()[:12]
    dossier.mkdir(parents=True, exist_ok=True)
    table = _Table(ident)
    res = ResultatMasquage(source=str(source), chemin=str(dossier / "plan.pdf"))

    doc = fitz.open(stream=octets, filetype="pdf")
    res.nb_pages = doc.page_count
    for page in doc:
        texte_page = page.get_text("text")
        if len(texte_page.strip()) < 20:
            res.pages_sans_texte += 1
        # annotations et liens (peuvent contenir des noms / adresses)
        for lien in page.get_links():
            try:
                page.delete_link(lien)
            except Exception:
                pass
        for annot in list(page.annots() or []):
            try:
                page.delete_annot(annot)
            except Exception:
                pass
        # repérage des textes à masquer, ligne par ligne
        cibles: list[tuple[object, str]] = []  # (rect, jeton)
        d = page.get_text("dict")
        lignes = []
        for bloc in d.get("blocks", []):
            for ligne in bloc.get("lines", []):
                spans = [s for s in ligne.get("spans", []) if s.get("text", "").strip()]
                if spans:
                    lignes.append(spans)
        for spans in lignes:
            texte_ligne = " ".join(s["text"].strip() for s in spans)
            rect_ligne = fitz.Rect(spans[0]["bbox"])
            for s in spans[1:]:
                rect_ligne |= fitz.Rect(s["bbox"])
            trouves = _cibles_texte(texte_ligne, noms, auto)
            # libellé seul (« Client : ») suivi de la valeur dans le span suivant de la même ligne
            for i, s in enumerate(spans[:-1]):
                m = _LIBELLE.match(s["text"])
                valeur = spans[i + 1]["text"].strip()
                if m and not m.group(2).strip(" :-–") and auto and not JETON_RE.search(valeur):
                    trouves.append((valeur, "CLIENT"))
            for cible, cat in trouves:
                jeton = table.jeton(cible, cat)
                rects = page.search_for(cible, clip=rect_ligne + (-1, -1, 1, 1))
                if not rects:
                    rects = page.search_for(cible)
                for r in rects:
                    cibles.append((r, jeton))
        # libellé sur une ligne et valeur sur la ligne suivante (cartouche en colonnes)
        if auto:
            for i, spans in enumerate(lignes[:-1]):
                if len(spans) == 1:
                    m = _LIBELLE.match(spans[0]["text"])
                    if m and not m.group(2).strip(" :-–"):
                        suivant = " ".join(s["text"].strip() for s in lignes[i + 1])
                        if suivant and not JETON_RE.search(suivant):
                            jeton = table.jeton(suivant, "CLIENT")
                            for r in page.search_for(suivant):
                                cibles.append((r, jeton))
        # noms connus présents ailleurs (texte coupé sur plusieurs spans)
        for j, original in list(table.jetons.items()):
            for r in page.search_for(original):
                cibles.append((r, j))
        # dédoublonnage : à un même endroit, on garde la zone la plus grande (texte le plus long)
        retenues: list[tuple[object, str]] = []
        for r, jeton in sorted(((fitz.Rect(r), j) for r, j in cibles), key=lambda x: -(x[0].width * x[0].height)):
            aire = max(r.width * r.height, 1e-6)
            if any((r & k).width * (r & k).height > 0.5 * aire for k, _ in retenues if not (r & k).is_empty):
                continue
            retenues.append((r, jeton))
        cibles = retenues
        for r, jeton in cibles:
            r = fitz.Rect(r)
            # zone légèrement réduite en hauteur : n'efface pas les lignes voisines très serrées
            r = fitz.Rect(r.x0, r.y0 + r.height * 0.18, r.x1, r.y1 - r.height * 0.18)
            h, w = max(r.height, 1), max(r.width, 1)
            taille = max(3.0, min(h * 1.05, w / (len(jeton) * 0.56)))
            page.add_redact_annot(r, text=jeton, fontname="helv", fontsize=taille, fill=(1, 1, 1),
                                  text_color=(0, 0, 0), cross_out=False)
            res.nb_occurrences += 1
        # logos : petites images d'une page vectorielle (pas les scans)
        logos = 0
        if retirer_logos and len(texte_page.strip()) >= 20:
            aire_page = page.rect.width * page.rect.height
            for info in page.get_image_info():
                bb = fitz.Rect(info.get("bbox", (0, 0, 0, 0)))
                if not bb.is_empty and bb.width * bb.height < 0.15 * aire_page:
                    page.add_redact_annot(bb, fill=(1, 1, 1), cross_out=False)
                    logos += 1
        res.logos_retires += logos
        if cibles or logos:
            try:
                page.apply_redactions(images=1 if logos else 0, graphics=0, text=0)
            except TypeError:  # anciennes versions de PyMuPDF
                page.apply_redactions(images=1 if logos else 0)
    # métadonnées, signets, pièces jointes
    try:
        doc.set_metadata({})
    except Exception:
        pass
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    try:
        doc.set_toc([])
    except Exception:
        pass
    try:
        for nom in list(doc.embfile_names()):
            doc.embfile_del(nom)
    except Exception:
        pass
    doc.save(res.chemin, garbage=4, deflate=True, clean=True)
    doc.close()
    res.jetons = table.jetons

    # vérification : plus aucun texte d'origine dans la copie
    verif = fitz.open(res.chemin)
    tout = _norm(" ".join(p.get_text("text") for p in verif))
    verif.close()
    for j, original in table.jetons.items():
        if _norm(original) and _norm(original) in tout:
            res.avertissements.append(f"« {original} » encore présent dans la copie masquée")
    if res.scanne:
        res.avertissements.append("PDF scanné (image sans texte) : le nom du client ne peut pas être repéré automatiquement")
    # table locale (jamais envoyée à Claude)
    (dossier / "masquage.json").write_text(json.dumps({
        "source": str(source), "copie": res.chemin, "jetons": table.jetons,
        "occurrences": res.nb_occurrences, "logos_retires": res.logos_retires,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


# --------------------------------------------------------------------------- réinjection
def toutes_les_tables() -> dict:
    """Fusion des tables de jetons connues sur ce PC."""
    tout = {}
    for f in dossier_masquage().glob("*/masquage.json"):
        try:
            tout.update(json.loads(f.read_text(encoding="utf-8")).get("jetons", {}))
        except ValueError:
            pass
    return tout


def reinjecter(obj, jetons: dict):
    """Remplace les jetons par les vrais textes dans une chaîne / un dict / une liste (codes en chaîne compris)."""
    if not jetons:
        return obj
    if isinstance(obj, str):
        for _ in range(4):
            nouveau = JETON_RE.sub(lambda m: jetons.get(m.group(0), m.group(0)), obj)
            if nouveau == obj:
                break
            obj = nouveau
        return obj
    if isinstance(obj, list):
        return [reinjecter(x, jetons) for x in obj]
    if isinstance(obj, dict):
        return {k: reinjecter(v, jetons) for k, v in obj.items()}
    return obj


def contient_jetons(obj) -> bool:
    return bool(JETON_RE.search(json.dumps(obj, ensure_ascii=False))) if not isinstance(obj, str) else bool(JETON_RE.search(obj))
