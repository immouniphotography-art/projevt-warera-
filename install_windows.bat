@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   WarEra Assistant - Windows Installer
echo ============================================
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python 3.11 or newer was not found.
  echo Install Python 3.11+ from https://www.python.org/downloads/windows/ then retry.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
echo Updating pip and installing dependencies...
call ".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
call ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
if not exist ".env" copy ".env.example" ".env" >nul
echo.
echo Installation complete.
echo To open the map, run start_dashboard.bat and visit:
echo http://127.0.0.1:8000/map
pause
exit /b 0
:failed
echo.
echo Installation failed. Check the error above and your internet connection.
pause
exit /b 1
