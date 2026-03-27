@echo off
cd /d "%~dp0companion"
start "" /b python wg_bypass_server.py
echo WG Bypass companion started on localhost:8765
timeout /t 2 >nul
start http://localhost:8765/status
