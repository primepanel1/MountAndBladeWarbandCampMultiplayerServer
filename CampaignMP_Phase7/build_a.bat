@echo off
cd /d "%~dp0"
py -3 build_phase7.py a
exit /b %ERRORLEVEL%
