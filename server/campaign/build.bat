@echo off
setlocal
REM Compile the Remote Player prototype with Python 2.7 (official Module System).
REM Output: Modules\RemotePlayerPrototype\

set "ROOT=%~dp0"
set "MS=%ROOT%Module_system 1.171"
set "NATIVE=%ROOT%..\Modules\Native"
set "OUT=%ROOT%..\Modules\RemotePlayerPrototype"

if not exist "%OUT%\module.ini" (
  echo Copying Native module assets to RemotePlayerPrototype...
  mkdir "%OUT%" >nul 2>&1
  robocopy "%NATIVE%" "%OUT%" /E /NFL /NDL /NJH /NJS /nc /ns /np
  if errorlevel 8 (
    echo robocopy failed
    exit /b 1
  )
)

powershell -NoProfile -Command ^
  "(Get-Content -LiteralPath '%OUT%\module.ini') -replace '^module_name = .*','module_name = Remote Player Prototype' | Set-Content -LiteralPath '%OUT%\module.ini' -Encoding ASCII"

cd /d "%MS%"
echo Compiling Module System with Python 2.7...
py -2 process_init.py
if errorlevel 1 exit /b 1
py -2 process_global_variables.py
if errorlevel 1 exit /b 1
py -2 process_strings.py
py -2 process_skills.py
py -2 process_music.py
py -2 process_animations.py
py -2 process_meshes.py
py -2 process_sounds.py
py -2 process_skins.py
py -2 process_map_icons.py
py -2 process_factions.py
py -2 process_items.py
py -2 process_scenes.py
py -2 process_troops.py
py -2 process_particle_sys.py
py -2 process_scene_props.py
py -2 process_tableau_materials.py
py -2 process_presentations.py
py -2 process_party_tmps.py
py -2 process_parties.py
py -2 process_quests.py
py -2 process_info_pages.py
py -2 process_scripts.py
if errorlevel 1 exit /b 1
py -2 process_mission_tmps.py
py -2 process_game_menus.py
if errorlevel 1 exit /b 1
py -2 process_simple_triggers.py
py -2 process_dialogs.py
py -2 process_global_variables_unused.py
py -2 process_postfx.py
del /q *.pyc >nul 2>&1
echo.
echo Compile finished. Enable the "Remote Player Prototype" module in the Warband launcher.
exit /b 0
