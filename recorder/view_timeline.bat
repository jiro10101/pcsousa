@echo off
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python.exe -m recorder.timeline %date:~0,4%-%date:~5,2%-%date:~8,2%
if errorlevel 1 pause
