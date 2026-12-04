@echo off
cd /d "%~dp0"
set /p "role=Character name (exactly as in workbook, without number): "
.venv\Scripts\python.exe nikke_extract.py --name "%role%"
pause
