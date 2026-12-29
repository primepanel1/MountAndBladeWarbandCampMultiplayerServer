@echo off
REM Players and accounts: accounts.bat without anything shows what it can do.
cd /d "%~dp0"
set "PY=py -3"
if exist "%~dp0python\python.exe" set PY="%~dp0python\python.exe"
if "%~1"=="" (
  %PY% CampaignMP_Phase7\external_controller\accounts.py --help
  pause
) else (
  %PY% CampaignMP_Phase7\external_controller\accounts.py %*
)
