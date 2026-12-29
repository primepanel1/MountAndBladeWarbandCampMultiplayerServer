@echo off
title WoR dock LEFT
cd /d "%~dp0CampaignMP_Phase_Lityum"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
%PY% console_tile.py monitors
echo.
echo Docking ALL consoles to LEFT monitor...
%PY% console_tile.py dock all left
pause
