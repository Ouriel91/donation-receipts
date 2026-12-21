@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONPATH="
set "DONATION_RECEIPTS_PRIVATE_ROOT="
set "DONATION_RECEIPTS_PREVIOUS_ROOT="
set "DONATION_RECEIPTS_REGISTRY_ROOT="
.venv\Scripts\python.exe -B -m src.main %*
exit /b %errorlevel%
