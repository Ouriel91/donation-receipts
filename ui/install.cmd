@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONPATH="
py -3.14 -c "import sys,platform; assert sys.version_info[:2]==(3,14) and platform.machine().lower() in ('amd64','x86_64') and sys.maxsize>2**32" || exit /b 1
py -3.14 -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install --disable-pip-version-check --only-binary=:all: --require-hashes -r requirements.txt || exit /b 1
.venv\Scripts\python.exe -c "import pymupdf, openpyxl, pypdf, googleapiclient" || exit /b 1
.venv\Scripts\python.exe -m pip check || exit /b 1
