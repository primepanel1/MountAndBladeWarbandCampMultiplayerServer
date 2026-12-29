@echo off
REM Players and accounts: accounts.bat without anything shows what it can do.
cd /d "%~dp0"
if "%~1"=="" (
  py -3 CampaignMP_Phase7\external_controller\accounts.py --help
  pause
) else (
  py -3 CampaignMP_Phase7\external_controller\accounts.py %*
)
