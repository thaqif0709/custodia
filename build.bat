@echo off
rem Build a single Custodia.exe (no console window) into the dist\ folder.
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || goto :error
python -m PyInstaller --noconfirm --onefile --noconsole --name Custodia --hidden-import pystray._win32 --collect-submodules custodia custodia_app.py || goto :error
echo.
echo Done: dist\Custodia.exe
goto :eof
:error
echo Build failed.
exit /b 1
