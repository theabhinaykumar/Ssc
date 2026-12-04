@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto failure
)
if not exist ".venv\dependencies-ready" (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failure
    type nul > ".venv\dependencies-ready"
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failure
exit /b 0
:failure
echo Theabhinaykumar could not start. Check Python 3 with Tk and the messages above.
pause
exit /b 1
