@echo off
REM Stage 1 runner — Commodity Pulse Dashboard
REM Double-click this file to install dependencies and run the weekly fetch.

setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo.
echo === Commodity Pulse — Stage 1 ===
echo Project folder: %cd%
echo.

REM ---- Locate a Python interpreter --------------------------------------
set "PY="

REM 1. Try "python" on PATH
where python >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
    goto :found
)

REM 2. Try the "py" launcher (usually installed with python.org installer)
where py >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    goto :found
)

REM 3. Try common Anaconda / Miniconda install locations
for %%P in (
    "%USERPROFILE%\anaconda3\python.exe"
    "%USERPROFILE%\miniconda3\python.exe"
    "%USERPROFILE%\Anaconda3\python.exe"
    "%USERPROFILE%\Miniconda3\python.exe"
    "%LOCALAPPDATA%\Continuum\anaconda3\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
    "C:\ProgramData\Anaconda3\python.exe"
    "C:\ProgramData\Miniconda3\python.exe"
    "C:\Python312\python.exe"
    "C:\Python311\python.exe"
    "C:\Python310\python.exe"
) do (
    if exist %%P (
        set "PY=%%~P"
        goto :found
    )
)

echo [ERROR] No Python interpreter found.
echo.
echo Tried: python on PATH, the "py" launcher, and common Anaconda/Python install folders.
echo.
echo If Python is installed somewhere else, open that environment
echo (for Anaconda: Start Menu -^> "Anaconda Prompt"), then run:
echo.
echo     cd /d "%cd%"
echo     pip install yfinance pandas
echo     python scripts\fetch_prices.py
echo.
pause
exit /b 1

:found
echo Python found: !PY!
"%PY%" --version 2>nul
if errorlevel 1 call !PY! --version
echo.

echo Installing / updating required packages (pandas, requests)...
call !PY! -m pip install --upgrade pip --quiet
call !PY! -m pip install --upgrade pandas requests --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install required packages.
    echo Check your internet connection and try again.
    pause
    exit /b 1
)
echo Done.
echo.

echo Running Stage 1 fetch...
echo ----------------------------------------
call !PY! scripts\fetch_prices.py
set RC=%errorlevel%
echo ----------------------------------------
echo.

if %RC% neq 0 (
    echo [ERROR] Script exited with code %RC%.
    pause
    exit /b %RC%
)

echo Outputs written. Opening the dashboard in your default browser...
start "" "%cd%\outputs\dashboard.html"

echo.
echo Done. Archive folder: archive\weekly\
pause
