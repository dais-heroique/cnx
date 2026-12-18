"""Page HTML de l'interface glisser-déposer (autonome, aucune ressource externe)."""

PAGE = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CNX - Plans clients</title>
<style>
:root{--bg:#f3f4f2;--panel:#fff;--ink:#1d2321;--muted:#5d6763;--line:#d9ddd9;--accent:#0f6b5c;--accent-ink:#fff;
--warn-bg:#fff4e0;--warn:#8a5a00;--err-bg:#fde8e6;--err:#9b1c12;--ok-bg:#e3f3ee;--ok:#0f6b5c;--soft:#f7f8f6}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#151918;--panel:#1e2422;--ink:#e7ebe9;--muted:#9aa5a0;
--line:#323b38;--accent:#3fb59c;--accent-ink:#0d1412;--warn-bg:#3a2e14;--warn:#f0c46a;--err-bg:#3d1c19;--err:#ff9b8f;
--ok-bg:#183630;--ok:#7fdcc5;--soft:#171c1b}}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:12px 20px;
background:var(--panel);border-bottom:1px solid var(--line)}
.logo b{font-size:20px;letter-spacing:.08em;margin-right:10px}.logo span{color:var(--muted)}
.chips{display:flex;gap:6px;flex-wrap:wrap}.chip{font-size:12px;padding:3px 9px;border-radius:999px;border:1px solid var(--line);color:var(--muted)}
.chip.ok{background:var(--ok-bg);color:var(--ok);border-color:transparent}.chip.ko{background:var(--err-bg);color:var(--err);border-color:transparent}
main{max-width:1100px;margin:0 auto;padding:18px 20px 40px}
@media (max-width:700px){main{padding:12px 16px 30px}}
.drop{display:grid;place-items:center;text-align:center;min-height:190px;border:2.5px dashed var(--line);border-radius:16px;
background:var(--panel);cursor:pointer;padding:24px;transition:border-color .15s,background .15s}
.drop:hover,.drop.over{border-color:var(--accent);background:var(--ok-bg)}
.drop .gros{font-size:21px;font-weight:650;margin-bottom:4px}.drop .petit{color:var(--muted)}
.fleche{font-size:34px;line-height:1;margin-bottom:8px;color:var(--accent)}
details.consignes{margin:10px 2px 0}details summary{cursor:pointer;color:var(--muted)}
textarea{width:100%;margin-top:6px;font:inherit;color:var(--ink);background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 10px}
h2{font-size:15px;margin:26px 0 10px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.carte{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:10px}
.ligne1{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.nom{font-weight:650;word-break:break-word}.sous{color:var(--muted);font-size:13px}
.badge{font-size:12px;font-weight:600;padding:3px 9px;border-radius:999px;white-space:nowrap}
.b-attente{background:var(--soft);color:var(--muted);border:1px solid var(--line)}.b-en_cours{background:var(--ok-bg);color:var(--ok)}
.b-termine{background:var(--accent);color:var(--accent-ink)}.b-erreur{background:var(--err-bg);color:var(--err)}
.etape{display:flex;align-items:center;gap:9px;margin-top:8px}
.spin{width:16px;height:16px;border:3px solid var(--line);border-top-color:var(--accent);border-radius:50%;animation:t .9s linear infinite;flex:none}
@keyframes t{to{transform:rotate(360deg)}}
.trace{display:flex;flex-wrap:wrap;gap:4px;margin-top:8px}.trace span{font-size:11.5px;color:var(--muted);background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:1px 6px}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
button{font:inherit;font-size:14px;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;padding:7px 12px;cursor:pointer}
button.prim{background:var(--accent);color:var(--accent-ink);border-color:var(--accent);font-weight:600}
button:hover{border-color:var(--accent)}
.boite{border-radius:8px;padding:9px 12px;margin-top:10px;font-size:14px}.warn{background:var(--warn-bg);color:var(--warn)}
.err{background:var(--err-bg);color:var(--err);white-space:pre-wrap}.okb{background:var(--ok-bg);color:var(--ok)}
.boite ul{margin:4px 0 0;padding-left:18px}
pre.cr{white-space:pre-wrap;font-size:13px;background:var(--soft);border-radius:8px;padding:10px;max-height:320px;overflow:auto;margin:8px 0 0}
.vide{color:var(--muted);font-size:14px;padding:6px 2px}
.confid{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-top:10px;display:grid;gap:6px}
.confid input[type=text]{font:inherit;color:var(--ink);background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:8px 10px;width:100%}
.case{color:var(--muted);font-size:13.5px;display:flex;gap:8px;align-items:flex-start}
.masq{margin-top:8px;font-size:13px;color:var(--muted)}
.aide{color:var(--muted);font-size:13px;margin-top:8px}
</style>
</head>
<body>
<header>
  <div class="logo"><b>CNX</b><span>Dépose tes plans clients, Claude fait le reste</span></div>
  <div class="chips"><span id="c-masq" class="chip">Masquage…</span><span id="c-claude" class="chip">Claude…</span><span id="c-fc" class="chip">FreeCAD…</span></div>
</header>
<main>
  <div id="drop" class="drop" tabindex="0" role="button" aria-label="Déposer des plans PDF">
    <div>
      <div class="fleche">&#8595;</div>
      <div class="gros">Glisse ici les plans clients (PDF)</div>
      <div class="petit">ou clique pour les choisir - plusieurs fichiers possibles</div>
    </div>
    <input id="fichiers" type="file" accept="application/pdf,.pdf" multiple hidden>
  </div>
  <div class="confid">
    <label for="nom-client"><b>Nom du client de ces plans</b> - masqué avant l'envoi à Claude, remis dans les fichiers sur ton PC</label>
    <input id="nom-client" type="text" placeholder="Ex. : ACME Robotics   (plusieurs noms : séparer par ;)" autocomplete="off">
    <label class="case"><input id="scan" type="checkbox"> Autoriser les PDF scannés (le nom du client ne peut pas y être masqué automatiquement)</label>
  </div>
  <details class="consignes"><summary>Noms toujours masqués (tous tes clients, fournisseurs, contacts…)</summary>
    <textarea id="noms" rows="4" placeholder="Un nom par ligne"></textarea>
    <div class="actions"><button id="b-noms">Enregistrer la liste</button><span id="noms-etat" class="sous"></span></div>
  </details>
  <details class="consignes"><summary>Consignes pour Claude (facultatif, s'appliquent aux prochains dépôts)</summary>
    <textarea id="consignes" rows="2" placeholder="Ex. : origine des cotes au centre de l'alésage ; garder l'orientation du client ; matière toujours en 7075 si non précisée…"></textarea>
  </details>
  <div id="msg"></div>
  <div class="aide">Avant l'envoi, CNX remplace sur ton PC le nom du client, les raisons sociales, e-mails, téléphones,
    sites web, logos et métadonnées par des codes : Claude ne lit que cette copie masquée (bouton « Voir ce que Claude a
    reçu »). Les vrais noms sont remis dans les fichiers à la fin, sur ton PC. Compter 1 à 3 minutes par plan.</div>

  <h2>En cours</h2>
  <div id="travaux"><div class="vide">Aucun plan en cours.</div></div>

  <h2>Dossiers de fabrication</h2>
  <div id="historique"><div class="vide">Aucun dossier pour l'instant.</div></div>
</main>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const LIB = {attente:"En attente", en_cours:"En cours", termine:"Terminé", erreur:"Erreur"};
let derniersEtats = {};

async function api(url, opt) {
  const r = await fetch(url, opt);
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error((d && d.detail) || ("Erreur " + r.status));
  return d;
}
function msg(type, html) { $("msg").innerHTML = html ? `<div class="boite ${type}">${html}</div>` : ""; }
function duree(s) { s = Math.max(0, Math.round(s)); return s < 60 ? s + " s" : Math.floor(s / 60) + " min " + String(s % 60).padStart(2, "0"); }
function trouve(fichiers, suffixe) { return (fichiers || []).find(f => f.toLowerCase().endsWith(suffixe)); }

function boutons(dossier, fichiers) {
  const pdf = trouve(fichiers, "_plan.pdf"), fc = trouve(fichiers, ".fcstd");
  let h = "";
  if (pdf) h += `<button class="prim" data-voir="${esc(pdf)}" data-d="${esc(dossier)}">Voir le plan PDF</button>`;
  if (fc) h += `<button data-ouvrir="${esc(fc)}" data-d="${esc(dossier)}">Ouvrir dans FreeCAD</button>`;
  h += `<button data-ouvrir="" data-d="${esc(dossier)}">Ouvrir le dossier</button>`;
  if (trouve(fichiers, "compte_rendu_claude.md")) h += `<button data-voir="compte_rendu_claude.md" data-d="${esc(dossier)}">Compte rendu de Claude</button>`;
  if (trouve(fichiers, "plan_envoye_a_claude.pdf")) h += `<button data-voir="plan_envoye_a_claude.pdf" data-d="${esc(dossier)}">Voir ce que Claude a reçu</button>`;
  return `<div class="actions">${h}</div>`;
}
function points(liste) {
  if (!liste || !liste.length) return `<div class="boite okb">Aucun doute signalé par Claude. Contrôler quand même les cotes importantes.</div>`;
  return `<div class="boite warn"><b>À vérifier avant de lancer la pièce (${liste.length})</b><ul>${liste.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`;
}

function carteTravail(t) {
  const maintenant = Date.now() / 1000;
  let corps = "";
  if (t.etat === "en_cours") {
    corps += `<div class="etape"><div class="spin"></div><span><b>${esc(t.etape)}</b> - ${duree(maintenant - t.debut)}</span></div>`;
  } else if (t.etat === "attente") {
    corps += `<div class="etape sous">En attente de son tour…</div>`;
  }
  if (t.journal && t.journal.length && t.etat !== "attente")
    corps += `<div class="trace">${t.journal.map(e => `<span>${esc(e)}</span>`).join("")}</div>`;
  if (t.etat === "termine") {
    if (t.fuite && t.fuite.length) corps += `<div class="boite err"><b>Attention : Claude a vu ces textes malgré le masquage :</b> ${t.fuite.map(esc).join(", ")}</div>`;
    if (t.masques && t.masques.length || t.logos_retires)
      corps += `<div class="masq">Masqué avant envoi à Claude : ${t.masques.map(esc).join(", ") || "-"}${t.logos_retires ? ` ; ${t.logos_retires} logo(s) retiré(s)` : ""}</div>`;
    else corps += `<div class="masq">Aucun nom de client trouvé à masquer dans ce plan : indique-le dans « Nom du client » si besoin.</div>`;
    if (t.couverture) corps += `<div class="boite warn"><b>Contrôle automatique : éléments du plan client pas repris dans le résultat</b><pre class="cr">${esc(t.couverture)}</pre></div>`;
    corps += points(t.points) + boutons(t.dossier, t.fichiers);
  }
  if (t.etat === "erreur") {
    corps += `<div class="boite err">${esc(t.erreur)}</div><div class="actions"><button data-relancer="${esc(t.id)}">Relancer</button></div>`;
  }
  const sous = t.etat === "termine" ? `Terminé en ${duree(t.fin - t.debut)} - dossier ${esc(t.dossier)}` : (t.consignes ? "Consignes : " + esc(t.consignes) : "");
  return `<div class="carte"><div class="ligne1"><div><div class="nom">${esc(t.fichier)}</div><div class="sous">${sous}</div></div>
    <span class="badge b-${t.etat}">${LIB[t.etat] || t.etat}</span></div>${corps}</div>`;
}

function carteHistorique(h) {
  const titre = h.designation || h.nom;
  const sous = [h.client, h.reference ? "plan " + h.reference : "", new Date(h.date * 1000).toLocaleString("fr-FR")].filter(Boolean).join(" - ");
  const badge = h.points && h.points.length ? `<span class="badge b-attente">${h.points.length} point(s) à vérifier</span>` : "";
  return `<div class="carte"><div class="ligne1"><div><div class="nom">${esc(titre)}</div><div class="sous">${esc(sous)} - ${esc(h.nom)}</div></div>${badge}</div>
    ${boutons(h.nom, h.fichiers)}</div>`;
}

async function rafraichir() {
  try {
    const tr = await api("/api/travaux");
    $("travaux").innerHTML = tr.length ? tr.map(carteTravail).join("") : `<div class="vide">Aucun plan en cours.</div>`;
    let fini = false;
    for (const t of tr) { if (derniersEtats[t.id] && derniersEtats[t.id] !== t.etat && t.etat === "termine") fini = true; derniersEtats[t.id] = t.etat; }
    if (fini) chargerHistorique();
    setTimeout(rafraichir, tr.some(t => t.etat === "en_cours" || t.etat === "attente") ? 1500 : 5000);
  } catch (e) { setTimeout(rafraichir, 5000); }
}
async function chargerHistorique() {
  try {
    const h = await api("/api/historique");
    $("historique").innerHTML = h.length ? h.map(carteHistorique).join("") : `<div class="vide">Aucun dossier pour l'instant.</div>`;
  } catch (e) {}
}

async function envoyer(liste) {
  const pdfs = [...liste].filter(f => f.name.toLowerCase().endsWith(".pdf") || f.type === "application/pdf");
  if (!pdfs.length) { msg("err", "Dépose des fichiers PDF."); return; }
  const fd = new FormData();
  pdfs.forEach(f => fd.append("fichiers", f));
  fd.append("consignes", $("consignes").value.trim());
  fd.append("nom_client", $("nom-client").value.trim());
  fd.append("autoriser_scan", $("scan").checked ? "1" : "");
  try {
    const r = await api("/api/deposer", { method: "POST", body: fd });
    msg("okb", `${r.length} plan(s) ajouté(s) : Claude s'en occupe.`);
    rafraichir();
  } catch (e) { msg("err", esc(e.message)); }
}

const drop = $("drop");
drop.addEventListener("click", () => $("fichiers").click());
drop.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("fichiers").click(); } });
drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", e => { e.preventDefault(); drop.classList.remove("over"); envoyer(e.dataTransfer.files); });
document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => { if (!drop.contains(e.target)) { e.preventDefault(); envoyer(e.dataTransfer.files); } });
$("fichiers").addEventListener("change", e => { envoyer(e.target.files); e.target.value = ""; });

