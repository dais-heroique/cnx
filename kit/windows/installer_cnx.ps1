#Requires -Version 5.1
<#
  CNX - installation (un seul PC : celui avec Claude ; SolidWorks n'est pas nécessaire)
  Installe et configure :
    - Python 3.12, Claude Code (terminal), Claude Desktop (facultatif), FreeCAD (CAO gratuite) via winget
    - CNX (moteur de plans + serveur MCP) dans C:\CNX\programme
    - les dossiers de travail, la déclaration du serveur MCP dans Claude Code / Claude Desktop,
      la commande /reprendre-plan, les raccourcis du Bureau, une pièce d'essai.
  Aucune clé API : tout passe par ton compte Claude. Relançable sans risque (mise à jour).
#>
param(
    [string]$Dossier = "C:\CNX",
    [string]$Societe = "",
    [string]$Sorties = "",
    [switch]$SansClaudeDesktop,
    [switch]$SansFreeCAD,
    [switch]$Silencieux
)

# "Continue" : sous Windows PowerShell 5.1, "Stop" interromprait le script dès qu'un programme
# (pip, winget) écrit un simple avertissement sur la sortie d'erreur.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

function Titre([string]$t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }
function Ok([string]$t) { Write-Host "    [OK] $t" -ForegroundColor Green }
function Info([string]$t) { Write-Host "    $t" }
function Alerte([string]$t) { Write-Host "    [!] $t" -ForegroundColor Yellow }
function Question([string]$texte, [string]$defaut) {
    if ($Silencieux) { return $defaut }
    $r = Read-Host "    $texte [$defaut]"
    if ([string]::IsNullOrWhiteSpace($r)) { return $defaut }
    return $r.Trim()
}

function Actualiser-Path {
    $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$m;$u;$env:LOCALAPPDATA\Microsoft\WinGet\Links;$env:USERPROFILE\.local\bin"
}

function Installer-Winget([string]$id, [string]$nom, [string]$portee) {
    $liste = & winget list --exact --id $id --accept-source-agreements 2>$null | Out-String
    if ($LASTEXITCODE -eq 0 -and $liste -match [regex]::Escape($id)) { Ok "$nom déjà installé"; return $true }
    Info "Installation de $nom (cela peut prendre quelques minutes)..."
    $arguments = @("install", "--exact", "--id", $id, "--silent", "--accept-package-agreements", "--accept-source-agreements")
    if ($portee) { $arguments += @("--scope", $portee) }
    & winget @arguments
    if ($LASTEXITCODE -eq 0) { Ok "$nom installé"; return $true }
    Alerte "$nom : winget a renvoyé le code $LASTEXITCODE"
    return $false
}

function Trouver-Python {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            $p = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { return ($p | Select-Object -First 1).Trim() }
        } catch {}
    }
    foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")) {
        if (Test-Path $c) { return $c }
    }
    $pp = Get-Command python -ErrorAction SilentlyContinue
    if ($pp -and $pp.Source -notlike "*WindowsApps*") { return $pp.Source }
    return $null
}

function Trouver-Claude {
    $c = Get-Command claude -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($p in @("$env:USERPROFILE\.local\bin\claude.exe", "$env:LOCALAPPDATA\Microsoft\WinGet\Links\claude.exe")) {
        if (Test-Path $p) { return $p }
    }
    return $null
}

function Trouver-FreeCADCmd {
    $racines = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs") | Where-Object { $_ }
    $trouves = @()
    foreach ($r in $racines) {
        $trouves += Get-ChildItem -Path (Join-Path $r "FreeCAD*\bin\FreeCADCmd.exe") -ErrorAction SilentlyContinue
    }
    if ($trouves.Count -gt 0) { return ($trouves | Sort-Object FullName | Select-Object -Last 1).FullName }
    return $null
}

function Dossier-Bureau {
    $b = [Environment]::GetFolderPath("Desktop")
    if (-not $b) { $b = Join-Path $env:USERPROFILE "Desktop" }
    New-Item -ItemType Directory -Force -Path $b | Out-Null
    return $b
}

function Creer-Raccourci([string]$nom, [string]$cible, [string]$arguments, [string]$dossierTravail, [string]$icone) {
    try {
        $sh = New-Object -ComObject WScript.Shell
        $lnk = $sh.CreateShortcut((Join-Path (Dossier-Bureau) "$nom.lnk"))
        $lnk.TargetPath = $cible
        if ($arguments) { $lnk.Arguments = $arguments }
        if ($dossierTravail) { $lnk.WorkingDirectory = $dossierTravail }
        if ($icone) { $lnk.IconLocation = $icone }
        $lnk.Save()
        Ok "Raccourci « $nom »"
    } catch { Alerte "Raccourci « $nom » non créé : $($_.Exception.Message)" }
}

