@echo off
chcp 65001 >nul
set "SRC=%~dp0"
set "DST=%USERPROFILE%\dev\pc-recorder"
set "LOG=%~dp0trial_log.txt"
echo [1/3] copy to %DST% > "%LOG%"
robocopy "%SRC%." "%DST%" /E /XD .venv __pycache__ .pytest_cache /XF trial_log.txt probe_log.txt run_trial.bat probe_python.bat /NFL /NDL /NJH /NJS >> "%LOG%" 2>&1
cd /d "%DST%"
echo [2/3] python version >> "%LOG%"
python --version >> "%LOG%" 2>&1
echo [3/3] setup (pip install, takes a few minutes) ...
echo [3/3] setup >> "%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1 >> "%LOG%" 2>&1
echo setup exit code %ERRORLEVEL% >> "%LOG%"
if not exist ".venv\Scripts\python.exe" (
  echo Setup failed. See trial_log.txt
  pause
  exit /b 1
)
echo ==== trial run start ==== >> "%LOG%"
echo PC Recorder trial run. Press Ctrl+C to stop.
.venv\Scripts\python.exe -m recorder --no-tray
echo recorder exit code %ERRORLEVEL% >> "%LOG%"
pause
