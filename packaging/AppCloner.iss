; Instalador de AppCloner (Inno Setup). Compila primero dist\AppCloner.exe con build.bat.
; Luego abre este .iss con Inno Setup Compiler (gratis) y pulsa Compilar.

#define MyAppName "AppCloner"
#define MyAppVersion "3.0.0"
#define MyAppPublisher "EazyHood"
#define MyAppURL "https://github.com/EazyHood/AppCloner"
#define MyAppExeName "AppCloner.exe"

[Setup]
AppId={{7C4E2B90-AC10-4C0E-9E2D-APPCLONER0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputBaseFilename=AppCloner-Setup-{#MyAppVersion}
SetupIconFile=..\appcloner\assets\appcloner.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\AppCloner.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
