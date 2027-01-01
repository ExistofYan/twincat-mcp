# Runs the real operations of scripts/xae_worker.ps1 against stand-in DTE objects.
# No XAE, no COM: it proves the worker's own decisions, not how TwinCAT answers.
param([string]$Root = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$text = [IO.File]::ReadAllText((Join-Path $Root 'scripts/xae_worker.ps1'), [Text.Encoding]::UTF8)
$cut = $text.IndexOf('# --- main loop ---')
if ($cut -lt 0) { throw 'main loop marker missing' }
$env:TCMCP_OFFLINE = $null
$env:TCMCP_CACHE = $null
. ([scriptblock]::Create($text.Substring(0, $cut)))
$script:filterError = $null
function Set-RetryLimit([int]$ms) { $script:lastLimit = $ms }
$script:count = 0
function Check($ok, [string]$name) { if (-not $ok) { throw ('FAILED ' + $name) }; $script:count++; [Console]::WriteLine('  OK ' + $name) }
function Code([scriptblock]$b) { try { $null = & $b; return 'NONE' } catch { return ([string]$_.Exception.Message).Split('|')[0] } }

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('tcx-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory $tmp
$slnA = Join-Path $tmp 'A.sln'; $slnB = Join-Path $tmp 'B.sln'
Set-Content $slnA 'a'; Set-Content $slnB 'b'

function New-Sm {
    $tree = @{}
    $sm = New-Object PSObject -Property @{ Tree = $tree; Net = '1.1.1.1.1.1'; Log = (New-Object System.Collections.ArrayList) }
    $sm | Add-Member ScriptMethod GetTargetNetId { $this.Net }
    $sm | Add-Member ScriptMethod SetTargetNetId { param($n) $this.Net = $n }
    $sm | Add-Member ScriptMethod IsTwinCATStarted { $false }
    $sm | Add-Member ScriptMethod ActivateConfiguration { [void]$this.Log.Add('activate') }
    $sm | Add-Member ScriptMethod LookupTreeItem { param($p) if (-not $this.Tree.ContainsKey($p)) { throw 'not found' }; return $this.Tree[$p] }
    $sm.Tree['TIPC'] = New-Object PSObject -Property @{ ChildCount = 0 }
    $sm.Tree['TIPC^P^P Project^POUs^MAIN'] = New-Object PSObject -Property @{ DeclarationText = "PROGRAM MAIN`r`n"; ImplementationText = 'a := 1;' }
    return $sm
}
function New-Dte([string]$open, [bool]$autoload) {
    $sol = New-Object PSObject -Property @{ IsOpen = [bool]$open; FullName = $open; Opens = 0; Closes = 0; Sm = (New-Sm); SolutionBuild = $null; Projects = $null }
    $sol | Add-Member ScriptMethod Open { param($p) $this.IsOpen = $true; $this.FullName = $p; $this.Opens++ }
    $sol | Add-Member ScriptMethod Close { param($s) $this.IsOpen = $false; $this.FullName = ''; $this.Closes++ }
    $proj = New-Object PSObject -Property @{ Object = $sol.Sm }
    $list = New-Object PSObject -Property @{ Count = 1; One = $proj }
    $list | Add-Member ScriptMethod Item { param($i) $this.One }
    $sol.Projects = $list
    $dte = New-Object PSObject -Property @{ Version = '15.0'; Solution = $sol; Documents = @(); SuppressUI = $false; Cmds = (New-Object System.Collections.ArrayList); Auto = $autoload; MainWindow = (New-Object PSObject -Property @{ Visible = $true }) }
    $dte | Add-Member ScriptMethod ExecuteCommand { param($c) [void]$this.Cmds.Add($c) }
    $dte | Add-Member ScriptMethod Properties { param($x, $y)
        $o = New-Object PSObject -Property @{ V = $this.Auto }
        $o | Add-Member ScriptMethod Item { param($n) New-Object PSObject -Property @{ Value = $this.V } }
        return $o }
    return $dte
}
function A($h) { return New-Object PSObject -Property $h }

$user = New-Dte 'C:\Line\User.sln' $true
$mine = New-Dte $slnA $true
$rot = @((A @{ Pid = 11; Name = '!TcXaeShell.DTE.15.0:11'; Dte = $user }), (A @{ Pid = 22; Name = '!TcXaeShell.DTE.15.0:22'; Dte = $mine }), (A @{ Pid = 33; Name = '!TcXaeShell.DTE.15.0:33'; Dte = $null }))
function Get-Rot($progids) { return $rot }

$i = (Invoke-Op 'instances' (A @{ progids = @('TcXaeShell.DTE.15.0') })).instances
Check ($i.Count -eq 3 -and $i[0].solution -eq 'C:\Line\User.sln' -and $i[1].pid -eq 22 -and -not $i[2].readable) 'instances: all listed, unreadable one marked'
Check ((Code { Invoke-Op 'start' (A @{ mode = 'attach'; pid = 99; progids = @() }) }) -eq 'XAE_NOT_RUNNING') 'attach: unknown PID refused, none created'
$st = Invoke-Op 'start' (A @{ mode = 'attach'; pid = 11; progids = @() })
Check ($st.pid -eq 11 -and $st.attached -and -not $user.SuppressUI) 'attach: the chosen PID, its options untouched'
Check ((Code { Invoke-Op 'open' (A @{ path = $slnA; workspace_root = $tmp }) }) -eq 'XAE_OTHER_PROJECT' -and $user.Solution.Closes -eq 0) 'open: a project outside the workspace is not closed'

$script:dte = $mine; $script:sm = $null; $script:xaePid = 22; $script:owned = $true
$st = Invoke-Op 'open' (A @{ path = $slnA; workspace_root = $tmp })
Check (-not $st.reopened -and $mine.Solution.Opens -eq 0) 'open: the same solution is not opened again'
$mine.Documents = @((A @{ Saved = $false; FullName = 'MAIN.TcPOU' }))
Check ((Code { Invoke-Op 'open' (A @{ path = $slnB; workspace_root = $tmp }) }) -eq 'XAE_UNSAVED' -and $mine.Solution.Closes -eq 0) 'open: unsaved documents stop the switch'
Check ((Code { Invoke-Op 'close' (A @{ save = $false }) }) -eq 'XAE_UNSAVED') 'close: unsaved documents are kept'
$it = $mine.Solution.Sm.Tree['TIPC^P^P Project^POUs^MAIN']
$items = @((A @{ path = 'TIPC^P^P Project^POUs^MAIN'; part = 'impl'; text = 'a := 2;' }), (A @{ path = 'TIPC^P^P Project^POUs^MAIN'; part = 'decl'; text = "PROGRAM MAIN`n" }))
Check ((Code { Invoke-Op 'sync_text' (A @{ items = $items }) }) -eq 'XAE_UNSAVED' -and $it.ImplementationText -eq 'a := 1;') 'sync: unsaved documents are not overwritten'
$mine.Documents = @()
$r = Invoke-Op 'sync_text' (A @{ items = $items })
Check ($it.ImplementationText -eq 'a := 2;' -and $r.items[0].state -eq 'written' -and $r.items[1].state -eq 'already_loaded' -and $mine.Solution.Closes -eq 0) 'sync: text changed in place, solution stays open'
$mine.Auto = $false
Check ((Code { Invoke-Op 'sync_text' (A @{ items = $items }) }) -eq 'SYNC_UNAVAILABLE') 'sync: refused when XAE would ask for each changed file'
$mine.Auto = $true
$st = Invoke-Op 'open' (A @{ path = $slnB; workspace_root = $tmp })
Check ($st.reopened -and $mine.Solution.FullName -eq $slnB -and -not $mine.SuppressUI) 'open: switch inside the workspace, prompts restored'

# ---- the project does not load
$script:LOOK_S = 0.2; $script:SURE_S = 0.6; $script:SETTLE_MS = 0
$goodList = $mine.Solution.Projects
$dead = New-Object PSObject -Property @{ Name = 'Demo'; Kind = '{67294A52-A4F0-11D2-AA88-00C04F688DDE}'; Touched = 0 }
$dead | Add-Member ScriptProperty Object { $this.Touched++; throw 'not loaded' }
$deadList = New-Object PSObject -Property @{ Count = 1; One = $dead }
$deadList | Add-Member ScriptMethod Item { param($i) $this.One }
$node = New-Object PSObject -Property @{ Name = 'Demo (unavailable)'; Mine = $mine; Good = $goodList; Works = $true }
$node | Add-Member ScriptMethod Select { param($x) if ($this.Works) { $this.Mine.Solution.Projects = $this.Good } }
$tops = New-Object PSObject -Property @{ Count = 1; One = $node }
$tops | Add-Member ScriptMethod Item { param($i) $this.One }
$rootItem = New-Object PSObject -Property @{ UIHierarchyItems = $tops }
$roots = New-Object PSObject -Property @{ One = $rootItem }
$roots | Add-Member ScriptMethod Item { param($i) $this.One }
$expl = New-Object PSObject -Property @{ Object = (New-Object PSObject -Property @{ UIHierarchyItems = $roots }) }
$expl | Add-Member ScriptMethod Activate { }
$wins = New-Object PSObject -Property @{ One = $expl }
$wins | Add-Member ScriptMethod Item { param($i) $this.One }
$mine | Add-Member NoteProperty Windows $wins -Force
$mine.Solution.Projects = $deadList; $mine.Cmds.Clear()
$st = Invoke-Op 'open' (A @{ path = $slnB; workspace_root = $tmp; reload = $true })
Check ($st.reopened -and $mine.Cmds -contains 'Project.ReloadProject' -and $st.project_loaded -and $dead.Touched -eq 0) 'open: an unloaded project is loaded with Reload Project, and never touched before'
$node.Works = $false; $mine.Solution.Projects = $deadList
$w = [Diagnostics.Stopwatch]::StartNew()
Check ((Code { Invoke-Op 'open' (A @{ path = $slnB; workspace_root = $tmp; reload = $true }) }) -eq 'PROJECT_LOAD_FAILED' -and $w.Elapsed.TotalSeconds -lt 20 -and $script:loadDetail.state -eq 'unloaded' -and $script:loadDetail.projects[0].name -eq 'Demo') 'open: stays unloaded, ended early with the project named'
$busy = New-Object PSObject -Property @{ Name = 'Demo'; Kind = '{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}'; Object = $null }
$mine.Solution.Projects = New-Object PSObject -Property @{ Count = 1; One = $busy }
$mine.Solution.Projects | Add-Member ScriptMethod Item { param($i) $this.One }
$panesWas = ${function:Get-Panes}
$script:paneText = 'old: Object reference not set to an instance of an object.'
function Get-Panes { return ,@(@{ name = 'TwinCAT'; guid = 'g'; text = $script:paneText; problem = $null }) }
$r = Wait-Project (Get-Panes) 3
Check ($r.state -eq 'timeout') 'wait: an error from before the opening does not count'
$was = Get-Panes; $script:paneText += "`n未将对象引用设置到对象的实例。"
$r = Wait-Project $was 20
Check ($r.state -eq 'error' -and $r.seconds -lt 10 -and $r.output -match '未将对象引用') 'wait: an error while loading ends the waiting'
${function:Get-Panes} = $panesWas
$mine.Solution.Projects = $null
Check ((Wait-Project @() 20).state -eq 'empty') 'wait: no project at all'
$mine.Solution.Projects = $goodList; Find-SysManager; $mine.Cmds.Clear()
# 4.1: XAE ends while a PLC is made; the second template must not hide it
$tplFile = Join-Path $tmp 'T.tsproj'; Set-Content $tplFile 't'
$rpc = New-Object Runtime.InteropServices.COMException 'The remote procedure call failed.', -2147023170
$new = New-Dte '' $true
$new.Solution | Add-Member ScriptMethod Create { param($d, $n) $this.IsOpen = $true }
$new.Solution | Add-Member ScriptMethod AddFromTemplate { param($t, $d, $n) $this.Opens++ }
$new.Solution | Add-Member ScriptMethod SaveAs { param($f) }
$script:tried = 0
$new.Solution.Sm.Tree['TIPC'] | Add-Member ScriptMethod CreateChild { param($n, $s, $b, $i) $script:tried++; throw $script:boom }
$keepDte = @($script:dte, $script:sm); $script:dte = $new; $script:CALM_S = 0; $script:CALM_GENTLE_S = 0
$script:boom = $rpc
Check ((Code { Invoke-Op 'new_project' (A @{ dir = (Join-Path $tmp 'N1'); name = 'N1'; plc_name = 'P'; templates = @($tplFile); workspace_root = $tmp }) }) -eq 'XAE_DIED' -and $script:tried -eq 1) 'new project: a lost server is a crash, no second template is tried'
$script:boom = New-Object Exception 'template not found'; $script:tried = 0; $new.Solution.IsOpen = $false
Check ((Code { Invoke-Op 'new_project' (A @{ dir = (Join-Path $tmp 'N2'); name = 'N2'; plc_name = 'P'; templates = @($tplFile); workspace_root = $tmp; plain = $true }) }) -eq 'XAE_FAILED' -and $script:tried -eq 2) 'new project: an ordinary error still tries the second template'
$new.Solution.IsOpen = $true; $new.Documents = @((A @{ Saved = $false; FullName = 'X' }))
$new | Add-Member NoteProperty Quits 0; $new | Add-Member NoteProperty UserControl $true
$new | Add-Member ScriptMethod Quit { $this.Quits++ }
$r = Invoke-Op 'quit' (A @{ close_xae = $true; owned = $true; discard = $true })
Check (-not $r.xae_closed -and $new.Quits -eq 0 -and $new.Solution.Closes -eq 0) 'quit: with an unsaved file XAE stays open'
$new.Documents = $null
Check ((Code { Invoke-Op 'quit' (A @{ close_xae = $true; owned = $true }) }) -eq 'XAE_FAILED' -and $new.Quits -eq 0) 'quit: open files that cannot be read count as unsaved'
$new.Documents = @()
$r = Invoke-Op 'quit' (A @{ close_xae = $true; owned = $true; discard = $true })
Check ($r.xae_closed -and $new.Quits -eq 1 -and $new.Solution.Closes -eq 1) 'quit: the solution that did not load is closed without saving, then XAE'
$w0 = [Diagnostics.Stopwatch]::StartNew(); Wait-Shell 0
Check ($w0.Elapsed.TotalSeconds -lt 5) 'a new XAE is used after three answers in a row'
$script:dte = $keepDte[0]; $script:sm = $keepDte[1]

$pane = A @{ Guid = '{1BD8A850-02D1-11D1-BEE7-00A0C913D1F8}'; Text = 'old'; TextDocument = $null }
$pane | Add-Member ScriptMethod Clear { $this.Text = '' }
$ep = A @{ P = $pane }; $ep | Add-Member ScriptMethod GetText { param($e) $this.P.Text }
$sp = A @{ E = $ep }; $sp | Add-Member ScriptMethod CreateEditPoint { $this.E }
$pane.TextDocument = A @{ StartPoint = $sp; EndPoint = $null }
$items0 = A @{ Count = 0 }
$el = A @{ ErrorItems = $items0; ShowErrors = $false; ShowWarnings = $false; ShowMessages = $false }
$mine | Add-Member NoteProperty ToolWindows (A @{ ErrorList = $el; OutputWindow = (A @{ OutputWindowPanes = @($pane) }) })
$b = A @{ LastBuildInfo = 0; BuildState = 3; Pane = $pane; Cleans = 0 }
$b | Add-Member ScriptMethod Build { param($w) $this.Pane.Text += '========== Build: 1 succeeded, 0 failed, 0 up-to-date, 0 skipped ==========' }
$b | Add-Member ScriptMethod Clean { param($w) $this.Cleans++ }
$mine.Solution.SolutionBuild = $b
$n = $mine.Cmds.Count
$pane2 = A @{ Name = 'TwinCAT'; Guid = '{2}'; Text = 'earlier'; TextDocument = $null; Problem = '' }
$ep2 = A @{ P = $pane2 }; $ep2 | Add-Member ScriptMethod GetText { param($e) $this.P.Text }
$sp2 = A @{ E = $ep2 }; $sp2 | Add-Member ScriptMethod CreateEditPoint { $this.E }
$pane2.TextDocument = A @{ StartPoint = $sp2; EndPoint = $null }
$mine.ToolWindows.OutputWindow.OutputWindowPanes = @($pane2, $pane)
$b | Add-Member NoteProperty Other $pane2
$r = Invoke-Op 'build' (A @{ clean = $false; max = 50 })
Check ($r.output -notmatch 'old' -and $r.output -match '1 succeeded' -and $r.before.total -eq 0) 'build: only the output of this build, error list read before and after'
$limit = $script:lastLimit
$b | Add-Member -Force ScriptMethod Build { param($w) $this.Other.Text += "`nC0032: from another pane"; $this.Pane.Text += '========== Build: 0 succeeded, 1 failed, 0 up-to-date, 0 skipped ==========' }
$b.LastBuildInfo = 1
$r = Invoke-Op 'build' (A @{ clean = $false; max = 50 })
$q = Invoke-Op 'build' (A @{ clean = $false; max = 50 })
Check ($r.output -match '1 failed' -and $r.output -match 'C0032' -and $r.output -notmatch 'earlier' -and $q.output -match '1 failed') 'build: text of the other panes too, the same result twice is not lost'
$o = Invoke-Op 'output' (A @{})
Check ($o.panes.Count -eq 2 -and $o.panes[0].name -eq 'TwinCAT' -and $o.panes[1].build) 'output: every pane with its name'
# 3.9: one PLC alone, a node that looks empty, XAE that has exited
$b.LastBuildInfo = 0
$b | Add-Member NoteProperty One ''
$b | Add-Member ScriptMethod BuildProject { param($c, $p, $w) if ($p -eq 'bad') { throw 'not a project' }; $this.One = $c + '#' + $p; $this.Pane.Text += '========== Build: 1 succeeded or up-to-date, 0 failed, 0 skipped ==========' }
$r = Invoke-Op 'build' (A @{ clean = $false; max = 50; plcproj = 'C:\w\P.plcproj'; config = 'Release|TwinCAT RT (x64)' })
Check ($b.One -eq 'Release|TwinCAT RT (x64)#C:\w\P.plcproj' -and $r.output -match 'or up-to-date' -and -not $r.built_whole_solution) 'build: one PLC alone'
$r = Invoke-Op 'build' (A @{ clean = $false; max = 50; plcproj = 'bad'; config = 'x' })
Check ($r.built_whole_solution -and $r.output -match '1 failed') 'build: where that is refused, the whole solution is built and it says so'
$t2 = $script:sm.Tree
$rt = A @{ Name = 'Tasks'; PathName = 'TIRT'; ChildCount = 1 }; $rt | Add-Member ScriptMethod Child { param($i) A @{ Name = 'PlcTask' } }
$t2['TIRT'] = $rt
$t2['TIPC^P^P Instance'] = A @{ Name = 'P Instance'; PathName = 'TIPC^P^P Instance'; ChildCount = 0 }
$t2['TIPC^P^P Instance^PlcTask Inputs'] = A @{ Name = 'PlcTask Inputs'; PathName = 'TIPC^P^P Instance^PlcTask Inputs'; ChildCount = 0 }
$r = Invoke-Op 'tree' (A @{ path = 'TIPC^P^P Instance'; depth = 1; max = 50 })
Check ($r.child_count -eq 1 -and $r.child_source -eq 'lookup' -and $r.children[0].name -eq 'PlcTask Inputs') 'tree: an instance that says 0 children is looked up by path'
$r = Invoke-Op 'lookup' (A @{ paths = @('TIPC^P^P Instance^PlcTask Inputs', 'TIPC^Nope') })
Check ($r.items.Count -eq 2 -and $r.items[0].found -and -not $r.items[1].found -and $r.tasks -contains 'PlcTask') 'lookup: many paths in one request'
$holdPid = $script:xaePid
$script:xaePid = $PID; $here = Test-XaeGone; $script:xaePid = 2147483000; $gone = Test-XaeGone; $script:xaePid = 0; $unknown = Test-XaeGone
$script:xaePid = $holdPid
Check (-not $here -and $gone -and -not $unknown) 'XAE gone: only when its process does not exist'
$b.LastBuildInfo = 0
# Without DTE2 the tool windows are $null in PowerShell: the window objects are the second way, and "cannot read" is not "empty".
$keep = $mine.ToolWindows
$mine.ToolWindows = $null
$r = Invoke-Op 'errors' (A @{ max = 5 })
Check (-not $r.list_readable -and $r.total -eq 0) 'errors: a list that cannot be reached is reported, not shown as empty'
$wins = A @{ E = (A @{ Object = $keep.ErrorList }); O = (A @{ Object = $keep.OutputWindow }) }
$wins | Add-Member ScriptMethod Item { param($k) if ($k -like '{D78612C7*') { return $this.E }; if ($k -like '{34E76E81*') { return $this.O }; throw 'no window' }
$mine | Add-Member NoteProperty Windows $wins -Force
$one = A @{ Count = 1 }; $one | Add-Member ScriptMethod Item { param($i) A @{ Description = 'C0077: x'; ErrorLevel = 4; FileName = 'A.TcPOU'; Line = 7; Project = 'P' } }
$el.ErrorItems = $one
$r = Invoke-Op 'errors' (A @{ max = 5 })
Check ($r.list_readable -and $r.counts.error -eq 1 -and $r.items[0].line -eq 7 -and $r.output -match 'C0032') 'errors and output through the window objects'
$el.ErrorItems = $items0
$mine.ToolWindows = $keep
Check ($mine.Cmds.Count -eq $n) 'build: no command is executed in the window (no focus change)'
Check ($limit -eq 180000) 'build: long retry limit; short for reads'

foreach ($op in 'activate', 'login', 'logout', 'plc_command') { Check ((Code { Invoke-Op $op (A @{ boot = $false }) }) -eq 'OFFLINE_MODE') ('offline: worker refuses ' + $op) }
Check ($mine.Solution.Sm.Log.Count -eq 0) 'offline: nothing reached the system manager'
Check ((Code { Invoke-Op 'consume' (A @{ path = 'TIID'; xml = '<TreeItem><DeviceDef><ScanBoxes>1</ScanBoxes></DeviceDef></TreeItem>' }) }) -eq 'OFFLINE_MODE') 'offline: field scan through raw XML refused'
Check ((Code { Invoke-Op 'xml' (A @{ path = 'TIID' }) }) -eq 'OFFLINE_MODE' -and (Code { Invoke-Op 'consume' (A @{ path = 'TIID'; xml = '<TreeItem><DeviceGrpDef><ReloadDevices>true</ReloadDevices></DeviceGrpDef></TreeItem>' }) }) -eq 'OFFLINE_MODE') 'offline: reading TIID starts a device scan, so it is refused'
Check ((Code { Invoke-Op 'target_set' (A @{ netid = '9.9.9.9.1.1' }) }) -eq 'OFFLINE_MODE' -and $mine.Solution.Sm.Net -eq '1.1.1.1.1.1') 'offline: foreign target refused'

# 4.3: the run commands of a start_control session. Stand-ins record what XAE would get.
$sm0 = $script:sm
$plc = New-Object PSObject -Property @{ BootProjectAutostart = $null; Boots = 0; Xml = (New-Object System.Collections.ArrayList); In = $false }
$plc | Add-Member ScriptMethod GenerateBootProject { param($on) $this.Boots++ }
$plc | Add-Member ScriptMethod ConsumeXml { param($x) [void]$this.Xml.Add($x); if ($x -match 'LoginCmd') { $this.In = $true } }
$plc | Add-Member ScriptMethod ProduceXml { param($b) '<TreeItem><LoggedIn>' + ([string]$this.In).ToLower() + '</LoggedIn></TreeItem>' }
$run = New-Object PSObject -Property @{ Net = '5.5.5.5.1.1'; Log = (New-Object System.Collections.ArrayList); Item = $plc }
$run | Add-Member ScriptMethod GetTargetNetId { $this.Net }
$run | Add-Member ScriptMethod LookupTreeItem { param($p) $this.Item }
$run | Add-Member ScriptMethod ActivateConfiguration { [void]$this.Log.Add('activate') }
$run | Add-Member ScriptMethod StartRestartTwinCAT { [void]$this.Log.Add('restart') }
$script:sm = $run
$gp = ${function:Get-Plcs}; $gl = ${function:Get-LocalNetId}; $gh = ${function:Use-Helper}
function Get-Plcs { return ,@(@{ name = 'P'; path = 'TIPC^P'; project_path = 'TIPC^P^P Project' }) }
function Get-LocalNetId { '5.5.5.5.1.1' }
function Use-Helper($n, $s) { $false }
$script:runSession = $true
$r = Invoke-Op 'activate' (A @{ boot = $true; autostart = $true })
Check ($r.activated -and $plc.Boots -eq 1 -and $plc.BootProjectAutostart -eq $true -and ($run.Log -join ',') -eq 'activate,restart') 'run session: boot project with autostart, activate, then restart'
$null = Invoke-Op 'activate' (A @{ boot = $true; autostart = $false })
Check ($plc.BootProjectAutostart -eq $false -and $plc.Boots -eq 2) 'run session: boot project without autostart when the PLC is to stay stopped'
$r = Invoke-Op 'plc_command' (A @{ command = 'reset_cold'; path = 'TIPC^P'; project_path = 'TIPC^P^P Project' })
Check ($r.logged_in_first -and $plc.Xml.Count -eq 2 -and $plc.Xml[0] -match '<LoginCmd>true' -and $plc.Xml[1] -match '<ResetColdCmd>true') 'PLC command: logs in first'
$r = Invoke-Op 'plc_command' (A @{ command = 'stop'; path = 'TIPC^P'; project_path = 'TIPC^P^P Project' })
Check (-not $r.logged_in_first -and $plc.Xml.Count -eq 3 -and $plc.Xml[2] -match '<StopCmd>true') 'PLC command: already logged in, no second login'
$null = Invoke-Op 'plc_command' (A @{ command = 'boot_project'; path = 'TIPC^P'; project_path = 'TIPC^P^P Project' })
Check ($plc.Boots -eq 3 -and $plc.BootProjectAutostart -eq $true -and $plc.Xml.Count -eq 3 -and $run.Log.Count -eq 4) 'PLC command: boot project alone, no restart'
$null = Invoke-Op 'login' (A @{ project_path = 'TIPC^P^P Project'; start = $true })
Check ($plc.Xml[3] -match '<LoginCmd>true</LoginCmd><StartCmd>true</StartCmd>') 'login and start in one request'
Check ((Code { Invoke-Op 'plc_command' (A @{ command = 'format_c'; path = 'x'; project_path = 'x' }) }) -eq 'INVALID_ARGS') 'PLC command: only the listed ones'
Check ((Code { Invoke-Op 'consume' (A @{ path = 'TIPC'; xml = '<TreeItem><Commands><StartCmd>true</StartCmd></Commands></TreeItem>' }) }) -eq 'OFFLINE_MODE') 'run session: no commands through raw XML'
$n = $plc.Xml.Count
$r = Invoke-Op 'xml' (A @{ path = 'TIID' })
$null = Invoke-Op 'consume' (A @{ path = 'TIID^M'; xml = '<TreeItem><DeviceDef><ScanBoxes>1</ScanBoxes></DeviceDef></TreeItem>' })
Check ($r.xml -match 'LoggedIn' -and $plc.Xml.Count -eq $n + 1 -and $plc.Xml[$n] -match 'ScanBoxes') 'run session: a field scan of this PC reaches XAE'
Check ((Code { Invoke-Op 'consume' (A @{ path = 'TIID'; xml = '<TreeItem><ScanBoxes>1</ScanBoxes><StartCmd>true</StartCmd></TreeItem>' }) }) -eq 'OFFLINE_MODE') 'run session: no command hidden behind a scan'
$keepDte = $script:dte
function NewDoc($n, $ok) { $d = New-Object PSObject -Property @{ FullName = (Join-Path $tmp $n); Saved = $false; Ok = $ok }; $d | Add-Member ScriptMethod Save { if (-not $this.Ok) { throw 'locked' }; $this.Saved = $true }; $d }
$docA = NewDoc 'A.TcVIS' $true; $docB = NewDoc 'B.TcVIS' $true; $docC = NewDoc 'C.TcVIS' $false
$script:dte = New-Object PSObject -Property @{ Documents = @($docA, $docB, $docC) }
$r = Invoke-Op 'save_docs' (A @{ files = @($docA.FullName, $docC.FullName) })
Check ($docA.Saved -and -not $docB.Saved -and $r.unsaved.Count -eq 2 -and $r.problems.Count -eq 1) 'save_docs: only the named documents, and what stayed unsaved'
$script:dte = $keepDte
$bad = New-Object PSObject -Property @{ BootProjectAutostart = $null }
$bad | Add-Member ScriptMethod GenerateBootProject { param($on) throw 'does not compile' }
$run.Item = $bad; $n = $run.Log.Count
Check ((Code { Invoke-Op 'activate' (A @{ boot = $true; strict = $true }) }) -eq 'BUILD_FAILED' -and $run.Log.Count -eq $n) 'own project: a PLC that does not compile stops before the activation'
$r = Invoke-Op 'activate' (A @{ boot = $true })
Check ($r.warnings.Count -eq 1 -and $run.Log.Count -eq $n + 2) 'workspace project: a boot project that fails stays a warning'
$run.Item = $plc
$run.Net = '127.0.0.1.1.1'; $n = $run.Log.Count
$r = Invoke-Op 'activate' (A @{ boot = $false })
Check ($r.activated -and $run.Log.Count -eq $n + 2) 'run session: a project whose target is <Local> (127.0.0.1.1.1) is this PC'
function Get-LocalNetId { '' }
Check (Test-LocalTarget '127.0.0.1.1.1') 'local target: also when the registry gives no NetId'
Check (-not (Test-LocalTarget '9.9.9.9.1.1') -and -not (Test-LocalTarget '')) 'local target: nothing else is let through then'
function Get-LocalNetId { '5.5.5.5.1.1' }
$run.Net = '9.9.9.9.1.1'; $n = $run.Log.Count
Check ((Code { Invoke-Op 'xml' (A @{ path = 'TIID' }) }) -eq 'TARGET_NOT_ALLOWED') 'run session: no scan on another target'
Check ((Code { Invoke-Op 'activate' (A @{ boot = $true }) }) -eq 'TARGET_NOT_ALLOWED' -and $run.Log.Count -eq $n) 'run session: another target is refused by the worker itself'
$script:runSession = $false; $script:sm = $sm0
Set-Item function:Get-Plcs $gp; Set-Item function:Get-LocalNetId $gl; Set-Item function:Use-Helper $gh
Check ([TcMcp.Rot]::ParsePid('!TcXaeShell.DTE.15.0:4711', @('TcXaeShell.DTE.15.0')) -eq 4711 -and [TcMcp.Rot]::ParsePid('!Excel.Application:5', @('TcXaeShell.DTE.15.0')) -eq 0) 'ROT name parsing'
$env:TCMCP_CACHE = Join-Path $tmp 'cache'; $script:cache = $env:TCMCP_CACHE
Add-Compiled 'x' 'public static class TcxCacheA { public static int V() { return 7; } }' @()
Check ([TcxCacheA]::V() -eq 7 -and @(Get-ChildItem $script:cache -Filter 'x_*.dll').Count -eq 1) 'compiled helper kept for the next start'

# 3.8: tree items that list their children, as the real ones do
Add-Type -TypeDefinition @'
using System.Collections;
public class TcxItem : IEnumerable { public string Name { get; set; } public ArrayList Kids = new ArrayList(); public string Got;
  public TcxItem(string n) { Name = n; } public string PathName { get { return Name; } } public int ChildCount { get { return Kids.Count; } } public object Child(int i) { return Kids[i - 1]; }
  public IEnumerator GetEnumerator() { return Kids.GetEnumerator(); } public string ProduceXml(bool b) { return "<" + Name + "/>"; } public void ConsumeXml(string x) { Got = x; } }
public class TcxSm { public Hashtable T = new Hashtable(); public object LookupTreeItem(string p) { if (!T.ContainsKey(p)) throw new System.Exception("not found"); return T[p]; } public string GetTargetNetId() { return "1"; } }
'@
$hold = $script:sm
$script:sm = [TcxSm]::new()
$tcxTask = [TcxItem]::new('PlcTask'); $tcxPlc = [TcxItem]::new('PLC1'); $tcxRoot = [TcxItem]::new('TIPC')
[void]$tcxPlc.Kids.Add(([TcxItem]::new('PLC1 Instance'))); [void]$tcxRoot.Kids.Add($tcxPlc)
$script:sm.T['TIRT^PlcTask'] = $tcxTask; $script:sm.T['TIPC^PLC1'] = $tcxPlc; $script:sm.T['TIPC'] = $tcxRoot
Check ((Invoke-Op 'xml' (A @{ path = 'TIRT^PlcTask' })).xml -eq '<PlcTask/>') 'xml: an item without children (a task) is read'
$null = Invoke-Op 'consume' (A @{ path = 'TIRT^PlcTask'; xml = '<a/>' })
Check ($tcxTask.Got -eq '<a/>') 'consume: a task is written'
Check ((Invoke-Op 'xml' (A @{ path = 'TIPC^PLC1' })).xml -eq '<PLC1/>') 'xml: the item itself, not its child'
Check ($null -eq (Get-Plcs)[0].project_path) 'plcs: no PLC project node'
$script:sm.T['TIPC^PLC1^PLC1 Project'] = [TcxItem]::new('PLC1 Project')
Check ((Get-Plcs)[0].project_path -eq 'TIPC^PLC1^PLC1 Project') 'plcs: the PLC project is found although it is not listed as a child'
Check ((Code { Invoke-Op 'xml' (A @{ path = 'TIRT^None' }) }) -eq 'OBJECT_NOT_FOUND') 'lookup: a missing node is still an error'
$script:sm = $hold

# 3.1: variants, claims, empty nodes, single project build, TwinSAFE
$script:interopTried = $true; $script:interop = $null
function New-Item2([string]$n) {
    $o = A @{ Name = $n; PathName = ('X^' + $n); Disabled = 0; PvDisable = $false; ResourcesCount = 1; Claimed = 0 }
    $o | Add-Member ScriptMethod CreateChild { param($n, $s, $b, $i) if ($s -eq 4711) { return (A @{ Name = ''; PathName = '' }) }; if ($s -eq 4712) { return $null }; return (New-Item2 $n) }
    $o | Add-Member ScriptMethod ClaimResources { param($i) $this.Claimed = $i }
    return $o
}
$node = New-Item2 'N'
function Lookup([string]$p) { return $node }
$script:sm = A @{ ProjectVariantConfig = '<a/>'; CurrentProjectVariant = 'V1' }
$r = Invoke-Op 'disable' (A @{ path = 'TIID^A'; disable = $true; per_variant = $true })
Check ($r.disabled -and $node.PvDisable -and $node.Disabled -eq 1) 'disable for one variant'
$null = Invoke-Op 'variant_set' (A @{ config = '<b/>' }); $r = Invoke-Op 'variant_set' (A @{ current = 'V2' })
Check ($r.config -eq '<b/>' -and $r.current -eq 'V2') 'variants: only the given part is written'
Check ((Invoke-Op 'claim' (A @{ path = 'TIID^A'; index = 0 })).resources -eq 1 -and $node.Claimed -eq 0) 'resources: counting claims nothing'
Check ((Code { Invoke-Op 'claim' (A @{ path = 'TIID^A'; index = 2 }) }) -eq 'OBJECT_NOT_FOUND') 'claim: number out of range refused'
Check ((Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; subtype = 1; info = '' })).name -eq 'B') 'create: name read back'
Check ((Code { Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; subtype = 4711 }) }) -eq 'BAD_NODE' -and (Code { Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; subtype = 4712 }) }) -eq 'BAD_NODE') 'create: an empty node is an error'
$sub = A @{ Name = 'Drv'; Kind = 'x'; UniqueName = 'F\Drv.vcxproj' }
$script:dte = $mine
$mine.Solution.Projects = @((A @{ Name = 'F'; Kind = '{66A26720-8FB5-11D2-AA7E-00C04F688DDE}'; UniqueName = 'F'; ProjectItems = @((A @{ SubProject = $sub })) }))
$b | Add-Member NoteProperty Built ''
$b | Add-Member -Force ScriptMethod BuildProject { param($c, $u, $w) $this.Built = $c + '|' + $u }
$r = Invoke-Op 'build_project' (A @{ project = 'Drv'; config = 'Release|TwinCAT RT (x64)'; max = 10 })
Check ($b.Built -eq 'Release|TwinCAT RT (x64)|F\Drv.vcxproj') 'build one project, also inside a solution folder'
Check ((Code { Invoke-Op 'link_many' (A @{ rows = @((A @{ a = 'TIPC^a'; b = 'TIID^b' }), (A @{ a = 'TIPC^a'; b = 'TISC^x' })) }) }) -eq 'SAFETY_READ_ONLY') 'link_many: one TwinSAFE end refuses the whole request'
foreach ($op in 'create', 'delete', 'rename', 'consume', 'link', 'import_child', 'disable') {
    Check ((Code { Invoke-Op $op (A @{ path = ' tisc^S'; parent = 'TISC'; a = 'TIID^x'; b = 'TISC^y'; name = 'n'; xml = '<TreeItem/>' }) }) -eq 'SAFETY_READ_ONLY') ('TwinSAFE is read only: ' + $op)
}
# 5.1: devices named in several ways, C++ wizards, the error list, network cards, a Scope project added
$script:asked = New-Object System.Collections.ArrayList
function Refuse([int]$hr) { throw (New-Object Runtime.InteropServices.COMException 'refused', $hr) }
$node = New-Item2 'N'
$node | Add-Member -Force ScriptMethod CreateChild { param($n, $s, $b, $i) [void]$script:asked.Add("$s/$i"); if ($i -eq 'GOOD') { return (New-Item2 $n) }; if ($i -eq 'BUSY') { Refuse -2147418111 }; Refuse -1739522045 }
$r = Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; tries = @((A @{ subtype = 9099; info = 'EL7211' }), (A @{ subtype = 9099; info = 'GOOD' }), (A @{ subtype = 1; info = 'NEVER' })) })
Check ($r.name -eq 'B' -and $r.used.info -eq 'GOOD' -and $r.refused.Count -eq 1 -and ($script:asked -join ' ') -eq '9099/EL7211 9099/GOOD') 'create: the next way is tried only after "unknown type", and stops at the first that works'
Check ((Code { Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; tries = @((A @{ subtype = 9099; info = 'x' }), (A @{ subtype = 9099; info = 'y' })) }) }) -eq 'TYPE_UNKNOWN') 'create: all ways refused'
$script:asked.Clear()
Check ((Code { Invoke-Op 'create' (A @{ parent = 'TIID'; name = 'B'; tries = @((A @{ subtype = 9099; info = 'BUSY' }), (A @{ subtype = 9099; info = 'GOOD' })) }) }) -ne 'NONE' -and $script:asked.Count -eq 1) 'create: any other error ends it at once'
$r = Invoke-Op 'cpp_create' (A @{ parent = 'TIXC'; name = 'C'; tries = @((A @{ subtype = 0; info = 'x' }), (A @{ subtype = 0; info = 'GOOD' })) })
Check ($r.created -and $r.name -eq 'C') 'cpp_create: name of the wizard, then its file'
Check ((Code { Invoke-Op 'cpp_create' (A @{ parent = 'TIXC'; name = 'C'; subtype = 0; info = 'x' }) }) -eq 'CPP_WIZARD_FAILED') 'cpp_create: a refused wizard is named'
$keepFns = @(${function:Get-Errors}, ${function:Use-Vs})
$script:left = 2
function Get-Errors($max) { return @{ total = $script:left; counts = @{ error = $script:left; warning = 0; message = 0 }; items = @(1..2 | ForEach-Object { @{ level = 'error'; text = 'old' } }); list_readable = $true } }
function Use-Vs { return $false }
$was = $mine
$mine | Add-Member -Force ScriptMethod ExecuteCommand { param($c) [void]$this.Cmds.Add($c); if ($c -match 'ErrorList') { if ($script:noClear) { throw 'not available' }; $script:left = 0 } }
$script:dte = $mine; $script:noClear = $true
$r = Clear-ErrorList
Check (-not $r.cleared -and $r.problem -and $r.left.error -eq 2) 'error list: a missing command is told, not hidden'
$script:noClear = $false
$r = Clear-ErrorList
Check ($r.cleared -and $r.before.error -eq 2 -and $r.left.error -eq 0 -and $r.errors.Count -eq 2 -and $r.command -match 'ErrorList') 'error list: cleared and read back, with what was in it'
${function:Get-Errors} = $keepFns[0]; ${function:Use-Vs} = $keepFns[1]
function Get-CimInstance { return @((A @{ Name = 'Intel'; NetConnectionID = 'LAN'; GUID = '{1}'; MACAddress = '00:01'; ServiceName = 'e1d'; NetConnectionStatus = 2 }), (A @{ Name = 'Virtual'; NetConnectionID = ''; GUID = $null; MACAddress = $null; ServiceName = ''; NetConnectionStatus = $null })) }
$r = Invoke-Op 'adapters' (A @{})
Check ($r.adapters.Count -eq 1 -and $r.adapters[0].connected -and $r.adapters[0].guid -eq '{1}') 'adapters: only cards that can be bound'
Remove-Item function:Get-CimInstance
$prjWas = $mine.Solution.Projects
$mine.Solution.Projects = @()
$mine.Solution | Add-Member -Force ScriptMethod AddFromFile { param($f, $x) $this.Projects = @((A @{ Name = 'Scope'; Kind = 'x'; FullName = $f; ProjectItems = @((New-Object PSObject -Property @{ Name = 'A.tcscopex' })) })) }
$mine.Solution | Add-Member -Force ScriptMethod SaveAs { param($f) $script:savedAs = $f }
$r = Invoke-Op 'scope_add' (A @{ file = 'C:\w\Scope.tcmproj'; item = '' })
Check ($r.added -and @($r.scopes).Count -eq 1 -and $r.scopes[0].name -eq 'A.tcscopex' -and $script:savedAs -eq $mine.Solution.FullName) 'scope_add: the project joins the open solution, which is saved'
$mine.Solution.Projects = $prjWas

