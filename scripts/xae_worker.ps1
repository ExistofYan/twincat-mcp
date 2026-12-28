# TwinCAT MCP - XAE automation worker (Windows PowerShell 5.1, TwinCAT 3.1.4024 / 4026)
# Started by server/lib/xae_bridge.py. Reads one JSON request per line from stdin and
# answers one line prefixed with @@TCX@@. Only the fixed operations below exist; no
# script text, file content or command line is ever accepted from the client.
$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
# Explicit UTF-8 streams: independent of the console code page and of whether a console exists.
$script:stdout = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $utf8)
$script:stdout.AutoFlush = $true
$script:stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
$MARK = '@@TCX@@'
$script:filterError = $null
# Offline engineering mode is the default. Only an explicit 0 from the server turns it off.
$script:offline = ($env:TCMCP_OFFLINE -ne '0')
$script:cache = $env:TCMCP_CACHE
# Silent mode (no message boxes) only while one of our operations runs: own = only in an XAE this service started, all, off.
$script:silentPolicy = $env:TCMCP_SILENT
if (@('own', 'all', 'off') -notcontains $script:silentPolicy) { $script:silentPolicy = 'own' }

# COM message filter: retries calls that XAE rejects while busy (RPC_E_CALL_REJECTED).
# LimitMs is set per operation, so a read does not wait minutes behind a dialog.
$nativeSource = @'
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
namespace TcMcp {
  [ComImport, Guid("00000016-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IOleMessageFilter {
    [PreserveSig] int HandleInComingCall(int dwCallType, IntPtr hTaskCaller, int dwTickCount, IntPtr lpInterfaceInfo);
    [PreserveSig] int RetryRejectedCall(IntPtr hTaskCallee, int dwTickCount, int dwRejectType);
    [PreserveSig] int MessagePending(IntPtr hTaskCallee, int dwTickCount, int dwPendingType);
  }
  public class MessageFilter : IOleMessageFilter {
    public static int LimitMs = 20000;
    public static int Retries = 0;
    [DllImport("Ole32.dll")]
    private static extern int CoRegisterMessageFilter(IOleMessageFilter newFilter, out IOleMessageFilter oldFilter);
    public static void Register() { IOleMessageFilter old; CoRegisterMessageFilter(new MessageFilter(), out old); }
    public static void Revoke() { IOleMessageFilter old; CoRegisterMessageFilter(null, out old); }
    int IOleMessageFilter.HandleInComingCall(int a, IntPtr b, int c, IntPtr d) { return 0; }
    int IOleMessageFilter.RetryRejectedCall(IntPtr a, int tick, int type) { if (type == 2 && tick < LimitMs) { Retries++; return 150; } return -1; }
    int IOleMessageFilter.MessagePending(IntPtr a, int b, int c) { return 2; }
  }
  public class RotEntry { public int Pid; public string Name; public object Dte; }
  public static class Rot {
    [DllImport("ole32.dll")] private static extern int GetRunningObjectTable(int r, out IRunningObjectTable t);
    [DllImport("ole32.dll")] private static extern int CreateBindCtx(int r, out IBindCtx c);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    public static int PidOf(long hwnd) { int p; GetWindowThreadProcessId(new IntPtr(hwnd), out p); return p; }
    public static int ParsePid(string name, string[] progids) {
      if (name == null) return 0;
      string n = name.TrimStart('!');
      foreach (string p in progids) {
        if (!n.StartsWith(p + ":", StringComparison.OrdinalIgnoreCase)) continue;
        int pid;
        return int.TryParse(n.Substring(p.Length + 1), NumberStyles.None, CultureInfo.InvariantCulture, out pid) ? pid : 0;
      }
      return 0;
    }
    public static RotEntry[] List(string[] progids, int[] skip) {
      List<RotEntry> found = new List<RotEntry>();
      IRunningObjectTable t; IBindCtx ctx; IEnumMoniker e;
      Marshal.ThrowExceptionForHR(GetRunningObjectTable(0, out t));
      Marshal.ThrowExceptionForHR(CreateBindCtx(0, out ctx));
      t.EnumRunning(out e);
      IMoniker[] m = new IMoniker[1];
      while (e.Next(1, m, IntPtr.Zero) == 0) {
        string name;
        try { m[0].GetDisplayName(ctx, null, out name); } catch { continue; }
        int pid = ParsePid(name, progids);
        if (pid == 0 || Array.IndexOf(skip, pid) >= 0 || found.Exists(delegate(RotEntry x) { return x.Pid == pid; })) continue;
        object o = null;
        try { t.GetObject(m[0], out o); } catch { }
        found.Add(new RotEntry { Pid = pid, Name = name, Dte = o });
      }
      return found.ToArray();
    }
  }
}
'@

function Get-CachePath([string]$name, [string]$text) {
    if (-not $script:cache) { return $null }
    $sha = [Security.Cryptography.SHA256]::Create()
    $hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text))).Replace('-', '').Substring(0, 24)
    return (Join-Path $script:cache ($name + '_' + $PSVersionTable.PSVersion.Major + '_' + $hash + '.dll'))
}

# Compile once and keep the assembly. Compiling at every worker start took most of its start time.
function Add-Compiled([string]$name, [string]$code, [string[]]$refs) {
    $file = Get-CachePath $name ($code + '|' + ($refs -join '|'))
    if ($file -and (Test-Path -LiteralPath $file)) {
        try { $null = [Reflection.Assembly]::LoadFrom($file); return } catch { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue }
    }
    $p = @{ TypeDefinition = $code; Language = 'CSharp' }
    if ($refs) { $p.ReferencedAssemblies = $refs }
    if ($file) {
        try {
            $null = New-Item -ItemType Directory -Path $script:cache -Force
            Add-Type @p -OutputAssembly $file -OutputType Library
            $null = [Reflection.Assembly]::LoadFrom($file)
            return
        } catch { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue }
    }
    Add-Type @p
}

try {
    Add-Compiled 'native' $nativeSource @()
    [TcMcp.MessageFilter]::Register()
} catch {
    $script:filterError = $_.Exception.Message
}

function Set-RetryLimit([int]$ms) { if (-not $script:filterError) { [TcMcp.MessageFilter]::LimitMs = $ms } }

$script:xaePid = 0
$script:dte = $null
$script:owned = $false
$script:sm = $null
$script:tcProject = $null
$script:progid = $null
$script:autoSettings = $null
$script:silentFails = 0
$script:silentProblem = $null
$script:xmlError = $null

function Fail([string]$code, [string]$msg, [string]$hint) {
    throw (New-Object System.Exception ($code + '|' + $msg + '|' + $hint))
}

function Send($obj) {
    $json = ConvertTo-Json -InputObject $obj -Compress -Depth 24
    $script:stdout.WriteLine($MARK + $json)
    $script:stdout.Flush()
}

function Send-Progress([string]$text) { if ($null -ne $script:reqId) { Send @{ id = $script:reqId; progress = $text } } }

function Need-Dte {
    if (-not $script:dte) { Fail 'XAE_NOT_STARTED' 'XAE 尚未启动' '先调用 xae_start' }
    try { $null = $script:dte.Version }
    catch {
        $hr = 0
        $x = $_.Exception
        while ($x.InnerException) { $x = $x.InnerException }
        try { $hr = $x.HResult } catch { }
        # Busy is not lost: keep the connection. 0x80010001 rejected, 0x8001010A retry later.
        if ($hr -eq -2147418111 -or $hr -eq -2147417846) {
            Fail 'XAE_BUSY' 'XAE 正忙或有对话框打开' '到离线机处理 XAE 中的对话框后重试；连接仍保留'
        }
        $script:dte = $null; $script:sm = $null; $script:xaePid = 0
        Fail 'XAE_NOT_STARTED' 'XAE 已被关闭或失去连接' '再调用 xae_start（会优先复用已打开的 XAE）'
    }
}

$UNLOADED = '{67294A52-A4F0-11D2-AA88-00C04F688DDE}'       # what EnvDTE gives as the kind of a project that is not loaded
$LOAD_ERROR = '(?i)未将对象引用设置到对象的实例|Object reference not set to an instance|Objektverweis wurde nicht auf eine Objektinstanz'
$script:SETTLE_MS = 1000; $script:LOOK_S = 3; $script:SURE_S = 12
$script:CALM_S = 0.5; $script:CALM_GENTLE_S = 5      # after opening: no question to the TwinCAT project before that; it may still be building itself up

# A new XAE answers before all of its packages are loaded. Wait until it has answered several times in a row.
function Wait-Shell([int]$rest_ms) {
    $w = [Diagnostics.Stopwatch]::StartNew()
    $good = 0
    while ($good -lt 3 -and $w.Elapsed.TotalSeconds -lt 60) {
        try { $null = $script:dte.Version; $null = $script:dte.Solution.IsOpen; $good++ } catch { $good = 0 }
        Start-Sleep -Milliseconds 300
    }
    if ($rest_ms) { Start-Sleep -Milliseconds $rest_ms }
}

function Get-HResult($e) {
    while ($e.InnerException) { $e = $e.InnerException }
    try { return ('0x{0:X8}' -f $e.HResult) } catch { return '' }
}
$LOST = @('0x800706BA', '0x800706BE', '0x80010108', '0x800401FD')
function Test-Lost($e) { return (($LOST -contains (Get-HResult $e)) -or (Test-XaeGone)) }

function Find-SysManager {
    $script:sm = $null
    $script:tcProject = $null
    try { if (-not $script:dte.Solution.IsOpen) { return } } catch { return }
    # A project that is not loaded is left alone: asking it for its object while XAE is still loading it disturbs the loading.
    $n = 0
    try { $projs = $script:dte.Solution.Projects; $n = [int]$projs.Count } catch { return }
    for ($i = 1; $i -le $n; $i++) {
        try {
            $p = $projs.Item($i)
            $kind = ''
            try { $kind = [string]$p.Kind } catch { }
            if ($kind -eq $UNLOADED) { continue }
            $o = $p.Object
            $null = $o.GetTargetNetId()
            $script:sm = $o
            $script:tcProject = $p
            return
        } catch { }
    }
}

function Get-ProjectStates {
    $l = New-Object System.Collections.ArrayList
    $n = 0
    try { $projs = $script:dte.Solution.Projects; $n = [int]$projs.Count } catch { return ,$l.ToArray() }
    for ($i = 1; $i -le $n; $i++) {
        $h = @{ name = ''; kind = ''; unloaded = $false }
        try { $p = $projs.Item($i); $h.name = [string]$p.Name; $h.kind = [string]$p.Kind } catch { }
        $h.unloaded = ($h.kind -eq $UNLOADED)
        [void]$l.Add($h)
    }
    return ,$l.ToArray()
}

# Wait until the TwinCAT project answers. Ends early when it is clear that it will not: state is loaded, unloaded, error, empty or timeout.
function Wait-Project($was, [int]$seconds, [bool]$gentle = $false) {
    $w = [Diagnostics.Stopwatch]::StartNew()
    $r = @{ state = 'timeout'; projects = @(); output = '' }
    $bad = $null; $since = 0; $grew = 0; $look = 0; $say = 10; $pause = $(if ($gentle) { 1000 } else { 250 })
    $script:sm = $null; $script:tcProject = $null
    Start-Sleep -Milliseconds ([int](1000 * $(if ($gentle) { $script:CALM_GENTLE_S } else { $script:CALM_S })))
    while ($true) {
        Find-SysManager
        if (-not $script:sm -and (Test-XaeGone)) { Fail 'XAE_DIED' 'XAE 在加载工程时退出' '' }
        if ($script:sm) { $r.state = 'loaded'; break }
        $t = $w.Elapsed.TotalSeconds
        if ($t -ge $look) {
            $look = $t + $script:LOOK_S
            $r.projects = Get-ProjectStates
            try { $now = (Get-NewOutput $was $true).text; if ($now -ne $r.output) { $r.output = $now; $grew = $t } } catch { }
            $why = $null
            if (@($r.projects | Where-Object { $_.unloaded }).Count) { $why = 'unloaded' }
            elseif ($r.output -match $LOAD_ERROR) { $why = 'error' }
            elseif ($r.projects.Count -eq 0) { $why = 'empty' }
            # The same finding must stand for a while: during loading a project is shown as unloaded for a moment.
            if ($why -ne $bad) { $bad = $why; $since = $t }
            if ($why -eq 'error' -and $grew -gt $since) { $since = $grew }      # XAE still writes: it is still at work
            if ($why -and ($t - $since) -ge $(if ($why -eq 'unloaded') { $script:SURE_S } else { 2 * $script:SURE_S })) { $r.state = $why; break }
        }
        if ($t -ge $seconds) { break }
        if ($t -ge $say) { Send-Progress ('等待 TwinCAT 工程加载，已 ' + [int]$t + ' 秒'); $say = $t + 10 }
        Start-Sleep -Milliseconds $pause
        if ($pause -lt 1000) { $pause += 250 }
    }
    $r.seconds = [int]$w.Elapsed.TotalSeconds
    if ($r.output.Length -gt 4000) { $r.output = $r.output.Substring($r.output.Length - 4000) }
    return $r
}

