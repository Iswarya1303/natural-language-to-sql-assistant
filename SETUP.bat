@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    py -3.12 -m venv .venv
    goto checkenv
)
py -3.13 --version >nul 2>&1
if not errorlevel 1 (
    py -3.13 -m venv .venv
    goto checkenv
)
echo Install Python 3.12 from python.org and reopen VS Code.
goto failed
:checkenv
if not exist ".venv\Scripts\python.exe" goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" setup_project.py
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto failed
echo Setup successful. Run START_APP.bat next.
exit /b 0
:failed
echo Setup did not complete. Read the error above; see README.md.
pause
exit /b 1
