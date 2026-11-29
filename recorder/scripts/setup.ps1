# 初回セットアップ: 仮想環境の作成と依存パッケージのインストール
# 使い方（PowerShell、プロジェクトのフォルダで）:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    # py ランチャーが無い環境（Microsoft Store 版 Python など）では python を使う
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
    else { python -m venv .venv }
    if (-not (Test-Path ".venv\Scripts\python.exe")) { throw "仮想環境を作れませんでした（Python 3.11以上が必要です）" }
}
& .venv\Scripts\python.exe -m pip install --upgrade pip
& .venv\Scripts\python.exe -m pip install -r requirements.txt

$dataDir = Join-Path $env:LOCALAPPDATA "PCRecorder"
New-Item -ItemType Directory -Force $dataDir | Out-Null
if (-not (Test-Path (Join-Path $dataDir "config.yaml"))) {
    Copy-Item config.example.yaml (Join-Path $dataDir "config.yaml")
    Write-Host "設定ファイルを作成しました: $dataDir\config.yaml"
}
Write-Host "セットアップ完了。試運転:  .venv\Scripts\python.exe -m recorder --no-tray"
