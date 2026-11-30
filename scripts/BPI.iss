#define MyAppName "Business Proof Intelligence"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "BPI"
#define MyAppURL "http://127.0.0.1:8730"
#define MyAppExeName "start_bpi.bat"

[Setup]
AppId={{BPI-LOCAL-FIRST}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\BusinessProofIntelligence
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\dist_installer
OutputBaseFilename=BPI-Setup-1.0.0
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "..\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".venv\*,frontend\node_modules\*,.pytest_cache\*,storage\_smoke\*,dist_installer\*,*.zip"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\scripts\start_bpi.bat"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\scripts\start_bpi.bat"; Tasks: desktopicon

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

[Run]
Filename: "{app}\scripts\install_bpi.ps1"; Description: "Install Python dependencies"; Flags: postinstall skipifsilent runhidden; Parameters: "-ExecutionPolicy Bypass"