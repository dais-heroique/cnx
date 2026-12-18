#Requires -Version 5.1
<#
  CNX - mise à jour depuis GitHub (une seule commande)
  Télécharge la dernière version de CNX, remplace le programme, met à jour les composants Python et vérifie le
  tout avec une pièce d'essai. Fonctionne aussi sur une installation faite avec l'ancien kit ZIP.
  CONSERVE : dossiers entrees / sorties, noms_a_masquer.txt, réglages, raccourcis, connexion à Claude.
  N'installe pas Python, Claude Code ni FreeCAD. Installe Git (gratuit) s'il manque. Relançable sans risque.
#>
param(
    [string]$Dossier = "C:\CNX",
    [string]$Depot = "https://github.com/dais-heroique/cnx.git",
    [string]$Branche = "claude/charming-dirac-3kf7nl"
)
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { $null = $_ }

function Titre([string]$t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }
function Ok([string]$t) { Write-Host "    [OK] $t" -ForegroundColor Green }
function Alerte([string]$t) { Write-Host "    [!] $t" -ForegroundColor Yellow }
function Echec([string]$t) { Write-Host ""; Write-Host "  $t" -ForegroundColor Red; exit 1 }

$Programme = Join-Path $Dossier "programme"
$VenvPython = $null
foreach ($c in @((Join-Path $Programme ".venv\Scripts\python.exe"), (Join-Path $Programme ".venv/bin/python"))) {
    if (Test-Path $c) { $VenvPython = $c; break }
}
if (-not $VenvPython) { Echec "CNX n'est pas installé dans $Dossier : utiliser d'abord INSTALLER_CNX.bat du kit." }

Write-Host ""
Write-Host "  CNX - mise à jour depuis GitHub" -ForegroundColor White

Titre "1/5 Git (gratuit, nécessaire pour télécharger les mises à jour)"
function Trouver-Git {
    $g = Get-Command git -ErrorAction SilentlyContinue
    if ($g) { return $g.Source }
    foreach ($p in @("$env:ProgramFiles\Git\cmd\git.exe", "${env:ProgramFiles(x86)}\Git\cmd\git.exe", "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe")) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return $null
}
$Git = Trouver-Git
if (-not $Git -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host "    Installation de Git via winget…"
    & winget install -e --id Git.Git --silent --accept-package-agreements --accept-source-agreements
    $Git = Trouver-Git
}
if (-not $Git) { Echec "Git est introuvable. Installer Git : winget install -e --id Git.Git, puis relancer cette mise à jour." }
Ok "Git : $Git"

Titre "2/5 Arrêt de l'interface CNX si elle tourne"
try {
    $procs = Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $_.CommandLine -like "*cnx.cli*interface*" }
    foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    if ($procs) { Ok "Interface arrêtée (à relancer à la fin)" } else { Ok "Interface non lancée" }
} catch { Alerte "Si la fenêtre « CNX - interface » est ouverte, la fermer avant de continuer." }

Titre "3/5 Téléchargement de la dernière version"
function Lire-Version {
    $f = Join-Path $Programme "pyproject.toml"
    if (Test-Path $f) {
        $m = Select-String -Path $f -Pattern '^version\s*=\s*"([^"]+)"' | Select-Object -First 1
        if ($m) { return $m.Matches[0].Groups[1].Value }
    }
    return "?"
}
$avant = Lire-Version
$estDepot = Test-Path (Join-Path $Programme ".git")
& $Git -C $Programme init -q
$origine = (& $Git -C $Programme remote get-url origin 2>$null)
if (-not $origine) { & $Git -C $Programme remote add origin $Depot }
elseif ($origine -ne $Depot) { & $Git -C $Programme remote set-url origin $Depot }
$ancien = if ($estDepot) { (& $Git -C $Programme rev-parse --short HEAD 2>$null) } else { "" }
& $Git -C $Programme fetch --quiet --depth 1 origin $Branche
if ($LASTEXITCODE -ne 0) { Echec "Téléchargement impossible : vérifier la connexion internet (et que le dépôt GitHub est public)." }
$nouveau = (& $Git -C $Programme rev-parse --short FETCH_HEAD)
if ($ancien -and ($ancien -eq $nouveau)) {
    Ok "Déjà à jour (version $avant, $nouveau)"
} else {
    & $Git -C $Programme reset --hard -q FETCH_HEAD
    & $Git -C $Programme checkout -q -B cnx-local FETCH_HEAD
    $apres = Lire-Version
    Ok "Programme mis à jour : $avant -> $apres ($nouveau)"
    Write-Host "    Dernières nouveautés :"
    & $Git -C $Programme log -5 --format="      - %s" FETCH_HEAD
}

Titre "4/5 Composants Python"
& $VenvPython -m pip install --quiet --upgrade pip 2>&1 | Out-Null
& $VenvPython -m pip install --quiet --upgrade -e "$Programme[mcp,cad]"
if ($LASTEXITCODE -ne 0) {
    Alerte "Moteur 3D non mis à jour : on continue sans (le plan PDF fonctionne quand même)."
    & $VenvPython -m pip install --quiet --upgrade -e "$Programme[mcp]"
}
$commande = Join-Path $Programme ".claude\commands\reprendre-plan.md"
if (Test-Path $commande) {
    $cmdDest = Join-Path $env:USERPROFILE ".claude\commands"
    New-Item -ItemType Directory -Force -Path $cmdDest | Out-Null
    Copy-Item $commande $cmdDest -Force
    Ok "Commande /reprendre-plan à jour"
}
# raccourci « Mettre à jour » (absent des anciennes installations)
try {
    $bureau = [Environment]::GetFolderPath("Desktop")
    if (-not $bureau) { $bureau = Join-Path $env:USERPROFILE "Desktop" }
    New-Item -ItemType Directory -Force -Path $bureau | Out-Null
    $lien = Join-Path $bureau "CNX - Mettre à jour.lnk"
    if (-not (Test-Path $lien)) {
        $sh = New-Object -ComObject WScript.Shell
        $l = $sh.CreateShortcut($lien)
        $l.TargetPath = "powershell.exe"
        $l.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"" + (Join-Path $Programme "scripts\mettre_a_jour.ps1") + "`" -Dossier `"$Dossier`""
        $l.WorkingDirectory = $Programme
        $l.Save()
        Ok "Raccourci « CNX - Mettre à jour » créé sur le Bureau"
    }
} catch { Alerte "Raccourci non créé : $($_.Exception.Message)" }

Titre "5/5 Vérification"
& $VenvPython -m cnx.cli diagnostic
$essai = Join-Path $Dossier "sorties\_ESSAI_CNX"
& $VenvPython -m cnx.cli generer (Join-Path $Programme "exemples\plaque_support.json") -o $essai 2>&1 | Out-Null
if (Test-Path (Join-Path $essai "CNX-0001_indA_plan.pdf")) { Ok "Pièce d'essai générée avec la nouvelle version" }
else { Alerte "La pièce d'essai n'a pas pu être générée : voir le diagnostic ci-dessus." }

Write-Host ""
Write-Host "  Mise à jour terminée." -ForegroundColor White
Write-Host "  Fermer et rouvrir Claude Code / Claude Desktop s'ils étaient ouverts, puis relancer « CNX - Interface »."
Write-Host ""
