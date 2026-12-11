; Inno Setup 6 Commercial Installer Script for ClipForge Studio v2.1
; Build via: ISCC.exe installer\ClipForgeStudio.iss

#define MyAppName "ClipForge Studio"
#define MyAppVersion "2.1.0"
#define MyAppPublisher "Pasha Automation Systems"
#define MyAppURL "https://github.com/pasha804/clipforge-autopublisher"
#define MyAppExeName "ClipForgeStudio.exe"

[Setup]
AppId={{B9F2E4D1-7A4C-4F55-A231-8C9E54A0F210}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\dist\installer
OutputBaseFilename=ClipForgeStudio_v2.1_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "Launch minimized in Windows System Tray on startup (keeps Daily Post Queue active)"; GroupDescription: "Background Automation"

[Files]
Source: "..\dist\ClipForgeStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ClipForgeStudio"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
