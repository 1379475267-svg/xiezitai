; Build:  "C:\Users\Mechrevo\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer\xiezitai.iss
; Needs dist\XieZiTai from `pyinstaller xiezitai.spec`. Installs per user (no admin password needed).
; Settings, machine modes and the glyph cache live in %APPDATA%\XieZiTai and are kept on uninstall/upgrade.
#define AppName "写字台"
#define AppVer "1.1.0"

[Setup]
AppId={{6B1F8C2E-4D0A-4B7B-9E55-2C7A1F3D8A10}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=小抄铺
DefaultDirName={autopf}\XieZiTai
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=XieZiTai-Setup
SetupIconFile=..\xiezitai.ico
UninstallDisplayIcon={app}\XieZiTai.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "在桌面创建快捷方式"; GroupDescription: "快捷方式："

[Files]
Source: "..\dist\XieZiTai\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\XieZiTai.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\XieZiTai.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\XieZiTai.exe"; Description: "现在打开写字台"; Flags: nowait postinstall skipifsilent
