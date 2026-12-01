#Requires -Version 5.1
<#
  CNX - désinstallation. Retire CNX de Claude Code / Claude Desktop, les raccourcis et le programme.
  Les dossiers entrees / sorties (tes plans et dossiers générés) sont CONSERVÉS.
  Les logiciels (Python, Claude, FreeCAD) ne sont pas désinstallés.
#>
param([string]$Dossier = "C:\CNX")
$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($claude) { & $claude.Source mcp remove --scope user cnx; Write-Host "Serveur cnx retiré de Claude Code" }

$cfg = Join-Path $env:APPDATA "Claude\claude_desktop_config.json"
if (Test-Path $cfg) {
    Copy-Item $cfg "$cfg.avant-desinstallation-cnx" -Force
    $json = Get-Content $cfg -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($json.mcpServers -and $json.mcpServers.PSObject.Properties["cnx"]) {
        $json.mcpServers.PSObject.Properties.Remove("cnx")
        $json | ConvertTo-Json -Depth 20 | Set-Content $cfg -Encoding UTF8
        Write-Host "Serveur cnx retiré de Claude Desktop"
    }
}

$cmd = Join-Path $env:USERPROFILE ".claude\commands\reprendre-plan.md"
if (Test-Path $cmd) { Remove-Item $cmd -Force }

$bureau = [Environment]::GetFolderPath("Desktop")
Get-ChildItem -Path $bureau -Filter "CNX - *.lnk" -ErrorAction SilentlyContinue | Remove-Item -Force
$demarrage = [Environment]::GetFolderPath("Startup")
if ($demarrage) { Remove-Item (Join-Path $demarrage "CNX - Interface.lnk") -Force -ErrorAction SilentlyContinue }
$prog = Join-Path $Dossier "programme"
if (Test-Path $prog) { Remove-Item $prog -Recurse -Force; Write-Host "Programme supprimé : $prog" }
Write-Host "Désinstallation terminée (dossiers de travail conservés dans $Dossier)."
Write-Host "Pour retirer aussi les logiciels : winget uninstall FreeCAD.FreeCAD / Anthropic.ClaudeCode / Python.Python.3.12"
