@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q pyinstaller pywebview
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name Prune --icon assets\icon.ico ^
  --add-data "web;web" ^
  --add-data "assets\mark.svg;assets" ^
  app.py
if errorlevel 1 (echo Prune 打包失败 & pause & exit /b 1)
echo.
echo 打包完成：dist\Prune.exe
pause
