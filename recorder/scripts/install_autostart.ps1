# ログオン時に自動起動するタスクを登録する（F-REC-00）。管理者権限は不要。
# 見張りプロセス（recorder.supervisor）経由で起動するので、異常終了しても自動で再起動する。
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "先に scripts\setup.ps1 を実行してください" }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-m recorder.supervisor" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "PCRecorder" -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "登録しました。今すぐ開始するには:  Start-ScheduledTask -TaskName PCRecorder"
