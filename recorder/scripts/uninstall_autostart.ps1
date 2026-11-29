# 自動起動の登録を外す（記録データは消さない）
Stop-ScheduledTask -TaskName "PCRecorder" -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "PCRecorder" -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "自動起動を解除しました。データは $env:LOCALAPPDATA\PCRecorder に残っています。"
