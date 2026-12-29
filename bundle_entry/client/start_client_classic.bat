@echo off
title WoR CLIENT
cd /d "%~dp0"
py -3 start_client.py %*
if errorlevel 1 pause
