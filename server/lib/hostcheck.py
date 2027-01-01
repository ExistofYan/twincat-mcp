"""Can the TwinCAT runtime start on this PC at all? Read-only: Windows, its virtualization features and the TwinCAT version.

Beckhoff's system requirements (infosys, tc3_overview/6162419083): build 4024 supports Windows 11 for the runtime from 4024.68,
build 4026 from 4026.16; the real-time runtime cannot start where Hyper-V runs, which includes virtualization-based security.
Nothing here is changed: these are settings of the PC, and its administrator decides about them.
"""
import json, os, re, subprocess

HOST = None            # tests put a dict here
_kept = None
WIN11 = 22000
WIN11_FROM = {4024: 68, 4026: 16}
_SCRIPT = r'''$ErrorActionPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
$s=Get-CimInstance Win32_ComputerSystem
$g=Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard
$p=@(Get-CimInstance Win32_Processor)[0]
$e=@(Get-WinEvent -FilterHashtable @{LogName='Application','System';Level=1,2,3;StartTime=(Get-Date).AddMinutes(-RECENT)} -MaxEvents 400 | Where-Object {$_.ProviderName -match '^(Tc|TwinCAT|Beckhoff)'} | Select-Object -First 12 | ForEach-Object {(''+$_.Message) -replace '\s+',' '})
@{hypervisor=$s.HypervisorPresent;vbs=$g.VirtualizationBasedSecurityStatus;vt=$p.VirtualizationFirmwareEnabled;events=$e}|ConvertTo-Json -Compress'''


def _query(minutes):
    ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    try:
        r = subprocess.run([ps, '-NoProfile', '-NonInteractive', '-Command', _SCRIPT.replace('RECENT', str(minutes))], stdin=subprocess.DEVNULL, capture_output=True, timeout=25, creationflags=0x08000000)
        got = json.loads(r.stdout.decode('utf-8', 'replace').strip().lstrip('\ufeff') or '{}')
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return got if isinstance(got, dict) else {}


def read(fresh=False, minutes=120):
    """{windows, xar, hypervisor, vbs, vt, events}. What could not be read is None: it is never taken for good.
    events: what TwinCAT wrote into the Windows event log in the last minutes."""
    global _kept
    if HOST is not None:
        return dict(HOST)
    if os.name != 'nt':
        return {}
    if _kept is None or fresh:
        import sys
        from tools import environment
        v, q = sys.getwindowsversion(), _query(minutes)
        # platform_version is the true version; the plain fields depend on what the program says it is compatible with
        build = v.platform_version[2] if getattr(v, 'platform_version', None) else v.build
        ev = q.get('events')
        _kept = {'windows': max(build, v.build), 'server': v.product_type != 1, 'xar': environment.runtime_version()[0], 'hypervisor': q.get('hypervisor'), 'vbs': q.get('vbs'), 'vt': q.get('vt'),
                 'events': [str(x) for x in (ev if isinstance(ev, list) else [ev] if ev else [])]}
    return dict(_kept)


def _tc(xar):
    """(4024, 53) from 3.1.4024.53, or None."""
    m = re.search(r'\b(40\d\d)\.(\d+)', str(xar or ''))
    return (int(m[1]), int(m[2])) if m else None


def problems(h=None):
    """[{code, why, next, source}]: reasons why the local runtime cannot, or need not, start here. Empty: nothing found."""
    h = read() if h is None else h
    out, tc, win = [], _tc(h.get('xar')), h.get('windows')
    if h.get('vbs') == 2 or h.get('hypervisor'):
        what = '基于虚拟化的安全性（VBS）正在运行' if h.get('vbs') == 2 else '这台电脑上有 Hyper-V 虚拟化层在运行（或者它本身是虚拟机）'
        out.append({'code': 'HYPERVISOR', 'why': what + '，TwinCAT 实时运行时在这种环境里不能启动，只能编程和编译',
                    'next': '换一台没有启用它的电脑或控制器来运行；要在这台上运行，由电脑管理员决定是否关闭 VBS、内存完整性和 Hyper-V（关闭会降低这台电脑的安全防护）'})
    if win and win >= WIN11 and not h.get('server') and tc and tc[0] in WIN11_FROM and tc[1] < WIN11_FROM[tc[0]]:
        out.append({'code': 'WINDOWS_11', 'why': f'这台电脑是 Windows 11，而 TwinCAT 3.1.{tc[0]}.{tc[1]} 的运行时不支持 Windows 11，要从 {tc[0]}.{WIN11_FROM[tc[0]]} 起',
                    'next': f'请管理员把 TwinCAT 升级到 {tc[0]}.{WIN11_FROM[tc[0]]} 或更高的 {tc[0]} 版本，或者换 Windows 10 电脑、控制器运行'})
    if h.get('vt') is False and not h.get('hypervisor') and h.get('vbs') != 2:
        out.append({'code': 'VT_OFF', 'why': '处理器的虚拟化功能（VT-x / AMD-V）在 BIOS 中没有打开，共享核心运行 TwinCAT 需要它', 'next': '请管理员在 BIOS 中打开 VT-x / AMD-V；或者把实时任务放到隔离核心（tc_realtime）'})
    for x in out:
        x['source'] = '倍福系统要求，TwinCAT 3.1 Build 4024 / 4026'
    return out


def describe(h=None):
    """Lines for a person."""
    h = read(fresh=True) if h is None else h
    yes = lambda v, a, b: '没有读到' if v is None else a if v else b
    win = h.get('windows')
    return [('Windows', f'{"11" if win >= WIN11 and not h.get("server") else "Server" if h.get("server") else "10"}（内部版本 {win}）' if win else '没有读到'),
            ('TwinCAT 运行时', h.get('xar') or '没有读到'),
            ('虚拟化安全 VBS', yes(None if h.get('vbs') is None else h['vbs'] == 2, '正在运行', '没有运行')),
            ('Hyper-V 虚拟化层', yes(h.get('hypervisor'), '正在运行', '没有运行')),
            ('BIOS 的 VT-x/AMD-V', '不用看（虚拟化层已在运行）' if h.get('hypervisor') else yes(h.get('vt'), '已打开', '没有打开'))]
