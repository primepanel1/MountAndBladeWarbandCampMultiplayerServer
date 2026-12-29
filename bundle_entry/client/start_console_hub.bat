@echo off
title WoR CLIENT
cd /d "%~dp0"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
REM Console Hub: sidecars in tabs + campaign game (no extra CMD windows).
%PY% CampaignMP_Phase_Lityum\wor_console_hub.py --role client --bundle "%~dp0."
if errorlevel 1 pause
