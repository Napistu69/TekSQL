; Inno Setup script for TekSQL. Per-user install: no admin rights, everything under HKCU, clean uninstall.
; Newer versions install over older ones in place (same AppId), so Start-menu and desktop shortcuts keep working.
; NEVER change AppId: it is what lets an update find the old install.
;   iscc /DAppVersion=1.2.3 /DSourceDir=..\dist\TekSQL /DOutputDir=..\release packaging\teksql.iss
; packaging/make_release.ps1 runs this for you (CI and build_windows.ps1 both call it).
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (make_release.ps1 does)
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\TekSQL"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif
#define AppName "TekSQL"
#define AppExe "TekSQL.exe"

[Setup]
AppId={{FD37F7A9-6F0A-4228-BCF9-83C50E26C349}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=TekTribe
AppPublisherURL=https://overseer.ae
AppSupportURL=https://github.com/Napistu69/TekSQL
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename={#AppName}-{#AppVersion}-win64-setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Desktop shortcut"; Flags: unchecked

[InstallDelete]
; Remove the previous version's bundled libraries first so an upgrade never mixes old and new DLLs.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "TekTribe.TekSQL"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon; AppUserModelID: "TekTribe.TekSQL"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start TekSQL"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; Settings in %APPDATA% are kept, and TekSQL never touches your databases: they live outside the program folder, so an update or reinstall remembers them.
