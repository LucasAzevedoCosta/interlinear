; Instalador do Interlinear para Windows (Inno Setup 6).
;
; Instala só para o usuário, em %LOCALAPPDATA%\Programs\Interlinear: não pede
; senha de administrador. Atalho no menu Iniciar e, se a pessoa quiser, na
; área de trabalho. Desinstalar não apaga os livros (%LOCALAPPDATA%\Interlinear).
;
; Roda depois do PyInstaller, a partir da raiz do repositório:
;   set INTERLINEAR_VERSION=0.2.0
;   iscc packaging\windows\interlinear.iss

#define AppVersion GetEnv("INTERLINEAR_VERSION")
#if AppVersion == ""
  #error Defina INTERLINEAR_VERSION
#endif

[Setup]
; Fixo para sempre: é como o Windows reconhece uma atualização do mesmo app.
AppId={{E93EECE4-8A8E-4D45-AB19-C804C6BBA054}
AppName=Interlinear
AppVersion={#AppVersion}
AppVerName=Interlinear {#AppVersion}
AppPublisher=Interlinear
AppPublisherURL=https://github.com/LucasAzevedoCosta/interlinear
AppSupportURL=https://github.com/LucasAzevedoCosta/interlinear/issues
DefaultDirName={localappdata}\Programs\Interlinear
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist\instaladores
OutputBaseFilename=Interlinear-{#AppVersion}-Windows-Setup
SetupIconFile=..\build\interlinear.ico
UninstallDisplayIcon={app}\Interlinear.exe
UninstallDisplayName=Interlinear
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Atualizar com o app aberto: o instalador pede para fechar.
CloseApplications=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\app\Interlinear\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
; Uma versão nova pode ter menos arquivos: começa a pasta do programa limpa.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Interlinear"; Filename: "{app}\Interlinear.exe"
Name: "{autodesktop}\Interlinear"; Filename: "{app}\Interlinear.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Interlinear.exe"; Description: "{cm:LaunchProgram,Interlinear}"; Flags: nowait postinstall skipifsilent
