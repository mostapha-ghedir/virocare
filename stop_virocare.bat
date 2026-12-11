@echo off
setlocal
echo Stopping the VIROCARE servers ^(API on 8000, web on 5500^)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and ($_.CommandLine -match 'backend\.main:app' -or $_.CommandLine -match 'http\.server 5500') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo Done. ^(Only VIROCARE processes are stopped; other programs are left alone.^)
pause
endlocal
