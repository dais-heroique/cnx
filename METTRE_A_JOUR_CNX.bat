@echo off
rem Mise a jour de CNX depuis GitHub (double-clic)
title Mise a jour CNX
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\mettre_a_jour.ps1" -Dossier "%~dp0.." %*
echo.
pause
