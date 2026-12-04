@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
if not exist "启动设置.json" copy /y "启动设置示例.json" "启动设置.json" >nul
if errorlevel 1 goto failed
echo Setup completed. Read README.md before running.
pause
exit /b 0
:failed
echo Setup failed. Install Python 3.11 or 3.12 and retry.
pause
exit /b 1
