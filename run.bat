@echo off
rem Run Custodia from source without a console window.
cd /d "%~dp0"
start "" pythonw custodia_app.py