# 3.2: silent mode, errors first, position, details of a failure, mapping, platform
$script:sm = $null
$set = A @{ SilentMode = $false; Turns = (New-Object System.Collections.ArrayList) }
$own = New-Dte $slnA $true
$own | Add-Member NoteProperty Settings $set
$own | Add-Member ScriptMethod GetObject { param($n) if ($n -ne 'TcAutomationSettings') { throw 'unknown object' }; return $this.Settings }
$script:dte = $own; $script:owned = $true; $script:autoSettings = $null; $script:silentPolicy = 'own'
$on = Enter-Silent 'build'
Check ($on -and $set.SilentMode) 'silent mode is on while an operation runs'
Exit-Silent $on
Check (-not $set.SilentMode) 'and off afterwards'
Check (-not (Enter-Silent 'tree') -and -not $set.SilentMode) 'reading does not touch it'
$set.SilentMode = $true
$on = Enter-Silent 'build'; Exit-Silent $on
Check (-not $on -and $set.SilentMode) 'silent mode that was on before stays on'
$set.SilentMode = $false; $script:owned = $false
Check (-not (Enter-Silent 'build') -and -not $set.SilentMode) 'an XAE the user opened keeps its message boxes'
$script:silentPolicy = 'all'; $on = Enter-Silent 'build'
Check ($on -and $set.SilentMode) 'policy all covers it too'
Exit-Silent $on
$script:owned = $true; $script:silentPolicy = 'off'
Check (-not (Enter-Silent 'build')) 'policy off'
$script:silentPolicy = 'own'
$bare = New-Dte $slnA $true; $script:dte = $bare; $script:autoSettings = $null
Check (-not (Enter-Silent 'build') -and $script:silentProblem) 'an XAE without this setting still works, the reason is kept'
$script:silentFails = 0