# The command "Reload Project" for every project that XAE shows as not loaded. Returns $null or what went wrong.
function Reload-Projects {
    try {
        $names = @(Get-ProjectStates | Where-Object { $_.unloaded } | ForEach-Object { $_.name })
        $win = $script:dte.Windows.Item('{3AE79031-E1BC-11D0-8F78-00A0C9110057}')
        $win.Activate()
        $top = $win.Object.UIHierarchyItems.Item(1).UIHierarchyItems
        for ($i = 1; $i -le $top.Count; $i++) {
            $x = $top.Item($i)
            $title = [string]$x.Name
            if (@($names | Where-Object { $title -eq $_ -or $title.StartsWith($_ + ' ') }).Count) { $x.Select(1); $script:dte.ExecuteCommand('Project.ReloadProject') }
        }
        return $null
    } catch { return [string]$_.Exception.Message }
}

function Need-Sm {
    Need-Dte
    if (-not $script:sm) { Find-SysManager }
    if (-not $script:sm) { Fail 'NO_SOLUTION' '尚未打开 TwinCAT 工程' '先调用 xae_open 打开工作区中的 .sln' }
}

function Lookup([string]$path) {
    # Tree items can be enumerated (they list their children). Without the comma PowerShell would return the children
    # instead of the item, and nothing at all for an item without children, such as a task.
    $it = $null
    try { $it = $script:sm.LookupTreeItem($path) } catch { $it = $null }
    if ($null -ne $it) { return ,$it }
    Fail 'OBJECT_NOT_FOUND' ('树节点不存在：' + $path) '常用根节点：TIPC(PLC) TIID(IO 设备) TIRC(实时) TIRT(任务) TINC(NC)；用 xae_tree 浏览'
}

function Get-Plcs {
    $list = New-Object System.Collections.ArrayList
    try { $tipc = $script:sm.LookupTreeItem('TIPC') } catch { return ,$list.ToArray() }
    for ($i = 1; $i -le $tipc.ChildCount; $i++) {
        $c = $tipc.Child($i)
        $name = [string]$c.Name
        $nested = $null
        for ($j = 1; $j -le $c.ChildCount; $j++) {
            $n = [string]$c.Child($j).Name
            if ($n -like '* Project') { $nested = 'TIPC^' + $name + '^' + $n; break }
        }
        # The IEC project is not always listed among the children; it can still be looked up by its name.
        if (-not $nested) {
            $guess = 'TIPC^' + $name + '^' + $name + ' Project'
            try { if ($null -ne $script:sm.LookupTreeItem($guess)) { $nested = $guess } } catch { }
        }
        if (-not $nested -and (Use-Helper 'HNested' 'public static string Run(object it) { return ((ITcProjectRoot)it).NestedProject.PathName; }')) {
            try { $nested = [string][TcMcp.HNested]::Run($c) } catch { }
        }
        [void]$list.Add(@{ name = $name; path = 'TIPC^' + $name; project_path = $nested })
    }
    return ,$list.ToArray()
}

function Forget-Xae {
    $script:dte = $null; $script:sm = $null; $script:xaePid = 0; $script:autoSettings = $null; $script:vsReady = $null
}
function Test-XaeGone {
    # The COM reference stays usable-looking after XAE has crashed. Only the process tells.
    if (-not $script:dte -or -not $script:xaePid) { return $false }
    try { $p = [Diagnostics.Process]::GetProcessById([int]$script:xaePid); $gone = $p.HasExited; $p.Dispose(); return [bool]$gone }
    catch [ArgumentException] { return $true }
    catch { return $false }
}

function Get-Status {
    $h = @{ worker_pid = $PID; started = [bool]$script:dte; owned = $script:owned; progid = $script:progid; pid = $script:xaePid; offline = $script:offline;
            message_filter = (-not $script:filterError) }
    if ($script:filterError) { $h.message_filter_error = $script:filterError }
    if ($script:dte) {
        try { $h.xae_version = [string]$script:dte.Version } catch { }
        try { $h.solution_open = [bool]$script:dte.Solution.IsOpen; $h.solution = [string]$script:dte.Solution.FullName } catch { }
        if ($script:sm) { try { $null = $script:sm.GetTargetNetId() } catch { $script:sm = $null } }      # its project was unloaded or loaded again
        if (-not $script:sm) { Find-SysManager }
        if ($h.solution_open) { $h.project_loaded = [bool]$script:sm }
        if ($script:sm) {
            try { $h.target = [string]$script:sm.GetTargetNetId() } catch { }
            try { $h.twincat_started = [bool]$script:sm.IsTwinCATStarted() } catch { }
            $h.plcs = Get-Plcs
        }
    }
    return $h
}

# ErrorList and OutputWindow belong to DTE2. PowerShell only sees DTE and gets $null for them without an error, so the
# answers looked empty. A small typed class makes the cast; the window objects are the second way.
$vsSource = @'
using System; using System.Collections.Generic; using EnvDTE; using EnvDTE80;
namespace TcMcp { public static class VsTool {
  static DTE2 D(object o) { DTE2 d = o as DTE2; if (d == null) throw new InvalidCastException("DTE2 not available"); return d; }
  public static object ErrorList(object o) { return D(o).ToolWindows.ErrorList; }
  public static string Hwnd(object o) { return Convert.ToString(D(o).MainWindow.HWnd); }
  public static void ShowAll(object o) { ErrorList e = D(o).ToolWindows.ErrorList; e.ShowErrors = true; e.ShowWarnings = true; e.ShowMessages = true; }
  public static string[][] Errors(object o) {
    List<string[]> r = new List<string[]>(); ErrorItems l = D(o).ToolWindows.ErrorList.ErrorItems;
    for (int i = 1; i <= l.Count; i++) {
      ErrorItem e = l.Item(i); string f = "", n = "", p = "";
      try { f = e.FileName; } catch { } try { n = e.Line.ToString(); } catch { } try { p = e.Project; } catch { }
      r.Add(new string[] { ((int)e.ErrorLevel).ToString(), e.Description, f, n, p });
    } return r.ToArray(); }
  public static void Clear(object o, string guid) {
    foreach (OutputWindowPane p in D(o).ToolWindows.OutputWindow.OutputWindowPanes) { if (string.Equals(p.Guid, guid, StringComparison.OrdinalIgnoreCase)) p.Clear(); } }
  public static string[][] Panes(object o) {
    List<string[]> r = new List<string[]>();
    foreach (OutputWindowPane p in D(o).ToolWindows.OutputWindow.OutputWindowPanes) {
      string n = "", g = "", t = "", x = "";
      try { n = p.Name; } catch { } try { g = p.Guid; } catch { }
      try { TextDocument d = p.TextDocument; t = d.StartPoint.CreateEditPoint().GetText(d.EndPoint); } catch (Exception e) { x = e.Message; }
      r.Add(new string[] { n, g, t, x });
    } return r.ToArray(); }
} }
'@
$script:vsReady = $null
$script:vsProblem = $null
function Use-Vs {
    # A failure is remembered only for the XAE it was seen with: its folder is where the assemblies are.
    if ($script:vsReady -or ($null -ne $script:vsReady -and $script:vsFor -eq $script:xaePid)) { return $script:vsReady }
    $script:vsFor = $script:xaePid
    $script:vsReady = $false
    try {
        $dirs = New-Object System.Collections.ArrayList
        if ($script:xaePid) { try { [void]$dirs.Add((Join-Path (Split-Path -Parent (Get-Process -Id $script:xaePid).Path) 'PublicAssemblies')) } catch { } }
        foreach ($b in ${env:ProgramFiles(x86)}, $env:ProgramFiles) { if ($b) { [void]$dirs.Add((Join-Path $b 'Beckhoff\TcXaeShell\Common7\IDE\PublicAssemblies')) } }
        $refs = @()
        foreach ($d in $dirs) {
            if (-not (Test-Path -LiteralPath (Join-Path $d 'EnvDTE80.dll'))) { continue }
            foreach ($f in 'EnvDTE.dll', 'EnvDTE80.dll', 'Microsoft.VisualStudio.Interop.dll') {
                $x = Join-Path $d $f
                if (Test-Path -LiteralPath $x) { $null = [Reflection.Assembly]::LoadFrom($x); $refs += $x }
            }
            break
        }
        if (-not $refs.Count) {
            foreach ($f in 'EnvDTE', 'EnvDTE80') { $m = [Reflection.Assembly]::LoadWithPartialName($f); if ($m) { $refs += $m.Location } }
        }
        if (-not $refs.Count) { throw 'EnvDTE80.dll 未找到' }
        Add-Compiled 'vstool' $vsSource $refs
        $script:vsReady = $true
    } catch { $script:vsProblem = $_.Exception.Message }
    return $script:vsReady
}

function Get-ToolObject([string]$name, [string]$kind) {
    $o = $null
    try { $o = $script:dte.ToolWindows.$name } catch { }
    if ($null -eq $o) { try { $o = $script:dte.Windows.Item($kind).Object } catch { } }
    return ,$o
}

function Read-ErrorList {
    # Rows of level, text, file, line, project. $null when the list cannot be reached: that is not an empty list.
    $rows = New-Object System.Collections.ArrayList
    if (Use-Vs) {
        try { [TcMcp.VsTool]::ShowAll($script:dte) } catch { }
        try { foreach ($r in [TcMcp.VsTool]::Errors($script:dte)) { [void]$rows.Add($r) }; return ,$rows.ToArray() } catch { $script:vsProblem = $_.Exception.Message }
    }
    # View.ErrorList is not executed: it moved the focus at every call.
    $el = Get-ToolObject 'ErrorList' '{D78612C7-9962-4B83-95D9-268046DAD23A}'
    if ($null -eq $el) { return $null }
    try { $el.ShowErrors = $true; $el.ShowWarnings = $true; $el.ShowMessages = $true } catch { }
    $items = $el.ErrorItems
    if ($null -eq $items) { return $null }
    for ($i = 1; $i -le [int]$items.Count; $i++) {
        $e = $items.Item($i)
        $f = ''; $n = ''; $p = ''
        try { $f = [string]$e.FileName } catch { }
        try { $n = [string]$e.Line } catch { }
        try { $p = [string]$e.Project } catch { }
        [void]$rows.Add(@([string][int]$e.ErrorLevel, [string]$e.Description, $f, $n, $p))
    }
    return ,$rows.ToArray()
}

