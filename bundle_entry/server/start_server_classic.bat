@echo off
title WoR SERVER
cd /d "%~dp0"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
%PY% start_server.py %*
if errorlevel 1 pause