$list = New-Object System.Collections.ArrayList
for ($i = 1; $i -le 300; $i++) { [void]$list.Add((A @{ Description = "warning $i"; ErrorLevel = 2; FileName = 'A.TcPOU'; Line = $i; Project = 'P' })) }
[void]$list.Add((A @{ Description = 'C0046: nOld not defined'; ErrorLevel = 4; FileName = 'Main.TcPOU'; Line = 3; Project = 'P' }))
$items1 = A @{ Count = 301; L = $list }
$items1 | Add-Member ScriptMethod Item { param($i) $this.L[$i - 1] }
$own | Add-Member NoteProperty ToolWindows (A @{ ErrorList = (A @{ ErrorItems = $items1; ShowErrors = $true; ShowWarnings = $true; ShowMessages = $true }) })
$script:dte = $own
$sm2 = New-Sm
$sm2 | Add-Member ScriptMethod GetLastErrorMessages { ' box not found ' }
$sm2 | Add-Member ScriptMethod ProduceMappingInfo { $this.Map }
$sm2 | Add-Member ScriptMethod ConsumeMappingInfo { param($x) $this.Map = $x }
$sm2 | Add-Member ScriptMethod ClearMappingInfo { $this.Map = '<VarLinks/>' }
$sm2 | Add-Member ScriptMethod UnlinkVariables { param($x, $y) [void]$this.Log.Add("unlink $x|$y") }
$sm2 | Add-Member NoteProperty Map '<VarLinks><OwnerA Name="TIPC^P^I"><OwnerB Name="TIID^T"><Link VarA="M.a" VarB="In"/></OwnerB><OwnerB Name="TISC^S"><Link VarA="M.s" VarB="Out"/></OwnerB></OwnerA></VarLinks>'
$sm2 | Add-Member NoteProperty ConfigurationManager (A @{ ActiveTargetPlatform = 'TwinCAT RT (x86)' })
$script:sm = $sm2
$r = Invoke-Op 'errors' (A @{ max = 5 })
Check ($r.items[0].level -eq 'error' -and $r.items.Count -eq 5 -and $r.total -eq 301 -and $r.matched -eq 301 -and $r.truncated -and $r.counts.warning -eq 300) 'errors: the only error comes before 300 warnings'
$r = Invoke-Op 'errors' (A @{ max = 50; level = 'warning'; text = 'WARNING 30' })
Check ($r.matched -eq 2 -and -not $r.truncated -and $r.system_messages -eq 'box not found') 'errors: filter by level and text, system messages'
$h = Get-FailureDetail 'link'
Check ($h.system_messages -eq 'box not found' -and (Get-FailureDetail 'errors').Count -eq 0) 'failure details: messages of the system manager for changes only'

