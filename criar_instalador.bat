@echo off
rem Gera build\instalador\GPO-Fishing-Setup-VERSAO.exe (precisa do Inno Setup 6).
cd /d "%~dp0"
rem Uma aspa perdida no PATH esconde o Python.
set "PATH=%PATH:"=%"
if not defined PY set PY=py
%PY% --version >nul 2>nul || set PY=python
for /f "tokens=2 delims== " %%v in ('findstr /b "VERSION" gpo_app.py') do set VERSAO=%%~v
set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
%PY% -m PyInstaller --noconfirm --onedir --windowed --icon assets\icone.ico --add-data "assets;assets" --collect-data customtkinter --distpath build\programa --name "GPO Fishing Macro" gpo_app.py || goto erro
if not exist "%ISCC%" echo Inno Setup 6 nao encontrado: https://jrsoftware.org/isdl.php& goto erro
"%ISCC%" /Q /DVersao=%VERSAO% instalador\instalador.iss || goto erro
echo Pronto: build\instalador\GPO-Fishing-Setup-%VERSAO%.exe
exit /b 0
:erro
echo Falhou. Veja a mensagem acima.
exit /b 1
