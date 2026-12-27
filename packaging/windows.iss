; Makes the Windows installer with Inno Setup. It installs for one person, so it needs no administrator password.
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppId={{6C6F5E85-03FE-4CF3-A611-7F0B3C95E282}
AppName=Hog Studio
AppVersion={#Version}
AppPublisher=Hog Studio
AppPublisherURL=https://github.com/opooladaniel/hog-studio
DefaultDirName={localappdata}\Programs\Hog Studio
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Hog Studio.exe
OutputDir=..\dist
OutputBaseFilename=HogStudio-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
[Tasks]
Name: desktopicon; Description: "Add a desktop shortcut"
Name: lookformodels; Description: "I already have AI models. Look for them when the app first opens, so nothing is downloaded twice"; GroupDescription: "AI models (if you leave this unticked, the app downloads what it needs):"; Flags: unchecked
[Files]
Source: "..\dist\Hog Studio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
[Icons]
Name: "{autoprograms}\Hog Studio"; Filename: "{app}\Hog Studio.exe"
Name: "{autodesktop}\Hog Studio"; Filename: "{app}\Hog Studio.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\Hog Studio.exe"; Description: "Open Hog Studio"; Flags: nowait postinstall skipifsilent
[UninstallDelete]
; Only what the studio downloaded itself goes. Books, audio, videos and your own AI models stay.
Type: filesandordirs; Name: "{%USERPROFILE}\HogStudio\models\kokoro"
Type: filesandordirs; Name: "{%USERPROFILE}\HogStudio\models\director"
Type: filesandordirs; Name: "{%USERPROFILE}\HogStudio\models\qwen-voices"
Type: filesandordirs; Name: "{%USERPROFILE}\HogStudio\models\speakers"
Type: dirifempty; Name: "{%USERPROFILE}\HogStudio\models"
Type: files; Name: "{%USERPROFILE}\HogStudio\look.txt"
Type: filesandordirs; Name: "{%USERPROFILE}\HogStudio\window"
Type: files; Name: "{%USERPROFILE}\HogStudio\log.txt"
Type: dirifempty; Name: "{%USERPROFILE}\HogStudio\books"
Type: dirifempty; Name: "{%USERPROFILE}\HogStudio"
[Code]
var Place: String;
procedure CurStepChanged(Step: TSetupStep);
begin
  // A note for the app's first start. It does the looking, not the installer.
  if (Step = ssPostInstall) and WizardIsTaskSelected('lookformodels') then begin
    ForceDirectories(ExpandConstant('{%USERPROFILE}\HogStudio'));
    SaveStringToFile(ExpandConstant('{%USERPROFILE}\HogStudio\look.txt'), 'yes', False);
  end;
end;
function InitializeUninstall(): Boolean;
var Raw: AnsiString;
begin
  // The folder chosen in the app, if it isn't the usual one. The studio always names its own folder HogStudio.
  if LoadStringFromFile(ExpandConstant('{%USERPROFILE}\HogStudio\folder.txt'), Raw) then Place := Trim(UTF8Decode(Raw));
  if ExtractFileName(Place) <> 'HogStudio' then Place := '';
  Result := True;
end;
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and (Place <> '') then begin
    DelTree(Place + '\models\kokoro', True, True, True);
    DelTree(Place + '\models\director', True, True, True);
    DelTree(Place + '\models\qwen-voices', True, True, True);
    DelTree(Place + '\models\speakers', True, True, True);
    RemoveDir(Place + '\models');
  end;
end;