$sm2 | Add-Member ScriptMethod LinkVariables { param($x, $y) if ($y -match 'bad') { throw 'no such variable' }; [void]$this.Log.Add("link $x|$y") }
$r = Invoke-Op 'link_many' (A @{ rows = @((A @{ a = 'P1'; b = 'I1' }), (A @{ a = 'P2'; b = 'bad' }), (A @{ a = 'P3'; b = 'I3' })) })
Check ($r.items.Count -eq 3 -and $r.items[0].ok -and -not $r.items[1].ok -and $r.items[1].error -match 'no such variable' -and $r.items[2].ok -and $sm2.Log -contains 'link P3|I3') 'link_many: a refused link is reported and the others still follow'
$sm2.Log.Clear()
Check ((Code { Invoke-Op 'mapping_clear' (A @{}) }) -eq 'SAFETY_READ_ONLY' -and $sm2.Map -match 'M\.a') 'mapping: not cleared while a TwinSAFE link exists'
Check ((Code { Invoke-Op 'mapping_import' (A @{ xml = $sm2.Map }) }) -eq 'SAFETY_READ_ONLY') 'mapping: a file with TwinSAFE links is refused'
Check ((Code { Invoke-Op 'unlink' (A @{ a = 'TIPC^P^I^M.s'; b = '' }) }) -eq 'SAFETY_READ_ONLY' -and $sm2.Log.Count -eq 0) 'unlink all: refused for a variable with a TwinSAFE link'
$null = Invoke-Op 'unlink' (A @{ a = 'TIPC^P^I^M.a'; b = '' })
Check ($sm2.Log[0] -eq 'unlink TIPC^P^I^M.a|') 'unlink all: other variables'
$null = Invoke-Op 'mapping_import' (A @{ xml = '<VarLinks><OwnerA Name="TIPC^Q"/></VarLinks>' })
Check ($sm2.Map -match 'TIPC\^Q') 'mapping import'
$null = Invoke-Op 'mapping_clear' (A @{})
Check ($sm2.Map -eq '<VarLinks/>') 'mapping clear'
$r = Invoke-Op 'platform_set' (A @{ platform = 'TwinCAT RT (x64)' })
Check ($r.old -eq 'TwinCAT RT (x86)' -and (Invoke-Op 'platform_get' (A @{})).platform -eq 'TwinCAT RT (x64)') 'target platform is written and read back'

