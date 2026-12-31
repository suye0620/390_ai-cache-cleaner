@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul || (echo Prune 需要 Python 3.10 或更高版本 & pause & exit /b 1)
rem Prune 默认离线启动；未安装 pywebview 时由 app.py 打开本地浏览器界面。
start "Prune" pythonw app.py
