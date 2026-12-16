@echo off
rem Build a standalone pksay folder in dist\pksay (uses the .venv: pip install pyinstaller)
setlocal
cd /d "%~dp0"
set PY=%~dp0.venv\Scripts\python.exe
set NV=%~dp0.venv\Lib\site-packages\nvidia
"%PY%" tools_make_icon.py || exit /b 1
rem CUDA DLLs are loaded by CTranslate2 at runtime, so PyInstaller cannot find them itself.
rem UPX is off: compressing the 2 GB of CUDA DLLs is slow and can break them.
"%PY%" -m PyInstaller --noconfirm --clean --windowed --onedir --noupx --name pksay ^
  --icon assets\pksay.ico ^
  --add-data "assets\pksay.png;assets" ^
  --add-data "assets\pksay_tray.png;assets" ^
  --add-data "config.json;." ^
  --add-binary "%NV%\cublas\bin\cublas64_12.dll;nvidia\cublas\bin" ^
  --add-binary "%NV%\cublas\bin\cublasLt64_12.dll;nvidia\cublas\bin" ^
  --add-binary "%NV%\cudnn\bin\*.dll;nvidia\cudnn\bin" ^
  --add-binary "%NV%\cuda_nvrtc\bin\*.dll;nvidia\cuda_nvrtc\bin" ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-binaries onnxruntime ^
  --hidden-import pystray._win32 ^
  pksay.pyw || exit /b 1
copy /y assets\pksay.ico dist\pksay\pksay.ico >nul
echo Built dist\pksay\pksay.exe
exit /b 0
