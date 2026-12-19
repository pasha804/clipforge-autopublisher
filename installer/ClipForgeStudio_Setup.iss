; ClipForge Studio v3.1 — Single-File Commercial Windows Setup Installer
; Compiled with Inno Setup 6 (ISCC.exe) -> ClipForgeStudio_v3.1_Setup.exe
; Zero personal secrets/cookies/settings are ever included.

#define MyAppName "ClipForge Studio"
#define MyAppVersion "3.1.0"
#define MyAppPublisher "ClipForge Studio"
#define MyAppExeName "ClipForgeStudio.exe"
#define SourceDir "E:\location\clipforge-autopublisher\dist\ClipForgeStudio"
#define OutDir "E:\location\ClipForge_Customer_Release"

[Setup]
AppId={{8D6E7B9C-4B21-4F92-9A55-71B83D9F3100}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\ClipForgeStudio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=ClipForgeStudio_v3.1_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=E:\location\clipforge-autopublisher\assets\brand\clipforge_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*secret.key*,*_private_secret*,*settings.json*,*license.json*,*_state.json*,*_cookies.txt*,*seller_ledger*,*.log"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} now"; Flags: nowait postinstall skipifsilent
