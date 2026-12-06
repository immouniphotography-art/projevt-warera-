@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run install_windows.bat first.
  pause
  exit /b 1
)
if not exist ".env" (
  echo .env is missing. Run install_windows.bat and configure your Discord token.
  pause
  exit /b 1
)
echo Starting WarEra Assistant Discord bot...
".venv\Scripts\python.exe" run_bot.py
pause
