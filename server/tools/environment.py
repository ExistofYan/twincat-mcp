import os, sys, platform, struct
from pathlib import Path
import common as c
from lib import offline


def shell():
    if os.name != 'nt':
        return None
    for key in ['ProgramFiles(x86)', 'ProgramW6432', 'ProgramFiles']:
        if not os.getenv(key):
            continue
        for name in ['TcXaeShell', 'TcXaeShell64']:
            p = Path(os.environ[key]) / 'Beckhoff' / name / 'Common7/IDE' / (name + '.exe')
            if p.is_file():
                return p
    return None


def com_versions():
    if os.name != 'nt':
        return []
    import winreg
    found = []
    progs = list(dict.fromkeys(c.settings()['xae']['progids'] + ['TcXaeShell.DTE.15.0', 'TcXaeShell.DTE.17.0']))
    for prog in progs:
        for view in [winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY]:
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + r'\CLSID', 0, winreg.KEY_READ | view) as k:
                    if winreg.QueryValueEx(k, None)[0]:
                        found.append(prog)
                        break
            except OSError:
                pass
    return found


@c.tool('server_status', '检查服务版本、连接模式、开放级别、运行控制是否开启、工具数量。每个新会话先调用它。')
def status():
    from tools import automation
    lv = c.LEVEL
    d = dict(server='TwinCAT Portable', version=c.VERSION, mode='LAN' if c.LAN else 'local', level=lv,
             level_name=' '.join(c.LEVEL_NAMES[i] for i in range(0, lv + 1)), tool_count=len(c.visible()),
             project_analysis=lv >= 1, workspace_write=lv >= 1, xae_automation=lv >= 2, monitor=lv >= 3,
             plc_control=c.CONTROL, confirm_on_offline_pc=True,
             xae_worker=automation.BRIDGE.alive())
    d['offline_mode'] = offline.enabled()
    if offline.enabled():
        d['how_to_enable_control'] = '离线工程助手模式不提供运行控制，也不需要开启：分析、复核和工程副本的编译都不用它'
    elif not c.CONTROL:
        d['how_to_enable_control'] = '在离线机重新启动服务，选择级别 3 并输入 CONTROL（settings.json 中 control_available 需为 true）'
    if lv < 3:
        d['how_to_raise_level'] = '在离线机重新启动服务并选择更高的开放级别（本机模式见 settings.json 的 local_level）'
    return d


@c.tool('twincat_environment', '检查离线机环境：XAE 程序、DTE 注册、PowerShell、TcAdsDll、本机 AMS NetId、TwinCAT 运行模式、Build 目录、原版组件。不会启动 XAE。')
def env():
    base = Path(os.getenv('SystemDrive', 'C:') + '/TwinCAT/3.1/Components/Base/Prj')
    builds = [p.name for p in base.glob('Build_*') if p.is_dir()] if os.name == 'nt' else []
    ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    d = dict(platform=platform.system(), python=platform.python_version(), python_bits=struct.calcsize('P') * 8,
             xae_found=bool(shell()), xae_path=str(shell()) if shell() else None, registered=com_versions(),
             powershell=os.path.isfile(ps) if os.name == 'nt' else False, build_dirs=builds,
             original_server=(c.ROOT / 'extensions/upstream/mcp-server/server.py').is_file(),
             worker=(c.ROOT / 'extensions/TcAuto/TcAutomation.exe').is_file(), worker_verified=False)
    from lib import ads
    found = [p for p in ads.dll_candidates() if os.path.isfile(p)] if os.name == 'nt' else []
    d['ads_dll'] = found[0] if found else None
    if c.LEVEL >= 3 or found:
        try:
            from tools import monitor
            cl = monitor.client()
            d['local_netid'] = cl.local_netid()
            d['twincat_mode'] = cl.state(ads.PORT_SYSTEM)['state']
        except c.ToolError as e:
            d['ads_problem'] = e.error
    return d