document.addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.voir !== undefined) {
    window.open(`/api/fichier?dossier=${encodeURIComponent(b.dataset.d)}&nom=${encodeURIComponent(b.dataset.voir)}`, "_blank");
  } else if (b.dataset.ouvrir !== undefined) {
    try { await api("/api/ouvrir", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ dossier: b.dataset.d, nom: b.dataset.ouvrir || null }) }); }
    catch (err) { msg("err", esc(err.message)); }
  } else if (b.dataset.relancer) {
    try { await api(`/api/travaux/${b.dataset.relancer}/relancer`, { method: "POST" }); rafraichir(); } catch (err) { msg("err", esc(err.message)); }
  }
});

api("/api/noms").then(d => {
  $("noms").value = (d.noms || []).join("\n");
  $("c-masq").textContent = d.actif ? "Masquage du client actif" : "Masquage désactivé";
  $("c-masq").className = "chip " + (d.actif ? "ok" : "ko");
}).catch(() => {});
$("b-noms").addEventListener("click", async () => {
  try {
    const d = await api("/api/noms", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ noms: $("noms").value.split("\n") }) });
    $("noms").value = d.noms.join("\n"); $("noms-etat").textContent = `${d.noms.length} nom(s) enregistré(s)`;
  } catch (e) { $("noms-etat").textContent = e.message; }
});
api("/api/etat").then(s => {
  $("c-claude").textContent = s.claude ? "Claude Code prêt" : "Claude Code introuvable";
  $("c-claude").className = "chip " + (s.claude ? "ok" : "ko");
  $("c-fc").textContent = s.freecad ? "FreeCAD prêt" : "FreeCAD absent";
  $("c-fc").className = "chip " + (s.freecad ? "ok" : "");
  if (!s.claude) msg("err", "Claude Code n'est pas installé ou introuvable : lancer l'installateur CNX, puis se connecter avec la commande « claude ».");
}).catch(() => {});
rafraichir();
chargerHistorique();
setInterval(chargerHistorique, 15000);
</script>
</body>
</html>
"""
