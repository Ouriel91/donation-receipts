@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0" || goto folder
set "PYTHONPATH="
py -3.14 -c "import sys,platform; assert sys.version_info[:2]==(3,14) and platform.machine().lower() in ('amd64','x86_64') and sys.maxsize>2**32" || goto python
py -3.14 -m venv .venv || goto environment
.venv\Scripts\python.exe -m pip install --disable-pip-version-check --only-binary=:all: --require-hashes -r requirements.txt || goto packages
.venv\Scripts\python.exe -c "import pymupdf, openpyxl, pypdf, googleapiclient" || goto verify
.venv\Scripts\python.exe -m pip check || goto verify
echo ההתקנה הושלמה. לפתיחה לחצו פעמיים על start.cmd
choice /C YN /M "Create a unique desktop shortcut? Y/N"
if errorlevel 2 exit /b 0
.venv\Scripts\python.exe -B -m src.installation || goto shortcut
exit /b 0
:folder
echo חלצו את כל הקבצים לתיקייה מקומית פרטית ופתחו אותה מחדש.
goto fail
:python
echo התקינו Python 3.14 x64 עם מפעיל py ונסו שוב.
echo https://www.python.org/downloads/windows/
goto fail
:environment
echo לא ניתן ליצור סביבת Python. בדקו מקום פנוי והרשאת כתיבה בתיקיית היישום.
goto fail
:packages
echo התקנת החבילות נכשלה. בדקו את חיבור האינטרנט ואת שלמות קובצי ההתקנה ונסו שוב.
goto fail
:verify
echo בדיקת התלויות נכשלה. בדקו שהארכיון חולץ במלואו והריצו שוב את install.cmd
goto fail
:shortcut
echo ההתקנה הצליחה אך הקיצור לא נוצר. קיצור קיים לא יוחלף. פתחו דרך start.cmd
pause
exit /b 0
:fail
pause
exit /b 1