@c.tool('twincat_search', '按中文或英文关键词搜索当前可用的工具。', optional=('query',))
def search(query=''):
    q = query.lower()
    return [{'name': k, 'level': v[3], 'description': v[0]['description']} for k, v in c.visible().items()
            if q in (k + ' ' + v[0]['description']).lower()]


@c.tool('twincat_describe', '按 name 查询单个工具的参数 schema 与说明。', ('name',))
def describe(name):
    if name not in c.visible():
        if name in c.TOOLS:
            raise c.ToolError('TOOL_LOCKED', f'{name} 需要级别 {c.TOOLS[name][3]}，当前服务级别 {c.LEVEL}',
                              '在离线机以更高级别重新启动服务' + ('，并输入 CONTROL' if c.TOOLS[name][2] == 'control' else ''))
        raise c.ToolError('TOOL_NOT_FOUND', '未找到该工具', '先 twincat_search')
    return c.visible()[name][0]


@c.tool('tc_license_info', '查看离线机上的 TwinCAT 许可证文件（文件名、修改时间、能识别时给出到期日）。只读。7 天试用许可证需在 XAE 中手动生成（要输入验证码）。')
def license_info():
    if os.name != 'nt':
        return {'available': False}
    import re, time as _t
    roots = [Path(os.getenv('SystemDrive', 'C:') + '/TwinCAT/3.1/Target/License'),
             Path(os.environ.get('ProgramData', 'C:/ProgramData')) / 'Beckhoff/TwinCAT/3.1/Target/License']
    files = []
    for r in roots:
        if not r.is_dir():
            continue
        for f in sorted(r.glob('*'))[:50]:
            if not f.is_file():
                continue
            d = {'file': str(f), 'size': f.stat().st_size, 'modified': _t.strftime('%Y-%m-%d %H:%M', _t.localtime(f.stat().st_mtime))}
            try:
                text = f.read_bytes()[:200000].decode('utf-8', 'replace')
                m = re.search(r'<(?:ExpireDate|ExpirationDate|Expires)[^>]*>([^<]+)<', text, re.I)
                if m:
                    d['expires'] = m[1].strip()
                if re.search(r'trial', text, re.I) or 'trial' in f.name.lower():
                    d['trial'] = True
            except OSError:
                pass
            files.append(d)
    return {'license_dirs': [str(r) for r in roots if r.is_dir()], 'files': files,
            'note': '这里只列出文件；运行时是否认可以激活结果为准（失败时 code=LICENSE）'}


@c.tool('xae_crash_log', '读取 Windows 事件日志中最近与 TcXaeShell/TwinCAT 相关的崩溃和错误记录（Application Error、.NET Runtime、Windows Error Reporting）。XAE 意外退出时用它查原因，只读。',
        params={'count': c.I('最多返回条数，默认 5', 1, 20)})
def crash_log(count=5):
    if os.name != 'nt':
        return {'available': False}
    import subprocess
    prog = os.path.join(os.environ['SystemRoot'], 'System32', 'wevtutil.exe')
    q = ("*[System[(Provider[@Name='Application Error'] or Provider[@Name='.NET Runtime'] or "
         "Provider[@Name='Windows Error Reporting'] or Provider[@Name='Application Hang'])]]")
    try:
        r = subprocess.run([prog, 'qe', 'Application', '/q:' + q, '/c:200', '/rd:true', '/f:text'],
                           capture_output=True, timeout=30)
    except Exception as e:
        raise c.ToolError('INTERNAL', '无法读取事件日志：' + str(e))
    text = r.stdout.decode('mbcs', 'replace')
    events = [b.strip() for b in text.split('Event[') if b.strip()]
    hits = [e for e in events if any(k in e for k in ('TcXaeShell', 'TwinCAT', 'TCatSysManager', 'TcAds'))]
    return {'found': len(hits), 'events': [('Event[' + e)[:1500] for e in hits[:count]],
            'hint': '常见原因：工程文件不完整（缺 .tmc / PLC 实例信息）、XAE 扩展冲突、许可证或 .NET 组件损坏；用 tc_new_project 新建的工程排除工程本身的问题'}
