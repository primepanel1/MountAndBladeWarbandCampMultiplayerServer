@echo off
title WoR Console Hub
cd /d "%~dp0"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
%PY% game\wor_console_hub.py --role server --bundle "%~dp0."
if errorlevel 1 pause
