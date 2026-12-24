@echo off
cd /d "%~dp0"
set PY=py
where py >nul 2>nul || set PY=python
%PY% -m pip install mss opencv-python numpy pynput pyinstaller || goto erro
%PY% -m PyInstaller --noconfirm --onefile --console --name "GPO Fishing Macro" gpo_fishing_macro.py || goto erro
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
