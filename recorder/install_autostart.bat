@echo off
chcp 65001 >nul
set "LOG=%~dp0autostart_log.txt"
cd /d "%~dp0"
echo [1/2] register task > "%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 >> "%LOG%" 2>&1
echo register exit code %ERRORLEVEL% >> "%LOG%"
echo [2/2] start task >> "%LOG%"
powershell -NoProfile -Command "Start-ScheduledTask -TaskName PCRecorder; Start-Sleep 5; Get-ScheduledTask -TaskName PCRecorder | Select-Object TaskName,State | Format-List" >> "%LOG%" 2>&1
echo done >> "%LOG%"
echo Done. Red tray icon should appear. See autostart_log.txt
timeout /t 5