function New-Parent([bool]$sorts) {
    $o = A @{ Name = 'Dev'; PathName = 'TIID^Dev'; Kids = (New-Object System.Collections.ArrayList); Sorts = $sorts }
    foreach ($n in 'Term 1', 'Term 2') { [void]$o.Kids.Add((A @{ Name = $n; PathName = ('TIID^Dev^' + $n) })) }
    $o | Add-Member ScriptProperty ChildCount { $this.Kids.Count }
    $o | Add-Member ScriptMethod Child { param($i) $this.Kids[$i - 1] }
    $o | Add-Member ScriptMethod CreateChild { param($n, $s, $b, $i)
        $c = A @{ Name = $n; PathName = ('TIID^Dev^' + $n) }; $at = $this.Kids.Count
        if ($b -and -not $this.Sorts) { for ($k = 0; $k -lt $this.Kids.Count; $k++) { if ($this.Kids[$k].Name -ceq $b) { $at = $k } } }
        $this.Kids.Insert($at, $c); return $c }
    return $o
}
$node = New-Parent $false
$r = Invoke-Op 'create' (A @{ parent = 'TIID^Dev'; name = 'New'; subtype = 9099; before = 'term 2'; info = 'EL1008' })
Check ($r.placed -and $r.before -eq 'Term 2' -and $node.Kids[1].Name -eq 'New') 'create: placed before the given node'
Check ((Code { Invoke-Op 'create' (A @{ parent = 'TIID^Dev'; name = 'X'; subtype = 9099; before = 'Term 9' }) }) -eq 'OBJECT_NOT_FOUND' -and $node.Kids.Count -eq 3) 'create: an unknown neighbour creates nothing'
$node = New-Parent $true
Check ((Invoke-Op 'create' (A @{ parent = 'TIID^Dev'; name = 'New'; subtype = 9099; before = 'Term 1' })).placed -eq $false) 'create: a different position is reported'
$node | Add-Member ScriptMethod PlcOpenImport { param($f, $o, $s, $d) $this.Name = "$f|$o|$s|$d" }
$null = Invoke-Op 'plcopen_import' (A @{ project_path = 'TIPC^P'; file = 'f.xml'; options = 3; selection = 'POUs.A'; folders = $true })
Check ($node.Name -eq 'f.xml|3|POUs.A|True') 'PLCopen import passes the rule for existing objects'
Check ((Code { Invoke-Op 'plcopen_import' (A @{ project_path = 'TIPC^P'; file = 'f.xml'; options = 9 }) }) -eq 'INVALID_ARGS') 'PLCopen import: unknown rule refused'

