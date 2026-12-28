# One step of xae_crash_check: starts its own XAE, does a little more than the step before, and ends it again.
# Only empty projects in the given folder. No activation, no download, no login. Cases 1-4 use nothing but the calls of
# Beckhoff's own examples; cases 5 and 6 go through the operations of the service.
param([int]$Case, [string]$Dir, [string]$Template, [string]$ProgIds, [string]$Root, [int]$Rest = 15)
$ErrorActionPreference = 'Stop'
$env:TCMCP_OFFLINE = '1'
$text = [IO.File]::ReadAllText((Join-Path $Root 'scripts/xae_worker.ps1'), [Text.Encoding]::UTF8)
. ([scriptblock]::Create($text.Substring(0, $text.IndexOf('# --- main loop ---'))))
function Say([string]$s) { $script:stdout.WriteLine('@@' + $s); $script:stdout.Flush() }
function Args2($h) { return New-Object PSObject -Property $h }
$list = $ProgIds.Split(',')
$name = 'CrashCase' + $Case
$where = Join-Path $Dir $name
try {
    if ($Case -le 4) {
        Say 'STEP 启动 XAE'
        $known = @(Get-Rot $list | ForEach-Object { $_.Pid })
        $dte = $null
        foreach ($pg in $list) {
            $t = [Type]::GetTypeFromProgID($pg)
            if ($t) { $dte = [Activator]::CreateInstance($t); break }
        }
        if (-not $dte) { throw '没有注册 TcXaeShell' }
        $script:dte = $dte; $script:owned = $true
        $dte.UserControl = $true
        $dte.MainWindow.Visible = $true
        Wait-Shell 3000
        $script:xaePid = [TcMcp.Rot]::PidOf([long]$dte.MainWindow.HWnd)
        Say ('PID ' + $script:xaePid)
        if ($Case -ge 2) {
            Say 'STEP 加载 TwinCAT 组件'
            $null = $dte.GetObject('TcAutomationSettings').SilentMode
            Start-Sleep -Seconds 3
        }
        if ($Case -ge 3) {
            Say 'STEP 新建空的 TwinCAT 工程'
            $null = New-Item -ItemType Directory -Path $where -Force
            $dte.Solution.Create($where, $name)
            $project = $dte.Solution.AddFromTemplate($Template, (Join-Path $where $name), $name)
            Start-Sleep -Seconds 5
            $sm = $dte.Solution.Projects.Item(1).Object
            $null = $sm.GetTargetNetId()
        }
        if ($Case -ge 4) {
            Say 'STEP 加入 PLC 子工程'
            $tipc = $sm.LookupTreeItem('TIPC')
            $null = $tipc.CreateChild('PLC1', 0, '', 'Standard PLC Template.plcproj')
            Start-Sleep -Seconds 5
            $dte.Solution.SaveAs((Join-Path $where ($name + '.sln')))
            $dte.ExecuteCommand('File.SaveAll')
        }
    } else {
        Say 'STEP 按服务平常的方式启动 XAE'
        $st = Invoke-Op 'start' (Args2 @{ mode = 'new'; progids = $list; visible = $true })
        Say ('PID ' + $st.pid)
        $script:silentPolicy = 'own'
        if ($Case -eq 5) {
            Say 'STEP 按服务平常的方式新建工程'
            $on = Enter-Silent 'new_project'
            try { $null = Invoke-Op 'new_project' (Args2 @{ dir = $where; name = $name; plc_name = 'PLC1'; templates = @($Template); workspace_root = $Dir }) } finally { Exit-Silent $on }
        } else {
            Say 'STEP 按服务平常的方式打开第 4 步建好的工程'
            $on = Enter-Silent 'open'
            try { $null = Invoke-Op 'open' (Args2 @{ path = (Join-Path $Dir 'CrashCase4\CrashCase4.sln'); workspace_root = $Dir }) } finally { Exit-Silent $on }
        }
    }
    Say 'STEP 什么也不做，观察一会儿'
    Start-Sleep -Seconds $Rest
    $null = $script:dte.Version
    Say 'OK'
    try { if ($script:dte.Solution.IsOpen) { $script:dte.Solution.Close($false) }; $script:dte.UserControl = $false; $script:dte.Quit() } catch { }
} catch {
    Say ('ERROR ' + (Get-HResult $_.Exception) + ' ' + ([string]$_.Exception.Message).Replace("`r", ' ').Replace("`n", ' '))
    exit 1
}
