@echo off
echo WG Bypass - Windows Installer
echo.

:: Find python
for /f "tokens=*" %%i in ('where python 2^>nul') do (
    set PYTHON=%%i
    goto :found_python
)
echo ERROR: Python not found. Install from python.org then re-run.
pause
exit /b 1

:found_python
echo Found Python: %PYTHON%

:: Get paths
set SCRIPT_DIR=%~dp0
set SERVER=%SCRIPT_DIR%companion\wg_bypass_server.py

:: Delete existing task
schtasks /Delete /TN "WGBypassCompanion" /F >nul 2>&1

:: Create task to run on login with highest privileges (eliminates UAC on apply)
schtasks /Create /TN "WGBypassCompanion" /TR "\"%PYTHON%\" \"%SERVER%\"" /SC ONLOGON /F /RL HIGHEST /RU SYSTEM
if %ERRORLEVEL% neq 0 (
    echo WARNING: Could not create scheduled task. Run as Administrator for auto-start.
    echo You can still start manually with start-companion.bat
) else (
    echo Auto-start task created.
)

:: Start it now
echo Starting companion server...
start "" /b "%PYTHON%" "%SERVER%"
timeout /t 2 >nul

:: Verify
curl -s http://localhost:8765/status >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo.
    echo SUCCESS! Companion is running on localhost:8765
) else (
    echo.
    echo Companion starting... may take a few seconds.
)

echo.
echo NEXT STEPS:
echo 1. Open Firefox
echo 2. Go to about:debugging#/runtime/this-firefox
echo 3. Click "Load Temporary Add-on"
echo 4. Select: %SCRIPT_DIR%extension\manifest.json
echo.
pause
