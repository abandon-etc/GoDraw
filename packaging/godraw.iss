; The installer of GoDraw (F25). packaging/build.py builds it with ISCC of
; Inno Setup 7, after PyInstaller, and gives Version, Source and Icon. The
; tests give the others too, so that they never touch what a real GoDraw
; installed.

#ifndef Version
  #error Version is given by build.py
#endif
#ifndef Source
  #error Source, the folder that PyInstaller built, is given by build.py
#endif
#ifndef Icon
  #error Icon is given by build.py
#endif
#ifndef AppId
  #define AppId "{{A261C1BD-1D6E-4668-A093-53A70DE94719}"
#endif
#ifndef Name
  #define Name "GoDraw"
#endif
; What GoDraw holds while it runs (godraw/running.py).
#ifndef Mutex
  #define Mutex "GoDraw-running"
#endif
; What GoDraw writes for starting with Windows (godraw/autostart.py).
#ifndef RunKey
  #define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
#endif
#ifndef RunName
  #define RunName "GoDraw"
#endif
; Where the shortcut in the Start menu goes.
#ifndef Programs
  #define Programs "{autoprograms}"
#endif
; Where GoDraw is installed unless the user chooses another folder, or it was
; installed before. The tests give a folder of their own: whatever goes wrong
; there, their installer never reaches a GoDraw of the user.
#ifndef DefaultDir
  #define DefaultDir "{localappdata}\GoDraw\app"
#endif

