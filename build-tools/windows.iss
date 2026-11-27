[Setup]
AppId={{9A7C9E08-BC7C-42E6-9917-03718CDA116D}
AppName=RouteDesk
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\RouteDesk
DefaultGroupName=RouteDesk
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=RouteDesk-0.1.0-windows-x64-setup
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\RouteDesk.exe
[Files]
Source: "..\dist\RouteDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\RouteDesk"; Filename: "{app}\RouteDesk.exe"
[Run]
Filename: "{app}\RouteDesk.exe"; Description: "Open RouteDesk"; Flags: postinstall nowait skipifsilent unchecked