# 3.3: bound task, own file, library repositories, clean, selection and login state.
$node = A @{ Name = 'PlcTask'; LinkedTask = 'TIRT^PlcTask'; SaveInOwnFile = $false; Libs = (New-Object System.Collections.ArrayList) }
$node | Add-Member ScriptMethod InstallLibrary { param($r, $f, $o) [void]$this.Libs.Add("$r|$o") }
Check ((Invoke-Op 'task_linked' (A @{ ref_path = 'TIPC^P^P Project^PlcTask' })).task -eq 'TIRT^PlcTask') 'the task of a PLC is read'
Check (-not (Invoke-Op 'own_file' (A @{ path = 'TIID' })).own_file -and -not $node.SaveInOwnFile) 'own file: reading changes nothing'
Check ((Invoke-Op 'own_file' (A @{ path = 'TIID'; set = $true })).own_file) 'own file: written and read back'
Check ((Code { Invoke-Op 'own_file' (A @{ path = 'TISC^S'; set = $false }) }) -eq 'SAFETY_READ_ONLY' -and $node.SaveInOwnFile) 'own file: TwinSAFE refused'
Check ((Code { Invoke-Op 'repositories' (A @{ refs_path = 'R' }) }) -eq 'UNSUPPORTED') 'repositories: missing interop library is said'
Check ((Code { Invoke-Op 'library_install' (A @{ refs_path = 'R'; repository = 'System'; file = (Join-Path $tmp 'none.library') }) }) -eq 'FILE_NOT_FOUND' -and $node.Libs.Count -eq 0) 'library: a missing file installs nothing'
$null = Invoke-Op 'library_install' (A @{ refs_path = 'R'; repository = 'System'; file = $slnA; overwrite = $false })
Check ($node.Libs[0] -eq 'System|False') 'library: installed without overwriting'
$sb = A @{ Cleans = 0; Quiet = $null }
$sb | Add-Member ScriptMethod Clean { param($w) $this.Cleans++; $this.Quiet = $script:dte.SuppressUI }
$hold = @($script:dte, $script:sm, $script:owned)
$script:dte = New-Dte $slnA $true; $script:dte.Solution.SolutionBuild = $sb; $script:sm = $script:dte.Solution.Sm; $script:owned = $true
Check ((Invoke-Op 'clean' (A @{})).cleaned -and $sb.Cleans -eq 1 -and $sb.Quiet -and -not $script:dte.SuppressUI) 'clean: once, without dialogs, no build'
$script:dte | Add-Member NoteProperty ActiveDocument (A @{ FullName = 'C:\w\MAIN.TcPOU' })
$script:dte | Add-Member NoteProperty SelectedItems @((A @{ Name = 'MAIN' }), (A @{ Name = 'POUs' }))
$f = Get-Focus
Check ($f.active_document -eq 'C:\w\MAIN.TcPOU' -and ($f.selected -join ',') -eq 'MAIN,POUs' -and $script:dte.Cmds.Count -eq 0) 'focus: read without running a command'
foreach ($v in @(@('true', $true), @('0', $false), @('?', $null))) {
    $q = A @{ X = ('<TreeItem><PlcProjectDef><LoggedIn>' + $v[0] + '</LoggedIn></PlcProjectDef></TreeItem>') }
    $q | Add-Member ScriptMethod ProduceXml { param($r) $this.X }
    $script:sm.Tree['TIPC^Q'] = $q
    Check ((Get-LoggedIn 'TIPC^Q') -eq $v[1]) ('login state: ' + $v[0])
}
Check ($null -eq (Get-LoggedIn 'TIPC^None')) 'login state: unknown stays unknown'
$script:dte = $hold[0]; $script:sm = $hold[1]; $script:owned = $hold[2]

