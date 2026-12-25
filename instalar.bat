@echo off
cd /d "%~dp0"
rem Uma aspa perdida no PATH esconde o Python.
set "PATH=%PATH:"=%"
set PY=py
py --version >nul 2>nul || set PY=python
%PY% -m pip install mss opencv-python numpy pynput customtkinter pillow pyinstaller || goto erro
%PY% -m PyInstaller --noconfirm --onefile --windowed --icon assets\icone.ico --add-data "assets;assets" --collect-data customtkinter --name "GPO Fishing Macro" gpo_app.py || goto erro
if not exist "dist\gpo_fishing_config.json" copy gpo_fishing_config.json dist\ >nul
echo.
echo Pronto. O programa esta na pasta dist.
pause
exit /b 0
:erro
echo.
echo Falhou. Copie a mensagem de erro acima e envie no chat.
pause
exit /b 1
