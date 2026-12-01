@echo off
rem Installation CNX (Claude + FreeCAD)
title Installation CNX (Claude + FreeCAD)
cd /d "%~dp0"
rem Debloque les fichiers telecharges (sinon Windows peut refuser de lancer le script)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -File | Unblock-File" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer_cnx.ps1" %*
echo.
pause
