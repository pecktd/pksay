@echo off
rem Install dist\pksay to C:\Tools\pksay and put a pkSay shortcut on the desktop.
rem Keeps the installed config.json, state.json and log (your settings survive a reinstall).
setlocal
cd /d "%~dp0"
set DEST=C:\Tools\pksay
if not exist dist\pksay\pksay.exe (
  echo dist\pksay\pksay.exe not found: run build.bat first.
  exit /b 1
)
set FIRST=0
if not exist "%DEST%\pksay.exe" set FIRST=1
rem Wait for it to exit (ping as a sleep: timeout fails when there is no console).
taskkill /im pksay.exe /f >nul 2>&1 && ping -n 3 127.0.0.1 >nul
robocopy dist\pksay "%DEST%" /MIR /XF config.json state.json pksay.log /R:15 /W:2 /NFL /NDL /NJH /NJS /NP
if errorlevel 8 (
  echo Copy failed.
  exit /b 1
)
rem First install: bring over the settings used while developing.
if not exist "%DEST%\config.json" copy /y config.json "%DEST%\config.json" >nul
if not exist "%DEST%\state.json" if exist state.json copy /y state.json "%DEST%\state.json" >nul
powershell -NoProfile -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\pkSay.lnk');" ^
  "$s.TargetPath = '%DEST%\pksay.exe'; $s.WorkingDirectory = '%DEST%';" ^
  "$s.IconLocation = '%DEST%\pksay.ico,0'; $s.Description = 'pkSay: offline voice typing'; $s.Save()"
rem First install: start with Windows by default (tray menu: Start with Windows to turn off).
if "%FIRST%"=="1" powershell -NoProfile -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:APPDATA + '\Microsoft\Windows\Start Menu\Programs\Startup\pkSay.lnk');" ^
  "$s.TargetPath = '%DEST%\pksay.exe'; $s.WorkingDirectory = '%DEST%';" ^
  "$s.IconLocation = '%DEST%\pksay.ico,0'; $s.Description = 'pkSay: offline voice typing'; $s.Save()"
rem Make Explorer redraw the desktop icon instead of showing a cached old one.
ie4uinit.exe -show >nul 2>&1
echo Installed %DEST%\pksay.exe and the desktop shortcut pkSay.
exit /b 0