function Get-Errors([int]$max, [string]$level = '', [string]$text = '') {
    if ($max -le 0) { $max = 100 }
    $all = Read-ErrorList
    $readable = ($null -ne $all)
    $all = @($all | Where-Object { $null -ne $_ })
    # Filter first, then errors before warnings before messages, then cut: many warnings can never hide an error.
    $rows = @{ error = (New-Object System.Collections.ArrayList); warning = (New-Object System.Collections.ArrayList); message = (New-Object System.Collections.ArrayList) }
    $cnt = @{ error = 0; warning = 0; message = 0 }
    $matched = 0
    foreach ($e in $all) {
        $lvl = 'message'
        if ($e[0] -eq '4') { $lvl = 'error' } elseif ($e[0] -eq '2') { $lvl = 'warning' }
        $cnt[$lvl] = $cnt[$lvl] + 1
        if ($level -and $lvl -ne $level) { continue }
        if ($text -and ([string]$e[1] + "`n" + [string]$e[2]).IndexOf($text, [StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
        $matched++
        if ($rows[$lvl].Count -lt $max) {
            $line = 0
            $null = [int]::TryParse([string]$e[3], [ref]$line)
            [void]$rows[$lvl].Add(@{ level = $lvl; text = [string]$e[1]; file = [string]$e[2]; line = $line; project = [string]$e[4] })
        }
    }
    $list = New-Object System.Collections.ArrayList
    foreach ($k in 'error', 'warning', 'message') { foreach ($row in $rows[$k]) { if ($list.Count -lt $max) { [void]$list.Add($row) } } }
    $h = @{ total = $all.Count; counts = $cnt; matched = $matched; truncated = ($matched -gt $list.Count); items = $list.ToArray(); list_readable = $readable }
    if (-not $readable) { $h.list_problem = [string]$script:vsProblem }
    return $h
}

# ------------------------------------------------------------------ instances, documents, build output
function Get-Unsaved($dte) {
    $list = New-Object System.Collections.ArrayList
    $docs = $dte.Documents
    if ($null -eq $docs) { Fail 'XAE_FAILED' '读不到 XAE 中打开的文件，不能确定有没有未保存的内容' '请用户在 XAE 中核对' }
    foreach ($d in $docs) { if (-not $d.Saved) { [void]$list.Add([string]$d.FullName) } }
    return ,$list.ToArray()
}

$script:skipPids = @()        # XAEs that have crashed but are still listed: asking one of them would never return
function Get-Rot($progids) { return [TcMcp.Rot]::List([string[]]$progids, [int[]]$script:skipPids) }

function Get-Instances($progids) {
    $list = New-Object System.Collections.ArrayList
    if ($script:filterError) { Fail 'XAE_FAILED' ('COM 辅助代码不可用：' + $script:filterError) '确认 PowerShell 允许 Add-Type' }
    Set-RetryLimit 3000
    foreach ($r in (Get-Rot $progids)) {
        $h = @{ pid = $r.Pid; moniker = $r.Name; readable = $false; solution = $null; unsaved = $null; version = $null }
        if ($r.Dte) {
            try {
                $h.version = [string]$r.Dte.Version
                $h.solution = ''
                if ($r.Dte.Solution.IsOpen) { $h.solution = [string]$r.Dte.Solution.FullName }
                $h.readable = $true
                $un = Get-Unsaved $r.Dte
                $h.unsaved = $un.Count
            } catch { $h.error = $_.Exception.Message }
        }
        [void]$list.Add($h)
    }
    return ,$list.ToArray()
}

$BUILD_PANE = '{1BD8A850-02D1-11D1-BEE7-00A0C913D1F8}'
function Get-Panes {
    # Every pane of the output window with its text. TwinCAT does not only write to the build pane.
    $list = New-Object System.Collections.ArrayList
    if (Use-Vs) {
        try {
            foreach ($r in [TcMcp.VsTool]::Panes($script:dte)) { [void]$list.Add(@{ name = $r[0]; guid = $r[1]; text = [string]$r[2]; problem = $r[3] }) }
            return ,$list.ToArray()
        } catch { $script:vsProblem = $_.Exception.Message; $list.Clear() }
    }
    $w = Get-ToolObject 'OutputWindow' '{34E76E81-EE4A-11D0-AE2E-00A0C90FFFC3}'
    if ($null -eq $w) { return ,$list.ToArray() }
    foreach ($p in $w.OutputWindowPanes) {
        $h = @{ name = ''; guid = ''; text = ''; problem = '' }
        try { $h.name = [string]$p.Name } catch { }
        try { $h.guid = [string]$p.Guid } catch { }
        try { $doc = $p.TextDocument; $h.text = [string]$doc.StartPoint.CreateEditPoint().GetText($doc.EndPoint) } catch { $h.problem = $_.Exception.Message }
        [void]$list.Add($h)
    }
    return ,$list.ToArray()
}

function Is-BuildPane($p) { return ($p.guid -eq $BUILD_PANE -or $p.name -match '(?i)^(build|生成|erstellen)$') }

function Start-Output {
    # Before a build: remember the text of all panes and empty the build pane, as XAE itself does.
    $was = @()
    try { $was = Get-Panes } catch { }
    try {
        if (Use-Vs) { [TcMcp.VsTool]::Clear($script:dte, $BUILD_PANE) }
        else { foreach ($p in (Get-ToolObject 'OutputWindow' '{34E76E81-EE4A-11D0-AE2E-00A0C90FFFC3}').OutputWindowPanes) { if ([string]$p.Guid -eq $BUILD_PANE) { $p.Clear() } } }
    } catch { }
    return ,$was
}

function Get-NewOutput($before, [bool]$all) {
    # What was written since the snapshot, the build pane first. The build pane starts empty, so all of its text is new.
    $old = @{}
    foreach ($p in $before) { $old[$p.name + $p.guid] = $p.text }
    $parts = New-Object System.Collections.ArrayList
    $info = New-Object System.Collections.ArrayList
    $panes = Get-Panes
    foreach ($first in $true, $false) {
        foreach ($p in $panes) {
            if ((Is-BuildPane $p) -ne $first) { continue }
            $t = $p.text
            $o = [string]$old[$p.name + $p.guid]
            if (($all -or -not $first) -and $o -and $t.StartsWith($o, [StringComparison]::Ordinal)) { $t = $t.Substring($o.Length) }
            [void]$info.Add(@{ name = $p.name; build = $first; chars = $p.text.Length; new_chars = $t.Length; problem = $p.problem })
            if ($t.Trim()) { [void]$parts.Add($(if ($first) { $t } else { '[' + $p.name + "]`n" + $t })) }
        }
    }
    return @{ text = ($parts.ToArray() -join "`n"); panes = $info.ToArray() }
}

function Add-Output($r, $before) {
    # The output window is filled a moment after Build returns: wait for the closing line, or until the text stops growing.
    $r.output = $null
    try {
        $end = (Get-Date).AddSeconds(8)
        $n = -1; $calm = 0
        while ($true) {
            $o = Get-NewOutput $before
            if ($o.text -match '(?m)^={5,}[^=\r\n]*\d[^=\r\n]*={5,}\s*$') { break }
            if ($o.text.Length -gt 0 -and $o.text.Length -eq $n) { $calm++ } else { $calm = 0 }
            if ($calm -ge 10 -or $o.panes.Count -eq 0 -or (Get-Date) -ge $end) { break }
            $n = $o.text.Length
            Start-Sleep -Milliseconds 200
        }
        $t = $o.text
        if ($t.Length -gt 200000) { $t = $t.Substring($t.Length - 200000) }
        $r.output = $t
        $r.panes = $o.panes
        if ($o.panes.Count -eq 0) { $r.output_problem = '不能读取输出窗口：' + [string]$script:vsProblem }
    } catch { $r.output_problem = $_.Exception.Message }
}

# Suppress XAE's own prompts only while one of our operations runs in an XAE that we started.
function With-Quiet([scriptblock]$body) {
    $set = $false
    if ($script:owned) { try { $script:dte.SuppressUI = $true; $set = $true } catch { } }
    try { return (& $body) } finally { if ($set) { try { $script:dte.SuppressUI = $false } catch { } } }
}

function Get-Autoload {
    try {
        $p = $script:dte.Properties('Environment', 'Documents')
        return ([bool]$p.Item('DetectFileChangesOutsideIDE').Value -and [bool]$p.Item('AutoloadExternalChanges').Value)
    } catch { return $false }
}

function Same-Path([string]$a, [string]$b) {
    if (-not $a -or -not $b) { return $false }
    try { return [string]::Equals([IO.Path]::GetFullPath($a), [IO.Path]::GetFullPath($b), [StringComparison]::OrdinalIgnoreCase) } catch { return $false }
}

function Norm-Text([string]$t) { return $t.Replace("`r`n", "`n").TrimEnd() }

function Get-PlcText($item, [string]$part) {
    if (Use-Helper 'HGetText' 'public static string Run(object it, bool decl) { return decl ? ((ITcPlcDeclaration)it).DeclarationText : ((ITcPlcImplementation)it).ImplementationText; }') {
        return [string][TcMcp.HGetText]::Run($item, ($part -eq 'decl'))
    }
    if ($part -eq 'decl') { return [string]$item.DeclarationText }
    return [string]$item.ImplementationText
}

function Set-PlcText($item, [string]$part, [string]$text) {
    if (Use-Helper 'HSetText' 'public static void Run(object it, bool decl, string t) { if (decl) ((ITcPlcDeclaration)it).DeclarationText = t; else ((ITcPlcImplementation)it).ImplementationText = t; }') {
        [TcMcp.HSetText]::Run($item, ($part -eq 'decl'), $text)
    } elseif ($part -eq 'decl') { $item.DeclarationText = $text }
    else { $item.ImplementationText = $text }
}

function Get-Tasks {
    $l = New-Object System.Collections.ArrayList
    try { $t = $script:sm.LookupTreeItem('TIRT'); for ($i = 1; $i -le $t.ChildCount; $i++) { [void]$l.Add([string]$t.Child($i).Name) } } catch { }
    return ,$l.ToArray()
}

function Get-Kids($item, [string]$path) {
    # XAE fills the node of a PLC instance only when somebody opens it in the window: ChildCount is 0 although the process
    # images below it can be looked up. Such a node is asked in two more ways. Only nodes near the PLC root can be like this,
    # so ordinary leaves cost nothing extra.
    $l = New-Object System.Collections.ArrayList
    $n = 0
    try { $n = [int]$item.ChildCount } catch { }
    for ($i = 1; $i -le $n; $i++) { [void]$l.Add($item.Child($i)) }
    if ($n -gt 0 -or $path -notmatch '^TIPC\^[^\^]+(\^[^\^]+)?$') { return ,$l.ToArray() }
    try { foreach ($c in $item) { if ($null -ne $c -and [string]$c.PathName -ne $path) { [void]$l.Add($c) } } } catch { $l.Clear() }
    if ($l.Count -eq 0 -and $path -match ' Instance$') {
        foreach ($t in (@(Get-Tasks) + 'PlcTask' | Select-Object -Unique)) {
            foreach ($s in ' Inputs', ' Outputs') {
                $c = $null
                try { $c = $script:sm.LookupTreeItem($path + '^' + $t + $s) } catch { }
                if ($null -ne $c) { [void]$l.Add($c) }
            }
        }
    }
    return ,$l.ToArray()
}

function Get-Node($item, [int]$depth, [ref]$budget) {
    $budget.Value = $budget.Value - 1
    $h = @{ name = [string]$item.Name }
    try { $h.path = [string]$item.PathName } catch { }
    try { $h.type = [int]$item.ItemType } catch { }
    try { $h.subtype = [int]$item.ItemSubType } catch { }
    try { $h.disabled = [string]$item.Disabled } catch { }
    $cc = 0
    try { $cc = [int]$item.ChildCount } catch { }
    $all = $null
    if ($cc -eq 0) {
        $all = Get-Kids $item ([string]$h.path)
        $cc = $all.Count
        if ($cc) { $h.child_source = 'lookup' }          # XAE itself still says 0
    }
    $h.child_count = $cc
    if ($depth -gt 0 -and $cc -gt 0) {
        $kids = New-Object System.Collections.ArrayList
        for ($i = 1; $i -le $cc -and $budget.Value -gt 0; $i++) {
            if ($all) { $kid = $all[$i - 1] } else { $kid = $item.Child($i) }
            [void]$kids.Add((Get-Node $kid ($depth - 1) $budget))
        }
        $h.children = $kids.ToArray()
        if ($kids.Count -lt $cc) { $h.truncated = $true }
    }
    return $h
}

# ---------------------------------------------------------------------------------------------
# Typed helpers through TwinCAT's interop assembly (TCatSysManagerLib). Late binding through
# IDispatch only sees a tree item's default interface; these casts reach ITcSysManager3,
# ITcPlcProject, ITcPlcIECProject. Each helper compiles on its own; if one does not match the
# installed TwinCAT version, the operation falls back to late binding.
$script:interop = $null
$script:interopTried = $false
$script:helpers = @{}
$script:helperErrors = @{}

function Load-Interop {
    if ($script:interopTried) { return $script:interop }
    $script:interopTried = $true
    $asm = $null
    try { $asm = [Reflection.Assembly]::LoadWithPartialName('TCatSysManagerLib') } catch { }
    $note = $null
    if ($script:cache) { $note = Join-Path $script:cache 'interop.txt' }
    if (-not $asm) {
        # The file found last time and the usual places first; searching the whole tree is the last resort.
        $tc = $env:SystemDrive + '\TwinCAT\3.1\Components\'
        $known = @()
        if ($note -and (Test-Path -LiteralPath $note)) { $known += [IO.File]::ReadAllText($note).Trim() }
        $known += ($tc + 'Base\TCatSysManagerLib.dll'), ($tc + 'TcBlockDiagram\Common\TCatSysManagerLib.dll')
        foreach ($k in $known) {
            if ($k -and (Test-Path -LiteralPath $k)) { try { $asm = [Reflection.Assembly]::LoadFrom($k); break } catch { } }
        }
    }
    if (-not $asm) {
        foreach ($root in @(($env:SystemDrive + '\TwinCAT'), (${env:ProgramFiles(x86)} + '\Beckhoff'))) {
            if (-not (Test-Path -LiteralPath $root)) { continue }
            $f = Get-ChildItem -LiteralPath $root -Filter 'TCatSysManagerLib.dll' -Recurse -Depth 6 -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($f) { try { $asm = [Reflection.Assembly]::LoadFrom($f.FullName) } catch { } }
            if ($asm) { break }
        }
    }
    if ($asm -and $note) { try { $null = New-Item -ItemType Directory -Path $script:cache -Force; [IO.File]::WriteAllText($note, $asm.Location) } catch { } }
    $script:interop = $asm
    return $asm
}

function Use-Helper([string]$name, [string]$body) {
    if ($script:helpers.ContainsKey($name)) { return $script:helpers[$name] }
    $ok = $false
    $asm = Load-Interop
    if ($asm) {
        $code = "using System;`nusing TCatSysManagerLib;`nnamespace TcMcp { public static class $name { $body } }"
        try { Add-Compiled $name $code @($asm.Location); $ok = $true }
        catch { $script:helperErrors[$name] = $_.Exception.Message }
    } else { $script:helperErrors[$name] = 'TCatSysManagerLib 未找到' }
    $script:helpers[$name] = $ok
    return $ok
}

function Do-Link([string]$x, [string]$y) {
    if (Use-Helper 'HLink' 'public static void Run(object sm, string a, string b) { ((ITcSysManager3)sm).LinkVariables(a, b, 0, 0, 0); }') {
        [TcMcp.HLink]::Run($script:sm, $x, $y)
    } else { $null = $script:sm.LinkVariables($x, $y) }
}
function Do-Unlink([string]$x, [string]$y) {
    # An empty second name removes every link of the first variable.
    if (Use-Helper 'HUnlink' 'public static void Run(object sm, string a, string b) { ((ITcSysManager3)sm).UnlinkVariables(a, b); }') {
        [TcMcp.HUnlink]::Run($script:sm, $x, $y)
    } else { $null = $script:sm.UnlinkVariables($x, $y) }
}
function Do-Mapping {
    if (Use-Helper 'HMapping' 'public static string Run(object sm) { return ((ITcSysManager3)sm).ProduceMappingInfo(); }') {
        return [string][TcMcp.HMapping]::Run($script:sm)
    }
    return [string]$script:sm.ProduceMappingInfo()
}
function Do-MappingImport([string]$xml) {
    if (Use-Helper 'HMappingImport' 'public static void Run(object sm, string x) { ((ITcSysManager3)sm).ConsumeMappingInfo(x); }') {
        [TcMcp.HMappingImport]::Run($script:sm, $xml)
    } else { $null = $script:sm.ConsumeMappingInfo($xml) }
}
function Do-MappingClear {
    if (Use-Helper 'HMappingClear' 'public static void Run(object sm) { ((ITcSysManager3)sm).ClearMappingInfo(); }') {
        [TcMcp.HMappingClear]::Run($script:sm)
    } else { $null = $script:sm.ClearMappingInfo() }
}
# Owners of links that have a TwinSAFE node on one side: all of them, or only those of one variable.
function Test-SafetyLinks([string]$only) {
    $x = New-Object System.Xml.XmlDocument
    $x.XmlResolver = $null
    $text = Do-Mapping
    if (-not $text) { return $false }
    $x.LoadXml($text)
    foreach ($l in $x.SelectNodes('//*[local-name()="Link"]')) {
        $b = $l.ParentNode; $a = $b.ParentNode
        $na = [string]$a.GetAttribute('Name'); $nb = [string]$b.GetAttribute('Name')
        if ($na -notmatch '(?i)^\s*TISC\s*(\^|$)' -and $nb -notmatch '(?i)^\s*TISC\s*(\^|$)') { continue }
        if (-not $only) { return $true }
        foreach ($p in ($na + '^' + $l.GetAttribute('VarA')), ($nb + '^' + $l.GetAttribute('VarB'))) {
            if ($p -eq $only -or $p.StartsWith($only + '.', [StringComparison]::OrdinalIgnoreCase) -or $p.StartsWith($only + '[', [StringComparison]::OrdinalIgnoreCase)) { return $true }
        }
    }
    return $false
}
function Get-Platform {
    if (Use-Helper 'HPlatformGet' 'public static string Run(object sm) { return ((ITcConfigManager)((ITcSysManager7)sm).ConfigurationManager).ActiveTargetPlatform; }') {
        return [string][TcMcp.HPlatformGet]::Run($script:sm)
    }
    return [string]$script:sm.ConfigurationManager.ActiveTargetPlatform
}
function Set-Platform([string]$id) {
    if (Use-Helper 'HPlatformSet' 'public static void Run(object sm, string p) { ((ITcConfigManager)((ITcSysManager7)sm).ConfigurationManager).ActiveTargetPlatform = p; }') {
        [TcMcp.HPlatformSet]::Run($script:sm, $id)
    } else { $script:sm.ConfigurationManager.ActiveTargetPlatform = $id }
}
function Get-SysMessages {
    $t = ''
    if (Use-Helper 'HMessages' 'public static string Run(object sm) { return ((ITcSysManager2)sm).GetLastErrorMessages(); }') { $t = [string][TcMcp.HMessages]::Run($script:sm) }
    else { $t = [string]$script:sm.GetLastErrorMessages() }
    $t = $t.Trim()
    if ($t.Length -gt 4000) { $t = $t.Substring(0, 4000) }
    return $t
}
function Do-Boot($item) {
    if (Use-Helper 'HBoot' 'public static void Run(object it) { ITcPlcProject p = (ITcPlcProject)it; p.BootProjectAutostart = true; p.GenerateBootProject(true); }') {
        [TcMcp.HBoot]::Run($item)
    } else { $item.BootProjectAutostart = $true; $item.GenerateBootProject($true) }
}
function Do-PlcOpenExport($item, [string]$file, [string]$sel) {
    if (Use-Helper 'HExport' 'public static void Run(object it, string f, string s) { ((ITcPlcIECProject)it).PlcOpenExport(f, s); }') {
        [TcMcp.HExport]::Run($item, $file, $sel)
    } else { $item.PlcOpenExport($file, $sel) }
}
function Do-PlcOpenImport($item, [string]$file, [int]$options, [string]$sel, [bool]$folders) {
    # options: PLCIMPORTOPTIONS 0 none, 1 replace, 2 rename, 3 skip
    if (Use-Helper 'HImport' 'public static void Run(object it, string f, int o, string s, bool d) { ((ITcPlcIECProject)it).PlcOpenImport(f, o, s, d); }') {
        [TcMcp.HImport]::Run($item, $file, $options, $sel, $folders)
    } else { $item.PlcOpenImport($file, $options, $sel, $folders) }
}

# ------------------------------------------------------------------ silent mode, failure details (3.2)
$SILENT_OPS = @('open', 'save', 'sync_text', 'build', 'new_project', 'create', 'delete', 'rename', 'consume', 'link', 'unlink', 'mapping_import', 'mapping_clear', 'plcopen_export',
    'plcopen_import', 'check_all', 'static_analysis', 'save_library', 'save_archive', 'export_child', 'import_child', 'task_assign', 'disable', 'variant_set', 'claim',
    'module_context', 'placeholder', 'cpp_create', 'build_project', 'platform_set', 'clean', 'own_file', 'library_install')
function Set-Silent([bool]$on) {
    if (-not $script:autoSettings) { $script:autoSettings = $script:dte.GetObject('TcAutomationSettings') }
    if (Use-Helper 'HSilent' 'public static bool Run(object s, bool on) { ITcAutomationSettings a = (ITcAutomationSettings)s; bool old = a.SilentMode; if (old != on) a.SilentMode = on; return old; }') {
        return [bool][TcMcp.HSilent]::Run($script:autoSettings, $on)
    }
    $old = [bool]$script:autoSettings.SilentMode
    if ($old -ne $on) { $script:autoSettings.SilentMode = $on }
    return $old
}
# Returns $true when silent mode was switched on here and has to be switched off again.
function Enter-Silent([string]$op) {
    if ($script:silentPolicy -eq 'off' -or -not $script:dte -or $SILENT_OPS -notcontains $op) { return $false }
    if ($script:silentPolicy -eq 'own' -and -not $script:owned) { return $false }
    if ($script:silentFails -ge 3) { return $false }
    Set-RetryLimit 3000
    try { $old = Set-Silent $true; $script:silentFails = 0; $script:silentProblem = $null; return (-not $old) }
    catch { $script:silentFails++; $script:silentProblem = $_.Exception.Message; $script:autoSettings = $null; return $false }
}
function Exit-Silent([bool]$entered) {
    if (-not $entered -or -not $script:dte) { return }
    Set-RetryLimit 10000
    try { $null = Set-Silent $false } catch { $script:silentProblem = 'SilentMode 没有恢复：' + $_.Exception.Message }
}
$DETAIL_OPS = @('open', 'create', 'delete', 'rename', 'consume', 'link', 'unlink', 'mapping_import', 'mapping_clear', 'plcopen_export', 'plcopen_import', 'import_child', 'export_child',
    'task_assign', 'disable', 'variant_set', 'claim', 'module_context', 'placeholder', 'cpp_create', 'platform_set', 'own_file', 'library_install')
function Get-FailureDetail([string]$op) {
    $h = @{}
    if ($script:xmlError) { $h.xml_error = $script:xmlError }
    if ('open', 'new_project' -contains $op -and $script:loadDetail) { foreach ($k in $script:loadDetail.Keys) { $h[$k] = $script:loadDetail[$k] } }
    if ($script:sm -and $DETAIL_OPS -contains $op) {
        Set-RetryLimit 2000
        try { $t = Get-SysMessages; if ($t) { $h.system_messages = $t; $h.system_messages_note = '系统管理器最近的消息，可能包含更早操作留下的内容' } } catch { }
    }
    return $h
}

function Do-CheckAll($item) {
    if (Use-Helper 'HCheckAll' 'public static void Run(object it) { ((ITcPlcIECProject2)it).CheckAllObjects(); }') {
        [TcMcp.HCheckAll]::Run($item)
    } else { $null = $item.CheckAllObjects() }
}
function Do-SaveLibrary($item, [string]$file, [bool]$install) {
    if (Use-Helper 'HSaveLib' 'public static void Run(object it, string f, bool i) { ((ITcPlcIECProject)it).SaveAsLibrary(f, i); }') {
        [TcMcp.HSaveLib]::Run($item, $file, $install)
    } else { $item.SaveAsLibrary($file, $install) }
}
function Do-ScanLibraries($refs) {
    $code = 'public static string Run(object r) { System.Text.StringBuilder sb = new System.Text.StringBuilder(); ' +
            'foreach (ITcPlcLibrary l in ((ITcPlcLibraryManager)r).ScanLibraries()) { sb.Append(l.Name).Append("|").Append(l.Version).Append("|").Append(l.Distributor).Append("\n"); } ' +
            'return sb.ToString(); }'
    if (Use-Helper 'HScanLibs' $code) { return [string][TcMcp.HScanLibs]::Run($refs) }
    $sb = New-Object System.Text.StringBuilder
    foreach ($l in $refs.ScanLibraries()) { [void]$sb.Append([string]$l.Name + '|' + [string]$l.Version + '|' + [string]$l.Distributor + "`n") }
    return $sb.ToString()
}
function Do-TaskRef($item, [string]$task) {
    if (Use-Helper 'HTaskRef' 'public static void Run(object it, string t) { ((ITcPlcTaskReference)it).LinkedTask = t; }') {
        [TcMcp.HTaskRef]::Run($item, $task)
    } else { $item.LinkedTask = $task }
}
function Get-TaskRef($item) {
    if (Use-Helper 'HTaskRefGet' 'public static string Run(object it) { return Convert.ToString(((ITcPlcTaskReference)it).LinkedTask); }') { return [string][TcMcp.HTaskRefGet]::Run($item) }
    return [string]$item.LinkedTask
}
# ------------------------------------------------------------------ own files, library repositories, selection (3.3)
function Get-OwnFile($item) {
    if (Use-Helper 'HOwnFileGet' 'public static bool Run(object it) { return ((ITcSmTreeItem6)it).SaveInOwnFile; }') { return [bool][TcMcp.HOwnFileGet]::Run($item) }
    return [bool]$item.SaveInOwnFile
}
function Set-OwnFile($item, [bool]$on) {
    if (Use-Helper 'HOwnFileSet' 'public static void Run(object it, bool on) { ((ITcSmTreeItem6)it).SaveInOwnFile = on; }') { [TcMcp.HOwnFileSet]::Run($item, $on) }
    else { $item.SaveInOwnFile = $on }
}
function Get-Repositories($refs) {
    $code = 'public static string[] Run(object r) { System.Collections.Generic.List<string> l = new System.Collections.Generic.List<string>(); ' +
            'foreach (object o in (System.Collections.IEnumerable)((ITcPlcLibraryManager)r).Repositories) { ITcPlcLibRepository p = o as ITcPlcLibRepository; if (p != null) l.Add(p.Name + "\n" + p.Folder); } return l.ToArray(); }'
    if (-not (Use-Helper 'HRepositories' $code)) { Fail 'UNSUPPORTED' ('库仓库列表不可用：' + $script:helperErrors['HRepositories']) '用 xae_helpers 查看互操作库状态' }
    $list = New-Object System.Collections.ArrayList
    foreach ($r in [TcMcp.HRepositories]::Run($refs)) { $x = ([string]$r).Split([char]10); [void]$list.Add(@{ name = $x[0]; folder = $x[1] }) }
    return ,$list.ToArray()
}
function Install-Library($refs, [string]$repo, [string]$file, [bool]$overwrite) {
    if (Use-Helper 'HInstallLib' 'public static void Run(object r, string n, string f, bool o) { ((ITcPlcLibraryManager)r).InstallLibrary(n, f, o); }') {
        [TcMcp.HInstallLib]::Run($refs, $repo, $file, $overwrite)
    } else { $refs.InstallLibrary($repo, $file, $overwrite) }
}
function Get-Focus {
    # What the user has in front of them. Read only: nothing is selected or activated.
    $h = @{ active_document = $null; selected = @() }
    try { if ($script:dte.ActiveDocument) { $h.active_document = [string]$script:dte.ActiveDocument.FullName } } catch { }
    try {
        $l = New-Object System.Collections.ArrayList
        foreach ($i in $script:dte.SelectedItems) { if ($l.Count -lt 20) { [void]$l.Add([string]$i.Name) } }
        $h.selected = $l.ToArray()
    } catch { }
    return $h
}
function Get-LoggedIn([string]$path) {
    try {
        $x = [string]$script:sm.LookupTreeItem($path).ProduceXml($false)
        if ($x -match '(?i)<LoggedIn>\s*(true|false|1|0)\s*</LoggedIn>') { return (@('true', '1') -contains $Matches[1].ToLower()) }
    } catch { }
    return $null
}


# ------------------------------------------------------------------ variants, modules, resources, placeholders (3.1)
function Get-Variant {
    $h = @{ config = ''; current = '' }
    if (Use-Helper 'HVariantGet' 'public static string[] Run(object sm) { ITcSysManager14 m = (ITcSysManager14)sm; return new string[] { m.ProjectVariantConfig, m.CurrentProjectVariant }; }') {
        $r = [TcMcp.HVariantGet]::Run($script:sm)
        $h.config = [string]$r[0]; $h.current = [string]$r[1]
    } else { $h.config = [string]$script:sm.ProjectVariantConfig; $h.current = [string]$script:sm.CurrentProjectVariant }
    return $h
}
function Set-Variant([string]$what, [string]$text) {
    if (Use-Helper 'HVariantSet' 'public static void Run(object sm, bool config, string t) { ITcSysManager14 m = (ITcSysManager14)sm; if (config) m.ProjectVariantConfig = t; else m.CurrentProjectVariant = t; }') {
        [TcMcp.HVariantSet]::Run($script:sm, ($what -eq 'config'), $text)
    } elseif ($what -eq 'config') { $script:sm.ProjectVariantConfig = $text }
    else { $script:sm.CurrentProjectVariant = $text }
}
function Set-PvDisable($item, [bool]$on) {
    if (Use-Helper 'HPvDisable' 'public static void Run(object it, bool on) { ((ITcSmTreeItem9)it).PvDisable = on; }') {
        [TcMcp.HPvDisable]::Run($item, $on)
    } else { $item.PvDisable = $on }
}
function Get-Resources($item) {
    if (Use-Helper 'HResources' 'public static int Run(object it) { return ((ITcSmTreeItem2)it).ResourcesCount; }') { return [int][TcMcp.HResources]::Run($item) }
    return [int]$item.ResourcesCount
}
function Do-Claim($item, [int]$index) {
    if (Use-Helper 'HClaim' 'public static void Run(object it, int i) { ((ITcSmTreeItem5)it).ClaimResources(i); }') { [TcMcp.HClaim]::Run($item, $index) }
    else { $item.ClaimResources($index) }
}
function Get-Modules {
    $code = 'public static string[] Run(object sm) { System.Collections.Generic.List<string> l = new System.Collections.Generic.List<string>(); ' +
            'foreach (object o in (System.Collections.IEnumerable)((ITcSysManager4)sm).GetModuleManager()) { ITcModuleInstance2 m = o as ITcModuleInstance2; if (m == null) continue; ' +
            'l.Add(m.ModuleInstanceName + "\n" + m.ModuleTypeName + "\n" + m.ClassID.ToString("B").ToUpper() + "\n" + m.oid + "\n" + m.ParentOID); } return l.ToArray(); }'
    if (-not (Use-Helper 'HModules' $code)) { Fail 'UNSUPPORTED' ('模块列表不可用：' + $script:helperErrors['HModules']) '用 xae_helpers 查看互操作库状态' }
    $list = New-Object System.Collections.ArrayList
    foreach ($r in [TcMcp.HModules]::Run($script:sm)) {
        $x = ([string]$r).Split([char]10)
        [void]$list.Add(@{ name = $x[0]; type = $x[1]; class_id = $x[2]; object_id = [long]$x[3]; parent_object_id = [long]$x[4] })
    }
    return ,$list.ToArray()
}
function Set-ModuleContext($item, [uint32]$index, [uint32]$task) {
    $code = 'public static uint Run(object it, uint i, uint t) { ITcModuleInstance2 m = (ITcModuleInstance2)it; m.SetModuleContext(i, t); uint now = 0; m.GetModuleContext(i, ref now); return now; }'
    if (-not (Use-Helper 'HModuleContext' $code)) { Fail 'UNSUPPORTED' ('无法设置模块的任务：' + $script:helperErrors['HModuleContext']) '用 xae_helpers 查看互操作库状态' }
    return [long][TcMcp.HModuleContext]::Run($item, $index, $task)
}
function Get-References($refs) {
    $code = 'public static string[] Run(object r) { System.Collections.Generic.List<string> l = new System.Collections.Generic.List<string>(); ' +
            'foreach (object o in (System.Collections.IEnumerable)((ITcPlcLibraryManager)r).References) { ITcPlcPlaceholderRef p = o as ITcPlcPlaceholderRef; ITcPlcLibrary b = o as ITcPlcLibrary; string k = "library", n = "", fix = ""; ' +
            'if (p != null) { k = "placeholder"; n = p.PlaceholderName; b = null; try { b = p.EffectiveResolution; } catch { } if (b != null) fix = "effective"; else { try { b = p.CurrentLibrary; } catch { } } } ' +
            'else if (b != null) n = b.LibraryName; else if (o is ITcPlcLibRef) n = ((ITcPlcLibRef)o).Name; ' +
            'l.Add(k + "\n" + n + "\n" + (b == null ? "" : b.LibraryName) + "\n" + (b == null ? "" : b.Version) + "\n" + (b == null ? "" : b.Distributor) + "\n" + fix); } return l.ToArray(); }'
    if (-not (Use-Helper 'HReferences' $code)) { Fail 'UNSUPPORTED' ('库引用列表不可用：' + $script:helperErrors['HReferences']) '可用 plc_library 读取工程文件中的引用' }
    $list = New-Object System.Collections.ArrayList
    foreach ($r in [TcMcp.HReferences]::Run($refs)) {
        $x = ([string]$r).Split([char]10)
        [void]$list.Add(@{ kind = $x[0]; name = $x[1]; library = $x[2]; version = $x[3]; vendor = $x[4]; resolved = ($x[5] -eq 'effective') })
    }
    return ,$list.ToArray()
}
function Set-Placeholder($refs, [string]$name, [string]$lib, [string]$ver, [string]$vendor) {
    if (Use-Helper 'HResolve' 'public static void Run(object r, string n, string l, string v, string d) { ((ITcPlcLibraryManager)r).SetEffectiveResolution(n, l, v, d); }') {
        [TcMcp.HResolve]::Run($refs, $name, $lib, $ver, $vendor)
    } else { $refs.SetEffectiveResolution($name, $lib, $ver, $vendor) }
}
function Freeze-Placeholder($refs, [string]$name) {
    if (Use-Helper 'HFreeze' 'public static void Run(object r, string n) { ITcPlcLibraryManager m = (ITcPlcLibraryManager)r; if (n.Length > 0) m.FreezePlaceholder(n); else m.FreezePlaceholder(); }') {
        [TcMcp.HFreeze]::Run($refs, $name)
    } elseif ($name) { $refs.FreezePlaceholder($name) } else { $refs.FreezePlaceholder() }
}
function Get-SolutionProjects($list) {
    # Solution folders hold further projects as sub projects.
    foreach ($p in $list) {
        if (-not $p) { continue }
        $p
        if ([string]$p.Kind -eq '{66A26720-8FB5-11D2-AA7E-00C04F688DDE}') {
            foreach ($i in $p.ProjectItems) { if ($i.SubProject) { Get-SolutionProjects @($i.SubProject) } }
        }
    }
}

function Get-Scopes {
    # The Scope documents of the solution, also inside measurement projects and solution folders.
    foreach ($p in (Get-SolutionProjects $script:dte.Solution.Projects)) {
        $list = $null
        try { $list = $p.ProjectItems } catch { }
        foreach ($i in $list) {
            if (-not $i -or [string]$i.Name -notmatch '(?i)\.tcscopex$') { continue }
            $file = ''
            try { $file = [string]$i.FileNames(1) } catch { }
            [pscustomobject]@{ project = [string]$p.Name; name = [string]$i.Name; file = $file; item = $i }
        }
    }
}

function Split-Path2([string]$path) {
    $i = $path.LastIndexOf('^')
    if ($i -le 0) { Fail 'INVALID_ARGS' ('不能对根节点操作：' + $path) '' }
    return @($path.Substring(0, $i), $path.Substring($i + 1))
}

function Get-LocalNetId {
    foreach ($k in 'HKLM:\SOFTWARE\WOW6432Node\Beckhoff\TwinCAT3\System', 'HKLM:\SOFTWARE\Beckhoff\TwinCAT3\System') {
        try { $b = (Get-ItemProperty -LiteralPath $k -ErrorAction Stop).AmsNetId; if ($b) { return (@($b) -join '.') } } catch { }
    }
    return ''
}

# The server refuses these first. The worker checks again, so no other caller can get past it.
$RUNTIME_OPS = @('activate', 'login', 'logout')
$RUNTIME_XML = '(?i)<\s*(ScanBoxes|ScanDevices|BroadcastSearch|Search|LoginCmd|StartCmd|StopCmd|ResetColdCmd|ResetOriginCmd|LogoutCmd|DownloadCmd)\b'
function Assert-NotSafety([string]$op, $a) {
    # TwinSAFE is read only, in every mode: safety logic belongs to the safety engineer and TwinCAT's safety editor.
    if (@('create', 'delete', 'rename', 'consume', 'link', 'unlink', 'import_child', 'disable', 'claim', 'module_context', 'mapping_import', 'own_file') -notcontains $op) { return }
    if ($op -eq 'mapping_import' -and [string]$a.xml -match '(?i)\bName\s*=\s*["'']\s*TISC\s*(\^|["''])') { Fail 'SAFETY_READ_ONLY' '映射中含 TwinSAFE 链接，没有导入' '安全链接由有资质的工程师在 XAE 中修改；先从文件中去掉这些链接' }
    foreach ($k in 'path', 'parent', 'a', 'b') {
        if ([string]$a.$k -match '(?i)^\s*TISC\s*(\^|$)') { Fail 'SAFETY_READ_ONLY' ('TwinSAFE 节点只读：' + $a.$k) '安全功能由有资质的工程师在 XAE 的安全编辑器中修改' }
    }
}

function Assert-Offline([string]$op, $a) {
    if (-not $script:offline) { return }
    if (($RUNTIME_OPS -contains $op) -or ($op -eq 'consume' -and [string]$a.xml -match $RUNTIME_XML)) {
        Fail 'OFFLINE_MODE' ('离线工程助手模式：不执行 ' + $op) '把变更差异和检查清单交给现场工程师'
    }
}

$LONG_OPS = @('open', 'build', 'new_project', 'check_all', 'static_analysis', 'save_library', 'save_archive', 'activate', 'login', 'build_project', 'cpp_create', 'clean', 'library_install')

function Invoke-Op([string]$op, $a) {
    Assert-NotSafety $op $a
    Assert-Offline $op $a
    if ($LONG_OPS -contains $op) { Set-RetryLimit 180000 } else { Set-RetryLimit 20000 }
    switch ($op) {
        'ping' { return @{ pong = $true; worker_pid = $PID } }
        'status' {
            $h = Get-Status
            if ($a.detail) {
                $h.silent_mode = @{ policy = $script:silentPolicy; problem = $script:silentProblem }
                if ($script:sm) { try { $h.target_platform = Get-Platform } catch { $h.target_platform_problem = $_.Exception.Message } }
                if ($script:dte) { $h.focus = Get-Focus }
                foreach ($q in $h.plcs) { if ($q -and $q.project_path) { $q.logged_in = Get-LoggedIn $q.project_path } }
            }
            return $h
        }
        'instances' { $script:skipPids = @($a.skip | Where-Object { $_ }); return @{ instances = (Get-Instances $a.progids) } }
        'start' {
            # mode attach: the XAE with exactly this PID, chosen by the server. mode new: create one.
            if ($script:dte) {
                try { $null = $script:dte.Version; return (Get-Status) } catch { $script:dte = $null; $script:sm = $null; $script:xaePid = 0 }
            }
            $problems = New-Object System.Collections.ArrayList
            $script:skipPids = @($a.skip | Where-Object { $_ })
            if ([string]$a.mode -ne 'new') {
                Set-RetryLimit 20000
                $hit = $null
                foreach ($r in (Get-Rot $a.progids)) { if ($r.Pid -eq [int]$a.pid) { $hit = $r } }
                if (-not $hit -or -not $hit.Dte) { Fail 'XAE_NOT_RUNNING' ('PID ' + $a.pid + ' 的 XAE 无法连接') '它可能刚被关闭，或与服务的权限级别不同' }
                # An XAE of the user: its options, prompts and visibility stay as they are.
                $script:dte = $hit.Dte; $script:progid = [string]$hit.Name; $script:owned = [bool]$a.owned; $script:xaePid = $hit.Pid
                $script:autoSettings = $null; $script:silentFails = 0; $script:silentProblem = $null
                # A worker that was stopped in the middle of an operation may have left our own XAE silent.
                if ($script:owned -and $script:silentPolicy -ne 'off') { try { $null = Set-Silent $false } catch { $script:autoSettings = $null } }
            } else {
                $errs = New-Object System.Collections.ArrayList
                $script:autoSettings = $null; $script:silentFails = 0; $script:silentProblem = $null
                $known = @()
                try { $known = @(Get-Rot $a.progids | ForEach-Object { $_.Pid }) } catch { }
                foreach ($pg in $a.progids) {
                    $t = [Type]::GetTypeFromProgID([string]$pg)
                    if (-not $t) { [void]$errs.Add([string]$pg + ' 未注册'); continue }
                    try {
                        $script:dte = [Activator]::CreateInstance($t)
                        $script:progid = [string]$pg; $script:owned = $true; break
                    } catch { [void]$errs.Add([string]$pg + ' ' + $_.Exception.Message) }
                }
                if (-not $script:dte) { Fail 'XAE_NOT_FOUND' ('无法创建 XAE 实例：' + ($errs -join '; ')) '用 twincat_environment 检查 DTE 注册，确认已安装 TwinCAT XAE' }
                # UserControl keeps XAE open when this worker exits; it is closed only on explicit request.
                try { $script:dte.UserControl = $true } catch { [void]$problems.Add('UserControl：' + $_.Exception.Message) }
                try {
                    $script:dte.MainWindow.Visible = [bool]$a.visible
                    # The window handle is 0 until the window exists; then the new entry among the running XAEs is the one.
                    $script:xaePid = 0
                    $until = (Get-Date).AddSeconds(30)
                    while (-not $script:xaePid) {
                        $h0 = 0
                        try { $h0 = [long]$script:dte.MainWindow.HWnd } catch { }
                        if ($h0) { $script:xaePid = [TcMcp.Rot]::PidOf($h0) }
                        if (-not $script:xaePid) {
                            $new = @(Get-Rot $a.progids | Where-Object { $known -notcontains $_.Pid })
                            if ($new.Count -eq 1) { $script:xaePid = $new[0].Pid }
                        }
                        if ($script:xaePid -or (Get-Date) -ge $until) { break }
                        Start-Sleep -Milliseconds 300
                    }
                    if (-not $script:xaePid) { [void]$problems.Add('没有得到新 XAE 的进程号') }
                } catch { [void]$problems.Add('MainWindow：' + $_.Exception.Message) }
                Wait-Shell $(if ($a.gentle) { 5000 } else { 0 })
                # Files are edited on disk by the server; without this XAE asks for each changed file.
                try {
                    $p = $script:dte.Properties('Environment', 'Documents')
                    $p.Item('DetectFileChangesOutsideIDE').Value = $true
                    $p.Item('AutoloadExternalChanges').Value = $true
                } catch { [void]$problems.Add('AutoloadExternalChanges：' + $_.Exception.Message) }
            }
            Find-SysManager
            $st = Get-Status
            $st.attached = ([string]$a.mode -ne 'new')
            try { $st.window_visible = [bool]$script:dte.MainWindow.Visible } catch { $st.window_visible = $null }
            $st.problems = $problems.ToArray()
            return $st
        }
        'docs' { Need-Dte; return @{ unsaved = (Get-Unsaved $script:dte); autoload = (Get-Autoload) } }
        'show' {
            Need-Dte
            $script:dte.MainWindow.Visible = $true
            return @{ window_visible = [bool]$script:dte.MainWindow.Visible }
        }
        'open' {
            Need-Dte
            $path = [string]$a.path
            if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { Fail 'FILE_NOT_FOUND' ('找不到解决方案 ' + $path) '用 workspace_list 查看工作区中的 .sln' }
            if ($script:dte.Solution.IsOpen) {
                $cur = [string]$script:dte.Solution.FullName
                if ((Same-Path $cur $path) -and -not $a.reload) {
                    if (-not $script:sm) { Find-SysManager }
                    if (-not $script:sm) { $null = Wait-Project @() 30 }        # perhaps the user has just opened it
                    if ($script:sm) { $st = Get-Status; $st.reopened = $false; return $st }
                }
                $root = [string]$a.workspace_root
                if (-not $root -or -not $cur.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
                    Fail 'XAE_OTHER_PROJECT' ('这个 XAE 正打开工作区以外的工程，不会关闭它：' + $cur) '在另一个 XAE 中操作，或由用户自己关闭该工程'
                }
                $un = Get-Unsaved $script:dte
                if ($un.Count -gt 0) { Fail 'XAE_UNSAVED' ('XAE 中有未保存的文件，未重新加载：' + ($un -join '; ')) '请用户在 XAE 中保存或关闭这些文件后重试' }
                $script:dte.Solution.Close([bool]$a.save_current)
            }
            $script:sm = $null
            Send-Progress '等待 XAE 关闭旧方案'
            # Files were changed on disk: XAE may be reloading them by itself. Opening in the middle of that breaks its project system.
            $until = (Get-Date).AddSeconds(10)
            while ((Get-Date) -lt $until) { $open = $true; try { $open = [bool]$script:dte.Solution.IsOpen } catch { }; if (-not $open) { break }; Start-Sleep -Milliseconds 200 }
            Start-Sleep -Milliseconds $script:SETTLE_MS
            $was = @()
            try { $was = Get-Panes } catch { }
            Send-Progress 'XAE 正在打开方案'
            if ($a.plain) { $null = $script:dte.Solution.Open($path) } else { $null = With-Quiet { $script:dte.Solution.Open($path) } }
            $w = Wait-Project $was ([int]$(if ($a.wait_s) { $a.wait_s } else { 150 })) ([bool]$a.plain)
            $reloaded = $null
            if ($w.state -eq 'unloaded') {
                Send-Progress 'TwinCAT 工程处于卸载状态，正在让 XAE 重新加载它'
                $reloaded = Reload-Projects
                $w = Wait-Project $was 40
            }
            if (-not $script:sm) {
                $w.reload = $reloaded
                $script:loadDetail = $w
                $say = @{ unloaded = 'TwinCAT 工程没有加载，在解决方案资源管理器中显示为不可用'; error = 'XAE 的 TwinCAT 工程系统在加载时出错'; empty = '方案已打开，但里面没有出现任何工程'; timeout = '等待时间已到，TwinCAT 工程仍没有加载出来' }[$w.state]
                Fail 'PROJECT_LOAD_FAILED' ($say + '（等了 ' + $w.seconds + ' 秒）') '看 detail.output 里 XAE 自己的报错'
            }
            $st = Get-Status
            $st.reopened = $true
            return $st
        }
        'sync_text' {
            # Bring edited code into the open project without closing it. Each part is read back.
            Need-Sm
            if (-not (Get-Autoload)) { Fail 'SYNC_UNAVAILABLE' 'XAE 未启用外部修改自动加载' '将改为重新加载工程' }
            $un = Get-Unsaved $script:dte
            if ($un.Count -gt 0) { Fail 'XAE_UNSAVED' ('XAE 中有未保存的文件：' + ($un -join '; ')) '请用户在 XAE 中保存或关闭这些文件后重试' }
            $out = New-Object System.Collections.ArrayList
            $changed = $false
            foreach ($x in $a.items) {
                $it = Lookup ([string]$x.path)
                $want = Norm-Text ([string]$x.text)
                $state = 'already_loaded'
                if ((Norm-Text (Get-PlcText $it ([string]$x.part))) -cne $want) {
                    Set-PlcText $it ([string]$x.part) ([string]$x.text)
                    $changed = $true
                    $state = 'written'
                    if ((Norm-Text (Get-PlcText $it ([string]$x.part))) -cne $want) { Fail 'SYNC_MISMATCH' ('写入后读回不一致：' + $x.path) '将改为重新加载工程' }
                }
                [void]$out.Add(@{ path = [string]$x.path; part = [string]$x.part; state = $state })
            }
            if ($changed) { $script:dte.ExecuteCommand('File.SaveAll') }
            return @{ items = $out.ToArray(); verified = $true }
        }
        'close' {
            Need-Dte
            if ($script:dte.Solution.IsOpen) {
                $un = Get-Unsaved $script:dte
                if (-not $a.save -and $un.Count -gt 0) { Fail 'XAE_UNSAVED' ('XAE 中有未保存的文件，未关闭：' + ($un -join '; ')) '请用户保存，或用 save=true' }
                $script:dte.Solution.Close([bool]$a.save)
            }
            $script:sm = $null
            return @{ closed = $true; saved = [bool]$a.save }
        }
        'save' {
            Need-Sm
            try { $script:dte.ExecuteCommand('File.SaveAll') }
            catch { $script:tcProject.Save() }
            return @{ saved = $true; solution = [string]$script:dte.Solution.FullName }
        }
        'build' {
            Need-Sm
            $sb = $script:dte.Solution.SolutionBuild
            # What the list still shows after cleaning is old for certain; everything else comes from this build.
            if ($a.clean) { $null = With-Quiet { $sb.Clean($true) } }
            $before = $null
            try { $before = (Get-Errors 200) } catch { }
            $was = Start-Output
            $only = [string]$a.plcproj
            $whole = ''
            if ($only) {
                try { $null = With-Quiet { $sb.BuildProject([string]$a.config, $only, $true) } } catch { $whole = $_.Exception.Message }
            }
            if (-not $only -or $whole) { $null = With-Quiet { $sb.Build($true) } }
            $r = Get-Errors ([int]$a.max)
            if ($whole) { $r.built_whole_solution = $whole }        # this XAE cannot build one PLC alone
            $r.failed_projects = [int]$sb.LastBuildInfo
            $r.build_state = [int]$sb.BuildState
            if ($before) { $r.before = $before }
            Add-Output $r $was
            if ($r.failed_projects -and -not $r.counts.error) {
                # The list may be filled later than the output.
                $again = Get-Errors ([int]$a.max)
                foreach ($k in 'total', 'counts', 'matched', 'truncated', 'items') { $r[$k] = $again[$k] }
            }
            return $r
        }
        'errors' {
            Need-Sm
            $r = Get-Errors ([int]$a.max) ([string]$a.level) ([string]$a.text)
            try { $r.output = (Get-NewOutput @()).text; if ($r.output.Length -gt 200000) { $r.output = $r.output.Substring($r.output.Length - 200000) } } catch { $r.output_problem = $_.Exception.Message }
            try { $r.system_messages = Get-SysMessages } catch { $r.system_messages_problem = $_.Exception.Message }
            return $r
        }
        'output' {
            Need-Dte
            $l = New-Object System.Collections.ArrayList
            foreach ($p in (Get-Panes)) {
                $t = $p.text
                if ($t.Length -gt 400000) { $t = $t.Substring($t.Length - 400000) }
                [void]$l.Add(@{ name = $p.name; build = [bool](Is-BuildPane $p); chars = $p.text.Length; text = $t; problem = $p.problem })
            }
            return @{ panes = $l.ToArray(); typed = [bool](Use-Vs); problem = [string]$script:vsProblem }
        }
        'tree' {
            Need-Sm
            $p = [string]$a.path
            if (-not $p) { $p = 'TIPC' }
            $it = Lookup $p
            $b = [int]$a.max
            if ($b -le 0) { $b = 300 }
            return (Get-Node $it ([int]$a.depth) ([ref]$b))
        }
        'lookup' {
            # Many paths in one request: which of them exist, and how XAE writes them.
            Need-Sm
            $l = New-Object System.Collections.ArrayList
            foreach ($p in $a.paths) {
                $it = $null
                try { $it = $script:sm.LookupTreeItem([string]$p) } catch { }
                $h = @{ path = [string]$p; found = ($null -ne $it) }
                if ($h.found) { try { $h.tree_path = [string]$it.PathName } catch { } }
                [void]$l.Add($h)
            }
            return @{ items = $l.ToArray(); tasks = (Get-Tasks) }
        }
        'xml' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            $s = [string]$it.ProduceXml($false)
            $max = [int]$a.max
            if ($max -le 0) { $max = 60000 }
            $len = $s.Length
            if ($len -gt $max) { $s = $s.Substring(0, $max) }
            return @{ path = [string]$a.path; length = $len; xml = $s; truncated = ($len -gt $max) }
        }
        'plcs' { Need-Sm; return @{ plcs = (Get-Plcs) } }
        'target_get' { Need-Sm; return @{ target = [string]$script:sm.GetTargetNetId() } }
        'target_set' {
            Need-Sm
            if ($script:offline -and [string]$a.netid -ne (Get-LocalNetId)) { Fail 'OFFLINE_MODE' '离线工程助手模式：只能把目标设为本机' '交给现场工程师处理' }
            $script:sm.SetTargetNetId([string]$a.netid)
            return @{ target = [string]$script:sm.GetTargetNetId() }
        }
        'activate' {
            Need-Sm
            $warn = New-Object System.Collections.ArrayList
            if ($a.boot) {
                foreach ($plc in (Get-Plcs)) {
                    try {
                        Do-Boot ($script:sm.LookupTreeItem($plc.path))
                    } catch { [void]$warn.Add('引导项目 ' + $plc.name + '：' + $_.Exception.Message) }
                }
            }
            $script:sm.ActivateConfiguration()
            $script:sm.StartRestartTwinCAT()
            return @{ activated = $true; restarted = $true; target = [string]$script:sm.GetTargetNetId(); warnings = $warn.ToArray() }
        }
        'login' {
            Need-Sm
            $it = Lookup ([string]$a.project_path)
            $cmd = '<LoginCmd>true</LoginCmd>'
            if ($a.start) { $cmd = $cmd + '<StartCmd>true</StartCmd>' }
            $null = $it.ConsumeXml('<TreeItem><IECProjectDef><OnlineSettings><Commands>' + $cmd + '</Commands></OnlineSettings></IECProjectDef></TreeItem>')
            return @{ login = $true; start = [bool]$a.start; plc = [string]$a.project_path }
        }
        'logout' {
            Need-Sm
            $it = Lookup ([string]$a.project_path)
            $null = $it.ConsumeXml('<TreeItem><IECProjectDef><OnlineSettings><Commands><LogoutCmd>true</LogoutCmd></Commands></OnlineSettings></IECProjectDef></TreeItem>')
            return @{ logout = $true; plc = [string]$a.project_path }
        }
        'quit' {
            $closed = $false
            $un = @()
            if ($a.close_xae -and $script:dte) { $un = Get-Unsaved $script:dte }
            if ($a.close_xae -and $script:dte -and ($script:owned -or $a.owned) -and $un.Count -eq 0) {
                # Its project did not load, so there is nothing in it to save. Without this XAE may stop at "save changes?".
                if ($a.discard) { try { if ($script:dte.Solution.IsOpen) { $script:dte.Solution.Close($false) } } catch { } }
                try { $script:dte.UserControl = $false; $script:dte.Quit(); $closed = $true } catch { }
            }
            return @{ quit = $true; xae_closed = $closed }
        }
        'new_project' {
            Need-Dte
            $dir = [string]$a.dir
            $name = [string]$a.name
            if (Test-Path -LiteralPath $dir) { Fail 'OBJECT_EXISTS' ('目录已存在：' + $dir) '换一个工程名' }
            $tpl = $null
            foreach ($t in $a.templates) { if ($t -and (Test-Path -LiteralPath ([string]$t))) { $tpl = [string]$t; break } }
            if (-not $tpl) { Fail 'XAE_NOT_FOUND' '找不到 TwinCAT 工程模板 TwinCAT Project.tsproj' '确认 XAE 安装完整，或在 settings.json 的 xae.project_template 指定模板路径' }
            if ($script:dte.Solution.IsOpen) {
                $cur = [string]$script:dte.Solution.FullName
                $root = [string]$a.workspace_root
                if (-not $root -or -not $cur.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { Fail 'XAE_OTHER_PROJECT' ('这个 XAE 正打开工作区以外的工程，不会关闭它：' + $cur) '由用户自己关闭该工程后重试' }
                $un = Get-Unsaved $script:dte
                if ($un.Count -gt 0) { Fail 'XAE_UNSAVED' ('XAE 中有未保存的文件：' + ($un -join '; ')) '请用户保存后重试' }
                $script:dte.Solution.Close($false)
            }
            $script:sm = $null
            $null = New-Item -ItemType Directory -Path $dir -Force
            $script:dte.Solution.Create($dir, $name)
            $was = @()
            try { $was = Get-Panes } catch { }
            $null = $script:dte.Solution.AddFromTemplate($tpl, (Join-Path $dir $name), $name)
            $w = Wait-Project $was 60 ([bool]$a.plain)
            if (-not $script:sm) { $script:loadDetail = $w; Fail 'PROJECT_LOAD_FAILED' ('工程已创建，但 TwinCAT 系统管理器没有出来（等了 ' + $w.seconds + ' 秒）') '看 detail.output 里 XAE 自己的报错' }
            $plcTpl = $null
            if ($a.plc_name) {
                $tipc = $script:sm.LookupTreeItem('TIPC')
                $errs = New-Object System.Collections.ArrayList
                foreach ($pt in @('Standard PLC Template.plcproj', 'Standard PLC Template')) {
                    try { $null = $tipc.CreateChild([string]$a.plc_name, 0, '', $pt); $plcTpl = $pt; break }
                    catch {
                        # The second template in a dead XAE would only hide that the first one has ended it.
                        if (Test-Lost $_.Exception) { Fail 'XAE_DIED' ('XAE 在新建 PLC 子工程时退出（' + (Get-HResult $_.Exception) + '）') '' }
                        [void]$errs.Add($pt + '：' + $_.Exception.Message)
                    }
                }
                if (-not $plcTpl) { Fail 'XAE_FAILED' ('PLC 工程创建失败：' + ($errs -join '; ')) '可在 XAE 中手动添加 Standard PLC Project' }
            }
            $sln = Join-Path $dir ($name + '.sln')
            $script:dte.Solution.SaveAs($sln)
            try { $script:dte.ExecuteCommand('File.SaveAll') } catch { }
            $st = Get-Status
            $st.created = $sln
            $st.template = $tpl
            $st.plc_template = $plcTpl
            return $st
        }
        'create' {
            Need-Sm
            $p = Lookup ([string]$a.parent)
            $info = $null
            if ($a.info) { $info = [string]$a.info }
            $before = [string]$a.before
            if ($before) {
                $names = New-Object System.Collections.ArrayList
                for ($i = 1; $i -le $p.ChildCount; $i++) { [void]$names.Add([string]$p.Child($i).Name) }
                $hit = $names | Where-Object { $_ -eq $before } | Select-Object -First 1
                if (-not $hit) { Fail 'OBJECT_NOT_FOUND' ('父节点下没有 ' + $before + '，没有新建') ('before 要写同一父节点下已有节点的名称，现有：' + ((@($names) | Select-Object -First 30) -join '、')) }
                $before = [string]$hit
            }
            $child = $p.CreateChild([string]$a.name, [int]$a.subtype, $before, $info)
            # A wrong sub type or type info can leave an empty node without a name instead of an error.
            $nm = ''
            try { $nm = [string]$child.Name } catch { }
            if (-not $child -or -not $nm.Trim()) { Fail 'BAD_NODE' ('XAE 返回了没有名称的空节点：' + $a.parent + ' / ' + $a.name) '子类型或型号不适合这个父节点。不要保存，重新打开工程即可丢弃这个空节点' }
            $h = @{ created = $true; parent = [string]$a.parent; name = $nm }
            try { $h.path = [string]$child.PathName } catch { }
            if ($before) {
                $h.before = $before; $h.placed = $false
                for ($i = 1; $i -lt $p.ChildCount; $i++) {
                    if ([string]$p.Child($i).Name -eq $nm) { $h.placed = ([string]$p.Child($i + 1).Name -eq $before); break }
                }
            }
            return $h
        }
        'delete' {
            Need-Sm
            $parts = Split-Path2 ([string]$a.path)
            $null = Lookup ([string]$a.path)
            $p = Lookup $parts[0]
            $p.DeleteChild($parts[1])
            return @{ deleted = [string]$a.path }
        }
        'rename' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            $it.Name = [string]$a.name
            return @{ renamed = [string]$a.path; name = [string]$it.Name; path = [string]$it.PathName }
        }
        'consume' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            try { $null = $it.ConsumeXml([string]$a.xml) }
            catch {
                $problem = $_
                try { $script:xmlError = ([string]$it.GetLastXmlError()).Trim() } catch { }
                throw $problem
            }
            return @{ consumed = $true; path = [string]$a.path }
        }
        'link' { Need-Sm; Do-Link ([string]$a.a) ([string]$a.b); return @{ linked = $true } }
        'unlink' {
            Need-Sm
            if (-not [string]$a.b -and (Test-SafetyLinks ([string]$a.a))) { Fail 'SAFETY_READ_ONLY' ('这个变量有 TwinSAFE 链接，没有取消：' + $a.a) '安全链接由有资质的工程师在 XAE 中修改；其余链接用 b 逐个指定' }
            Do-Unlink ([string]$a.a) ([string]$a.b)
            return @{ unlinked = $true }
        }
        'mapping_import' { Need-Sm; Do-MappingImport ([string]$a.xml); return @{ imported = $true } }
        'mapping_clear' {
            Need-Sm
            if (Test-SafetyLinks '') { Fail 'SAFETY_READ_ONLY' '工程中有 TwinSAFE 链接，没有清除映射' '用 xae_link(unlink=true) 或 xae_batch 逐个取消普通链接' }
            Do-MappingClear
            return @{ cleared = $true }
        }
        'platform_get' { Need-Sm; return @{ platform = (Get-Platform) } }
        'platform_set' {
            Need-Sm
            $old = Get-Platform
            Set-Platform ([string]$a.platform)
            return @{ old = $old; platform = (Get-Platform) }
        }
        'mapping' {
            Need-Sm
            $s = Do-Mapping
            $max = [int]$a.max
            if ($max -le 0) { $max = 500000 }
            $len = $s.Length
            if ($len -gt $max) { $s = $s.Substring(0, $max) }
            return @{ xml = $s; length = $len; truncated = ($len -gt $max) }
        }
        'plcopen_export' {
            Need-Sm
            Do-PlcOpenExport (Lookup ([string]$a.project_path)) ([string]$a.file) ([string]$a.selection)
            return @{ exported = [string]$a.file }
        }
        'plcopen_import' {
            Need-Sm
            $o = [int]$a.options
            if ($o -lt 0 -or $o -gt 3) { Fail 'INVALID_ARGS' ('导入选项不合法：' + $o) '' }
            Do-PlcOpenImport (Lookup ([string]$a.project_path)) ([string]$a.file) $o ([string]$a.selection) ([bool]$a.folders)
            return @{ imported = [string]$a.file }
        }
        'check_all' {
            Need-Sm
            Do-CheckAll (Lookup ([string]$a.project_path))
            return (Get-Errors ([int]$a.max))
        }
        'static_analysis' {
            Need-Sm
            $it = Lookup ([string]$a.project_path)
            $done = $false
            $errs = New-Object System.Collections.ArrayList
            foreach ($variant in 0, 1) {
                try {
                    if ($variant -eq 0) { $null = $it.RunStaticAnalysis() } else { $null = $it.RunStaticAnalysis($true) }
                    $done = $true; break
                } catch { [void]$errs.Add($_.Exception.Message) }
            }
            if (-not $done) { Fail 'UNSUPPORTED' ('静态分析不可用：' + ($errs -join '; ')) '需要 TE1200 静态分析许可证，且 TwinCAT 版本支持 ITcPlcIECProject3' }
            return (Get-Errors ([int]$a.max))
        }
        'save_library' {
            Need-Sm
            Do-SaveLibrary (Lookup ([string]$a.project_path)) ([string]$a.file) ([bool]$a.install)
            return @{ saved = [string]$a.file; installed = [bool]$a.install }
        }
        'save_archive' {
            Need-Sm
            $script:sm.SaveAsArchive([string]$a.file)
            return @{ saved = [string]$a.file }
        }
        'export_child' {
            Need-Sm
            $parts = Split-Path2 ([string]$a.path)
            $null = Lookup ([string]$a.path)
            $p = Lookup $parts[0]
            $p.ExportChild($parts[1], [string]$a.file)
            return @{ exported = [string]$a.file; item = [string]$a.path }
        }
        'import_child' {
            Need-Sm
            $p = Lookup ([string]$a.parent)
            $f = [string]$a.file
            if ($f -match '(?i)\.(tpzip|plcproj)$') { $child = $p.CreateChild([string]$a.name, 0, '', $f) }
            else { $child = $p.ImportChild($f, '', $true, [string]$a.name) }
            $h = @{ imported = $f; parent = [string]$a.parent }
            try { $h.name = [string]$child.Name; $h.path = [string]$child.PathName } catch { }
            return $h
        }
        'scan_libraries' {
            Need-Sm
            $refs = Lookup ([string]$a.refs_path)
            return @{ text = (Do-ScanLibraries $refs) }
        }
        'task_assign' {
            Need-Sm
            Do-TaskRef (Lookup ([string]$a.ref_path)) ([string]$a.task_path)
            return @{ assigned = [string]$a.ref_path; task = [string]$a.task_path }
        }
        'task_linked' { Need-Sm; return @{ ref = [string]$a.ref_path; task = (Get-TaskRef (Lookup ([string]$a.ref_path))) } }
        'own_file' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            if ($null -ne $a.set) { Set-OwnFile $it ([bool]$a.set) }
            return @{ path = [string]$a.path; own_file = (Get-OwnFile $it) }
        }
        'repositories' { Need-Sm; return @{ repositories = (Get-Repositories (Lookup ([string]$a.refs_path))) } }
        'library_install' {
            Need-Sm
            $f = [string]$a.file
            if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { Fail 'FILE_NOT_FOUND' ('找不到库文件 ' + $f) '' }
            Install-Library (Lookup ([string]$a.refs_path)) ([string]$a.repository) $f ([bool]$a.overwrite)
            return @{ installed = $f; repository = [string]$a.repository }
        }
        'clean' {
            Need-Sm
            $null = With-Quiet { $script:dte.Solution.SolutionBuild.Clean($true) }
            return @{ cleaned = $true }
        }
        'disable' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            if ($a.per_variant) { Set-PvDisable $it $true }
            $it.Disabled = [int][bool]$a.disable
            return @{ path = [string]$a.path; disabled = ([int]$it.Disabled -ne 0); state = [int]$it.Disabled }
        }
        'variant_get' { Need-Sm; return (Get-Variant) }
        'variant_set' {
            Need-Sm
            if ($null -ne $a.config) { Set-Variant 'config' ([string]$a.config) }
            if ($null -ne $a.current) { Set-Variant 'current' ([string]$a.current) }
            return (Get-Variant)
        }
        'claim' {
            Need-Sm
            $it = Lookup ([string]$a.path)
            $n = Get-Resources $it
            if ([int]$a.index -gt 0) {
                if ([int]$a.index -gt $n) { Fail 'OBJECT_NOT_FOUND' ('可绑定的硬件只有 ' + $n + ' 个') '需要接好硬件，或先在工程中加入对应端子（如 EL6751）' }
                Do-Claim $it ([int]$a.index)
            }
            return @{ path = [string]$a.path; resources = $n; claimed = [int]$a.index }
        }
        'modules' { Need-Sm; return @{ modules = (Get-Modules) } }
        'module_context' {
            Need-Sm
            $now = Set-ModuleContext (Lookup ([string]$a.path)) ([uint32]$a.context) ([uint32]$a.task_object_id)
            return @{ path = [string]$a.path; context = [int]$a.context; task_object_id = $now }
        }
        'references' { Need-Sm; return @{ references = (Get-References (Lookup ([string]$a.refs_path))) } }
        'placeholder' {
            Need-Sm
            $refs = Lookup ([string]$a.refs_path)
            if ($a.freeze) { Freeze-Placeholder $refs ([string]$a.name) }
            else { Set-Placeholder $refs ([string]$a.name) ([string]$a.library) ([string]$a.version) ([string]$a.vendor) }
            return @{ references = (Get-References $refs) }
        }
        'cpp_create' {
            # The wizards of TwinCAT C++; XAE may show their dialog when the C++ tools are missing.
            Need-Sm
            $p = Lookup ([string]$a.parent)
            $null = With-Quiet { $script:made = $p.CreateChild([string]$a.name, [int]$a.subtype, '', [string]$a.info) }
            $child = $script:made
            $nm = ''
            try { $nm = [string]$child.Name } catch { }
            if (-not $child -or -not $nm.Trim()) { Fail 'BAD_NODE' ('没有得到 C++ 对象：' + $a.info) '确认装有 Visual Studio 的 C++ 组件和 TwinCAT C++ 模板；TcXaeShell 自带环境不能新建 C++ 工程' }
            return @{ created = $true; name = $nm; path = [string]$child.PathName; parent = [string]$a.parent }
        }
        'build_project' {
            Need-Sm
            $hit = $null
            foreach ($p in (Get-SolutionProjects $script:dte.Solution.Projects)) { if ([string]$p.Name -eq [string]$a.project) { $hit = $p; break } }
            if (-not $hit) { Fail 'OBJECT_NOT_FOUND' ('解决方案中没有工程 ' + $a.project) '用 xae_tree(path="TIXC") 查看 C++ 工程名' }
            $sb = $script:dte.Solution.SolutionBuild
            $was = Start-Output
            $null = With-Quiet { $sb.BuildProject([string]$a.config, [string]$hit.UniqueName, $true) }
            $r = Get-Errors ([int]$a.max)
            $r.failed_projects = [int]$sb.LastBuildInfo
            $r.config = [string]$a.config
            Add-Output $r $was
            return $r
        }
        'remote_manager' {
            Need-Dte
            $rm = $script:dte.GetObject('TcRemoteManager')
            return @{ version = [string]$rm.Version; versions = @($rm.Versions | ForEach-Object { [string]$_ }) }
        }
        'scope_list' {
            Need-Dte
            return @{ scopes = @(Get-Scopes | ForEach-Object { @{ project = $_.project; name = $_.name; file = $_.file } }) }
        }
        'scope_record' {
            # Reads variables only. Nothing is written to the PLC, and neither PLC nor axis is started.
            Need-Dte
            $hit = $null
            foreach ($s in (Get-Scopes)) { if ($s.project -eq [string]$a.project -and $s.name -eq [string]$a.item) { $hit = $s; break } }
            if (-not $hit) { Fail 'OBJECT_NOT_FOUND' ('方案中没有 Scope 工程 ' + $a.item) '' }
            $m = $hit.item.Object
            if (-not $m) { Fail 'UNSUPPORTED' 'Scope 工程没有提供自动化接口' '确认装有 TwinCAT 3 Scope View，并先在 XAE 中打开一次该 Scope 工程' }
            try { $m.ShowControl() } catch { }          # the recording needs its chart loaded
            $watch = [Diagnostics.Stopwatch]::StartNew()
            $m.StartRecord()
            try {
                while ($watch.Elapsed.TotalSeconds -lt [int]$a.seconds) {
                    Start-Sleep -Milliseconds ([int][Math]::Min(1000, [Math]::Max(1, 1000 * ([int]$a.seconds - $watch.Elapsed.TotalSeconds))))
                    Send-Progress ('Scope 记录中 ' + [int]$watch.Elapsed.TotalSeconds + ' / ' + $a.seconds + ' 秒')
                }
            } finally { $took = [Math]::Round($watch.Elapsed.TotalSeconds, 1); $m.StopRecord() }
            $null = $m.SaveSVD([string]$a.file)
            return @{ scope = $hit.name; seconds = $took; file = [string]$a.file }
        }
        'helpers' {
            $asm = Load-Interop
            $loc = $null
            if ($asm) { $loc = $asm.Location }
            return @{ interop = $loc; compiled = $script:helpers; errors = $script:helperErrors; vs_tool = [bool](Use-Vs); vs_problem = [string]$script:vsProblem }
        }
        default { Fail 'UNKNOWN_OP' ('未知操作 ' + $op) '' }
    }
}

