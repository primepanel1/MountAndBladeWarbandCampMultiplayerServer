@echo off
title WoR dock RIGHT
cd /d "%~dp0CampaignMP_Phase_Lityum"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
%PY% console_tile.py monitors
echo.
echo Docking ALL consoles to RIGHT monitor...
%PY% console_tile.py dock all right
pause
