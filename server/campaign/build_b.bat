@echo off
cd /d "%~dp0"
py -3 build_phase7.py b
exit /b %ERRORLEVEL%