# --- main loop ---
while ($true) {
    $line = $script:stdin.ReadLine()
    if ($null -eq $line) { break }
    if ($line.Trim().Length -eq 0) { continue }
    $id = $null
    $op = ''
    $more = @{}
    try {
        $req = ConvertFrom-Json -InputObject $line
        $id = $req.id
        $op = [string]$req.op
        $args2 = $req.args
        if ($null -eq $args2) { $args2 = New-Object PSObject }
        $watch = [Diagnostics.Stopwatch]::StartNew()
        $script:xmlError = $null; $script:loadDetail = $null; $script:reqId = $id
        if ($op -ne 'quit' -and (Test-XaeGone)) {
            $lost = $script:xaePid
            Forget-Xae
            if ('start', 'status', 'ping', 'instances' -notcontains $op) { Fail 'XAE_DIED' ('XAE（PID ' + $lost + '）已经退出') '用 xae_start 重新打开，再 xae_open' }
        }
        $silent = $false
        if (-not $args2.plain) { $silent = Enter-Silent $op }
        try { $data = Invoke-Op $op $args2 }
        catch { $why = $_; $more = Get-FailureDetail $op; throw $why }
        finally { Exit-Silent $silent }
        Send @{ id = $id; ok = $true; data = $data; ms = [int]$watch.ElapsedMilliseconds }
    } catch {
        $m = [string]$_.Exception.Message
        if ($m -match '^([A-Z_]+)\|([^|]*)\|(.*)$') {
            $answer = @{ id = $id; ok = $false; code = $Matches[1]; error = $Matches[2]; hint = $Matches[3] }
            if ('BAD_NODE', 'PROJECT_LOAD_FAILED' -contains $answer.code -and $more.Count) { $answer.detail = $more }
            Send $answer
        } else {
            $inner = $_.Exception
            while ($inner.InnerException) { $inner = $inner.InnerException }
            $hr = Get-HResult $inner
            $msg = [string]$inner.Message
            $code = 'XAE_FAILED'
            $hint = '查看离线机 XAE 窗口中的提示；必要时 xae_errors 读取错误列表'
            if ($LOST -contains $hr -or (Test-XaeGone)) { Forget-Xae; $code = 'XAE_DIED'; $hint = 'XAE 进程已退出或断开：用 xae_start 重新打开，再 xae_open' }
            elseif ($msg -match '(?i)licen') { $code = 'LICENSE'; $hint = '运行时缺少许可证：请在离线机 XAE 中手动生成 7 天试用许可证（需要输入验证码），然后重试' }
            elseif ($hr -eq '0x80010001' -or $msg -match '(?i)rejected|busy') { $code = 'XAE_BUSY'; $hint = 'XAE 正忙或有对话框打开：到离线机处理对话框后重试' }
            elseif ($msg -match '(?i)ADS|0x745|0x6\b|target') { $hint = '检查目标运行时是否启动、路由与 NetId（ads_status / xae_status）' }
            $more.hresult = $hr
            $more.exception = $inner.GetType().FullName
            $said = 'XAE 操作 ' + $op + ' 失败：' + $msg
            if ($more.xml_error) { $said += '；XML 错误：' + $more.xml_error.Substring(0, [Math]::Min(400, $more.xml_error.Length)) }
            Send @{ id = $id; ok = $false; code = $code; error = $said; hint = $hint; detail = $more }
        }
    }
    if ($op -eq 'quit') { break }
}
try { [TcMcp.MessageFilter]::Revoke() } catch { }
