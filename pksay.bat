@echo off
rem Start pkSay in the background (tray icon, no console window).
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -m pksay
