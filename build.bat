@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q "pyinstaller>=6.0" "pywebview>=5.0"
if errorlevel 1 exit /b 1
python packaging\build.py --target windows
if errorlevel 1 (echo Prune 打包失败 & pause & exit /b 1)
echo.
echo 打包完成：dist\Prune.exe
pause
