@echo off
REM One-time setup on Windows: double-click this file, or run it from a terminal.
cd /d "%~dp0"

set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY (
    where python >nul 2>nul && set PY=python
)
if not defined PY (
    echo Python was not found.
    echo Install Python 3.12 from https://www.python.org/downloads/windows/
    echo and tick "Add python.exe to PATH" on the first screen of the installer.
    pause
    exit /b 1
)

echo Creating virtual environment...
%PY% -m venv .venv || goto :fail
echo Installing packages (OpenCV, numpy, pyserial, pytest)...
.venv\Scripts\python -m pip install --upgrade pip || goto :fail
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
echo Running self-tests (about a minute)...
.venv\Scripts\python -m pytest -q tests || goto :fail

echo.
echo Setup OK. Next:  run list_cameras.py   then   run app.py --camera 0
pause
exit /b 0

:fail
echo.
echo Setup FAILED - see the error above.
pause
exit /b 1
