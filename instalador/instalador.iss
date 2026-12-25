; Roteiro do instalador (Inno Setup 6). Use criar_instalador.bat para gerar.
#define Nome "GPO Fishing Macro"
#ifndef Versao
  #error Informe a versao: ISCC /DVersao=1.8 instalador.iss
#endif

[Setup]
; O AppId identifica o programa nas atualizacoes: nunca mude.
AppId={{6B0F2E57-3C1A-4C0E-9A56-7D1E5F0B8C21}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
AppPublisher={#Nome}
AppPublisherURL=https://github.com/Felippe-Rios/Automatiza-o-De-Pesca-GPO
; Instala so para o usuario, sem pedir senha de administrador.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#Nome}
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; O mesmo nome usado em gpo_app.py: pede para fechar o macro aberto.
AppMutex=GPOFishingMacro
SetupIconFile=..\assets\icone.ico
UninstallDisplayIcon={app}\{#Nome}.exe
OutputDir=..\build\instalador
OutputBaseFilename=GPO-Fishing-Setup-{#Versao}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Numa atualizacao, tira os arquivos da versao anterior.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\build\programa\{#Nome}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#Nome}"; Filename: "{app}\{#Nome}.exe"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\{#Nome}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Nome}.exe"; Description: "{cm:LaunchProgram,{#Nome}}"; Flags: nowait postinstall skipifsilent