# 4.0: the TwinCAT version chosen in the Remote Manager
$hold = @($script:dte)
$script:dte = A @{ Version = '15.0' }
$script:dte | Add-Member ScriptMethod GetObject { param($n) if ($n -ne 'TcRemoteManager') { throw 'no' }; return (New-Object PSObject -Property @{ Version = '3.1.4024.53'; Versions = @('3.1.4024.53', '3.1.4024.79') }) }
$r = Invoke-Op 'remote_manager' (A @{})
Check ($r.version -eq '3.1.4024.53' -and $r.versions.Count -eq 2) 'remote manager: chosen and available versions'
$script:dte = $hold[0]

# 4.0: Scope documents of the solution, also in folders; a recording always stops, also when it fails.
$meas = A @{ Log = (New-Object System.Collections.ArrayList); Bad = $false }
$meas | Add-Member ScriptMethod ShowControl { [void]$this.Log.Add('show') }
$meas | Add-Member ScriptMethod StartRecord { [void]$this.Log.Add('start') }
$meas | Add-Member ScriptMethod StopRecord { [void]$this.Log.Add('stop') }
$meas | Add-Member ScriptMethod SaveSVD { param($f) if ($this.Bad) { throw 'no data' }; [void]$this.Log.Add('save ' + $f) }
$doc = A @{ Name = 'Axis.tcscopex'; Object = $meas }
$sproj = A @{ Name = 'Scope'; Kind = 'm'; UniqueName = 'F\Scope.tcmproj'; ProjectItems = @($doc, (A @{ Name = 'readme.txt' })) }
$hold = @($script:dte); $script:dte = $mine
$mine.Solution.Projects = @((A @{ Name = 'F'; Kind = '{66A26720-8FB5-11D2-AA7E-00C04F688DDE}'; UniqueName = 'F'; ProjectItems = @((A @{ SubProject = $sproj })) }))
$r = Invoke-Op 'scope_list' (A @{})
Check ($r.scopes.Count -eq 1 -and $r.scopes[0].name -eq 'Axis.tcscopex' -and $r.scopes[0].project -eq 'Scope') 'scope: documents inside a solution folder are found'
$r = Invoke-Op 'scope_record' (A @{ project = 'Scope'; item = 'Axis.tcscopex'; seconds = 1; file = 'C:\x.svdx' })
Check ((@($meas.Log) -join '|') -eq 'show|start|stop|save C:\x.svdx' -and $r.seconds -ge 1) 'scope: start, wait, stop, save'
$meas.Bad = $true; $meas.Log.Clear()
Check ((Code { Invoke-Op 'scope_record' (A @{ project = 'Scope'; item = 'Axis.tcscopex'; seconds = 1; file = 'x' }) }) -ne 'NONE' -and @($meas.Log) -contains 'stop') 'scope: a failed save is an error and the recording has stopped'
Check ((Code { Invoke-Op 'scope_record' (A @{ project = 'Scope'; item = 'None.tcscopex'; seconds = 1; file = 'x' }) }) -eq 'OBJECT_NOT_FOUND') 'scope: an unknown document'
$script:dte = $hold[0]

