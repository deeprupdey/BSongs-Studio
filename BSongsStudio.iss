[Setup]
AppName=BSongs Studio
AppVersion=1.0.0
AppPublisher=BSongs Studio
DefaultDirName={autopf}\BSongs Studio
DefaultGroupName=BSongs Studio
UninstallDisplayIcon={app}\BSongs Studio.exe
SetupIconFile=C:\BSongs\BSongs.ico
Compression=lzma2
SolidCompression=yes
OutputDir=C:\BSongs\installer_out
OutputBaseFilename=BSongsStudio_Setup
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "C:\Users\Deeprup Dey\dist\BSongs Studio.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "C:\BSongs\BSongs.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\BSongs Studio"; Filename: "{app}\BSongs Studio.exe"; IconFilename: "{app}\BSongs.ico"
Name: "{autodesktop}\BSongs Studio"; Filename: "{app}\BSongs Studio.exe"; IconFilename: "{app}\BSongs.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional icons:"
Name: "samplesongs"; Description: "Create a sample &songs.txt file"; GroupDescription: "Starter files:"; Flags: checkedonce
Name: "installffmpeg"; Description: "Download and install &FFmpeg (required for audio conversion)"; GroupDescription: "Dependencies:"; Flags: checkedonce

[Run]
Filename: "powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {{ winget install -e --id Gyan.FFmpeg --silent --accept-package-agreements --accept-source-agreements }}"""; \
  StatusMsg: "Checking and installing FFmpeg..."; Tasks: installffmpeg; Flags: runhidden waituntilterminated; Check: WizardIsTaskSelected('installffmpeg')
Filename: "{app}\BSongs Studio.exe"; Description: "Launch BSongs Studio"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  SongsPath: string;
  SampleLines: TArrayOfString;
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('samplesongs') then
  begin
    SongsPath := ExpandConstant('{app}\songs.txt');
    if not FileExists(SongsPath) then
    begin
      SetArrayLength(SampleLines, 4);
      SampleLines[0] := '# BSongs Studio sample queue';
      SampleLines[1] := '# Add one audio/video URL per line (lines starting with # are ignored)';
      SampleLines[2] := '# https://www.youtube.com/watch?v=dQw4w9WgXcQ';
      SampleLines[3] := '';
      SaveStringsToUTF8File(SongsPath, SampleLines, False);
    end;
  end;
end;


