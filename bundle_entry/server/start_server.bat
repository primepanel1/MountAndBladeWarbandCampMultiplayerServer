@echo off
title WoR SERVER
cd /d "%~dp0"
REM Console Hub auto-starts HTTP / Location / Battle (WOR_EMBEDDED = no extra Python windows).
py -3 CampaignMP_Phase_Lityum\wor_console_hub.py --role server --bundle "%~dp0."
if errorlevel 1 pause
