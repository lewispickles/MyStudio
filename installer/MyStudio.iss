; My Music Studio - Windows installer (Inno Setup 6)
; Build:  ISCC.exe /DMyAppVersion=1.0.0 installer\MyStudio.iss
;
; The installer itself is small: it copies the studio, then runs studio\tools\setup.ps1, which
; downloads the right graphics-card support (AMD or NVIDIA), the music engine and the models,
; and tunes the studio once for this PC's graphics card.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0-dev"
#endif
#define MyAppName "My Music Studio"
#define MyAppExe "{app}\runtime\venv\Scripts\pythonw.exe"

[Setup]
AppId={{6F3A9C2E-5B1D-4E8A-9C47-2D8E1F0B7A35}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=MyStudio
AppPublisherURL=https://github.com/lewispickles/MyStudio
AppUpdatesURL=https://github.com/lewispickles/MyStudio/releases
DefaultDirName={localappdata}\Programs\My Music Studio
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
; Per-user install that never runs elevated. Windows' RedirectionGuard would be inherited by the
; setup script and block the folder links Python's installer (uv) creates (error 448).
RedirectionGuard=no
OutputDir=Output
OutputBaseFilename=MyStudio-Setup-{#MyAppVersion}
SetupIconFile=..\studio\web\icon.ico
UninstallDisplayIcon={app}\studio\web\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
; models, Python and graphics support are downloaded during setup (~25 GB on disk)
ExtraDiskSpaceRequired=32212254720
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\studio\*"; DestDir: "{app}\studio"; Excludes: "__pycache__\*,*.pyc,tuned_settings.json"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\START HERE.txt"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "..\Start Music Studio.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\fix-it.bat"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
Name: "{app}\My Songs"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{#MyAppExe}"; Parameters: """{app}\studio\launcher.py"""; WorkingDir: "{app}\studio"; IconFilename: "{app}\studio\web\icon.ico"; Comment: "Make music with AI on your PC"
Name: "{group}\My Songs"; Filename: "{app}\My Songs"
Name: "{group}\Repair My Music Studio"; Filename: "{app}\fix-it.bat"; WorkingDir: "{app}"
Name: "{group}\Start here (guide)"; Filename: "{app}\START HERE.txt"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{#MyAppExe}"; Parameters: """{app}\studio\launcher.py"""; WorkingDir: "{app}\studio"; IconFilename: "{app}\studio\web\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{#MyAppExe}"; Parameters: """{app}\studio\launcher.py"""; WorkingDir: "{app}\studio"; Description: "Open My Music Studio now"; Flags: postinstall nowait skipifsilent skipifdoesntexist

[UninstallDelete]
; the downloaded parts (keeps "My Songs")
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\engine"
Type: filesandordirs; Name: "{app}\studio"

[Code]
var
  GpuPage: TInputOptionWizardPage;
  DetectedMode, DetectedName: String;
  SetupOk: Boolean;

procedure DetectGpu();
var
  Locator, Services, Items, Item: Variant;
  i: Integer;
  n: String;
begin
  DetectedMode := '';
  DetectedName := '';
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Services := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Services.ExecQuery('SELECT Name FROM Win32_VideoController');
    for i := 0 to Items.Count - 1 do
    begin
      Item := Items.ItemIndex(i);
      n := Item.Name;
      { Ryzen CPUs have built-in Radeon graphics too - a GeForce card always wins }
      if Pos('NVIDIA', Uppercase(n)) > 0 then
      begin
        DetectedMode := 'nvidia';
        DetectedName := n;
        Exit;
      end;
      if (DetectedMode = '') and ((Pos('RADEON RX', Uppercase(n)) > 0) or (Pos('RADEON PRO', Uppercase(n)) > 0) or (Pos('RADEON AI', Uppercase(n)) > 0)) then
      begin
        DetectedMode := 'amd';
        DetectedName := n;
      end;
    end;
  except
  end;
end;

function AlreadyInstalled(): Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\runtime\gpu.json'));
end;

procedure InitializeWizard();
var
  Found: String;
begin
  DetectGpu();
  if DetectedName <> '' then
    Found := 'We checked your PC and found: ' + DetectedName + '. The matching option is already selected.'
  else
    Found := 'We couldn''t tell which graphics card this PC has. Please choose the one it uses.';
  GpuPage := CreateInputOptionPage(wpSelectDir,
    'Graphics card', 'Which graphics card should the studio use?',
    Found + #13#10#13#10 + 'The studio makes music on your graphics card and sets itself up for it.',
    True, False);
  GpuPage.Add('AMD Radeon  (AMD Mode)  -  RX 7000 / RX 9000 series');
  GpuPage.Add('NVIDIA GeForce RTX  (NVIDIA Mode)  -  RTX 30 / 40 / 50 series');
  if DetectedMode = 'nvidia' then GpuPage.SelectedValueIndex := 1 else GpuPage.SelectedValueIndex := 0;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { updating an existing install: keep the graphics card it was set up for }
  Result := (PageID = GpuPage.ID) and AlreadyInstalled();
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine;
  if not AlreadyInstalled() then
  begin
    if GpuPage.SelectedValueIndex = 1 then Result := Result + 'Graphics card:' + NewLine + Space + 'NVIDIA Mode' + NewLine + NewLine
    else Result := Result + 'Graphics card:' + NewLine + Space + 'AMD Mode' + NewLine + NewLine;
    Result := Result + 'What happens next:' + NewLine +
      Space + 'After copying, a window downloads the music engine and models (about 20 GB)' + NewLine +
      Space + 'and tunes the studio for your graphics card. Depending on your internet' + NewLine +
      Space + 'speed this takes 20-60 minutes. Keep the PC on and connected.' + NewLine;
  end;
  if MemoTasksInfo <> '' then Result := Result + NewLine + MemoTasksInfo;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Params, Gpu: String;
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    Gpu := '';
    if not AlreadyInstalled() then
    begin
      if GpuPage.SelectedValueIndex = 1 then Gpu := ' -Gpu nvidia' else Gpu := ' -Gpu amd';
    end;
    Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\studio\tools\setup.ps1') + '"' + Gpu + ' -NoShortcut';
    WizardForm.StatusLabel.Caption := 'Setting up the studio - a window shows the progress. This can take a while...';
    SetupOk := Exec('powershell.exe', Params, ExpandConstant('{app}'), SW_SHOW, ewWaitUntilTerminated, Code) and (Code = 0);
    { after a silent update from inside the studio, reopen it (the [Run] section runs before this) }
    if SetupOk and WizardSilent() then
      Exec(ExpandConstant('{#MyAppExe}'), '"' + ExpandConstant('{app}\studio\launcher.py') + '"', ExpandConstant('{app}\studio'), SW_HIDE, ewNoWait, Code);
    if not SetupOk then
      SuppressibleMsgBox('The studio was copied, but setting it up didn''t finish (usually the internet connection dropped).' + #13#10#13#10 +
        'Run "Repair My Music Studio" from the Start menu to carry on where it stopped - nothing is downloaded twice.' + #13#10 +
        'Details are in: ' + ExpandConstant('{app}\runtime\install.log'), mbError, MB_OK, IDOK);
  end;
end;
