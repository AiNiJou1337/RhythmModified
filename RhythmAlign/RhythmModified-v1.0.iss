#define MyAppName "RhythmModified"
#define MyAppVersion "1.0"
#define MyAppPublisher "RhythmModified"
#define MyAppURL "https://github.com/Daozhu1007/RhythmAlign"
#define MyAppExeName "RhythmModified.exe"
#define MyAppUserModelID "RhythmModified.Desktop"

[Setup]
AppId={{E2D1459A-C887-4A07-89AF-9B886FA9EE33}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\release\setup
OutputBaseFilename=RhythmModified_v1.0_Setup
SetupIconFile=assets\logo.ico
Compression=lzma2
SolidCompression=yes
LicenseFile=LICENSE
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\release\RhythmModified-v1.0\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\release\RhythmModified-v1.0\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\release\RhythmModified-v1.0\*.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\assets\logo.ico"; AppUserModelID: "{#MyAppUserModelID}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\_internal\assets\logo.ico"; AppUserModelID: "{#MyAppUserModelID}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
