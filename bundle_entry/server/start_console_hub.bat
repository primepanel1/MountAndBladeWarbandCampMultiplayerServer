@echo off
title WoR Console Hub
cd /d "%~dp0"
py -3 CampaignMP_Phase_Lityum\wor_console_hub.py --role server --bundle "%~dp0."
if errorlevel 1 pause
