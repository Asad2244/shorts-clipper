; Inno Setup script: one Setup.exe, no zip to extract, no admin needed.
; Build:  ISCC /DAppDir=C:\cb\dist\ShortsClipper /DOutDir=C:\cb tools\ShortsClipper.iss
#ifndef AppDir
  #define AppDir "C:\cb\dist\ShortsClipper"
#endif
#ifndef OutDir
  #define OutDir "C:\cb"
#endif

[Setup]
AppId={{6F1B0C7E-5D2A-4B8E-9C11-7A3E2D54B9A1}
AppName=Shorts Clipper
AppVersion=1.2
AppPublisher=Shorts Clipper
DefaultDirName={localappdata}\Programs\ShortsClipper
DefaultGroupName=Shorts Clipper
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir={#OutDir}
OutputBaseFilename=ShortsClipper-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ShortsClipper.exe
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; Flags: checkedonce

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Shorts Clipper"; Filename: "{app}\ShortsClipper.exe"
Name: "{autodesktop}\Shorts Clipper"; Filename: "{app}\ShortsClipper.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ShortsClipper.exe"; Description: "Open Shorts Clipper"; Flags: nowait postinstall skipifsilent
