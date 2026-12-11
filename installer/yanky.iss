; ---------------------------------------------------------------------------
; Yanky installer (Inno Setup 6.x / 7.x), repo copy
;
; Used by .github/workflows/release.yml to build Yanky-Setup-x.y.z.exe from this
; repository's own files. It is the same installer as the one built on the PC
; from the "Yanky (share)" folder; only SrcDir differs. Keep the two in step.
;
; Build by hand: ISCC /DMyAppVersion=1.15.7 installer\yanky.iss
; The setup file lands in installer\Output\.
; ---------------------------------------------------------------------------

#define MyAppName      "Yanky"
; "Build installer.bat" passes the version read from yanky_web.py; this is the fallback.
#ifndef MyAppVersion
  #define MyAppVersion "1.3.0"
#endif
#define MyAppPublisher "Ming"
#define MyAppURL       "https://github.com/harrison-Fx"
; The repository root, one folder up from this file
#define SrcDir         ".."

[Setup]
; Never change AppId: it's how Windows knows a new version is an update of this app.
AppId={{B76CE40F-82BE-4B5A-BE0C-4B1CE7D8F45D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}

; Per-user install, no admin prompt. With PrivilegesRequired=lowest, {autopf} is
; %LOCALAPPDATA%\Programs, which Yanky can write its settings and log into.
; (Program Files would break that, so admin mode is deliberately not offered.)
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes

OutputDir=Output
OutputBaseFilename=Yanky-Setup-{#MyAppVersion}
SetupIconFile={#SrcDir}\yanky.ico
UninstallDisplayIcon={app}\yanky.ico
UninstallDisplayName={#MyAppName}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
MinVersion=10.0

; Yanky holds this mutex while running, so setup/uninstall can ask to close it first.
AppMutex=Global\Yanky_SingleInstance

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "ffmpeg"; Description: "Install &ffmpeg (needed for HD video and MP3)"; GroupDescription: "Also install (uses winget, Windows' own installer):"; Check: NeedFfmpeg
Name: "deno"; Description: "Install &Deno (needed for YouTube)"; GroupDescription: "Also install (uses winget, Windows' own installer):"; Check: NeedDeno

[Files]
Source: "{#SrcDir}\yanky_web.py";     DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\yanky_ui.html";    DestDir: "{app}"; Flags: ignoreversion
; The engine is split into small yk_*.py modules (1.9.0 and later); yanky_web.py imports them
Source: "{#SrcDir}\yk_*.py";          DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\yanky.ico";        DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\yanky.png";        DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\README.md";        DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
; Fallback launcher, used by the shortcuts only if Python can't be found at install time
Source: "{#SrcDir}\Start Yanky.bat";  DestDir: "{app}"; Flags: ignoreversion

[UninstallDelete]
; Left behind by running Yanky and by its in-app updater; nothing personal in them
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\update_backup"

[Icons]
; AppUserModelID matches the one Yanky sets at startup, so pinning to the taskbar works.
Name: "{autoprograms}\{#MyAppName}"; Filename: "{code:LaunchExe}"; Parameters: "{code:LaunchParams}"; WorkingDir: "{app}"; IconFilename: "{app}\yanky.ico"; AppUserModelID: "Yanky.Downloader"; Comment: "Yanky video downloader"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{code:LaunchExe}"; Parameters: "{code:LaunchParams}"; WorkingDir: "{app}"; IconFilename: "{app}\yanky.ico"; AppUserModelID: "Yanky.Downloader"; Comment: "Yanky video downloader"; Tasks: desktopicon

[Run]
; Python packages Yanky needs. If this fails (offline, etc.), Yanky's own welcome
; check offers the same installs on first launch.
Filename: "{code:PyConsoleExe}"; Parameters: "{code:PipParams}"; WorkingDir: "{app}"; StatusMsg: "Installing yt-dlp and pywebview (about a minute)..."; Flags: runhidden waituntilterminated; Check: HavePython
Filename: "{cmd}"; Parameters: "/c winget install --id Gyan.FFmpeg --exact --source winget --accept-package-agreements --accept-source-agreements"; StatusMsg: "Installing ffmpeg (about a minute)..."; Flags: runhidden waituntilterminated; Tasks: ffmpeg
Filename: "{cmd}"; Parameters: "/c winget install --id DenoLand.Deno --exact --source winget --accept-package-agreements --accept-source-agreements"; StatusMsg: "Installing Deno..."; Flags: runhidden waituntilterminated; Tasks: deno
; "Launch Yanky" checkbox on the last page
Filename: "{code:LaunchExe}"; Parameters: "{code:LaunchParams}"; WorkingDir: "{app}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
var
  PyExe: String;        // pyw.exe (Python launcher) or pythonw.exe
  PyIsLauncher: Boolean;

{ ---------- finding Python ------------------------------------------------ }

function TryPython(const Path: String; IsLauncher: Boolean): Boolean;
begin
  Result := (Path <> '') and FileExists(Path);
  if Result then
  begin
    PyExe := Path;
    PyIsLauncher := IsLauncher;
  end;
end;

{ Python installs register themselves under Software\Python\PythonCore (PEP 514). }
function TryRegistry(RootKey: Integer): Boolean;
var
  Names: TArrayOfString;
  I: Integer;
  P: String;
begin
  Result := False;
  if not RegGetSubkeyNames(RootKey, 'Software\Python\PythonCore', Names) then
    Exit;
  for I := GetArrayLength(Names) - 1 downto 0 do
    if (Pos('3.', Names[I]) = 1) and
       RegQueryStringValue(RootKey, 'Software\Python\PythonCore\' + Names[I] + '\InstallPath',
                           'WindowedExecutablePath', P) and TryPython(P, False) then
    begin
      Result := True;
      Exit;
    end;
end;

function FindPython(): Boolean;
var
  P: String;
begin
  PyExe := '';
  PyIsLauncher := False;
  Result := True;
  { The Python launcher (pyw.exe) picks the newest Python 3 by itself. }
  if TryPython(ExpandConstant('{localappdata}\Programs\Python\Launcher\pyw.exe'), True) then Exit;
  if TryPython(ExpandConstant('{win}\pyw.exe'), True) then Exit;
  if TryRegistry(HKEY_CURRENT_USER) then Exit;
  if TryRegistry(HKEY_LOCAL_MACHINE_32) then Exit;
  if IsWin64 and TryRegistry(HKEY_LOCAL_MACHINE_64) then Exit;
  { Last resort: pythonw.exe somewhere on PATH }
  P := FileSearch('pythonw.exe', GetEnv('PATH'));
  if (P <> '') and (Pos('WindowsApps', P) = 0) and TryPython(P, False) then Exit;
  Result := False;
end;

function HavePython(): Boolean;
begin
  Result := PyExe <> '';
end;

function HaveWinget(): Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\Microsoft\WindowsApps\winget.exe'));
end;

{ ---------- finding ffmpeg / Deno ------------------------------------------ }

function OnPathOrWinget(const ExeName: String): Boolean;
begin
  Result := (FileSearch(ExeName, GetEnv('PATH')) <> '') or
            FileExists(ExpandConstant('{localappdata}\Microsoft\WinGet\Links\') + ExeName);
end;

function NeedFfmpeg(): Boolean;
begin
  Result := HaveWinget() and not OnPathOrWinget('ffmpeg.exe');
end;

function NeedDeno(): Boolean;
begin
  { Node 22+ also works, so only offer Deno when neither is around. }
  Result := HaveWinget() and not OnPathOrWinget('deno.exe') and not OnPathOrWinget('node.exe');
end;

{ ---------- values used by [Icons] and [Run] ------------------------------- }

function LaunchExe(Param: String): String;
begin
  if PyExe <> '' then
    Result := PyExe
  else
    Result := ExpandConstant('{app}\Start Yanky.bat');
end;

function LaunchParams(Param: String): String;
begin
  Result := '';
  if PyExe = '' then Exit;
  Result := '"' + ExpandConstant('{app}\yanky_web.py') + '"';
  if PyIsLauncher then
    Result := '-3 ' + Result;
end;

{ pip needs the console version: py.exe next to pyw.exe, or python.exe next to pythonw.exe }
function PyConsoleExe(Param: String): String;
begin
  if PyIsLauncher then
    Result := ExtractFilePath(PyExe) + 'py.exe'
  else
    Result := ExtractFilePath(PyExe) + 'python.exe';
end;

function PipParams(Param: String): String;
begin
  Result := '-m pip install --upgrade "yt-dlp[default]" pywebview';
  if PyIsLauncher then
    Result := '-3 ' + Result;
end;

{ ---------- install flow ---------------------------------------------------- }

function InitializeSetup(): Boolean;
begin
  FindPython();
  Result := True;
end;

{ Runs after "Install" is clicked, before any files are copied. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  if FindPython() then Exit;

  if not HaveWinget() then
  begin
    SuppressibleMsgBox('Yanky runs on Python 3, which isn''t installed on this PC.' + #13#10#13#10 +
      'Install it from python.org (tick "Add python.exe to PATH"), then start Yanky. ' +
      'Yanky will be installed now either way.', mbInformation, MB_OK, IDOK);
    Exit;
  end;

  if SuppressibleMsgBox('Yanky runs on Python 3, which isn''t installed on this PC.' + #13#10#13#10 +
       'Install Python 3.12 now? It uses winget, Windows'' own installer, and needs no admin rights. ' +
       'A window will show its progress.', mbConfirmation, MB_YESNO, IDYES) = IDYES then
  begin
    WizardForm.PreparingLabel.Caption := 'Installing Python 3.12...';
    WizardForm.PreparingLabel.Visible := True;
    Exec(ExpandConstant('{cmd}'),
      '/c winget install --id Python.Python.3.12 --exact --source winget --scope user ' +
      '--accept-package-agreements --accept-source-agreements',
      '', SW_SHOW, ewWaitUntilTerminated, ResultCode);
    if not FindPython() then
      SuppressibleMsgBox('Python couldn''t be installed automatically. Yanky will be installed anyway; ' +
        'when you start it, it will help you get Python.', mbInformation, MB_OK, IDOK);
  end;
end;

{ ---------- uninstall: offer to remove personal data ----------------------- }

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  App: String;
begin
  if CurUninstallStep <> usPostUninstall then Exit;
  App := ExpandConstant('{app}');
  if not (DirExists(App + '\cookies') or DirExists(App + '\webdata') or
          FileExists(App + '\yanky_settings.json')) then Exit;
  if SuppressibleMsgBox('Also delete your Yanky data?' + #13#10#13#10 +
       'That''s your saved sign-ins, settings, queue and log. ' +
       'Choose No to keep them for a later reinstall.',
       mbConfirmation, MB_YESNO, IDNO) = IDYES then
  begin
    DelTree(App + '\webdata', True, True, True);
    DelTree(App + '\cookies', True, True, True);
    DelTree(App + '\archives', True, True, True);
    DelTree(App + '\__pycache__', True, True, True);
    DelTree(App + '\yanky_thumbs', True, True, True);
    DeleteFile(App + '\yanky_library.json');
    DeleteFile(App + '\yanky_archive.json');
    DeleteFile(App + '\yanky_settings.json');
    DeleteFile(App + '\yanky_queue.json');
    DeleteFile(App + '\yanky_cache.json');
    DeleteFile(App + '\yanky.log');
    DeleteFile(App + '\error.log');
    RemoveDir(App);
  end;
end;
