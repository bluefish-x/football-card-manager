@echo off
rem ============================================================
rem  FC SQUAD - one-click launcher (Windows)
rem  Usage: double-click this file, or run:  start.bat
rem  Self-check only:  start.bat --check
rem ============================================================
title FC SQUAD Launcher
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3 and add it to PATH.
    pause
    exit /b 1
)

python -c "import PyQt6" >nul 2>nul
if errorlevel 1 (
    echo [INFO] PyQt6 is missing, installing now...
    python -m pip install PyQt6
    if errorlevel 1 (
        echo [ERROR] Failed to install PyQt6.
        echo         Please run manually:  python -m pip install PyQt6
        pause
        exit /b 1
    )
)

if "%~1"=="--check" (
    python --version
    python -c "import PyQt6.QtCore as q; print('PyQt6 OK, Qt', q.qVersion())"
    echo [OK] Environment ready.
    exit /b 0
)

echo Starting FC SQUAD...
python "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo [ERROR] Program exited with code %errorlevel%.
    pause
)
exit /b 0