[Setup]
AppId={#AppId}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=abandon-etc
AppPublisherURL=https://github.com/abandon-etc/GoDraw
; For the current user only, without the rights of an administrator.
PrivilegesRequired=lowest
; Beside the records, which are always in %LOCALAPPDATA%\GoDraw. The user
; can choose another folder; an update uses the one of before.
DefaultDirName={#DefaultDir}
DisableDirPage=no
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
; GoDraw is never closed by the installer, which could lose time that is
; being recorded. The user is asked to quit it.
AppMutex={#Mutex}
CloseApplications=no
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\GoDraw.exe
UninstallDisplayName={#Name}
OutputBaseFilename=GoDraw-Setup-{#Version}
WizardStyle=modern
SolidCompression=yes
; In the language of Windows, if it is one of these.
ShowLanguageDialog=auto
LanguageDetectionMethod=uilanguage

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[Messages]
en.ConfirmUninstall=Uninstall %1?
en.UninstalledAll=%1 was uninstalled
en.UninstalledMost=%1 was uninstalled%n%nSome files couldn't be deleted. Please delete them yourself
zh.ConfirmUninstall=卸载 %1？
zh.UninstalledAll=%1 已卸载
zh.UninstalledMost=%1 已卸载%n%n部分文件无法删除，请手动删除
ja.ConfirmUninstall=%1 をアンインストールしますか？
ja.UninstalledAll=%1 をアンインストールしました
ja.UninstalledMost=%1 をアンインストールしました%n%n一部のファイルを削除できませんでした。手動で削除してください

[CustomMessages]
en.StartMenuIcon=Create a &Start menu shortcut
en.KeepRecords=Keep the records, settings and automatic backups?
en.Keep=Keep
en.Recycle=Move to Recycle Bin
en.RecycleFailed=Couldn't move to the Recycle Bin%n%nThe files may be in use by another program. They are still in: %1
zh.StartMenuIcon=创建开始菜单快捷方式(&S)
zh.KeepRecords=保留记录、设置和自动备份？
zh.Keep=保留
zh.Recycle=移到回收站
zh.RecycleFailed=移到回收站失败%n%n文件可能被其他程序占用，仍在：%1
ja.StartMenuIcon=スタートメニューにショートカットを作成する(&S)
ja.KeepRecords=記録、設定、自動バックアップを残しますか？
ja.Keep=残す
ja.Recycle=ごみ箱に移動
ja.RecycleFailed=ごみ箱に移動できませんでした%n%nファイルがほかのプログラムで使用中かもしれません。保存場所：%1

[Tasks]
Name: "startmenu"; Description: "{cm:StartMenuIcon}"
Name: "desktop"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; What an older version had, which this one may not have. Never anything
; else, also if the folder is the one of the records.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Not when GoDraw updates itself: the user may have removed them since.
Name: "{#Programs}\{#Name}"; Filename: "{app}\GoDraw.exe"; AppUserModelID: "GoDraw"; Tasks: startmenu; Check: not Updating
Name: "{autodesktop}\{#Name}"; Filename: "{app}\GoDraw.exe"; AppUserModelID: "GoDraw"; Tasks: desktop; Check: not Updating

[Run]
Filename: "{app}\GoDraw.exe"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent
; A GoDraw that updates itself is opened again.
Filename: "{app}\GoDraw.exe"; Flags: nowait; Check: Updating

[Code]
var
  // What to do with the records: keep or discard them. GoDraw says it when it
  // starts the uninstaller. It is empty if Windows or something else does.
  Records: String;
  RecycleFailed: Boolean;

// GoDraw starts this just before it ends. If it does not end within 10
// seconds, the user is asked to quit it, like without this.
procedure WaitForGoDraw;
var
  Tries: Integer;
begin
  Tries := 0;
  while CheckForMutexes('{#Mutex}') and (Tries < 100) do
  begin
    Sleep(100);
    Tries := Tries + 1;
  end;
end;

// Whether a GoDraw runs this to update itself (godraw/updates.py). Nothing
// is asked then.
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:update}') <> '';
end;

function InitializeSetup: Boolean;
begin
  if Updating then
    WaitForGoDraw;
  Result := True;
end;

function InitializeUninstall: Boolean;
begin
  Records := ExpandConstant('{param:records}');
  if Records <> '' then
    WaitForGoDraw;
  Result := True;
end;

// Only asked if the user is here and GoDraw has not asked it. Otherwise, the
// records are kept.
procedure AskForRecords;
var
  Labels: TArrayOfString;
begin
  if (Records <> '') or UninstallSilent then
    exit;
  Labels := [CustomMessage('Keep'), CustomMessage('Recycle')];
  if TaskDialogMsgBox(CustomMessage('KeepRecords'), '', mbConfirmation, MB_YESNO, Labels, 0) = IDNO then
    Records := 'discard';
end;

// GoDraw does this itself, because it knows its files. Before it is deleted.
procedure DiscardRecords;
var
  Code: Integer;
begin
  if Records = 'discard' then
    RecycleFailed := not Exec(ExpandConstant('{app}\GoDraw.exe'), '--discard-records', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) or (Code <> 0);
end;

// Starting with Windows goes with this GoDraw, but not with another one,
// such as a copy that the user runs from elsewhere.
procedure StopStartingWithWindows;
var
  Command: String;
begin
  if RegQueryStringValue(HKCU, '{#RunKey}', '{#RunName}', Command) then
    if Pos(AnsiLowercase(ExpandConstant('{app}\GoDraw.exe')), AnsiLowercase(Command)) > 0 then
      RegDeleteValue(HKCU, '{#RunKey}', '{#RunName}');
end;

// GoDraw cannot remove its folder while the program is in it. This does, if
// nothing else is left there.
procedure RemoveFolderOfRecords;
begin
  if Records = 'discard' then
    RemoveDir(GetEnv('LOCALAPPDATA') + '\GoDraw');
end;

procedure TellIfRecycleFailed;
begin
  if RecycleFailed then
    // Where GoDraw looks for them.
    SuppressibleMsgBox(FmtMessage(CustomMessage('RecycleFailed'), [GetEnv('LOCALAPPDATA') + '\GoDraw']), mbError, MB_OK, IDOK);
end;

procedure TellTheEnd;
begin
  // Windows says this itself, but not when GoDraw started this.
  if UninstallSilent and (Records <> '') then
    SuppressibleMsgBox(FmtMessage(SetupMessage(msgUninstalledAll), ['{#Name}']), mbInformation, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  case CurUninstallStep of
    // After the question whether to uninstall it at all.
    usAppMutexCheck:
      AskForRecords;
    usUninstall:
      begin
        DiscardRecords;
        StopStartingWithWindows;
      end;
    // Before it says that GoDraw was uninstalled.
    usPostUninstall:
      begin
        RemoveFolderOfRecords;
        TellIfRecycleFailed;
      end;
    usDone:
      TellTheEnd;
  end;
end;
