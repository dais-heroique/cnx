#Requires -Version 5.1
<#
  CNX - installation du PC 2 (le PC avec la licence SolidWorks, SANS Claude)
  Ce PC ne fait que RECEVOIR les dossiers de fabrication générés sur le PC 1.
  Rien n'est connecté à Claude ici. Installe (facultatif) FreeCAD pour ouvrir les fichiers .FCStd,
  prépare le dossier de réception, le mode d'emploi SolidWorks et un raccourci sur le Bureau.
#>
param([string]$Dossier = "C:\CNX", [switch]$Silencieux)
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

$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path $Dossier | Out-Null

Write-Host ""
Write-Host "  ============================================================" -ForegroundColor White
Write-Host "   CNX - installation du PC 2 (SolidWorks, sans Claude)" -ForegroundColor White
Write-Host "  ============================================================" -ForegroundColor White

Titre "1/3 Où arrivent les dossiers de fabrication ?"
$od = $env:OneDrive
$Recus = Join-Path $Dossier "recus"
Info "  1 = $Recus (tu y copies les dossiers : clé USB, transfert de fichiers de l'accès à distance...)"
if ($od) { Info "  2 = OneDrive : $od\CNX\sorties (si le PC 1 envoie dans OneDrive avec le même compte Microsoft)" }
Info "  3 = autre dossier (Google Drive, Dropbox, dossier réseau...) - le même que celui choisi sur le PC 1"
$choix = Question "Ton choix (le même mode que sur le PC 1)" "1"
if ($choix -eq "2" -and $od) { $Recus = Join-Path $od "CNX\sorties" }
elseif ($choix -eq "3") { $Recus = Question "Chemin complet du dossier" $Recus }
New-Item -ItemType Directory -Force -Path $Recus | Out-Null
Ok "Dossier de réception : $Recus"

Titre "2/3 FreeCAD (facultatif, gratuit) pour ouvrir les fichiers .FCStd sur ce PC aussi"
$rep = Question "Installer FreeCAD ? o/n" "n"
if ($rep -match "^[oOyY]") {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install --exact --id FreeCAD.FreeCAD --silent --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -eq 0) { Ok "FreeCAD installé" } else { Alerte "winget a renvoyé le code $LASTEXITCODE" }
    } else { Alerte "winget absent : télécharger FreeCAD sur https://www.freecad.org/downloads.php" }
} else { Info "FreeCAD non installé (SolidWorks ouvre directement les fichiers .step)." }

Titre "3/3 Mode d'emploi et raccourcis"
$mode = Join-Path $Kit "Mode_emploi_SolidWorks.txt"
if (Test-Path $mode) { Copy-Item $mode (Join-Path $Dossier "Mode_emploi_SolidWorks.txt") -Force; Ok "Mode d'emploi copié dans $Dossier" }
$bureau = [Environment]::GetFolderPath("Desktop")
if (-not $bureau) { $bureau = Join-Path $env:USERPROFILE "Desktop" }
New-Item -ItemType Directory -Force -Path $bureau | Out-Null
try {
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut((Join-Path $bureau "CNX - Pièces reçues.lnk"))
    $lnk.TargetPath = $Recus
    $lnk.Save()
    Ok "Raccourci « CNX - Pièces reçues »"
    $lnk = $sh.CreateShortcut((Join-Path $bureau "CNX - Mode d'emploi SolidWorks.lnk"))
    $lnk.TargetPath = (Join-Path $Dossier "Mode_emploi_SolidWorks.txt")
    $lnk.Save()
    Ok "Raccourci « CNX - Mode d'emploi SolidWorks »"
} catch { Alerte "Raccourcis non créés : $($_.Exception.Message)" }

Write-Host ""
Write-Host "  Terminé. Pour chaque pièce reçue (dossier dans « CNX - Pièces reçues ») :" -ForegroundColor White
Write-Host "   - SolidWorks : Outils > Macro > Exécuter... > fichier ..._import_solidworks.swb du dossier"
Write-Host "     (ou Fichier > Ouvrir > le fichier .step)."
Write-Host "   - Le plan PDF du dossier est directement imprimable pour l'atelier."
Write-Host ""
