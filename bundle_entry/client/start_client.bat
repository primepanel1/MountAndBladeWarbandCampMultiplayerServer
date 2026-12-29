@echo off
title WoR CLIENT
cd /d "%~dp0"
REM Console Hub: sidecars in tabs + campaign game (no extra CMD windows).
py -3 CampaignMP_Phase_Lityum\wor_console_hub.py --role client --bundle "%~dp0."
if errorlevel 1 pause
