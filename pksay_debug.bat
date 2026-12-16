@echo off
rem Start pkSay with a console window that shows the log.
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" -m pksay
pause
