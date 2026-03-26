@echo off
REM WireGuard Bypass Companion - Windows Installer
REM Run this by double-clicking or from an elevated command prompt.

echo ========================================
echo WG Bypass Companion - Windows Installer
echo ========================================
echo.

set "SCRIPT_DIR=%~dp0"
set "COMPANION=%SCRIPT_DIR%wg_bypass_companion.py"
set "MANIFEST=%SCRIPT_DIR%wg_bypass.json"
set "WRAPPER=%SCRIPT_DIR%run_companion.bat"

REM Check Python
where python >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Download from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    goto :end
)

for /f "tokens=*" %%i in ('python --version 2^>^&1') do set PYVER=%%i
echo [OK] %PYVER% found

REM Install dnspython
echo.
echo Installing dnspython...
python -m pip install dnspython >nul 2>nul
if %ERRORLEVEL% equ 0 (
    echo [OK] dnspython installed
) else (
    echo [WARNING] Could not install dnspython.
    echo Try manually: pip install dnspython
)

REM Create run_companion.bat wrapper
echo @echo off> "%WRAPPER%"
echo python "%COMPANION%" %%*>> "%WRAPPER%"
echo [OK] Created run_companion.bat wrapper

REM Get Python path for the manifest
for /f "tokens=*" %%i in ('where python') do set "PYTHON_PATH=%%i"

REM Generate native messaging manifest with absolute paths
REM Use forward slashes for JSON and escape properly
set "COMPANION_ESCAPED=%WRAPPER:\=/%"

echo {> "%MANIFEST%"
echo   "name": "wg_bypass",>> "%MANIFEST%"
echo   "description": "WireGuard Bypass Companion",>> "%MANIFEST%"
echo   "path": "%WRAPPER:\=\\%",>> "%MANIFEST%"
echo   "type": "stdio",>> "%MANIFEST%"
echo   "allowed_extensions": ["wg-bypass@example.com"]>> "%MANIFEST%"
echo }>> "%MANIFEST%"
echo [OK] Native messaging manifest created: %MANIFEST%

REM Create registry key for Firefox native messaging
reg add "HKCU\SOFTWARE\Mozilla\NativeMessagingHosts\wg_bypass" /ve /t REG_SZ /d "%MANIFEST%" /f >nul 2>nul
if %ERRORLEVEL% equ 0 (
    echo [OK] Registry key created for native messaging
) else (
    echo [WARNING] Could not create registry key.
    echo Try running this installer as Administrator.
)

REM Create scheduled task for 6-hour IP refresh
schtasks /create /tn "WGBypassRefresh" /tr "python \"%COMPANION%\" --refresh" /sc hourly /mo 6 /f >nul 2>nul
if %ERRORLEVEL% equ 0 (
    echo [OK] Scheduled task created (every 6 hours)
) else (
    echo [WARNING] Could not create scheduled task.
    echo You can manually run refresh with: python "%COMPANION%" --refresh
)

echo.
echo ========================================
echo Installation complete!
echo.
echo Next steps:
echo   1. Edit config.json to set your WireGuard config path
echo   2. Load the extension in Firefox:
echo      - Go to about:debugging#/runtime/this-firefox
echo      - Click "Load Temporary Add-on..."
echo      - Select extension\manifest.json
echo   3. Test: python "%COMPANION%" --test
echo ========================================

:end
echo.
pause
