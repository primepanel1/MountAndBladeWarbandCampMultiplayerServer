@echo off
title WoR dock LEFT
cd /d "%~dp0CampaignMP_Phase_Lityum"
py -3 console_tile.py monitors
echo.
echo Docking ALL consoles to LEFT monitor...
py -3 console_tile.py dock all left
pause
