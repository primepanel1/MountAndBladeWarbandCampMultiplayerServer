@echo off
title WoR SERVER
cd /d "%~dp0"
py -3 start_server.py %*
if errorlevel 1 pause