# The main loop itself: a failing operation answers with details and leaves silent mode off.
$node = A @{ Name = 'N'; PathName = 'TIID^N' }
$node | Add-Member ScriptMethod ConsumeXml { param($x) if (-not $set.SilentMode) { throw 'not silent' }; throw 'consume failed' }
$node | Add-Member ScriptMethod GetLastXmlError { 'line 1: unknown element' }
$node | Add-Member ScriptMethod ProduceXml { param($r) '<TreeItem/>' }
$script:dte = $own; $script:autoSettings = $null; $script:owned = $true; $set.SilentMode = $false
$script:stdin = New-Object IO.StringReader('{"id":1,"op":"consume","args":{"path":"TIID^N","xml":"<TreeItem/>"}}' + "`n" + '{"id":2,"op":"xml","args":{"path":"TIID^N","max":100}}' + "`n")
$real = $script:stdout; $script:stdout = New-Object IO.StringWriter
. ([scriptblock]::Create($text.Substring($cut)))
$ans = @($script:stdout.ToString().Trim() -split "`n" | ForEach-Object { $_.Substring($MARK.Length) | ConvertFrom-Json })
$script:stdout = $real
Check (-not $ans[0].ok -and $ans[0].error -match 'consume failed.*unknown element' -and $ans[0].detail.xml_error -and $ans[0].detail.system_messages -eq 'box not found') 'loop: the XML error and system messages reach the caller'
Check (-not $set.SilentMode -and $ans[1].ok) 'loop: silent mode is off again after a failure, the next request works'
$script:dte = $own; $script:xaePid = 2147483000
$script:stdin = New-Object IO.StringReader('{"id":1,"op":"xml","args":{"path":"TIID^N","max":100}}' + "`n" + '{"id":2,"op":"status","args":{}}' + "`n")
$script:stdout = New-Object IO.StringWriter
. ([scriptblock]::Create($text.Substring($cut)))
$ans = @($script:stdout.ToString().Trim() -split "`n" | ForEach-Object { $_.Substring($MARK.Length) | ConvertFrom-Json })
$script:stdout = $real
Check ($ans[0].code -eq 'XAE_DIED' -and $ans[1].ok -and -not $ans[1].data.started) 'loop: after XAE has exited nothing says started any more'
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
[Console]::WriteLine('PASS ' + $script:count + ' worker checks (stand-in objects, no XAE)')
