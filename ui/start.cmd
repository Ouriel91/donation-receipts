@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0" || goto missing
set "PYTHONPATH="
set "DONATION_RECEIPTS_PREVIOUS_ROOT="
set "DONATION_RECEIPTS_REGISTRY_ROOT="
set "DONATION_RECEIPTS_PRIVATE_ROOT="
if not exist ".venv\Scripts\python.exe" goto missing
if not exist "web_ui.py" goto missing
.venv\Scripts\python.exe -B web_ui.py %*
if not errorlevel 1 exit /b 0
echo אם חסרים רכיבי תוכנה, הפעילו שוב את install.cmd בתיקייה זו.
goto fail
:missing
echo חלצו את הארכיון במלואו ולחצו פעמיים על install.cmd לפני ההפעלה.
:fail
echo https://www.python.org/downloads/windows/
pause
exit /b 1
