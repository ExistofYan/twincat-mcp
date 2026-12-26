@echo off
setlocal DisableDelayedExpansion
echo Test TwinCAT Portable from the Workspace PC
set "TC_HOST="
set /p "TC_HOST=Server IPv4 [192.168.1.10]: "
if not defined TC_HOST set "TC_HOST=192.168.1.10"
set "TC_PORT="
set /p "TC_PORT=Port [8001]: "
if not defined TC_PORT set "TC_PORT=8001"
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $ip=[ipaddress]::Parse($env:TC_HOST); $port=[int]$env:TC_PORT; if ($ip.AddressFamily -ne 'InterNetwork' -or $port -lt 1024 -or $port -gt 65535) {throw 'Invalid IP/port'}; $url='http://'+$ip.IPAddressToString+':'+$port+'/mcp'; Write-Host $url; function Invoke-TwinCATProbe($id,$op,$p) { $body=@{jsonrpc='2.0';method=$op;params=$p}; if ($null -ne $id) {$body.id=$id}; $r=Invoke-RestMethod -Uri $url -Method Post -ContentType 'application/json' -Headers @{Accept='application/json, text/event-stream'} -Body (ConvertTo-Json -InputObject $body -Depth 8 -Compress) -TimeoutSec 8 -MaximumRedirection 0; if ($r.error) {throw $r.error.message}; return $r.result }; $init=Invoke-TwinCATProbe 1 'initialize' @{protocolVersion='2025-03-26';capabilities=@{};clientInfo=@{name='windows-probe';version='1'}}; if ($init.serverInfo.name -ne 'twincat-portable') {throw 'Unexpected server. Stop old server_http.py and start the portable server.'}; Write-Host 'Initialize OK'; Invoke-TwinCATProbe $null 'notifications/initialized' @{}; $list=Invoke-TwinCATProbe 2 'tools/list' @{}; Write-Host 'Tools:' $list.tools.Count; $list.tools.name; $r=Invoke-TwinCATProbe 3 'tools/call' @{name='server_status';arguments=@{}}; if ($r.isError -or !$r.content) {throw 'Status check failed'}; Write-Host $r.content[0].text; Write-Host 'MCP OK'"
set "rc=%errorlevel%"
pause
exit /b %rc%