# ---------------------------------------------------------------------------------------------
$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Test-Path (Join-Path $Kit "cnx-source\pyproject.toml")) { $Source = Join-Path $Kit "cnx-source" }
elseif (Test-Path (Join-Path $Kit "..\..\pyproject.toml")) { $Source = (Resolve-Path (Join-Path $Kit "..\..")).Path }
else { Write-Host "Code CNX introuvable à côté de ce script (dossier cnx-source)." -ForegroundColor Red; exit 1 }

New-Item -ItemType Directory -Force -Path $Dossier | Out-Null
try { Start-Transcript -Path (Join-Path $Dossier "installation_cnx.log") -Append | Out-Null } catch {}

Write-Host ""
Write-Host "  ============================================================" -ForegroundColor White
Write-Host "   CNX - installation (Claude + FreeCAD, SolidWorks inutile)" -ForegroundColor White
Write-Host "   Aucune clé API, aucun abonnement en plus." -ForegroundColor White
Write-Host "  ============================================================" -ForegroundColor White

# 1 -------------------------------------------------------------------------------------------
Titre "1/7 Réglages"
if (-not $Societe) { $Societe = Question "Nom de ton atelier (affiché dans le cartouche des plans)" "" }
$Entrees = Join-Path $Dossier "entrees"
if (-not $Sorties) { $Sorties = Join-Path $Dossier "sorties" }
Ok "Plans clients à déposer dans : $Entrees"
Ok "Dossiers générés dans      : $Sorties"

# 2 -------------------------------------------------------------------------------------------
Titre "2/7 Logiciels gratuits (via winget)"
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Alerte "winget est absent. Installer « Programme d'installation d'application » (App Installer) depuis le Microsoft Store, puis relancer."
    Start-Process "ms-windows-store://pdp/?productid=9NBLGGH4NNS1"
    exit 1
}
Installer-Winget "Python.Python.3.12" "Python 3.12" "user" | Out-Null
Installer-Winget "Anthropic.ClaudeCode" "Claude Code (version terminal)" "" | Out-Null
if (-not $SansFreeCAD) { Installer-Winget "FreeCAD.FreeCAD" "FreeCAD (CAO gratuite, remplace SolidWorks)" "" | Out-Null }
if (-not $SansClaudeDesktop) {
    $rep = Question "Installer aussi Claude Desktop (application de bureau, facultatif) ? o/n" "o"
    if ($rep -match "^[oOyY]") { Installer-Winget "Anthropic.Claude" "Claude Desktop" "" | Out-Null }
}
Actualiser-Path

$Python = Trouver-Python
if (-not $Python) { Alerte "Python 3.12 introuvable après installation : fermer cette fenêtre et relancer l'installateur."; exit 1 }
Ok "Python : $Python"
$FreeCADCmd = Trouver-FreeCADCmd
if ($FreeCADCmd) { Ok "FreeCAD : $FreeCADCmd" } else { Alerte "FreeCAD non trouvé : les fichiers FreeCAD ne seront pas créés automatiquement." }
$Claude = Trouver-Claude
if ($Claude) { Ok "Claude Code : $Claude" } else { Alerte "Claude Code non trouvé : relancer l'installateur après l'avoir installé." }

