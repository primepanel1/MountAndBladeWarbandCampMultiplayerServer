@echo off
title WoR dock RIGHT
cd /d "%~dp0CampaignMP_Phase_Lityum"
py -3 console_tile.py monitors
echo.
echo Docking ALL consoles to RIGHT monitor...
py -3 console_tile.py dock all right
pause
