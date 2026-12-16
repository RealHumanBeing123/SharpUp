@echo off
rem Builds SharpUp.exe (a normal Windows program) into the "dist\SharpUp" folder.
rem Takes a few minutes the first time.
setlocal
cd /d "%~dp0"
call make_env.bat
if errorlevel 1 (
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Installing failed.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name SharpUp ^
  --add-data "sharpup\data;sharpup\data" --collect-all onnxruntime --collect-all av ^
  --exclude-module pkg_resources run.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Done. Open dist\SharpUp\SharpUp.exe  (you can copy the whole SharpUp folder anywhere).
pause
