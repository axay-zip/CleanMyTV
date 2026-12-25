; Inno Setup recipe for Windows. scripts/build_app.py passes Version, Source and Output.
[Setup]
AppId={{6E0B5C1D-6A0E-4C0B-9C39-2F3D7B0C9A41}
AppName=TV Home Manager
AppVersion={#Version}
AppVerName=TV Home Manager {#Version}
AppPublisherURL=https://github.com/axay-zip/CleanMyTV
DefaultDirName={autopf}\TV Home Manager
DisableProgramGroupPage=yes
; Installs for this user only, so it never asks for an administrator.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\TV Home Manager.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
OutputDir={#Output}
OutputBaseFilename=TV-Home-Manager-{#Version}-windows-x64-setup

[InstallDelete]
; An update must not leave files of the old version behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\TV Home Manager"; Filename: "{app}\TV Home Manager.exe"

[Run]
Filename: "{app}\TV Home Manager.exe"; Description: "Open TV Home Manager"; Flags: nowait postinstall skipifsilent
