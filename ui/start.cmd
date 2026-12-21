@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1
set "PYTHONPATH="
set "DONATION_RECEIPTS_PREVIOUS_ROOT="
set "DONATION_RECEIPTS_REGISTRY_ROOT="
set "DONATION_RECEIPTS_PRIVATE_ROOT="
.venv\Scripts\python.exe -B web_ui.py %*
if errorlevel 1 pause
