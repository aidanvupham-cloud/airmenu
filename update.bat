@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo AirMenu updater
echo.

set "PY_CMD="
if exist ".venv\Scripts\python.exe" (
  set "PY_CMD=.venv\Scripts\python.exe"
) else (
  where py >nul 2>nul
  if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 set "PY_CMD=python"
)

if not defined PY_CMD (
  echo Python was not found.
  echo Run run.bat once to create .venv, or install Python 3.10-3.13.
  pause
  exit /b 1
)

%PY_CMD% -m hand_mouse.updater %*
set "EXITCODE=%ERRORLEVEL%"
echo.
if not "%EXITCODE%"=="0" (
  echo Update failed. Check the messages above.
  pause
  exit /b %EXITCODE%
)

set "LAUNCH="
set /p LAUNCH=Launch AirMenu now? [Y/N] 
if /i "%LAUNCH%"=="Y" (
  call "%~dp0run.bat"
)
exit /b 0
