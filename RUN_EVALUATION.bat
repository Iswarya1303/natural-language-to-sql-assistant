@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run SETUP.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" evaluate.py %*
if errorlevel 1 (
    echo Evaluation stopped. Check the error above.
    pause
    exit /b 1
)
echo Review the saved results and metrics, including any failed cases.
pause
