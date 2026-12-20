@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo Hand Mouse Controller
echo.

set "PY_CMD="
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 -c "import sys; raise SystemExit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul
  if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 (
    python -c "import sys; raise SystemExit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul
    if %ERRORLEVEL%==0 set "PY_CMD=python"
  )
)

if not defined PY_CMD (
  echo Python 3.10-3.13 was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  echo Also enable the Tcl/Tk option so the desktop window can open.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating local virtual environment...
  %PY_CMD% -m venv .venv
  if errorlevel 1 (
    echo Failed to create .venv
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :fail
python -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo Starting Hand Mouse Controller...
python -m hand_mouse %*
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" pause
exit /b %EXITCODE%

:fail
echo.
echo Setup failed. Check the messages above, then run run.bat again.
pause
exit /b 1
