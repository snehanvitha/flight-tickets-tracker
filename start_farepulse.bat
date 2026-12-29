@echo off
title FarePulse Launcher
cd /d "%~dp0"

echo Starting FarePulse...
echo Folder: %CD%
echo.

if exist ".venv\Scripts\python.exe" goto USE_LOCAL_VENV
if exist "..\.venv\Scripts\python.exe" goto USE_PARENT_VENV
goto FIND_SYSTEM_PYTHON

:USE_LOCAL_VENV
set "PY=.venv\Scripts\python.exe"
goto RUN_LAUNCHER

:USE_PARENT_VENV
set "PY=..\.venv\Scripts\python.exe"
goto RUN_LAUNCHER

:FIND_SYSTEM_PYTHON
where py >nul 2>&1
if errorlevel 1 goto TRY_PYTHON_CMD
set "PY=py"
echo Creating local virtual environment using py launcher...
py -3 -m venv .venv
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
goto RUN_LAUNCHER

:TRY_PYTHON_CMD
where python >nul 2>&1
if errorlevel 1 goto NO_PYTHON
python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if errorlevel 1 goto NO_PYTHON
echo Creating local virtual environment using python...
python -m venv .venv
if exist ".venv\Scripts\python.exe" goto USE_LOCAL_VENV
set "PY=python"
goto RUN_LAUNCHER

:RUN_LAUNCHER
echo Using Python: %PY%
echo.
"%PY%" "scripts\launch_farepulse.py"
if errorlevel 1 goto FAILED
echo.
echo FarePulse stopped normally.
pause
exit /b 0

:NO_PYTHON
echo [ERROR] Python 3.10 or newer was not found on this PC.
echo Please install Python from https://www.python.org/downloads/
echo Check the box "Add python.exe to PATH" during installation.
echo.
pause
exit /b 1

:FAILED
echo.
echo [ERROR] FarePulse failed to start. See the error output above.
echo.
pause
exit /b 1
