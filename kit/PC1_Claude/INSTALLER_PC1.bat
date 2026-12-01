@echo off
rem Installation CNX - PC 1 (Claude + FreeCAD)
title Installation CNX - PC 1 (Claude + FreeCAD)
cd /d "%~dp0"
rem Debloque les fichiers telecharges (sinon Windows peut refuser de lancer le script)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -File | Unblock-File" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer_pc1.ps1" %*
echo.
pause
