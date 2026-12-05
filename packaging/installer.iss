; pcsousa 記録アプリのインストーラー（Inno Setup 6）。管理者権限は不要で、ユーザーごとに入れる。
; 事前に packaging\build_windows.ps1 で dist\pcsousa-recorder\ を作っておく。
;   ISCC.exe packaging\installer.iss          （バージョンは環境変数 PCSOUSA_VERSION、無ければ 0.0.0-dev）

#define AppVersion GetEnv("PCSOUSA_VERSION")
#if AppVersion == ""
  #define AppVersion "0.0.0-dev"
#endif

[Setup]
AppId={{6F3C2A0E-6B1D-4C59-9A77-2D2F1E5B8C41}
AppName=pcsousa 記録アプリ
AppVersion={#AppVersion}
AppPublisher=pcsousa
AppPublisherURL=https://github.com/jiro10101/pcsousa
DefaultDirName={localappdata}\Programs\pcsousa
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=pcsousa-recorder-setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\pcsousa-recorder.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Files]
Source: "..\dist\pcsousa-recorder\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\recorder\chrome-extension\*"; DestDir: "{app}\chrome-extension"; Flags: recursesubdirs ignoreversion
Source: "..\docs\PRIVACY.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; ログオン時に起動（見張りプロセスとして動き、異常終了しても自動で再起動する）
Name: "{userstartup}\pcsousa 記録アプリ"; Filename: "{app}\pcsousa-recorder.exe"
Name: "{userprograms}\pcsousa\pcsousa 記録アプリ"; Filename: "{app}\pcsousa-recorder.exe"
Name: "{userprograms}\pcsousa\Chrome 拡張のフォルダ"; Filename: "{app}\chrome-extension"
Name: "{userprograms}\pcsousa\アンインストール"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\pcsousa-recorder.exe"; Description: "今すぐ記録アプリを起動する（初回は説明と同意の画面が出ます）"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM pcsousa-recorder.exe"; Flags: runhidden; RunOnceId: "StopRecorder"

[Messages]
japanese.FinishedLabel=インストールが終わりました。記録したデータは %LOCALAPPDATA%\PCRecorder に暗号化して保存され、アンインストールしても残ります（不要なら手で削除してください）。
