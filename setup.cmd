@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
cd /d "%~dp0"
set "NIKKE_SETUP_PYTHON="
set "NIKKE_SETUP_CHECK="
set "NIKKE_SETUP_EXIT=1"
if /i "%~1"=="--check-python" set "NIKKE_SETUP_CHECK=--check-only"
if not "%~1"=="" if not defined NIKKE_SETUP_CHECK (
  call :try_python "%~1"
  if not defined NIKKE_SETUP_PYTHON goto bad_override
)
if not defined NIKKE_SETUP_PYTHON if defined NIKKE_PYTHON (
  call :try_python "%NIKKE_PYTHON%"
  if not defined NIKKE_SETUP_PYTHON goto bad_override
)
call :try_python "%CD%\.venv\Scripts\python.exe"
where py >nul 2>&1
if not errorlevel 1 (
  for /f "delims=" %%P in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do call :try_python "%%P"
  for /f "delims=" %%P in ('py -3.11 -c "import sys; print(sys.executable)" 2^>nul') do call :try_python "%%P"
)
for /f "delims=" %%P in ('where python 2^>nul') do call :try_python "%%P"
for /f "delims=" %%P in ('where python3 2^>nul') do call :try_python "%%P"
for %%V in (312 311) do (
  call :try_python "%LocalAppData%\Programs\Python\Python%%V\python.exe"
  call :try_python "%ProgramFiles%\Python%%V\python.exe"
)
if not defined NIKKE_SETUP_PYTHON goto missing_python
echo Using Python: "%NIKKE_SETUP_PYTHON%"
"%NIKKE_SETUP_PYTHON%" "%~dp0scripts\install_dependencies.py" %NIKKE_SETUP_CHECK%
set "NIKKE_SETUP_EXIT=%ERRORLEVEL%"
goto finish

:missing_python
echo No supported 64-bit Python 3.11 or 3.12 was found.
echo The WindowsApps Microsoft Store alias is not a Python installation.
echo Install Python first: https://www.python.org/downloads/windows/
echo Then reopen setup.cmd. Include Python Launcher or add Python to PATH.
echo Advanced: setup.cmd "C:\path\to\python.exe"
goto finish

:bad_override
echo The specified interpreter is not a working 64-bit Python 3.11 or 3.12.
goto finish

:finish
if not "%NIKKE_SETUP_NO_PAUSE%"=="1" pause
exit /b %NIKKE_SETUP_EXIT%

:try_python
if defined NIKKE_SETUP_PYTHON exit /b 0
if not exist "%~1" exit /b 0
echo(%~1| findstr /i /c:"Microsoft\WindowsApps" >nul
if not errorlevel 1 exit /b 0
"%~1" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) and struct.calcsize('P')==8 else 1)" >nul 2>&1
if not errorlevel 1 set "NIKKE_SETUP_PYTHON=%~1"
exit /b 0