# 3 -------------------------------------------------------------------------------------------
Titre "3/7 Copie de CNX dans $Dossier\programme"
$Programme = Join-Path $Dossier "programme"
New-Item -ItemType Directory -Force -Path $Programme | Out-Null
if ((Resolve-Path $Source).Path.TrimEnd('\') -ne (Resolve-Path $Programme).Path.TrimEnd('\')) {
    Get-ChildItem -Path $Source -Force | Where-Object { $_.Name -ne ".venv" -and $_.Name -ne ".git" } |
        ForEach-Object { Copy-Item -Path $_.FullName -Destination $Programme -Recurse -Force }
}
Ok "CNX copié"

# 4 -------------------------------------------------------------------------------------------
Titre "4/7 Installation de CNX et déclaration dans Claude (serveur MCP)"
$argsInst = @((Join-Path $Programme "scripts\installer.py"), "--dossier", $Dossier, "--entrees", $Entrees, "--sorties", $Sorties)
if ($Societe) { $argsInst += @("--societe", $Societe) }
if ($FreeCADCmd) { $argsInst += @("--freecad", $FreeCADCmd) }
& $Python @argsInst
if ($LASTEXITCODE -ne 0) { Alerte "L'installation de CNX a signalé une erreur (code $LASTEXITCODE) : voir le journal $Dossier\installation_cnx.log" }
$VenvPython = Join-Path $Programme ".venv\Scripts\python.exe"

# 5 -------------------------------------------------------------------------------------------
Titre "5/7 Raccourcis sur le Bureau"
$interface = Join-Path $Programme "cnx_interface.bat"
if (Test-Path $interface) { Creer-Raccourci "CNX - Interface (déposer les plans)" $interface "" $Programme "" }
Creer-Raccourci "CNX - Dossiers de fabrication" $Sorties "" "" ""
if ($Claude) {
    Creer-Raccourci "CNX - Claude Code" "powershell.exe" "-NoExit -Command `"Write-Host 'Taper : /reprendre-plan entrees\nom_du_plan.pdf' -ForegroundColor Cyan; & '$Claude'`"" $Dossier ""
}
Creer-Raccourci "CNX - Mettre à jour" "powershell.exe" "-NoProfile -ExecutionPolicy Bypass -File `\"$Programme\scripts\mettre_a_jour.ps1`\" -Dossier `\"$Dossier`\"" $Programme ""
Creer-Raccourci "CNX - Diagnostic" "powershell.exe" "-NoExit -Command `"& '$VenvPython' -m cnx.cli diagnostic`"" $Programme ""
# anciens raccourcis des versions précédentes
$bureauAncien = [Environment]::GetFolderPath("Desktop")
if ($bureauAncien) {
    foreach ($ancien in @("CNX - 1 Déposer les plans clients.lnk", "CNX - 2 Dossiers de fabrication.lnk", "CNX - Mode automatique.lnk")) {
        $f = Join-Path $bureauAncien $ancien
        if (Test-Path $f) { Remove-Item $f -Force -ErrorAction SilentlyContinue }
    }
}
if (Test-Path $interface) {
    $rep = Question "Lancer l'interface CNX automatiquement au démarrage de Windows (fenêtre réduite) ? o/n" "o"
    if ($rep -match "^[oOyY]") {
        try {
            $demarrage = [Environment]::GetFolderPath("Startup")
            if (-not $demarrage) { $demarrage = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup" }
            New-Item -ItemType Directory -Force -Path $demarrage | Out-Null
            $sh = New-Object -ComObject WScript.Shell
            $lnk = $sh.CreateShortcut((Join-Path $demarrage "CNX - Interface.lnk"))
            $lnk.TargetPath = $interface
            $lnk.Arguments = "--sans-navigateur"
            $lnk.WorkingDirectory = $Programme
            $lnk.WindowStyle = 7
            $lnk.Save()
            Ok "Démarrage automatique activé (l'interface tourne en fond, fenêtre réduite)"
        } catch { Alerte "Démarrage automatique non configuré : $($_.Exception.Message)" }
    }
}

# 6 -------------------------------------------------------------------------------------------
Titre "6/7 Connexion à ton compte Claude"
if ($Claude) {
    Info "Une fenêtre Claude Code va s'ouvrir : choisis la connexion avec ton compte Claude (abonnement),"
    Info "valide dans le navigateur, puis ferme la fenêtre (ou tape /exit). À faire une seule fois."
    $rep = Question "Ouvrir Claude Code maintenant pour te connecter ? o/n" "o"
    if ($rep -match "^[oOyY]") {
        Start-Process -FilePath "powershell.exe" -WorkingDirectory $Dossier -ArgumentList @("-NoExit", "-Command", "& '$Claude'")
    }
} else { Alerte "Claude Code absent : connexion à faire plus tard (commande « claude »)." }

# 7 -------------------------------------------------------------------------------------------
Titre "7/7 Terminé"
$essai = Join-Path $Sorties "_ESSAI_CNX"
if (Test-Path $essai) { Ok "Pièce d'essai générée : $essai" }
Write-Host ""
Write-Host "  Utilisation :" -ForegroundColor White
Write-Host "   1. Ouvrir « CNX - Interface (déposer les plans) » sur le Bureau (page dans ton navigateur)."
Write-Host "   2. Glisser les PDF des plans clients dans la page : Claude fait tout (1 à 3 min par plan)."
Write-Host "   3. Cliquer sur « Voir le plan PDF », « Ouvrir dans FreeCAD » ou « Ouvrir le dossier »."
Write-Host "   Autres possibilités : « CNX - Claude Code » puis /reprendre-plan entrees\nom_du_plan.pdf,"
Write-Host "   ou Claude Desktop : « Reprends le plan $Entrees\nom_du_plan.pdf »."
Write-Host ""
if (Test-Path $interface) {
    $rep = Question "Ouvrir l'interface maintenant ? o/n" "o"
    if ($rep -match "^[oOyY]") { Start-Process -FilePath $interface -WorkingDirectory $Programme -WindowStyle Minimized }
}
try { Stop-Transcript | Out-Null } catch {}
