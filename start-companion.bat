@echo off
:: Self-elevate if not already admin (required for WireGuard tunnel management)
net session >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo Requesting administrator privileges...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0companion"
start "" /b python wg_bypass_server.py
echo WG Bypass companion started on localhost:8765 (elevated)
timeout /t 2 >nul
start http://localhost:8765/status
