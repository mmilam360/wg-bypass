@echo off
REM WG Bypass - Setup and Test Script (Windows)

echo ========================================
echo WG Bypass - Setup and Test
echo ========================================
echo.

set "SCRIPT_DIR=%~dp0"
set "COMPANION_DIR=%SCRIPT_DIR%companion\"

REM Step 1: Run installer
echo Step 1: Running installer...
echo.
start "" pythonw.exe "%SCRIPT_DIR%installer-windows.py"
echo.

REM Step 2: Run companion test
echo Step 2: Running companion test...
echo.
python "%COMPANION_DIR%wg_bypass_companion.py" --test
echo.

REM Step 3: Print Firefox instructions
echo ========================================
echo Setup complete! To load the extension:
echo.
echo   1. Open Firefox
echo   2. Go to: about:debugging#/runtime/this-firefox
echo   3. Click "Load Temporary Add-on..."
echo   4. Navigate to: %SCRIPT_DIR%extension\
echo   5. Select manifest.json
echo.
echo The WG Bypass icon will appear in your toolbar.
echo ========================================
echo.
pause
