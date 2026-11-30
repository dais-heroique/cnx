"""Ligne de commande CNX.

  cnx generer spec.json [-o dossier] [--sans-3d]   dossier de fabrication depuis une spécification
  cnx analyser plan.pdf                            pré-analyse du PDF client (textes, détections), sans IA
  cnx auto plan.pdf [-o dossier] [--consignes ...] chaîne complète avec Claude (ANTHROPIC_API_KEY)
  cnx surveiller [dossier_entrees] [-o sorties]    traite automatiquement chaque nouveau PDF déposé
  cnx web [--port 8000]                            lance l'interface web en local
  cnx mcp [--http PORT]                            lance le serveur MCP
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path


def _auto(pdf_path: Path, sortie: Path, consignes: str = "", verifier: bool = True) -> dict:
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
    au.add_argument("--sans-verification", action="store_true")
    s = sub.add_parser("surveiller")
    s.add_argument("entrees", nargs="?", default=os.environ.get("CNX_ENTREES", str(Path.home() / "CNX" / "entrees")))
    s.add_argument("-o", "--sortie", default=os.environ.get("CNX_SORTIES", str(Path.home() / "CNX" / "sorties")))
    s.add_argument("--intervalle", type=float, default=10)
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
        res = _auto(Path(args.pdf), Path(args.sortie), args.consignes, not args.sans_verification)
        print(json.dumps(res, ensure_ascii=False, indent=1))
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
                    res = _auto(pdf, sortie)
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
