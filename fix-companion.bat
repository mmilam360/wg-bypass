@echo off
echo WG Bypass - Companion Fix
echo.

:: Find python.exe
for /f "tokens=*" %%i in ('where python 2^>nul') do set PYTHON=%%i
if not defined PYTHON (
    echo ERROR: Python not found. Please install Python from python.org
    pause
    exit /b 1
)

echo Found Python: %PYTHON%

:: Get script directory
set SCRIPT_DIR=%~dp0
set COMPANION=%SCRIPT_DIR%companion\wg_bypass_companion.py
set BAT=%SCRIPT_DIR%companion\wg_bypass_run.bat
set MANIFEST_DIR=%APPDATA%\Mozilla\NativeMessagingHosts
set MANIFEST=%MANIFEST_DIR%\wg_bypass.json

:: Write the bat wrapper (python.exe, not pythonw.exe)
echo @echo off > "%BAT%"
echo "%PYTHON%" "%COMPANION%" %%* >> "%BAT%"
echo Written: %BAT%

:: Create Firefox native messaging dir
if not exist "%MANIFEST_DIR%" mkdir "%MANIFEST_DIR%"

:: Write the manifest
(
echo {
echo   "name": "wg_bypass",
echo   "description": "WG Bypass companion script",
echo   "path": "%BAT:\=\\%",
echo   "type": "stdio",
echo   "allowed_extensions": ["wg-bypass@example.com"]
echo }
) > "%MANIFEST%"

echo Written: %MANIFEST%

:: Write registry key
reg add "HKCU\SOFTWARE\Mozilla\NativeMessagingHosts\wg_bypass" /ve /t REG_SZ /d "%MANIFEST%" /f
echo Registry key written.

echo.
echo Done! Restart Firefox and reload the extension.
pause
