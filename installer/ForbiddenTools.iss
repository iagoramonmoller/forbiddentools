; Instalador do Forbidden Tools (Inno Setup 6). Gera dist\installer\ForbiddenTools-Setup-<versão>.exe a partir de dist\FM_Suite.
; Uso: tools\build_installer.ps1  (ou: ISCC /DAppVersion=0.9.1 installer\ForbiddenTools.iss)
;
; - Instala por padrão só para o usuário atual (sem pedir administrador) em %LOCALAPPDATA%\Programs\Forbidden Tools; na primeira
;   tela o usuário pode escolher «para todos os usuários» (aí pede administrador e vai para Arquivos de Programas).
; - Registra o programa em «Aplicativos instalados» do Windows (desinstalação, ícone, versão, links do GitHub).
; - Atualizar = rodar o instalador de uma versão nova por cima (mesmo AppId): substitui os arquivos e mantém as preferências.
; - Os dados do usuário ficam em %APPDATA%\ForbiddenTools; a desinstalação pergunta se quer apagá-los (padrão: não).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\FM_Suite"
#endif
#define AppName "Forbidden Tools"
#define AppExe "FM_Suite.exe"
#define RepoUrl "https://github.com/iagoramonmoller/forbiddentools"
; versão numérica (a..d) para as propriedades do arquivo: tira o sufixo de pré-versão
#define NumVersion Copy(AppVersion, 1, Pos("-", AppVersion + "-") - 1) + ".0"

[Setup]
; GUID fixo: identifica o programa para atualizar por cima e para o registro de desinstalação. NÃO mudar.
AppId={{6E1D0B6A-3C54-4B58-9D1F-7A2C8E4F5B93}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Forbidden Tools (fork de ZeuskaF/ygo-fm-rom-suite)
AppPublisherURL={#RepoUrl}
AppSupportURL={#RepoUrl}/issues
AppUpdatesURL={#RepoUrl}/releases
VersionInfoVersion={#NumVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} - instalador
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=..\assets\forbiddentools.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=ForbiddenTools-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
brazilianportuguese.RemoveData=Também apagar as preferências e o registro de erros do Forbidden Tools?%n%n%1%n%nSeus projetos (.fmproj), ISOs e patches NÃO são tocados.
english.RemoveData=Also delete the Forbidden Tools preferences and error log?%n%n%1%n%nYour projects (.fmproj), ISOs and patches are NOT touched.
spanish.RemoveData=¿Borrar también las preferencias y el registro de errores de Forbidden Tools?%n%n%1%n%nTus proyectos (.fmproj), ISOs y parches NO se tocan.
brazilianportuguese.LaunchAfter=Abrir o {#AppName} agora
english.LaunchAfter=Open {#AppName} now
spanish.LaunchAfter=Abrir {#AppName} ahora

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchAfter}"; Flags: nowait postinstall skipifsilent

[Code]
function UserDataDir(): String;
begin
  Result := ExpandConstant('{userappdata}\ForbiddenTools');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) and DirExists(UserDataDir()) then
    if MsgBox(FmtMessage(CustomMessage('RemoveData'), [UserDataDir()]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(UserDataDir(), True, True, True);
end;
