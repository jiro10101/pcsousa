# 記録アプリを exe にする（Windows で実行）。出力: dist\pcsousa-recorder\pcsousa-recorder.exe
# 事前に:  python -m pip install -r recorder\requirements.txt pyinstaller
# インストーラーも作る場合は、続けて Inno Setup の ISCC.exe で packaging\installer.iss をコンパイルする。
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

python packaging\make_icon.py packaging\app.ico
if ($LASTEXITCODE -ne 0) { throw "アイコンを作れませんでした" }

python -m PyInstaller --noconfirm --clean --windowed `
  --name pcsousa-recorder `
  --icon "$root\packaging\app.ico" `
  --paths "$root\recorder" `
  --collect-all uiautomation `
  --collect-submodules comtypes `
  --hidden-import pynput.keyboard._win32 `
  --hidden-import pynput.mouse._win32 `
  --hidden-import pystray._win32 `
  --add-data "$root\recorder\config.example.yaml;." `
  --distpath dist --workpath build\pyinstaller --specpath build `
  "$root\packaging\pcsousa_recorder.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller が失敗しました" }
Write-Host "できました: dist\pcsousa-recorder\pcsousa-recorder.exe"
