@echo off
setlocal
cd /d "%~dp0"
title Twiggy Genie
if exist ".venv\Scripts\python.exe" goto install
echo Creating a private Python environment...
py -3.11 -m venv .venv 2>nul
if errorlevel 1 py -3.12 -m venv .venv 2>nul
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto missing
:install
echo Checking packages. First launch needs internet.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" prepare_local.py
if errorlevel 1 goto failed
set PORT=8000
set BIND=127.0.0.1
echo Open http://127.0.0.1:8000 in Chrome or Edge when startup completes.
echo Leave this window open while using Twiggy. Press Ctrl+C to stop.
start "" /b ".venv\Scripts\python.exe" open_browser.py
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto failed
exit /b
:missing
echo Install Python 3.11 or 3.12 x64 from python.org with Add Python to PATH checked.
:failed
echo Check the error above. See START_HERE.txt for help.
pause
