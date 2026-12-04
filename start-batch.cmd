@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe nikke_extract.py --scan --limit 120
pause
