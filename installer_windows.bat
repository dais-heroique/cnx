@echo off
rem Installation de CNX (serveur MCP pour Claude Desktop / Claude Code). Aucune cle API necessaire.
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul
if %errorlevel%==0 (
  py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
  if not defined PY py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python est introuvable.
  echo Installer Python 3.12 depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH", puis relancer.
  pause
  exit /b 1
)
echo Python utilise : %PY%
set "SOCIETE="
set /p SOCIETE=Nom de l'atelier pour le cartouche (Entree pour ignorer) : 
if defined SOCIETE (
  %PY% scripts\installer.py --societe "%SOCIETE%" %*
) else (
  %PY% scripts\installer.py %*
)
echo.
pause
