import os, sys, platform, struct
from pathlib import Path
import common as c
from lib import crash, fs, offline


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


def file_version(path):
    """Version stored in a Windows program, or None."""
    if os.name != 'nt' or not path or not os.path.isfile(path):
        return None
    import ctypes
    v = ctypes.WinDLL('version')
    n = v.GetFileVersionInfoSizeW(str(path), None)
    if not n:
        return None
    buf, p, size = ctypes.create_string_buffer(n), ctypes.c_void_p(), ctypes.c_uint()
    if not v.GetFileVersionInfoW(str(path), 0, n, buf) or not v.VerQueryValueW(buf, '\\', ctypes.byref(p), ctypes.byref(size)) or size.value < 16:
        return None
    ms, ls = struct.unpack_from('<II', ctypes.string_at(p, size.value), 8)
    return f'{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}'


def versions(project=None):
    """Every version with the place it was read from. What was not read stays null: nothing is concluded from a folder name."""
    from tools import automation
    rows = []
    add = lambda item, value, source: rows.append({'item': item, 'value': value or None, 'source': source})
    add('XAE Shell', file_version(shell()), 'TcXaeShell.exe 的文件版本')
    add('DTE ProgID', com_versions(), '注册表 HKCR')
    add('服务进程位数', f'{struct.calcsize("P") * 8} 位', '本进程')
    sysdir = Path(os.getenv('SystemDrive', 'C:') + '/TwinCAT/3.1/System')
    exe = next((p for n in ('TCATSysSrv.exe', 'TcSystemService.exe') if os.name == 'nt' and (p := sysdir / n).is_file()), None)
    add('本机 TwinCAT 系统服务（XAR）', file_version(exe), str(exe) + ' 的文件版本' if exe else '没有找到系统服务程序')
    rm = {}
    if automation.BRIDGE.alive():
        try:
            rm = automation.BRIDGE.call('remote_manager', timeout=automation.T_SHORT)
        except c.ToolError as e:
            rm = {'problem': e.error}
    add('Remote Manager 当前选中', rm.get('version'), 'XAE 的 TcRemoteManager' if rm.get('version') else rm.get('problem') or 'XAE 没有由本服务连接，没有读取')
    add('Remote Manager 可选版本', rm.get('versions'), 'XAE 的 TcRemoteManager' if rm.get('versions') else '没有读取')
    if project:
        from tools import audit
        rel, root = audit._folder(project)
        v = audit._versions(root, rel)[0]
        add('工程保存时的 TwinCAT 版本', [{'file': x['file'], 'version': x['tc_version'], 'pinned': x['pinned']} for x in v['tsproj']], '.tsproj 的 TcVersion')
        add('PLC 工程版本', [{'file': x['file'], 'version': x['program_version']} for x in v['plc']], '.plcproj 的 ProgramVersion')
    add('PLC 编译器', None, '编译一次后在 xae_build 的输出第一行查看；这里不推断')
    return rows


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


@c.tool('twincat_environment', '检查离线机环境：XAE 程序、DTE 注册、PowerShell、TcAdsDll、本机 AMS NetId、TwinCAT 运行模式、Build 目录、原版组件，以及每个版本号和它的来源（XAE Shell、系统服务、Remote Manager、工程保存版本）；没有读到的写 null，不从文件夹名推断。不会启动 XAE。',
        params={'project': c.S('可选：同时列出这个工程（.sln/.tsproj/.plcproj）保存时的版本')})
def env(project=None):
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
    d['versions'] = versions(project)
    d['build_dirs_note'] = 'build_dirs 只是磁盘上的文件夹，不代表正在使用的版本'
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


@c.tool('xae_crash_log', 'XAE 崩溃诊断，只读：读 Windows 事件日志里 TcXaeShell 的崩溃记录，按特征（模块、版本、偏移）归类计数，读最近一次崩溃转储指出出错位置和进程里的外来模块，列出 TwinCAT 组件的版本和编译日期，并给出结论和下一步。XAE 意外退出、XAE_DIED、XAE_CRASHED 时用它。',
        params={'count': c.I('最多返回几条明细，默认 5', 1, 20), 'days': c.I('看最近几天，默认 30', 1, 365), 'dump': c.S('另一台电脑拷来的转储文件（.dmp/.hdmp/.mdmp），在 project、workspace 等目录里；默认自动找本机最近的一个', 400)})
def crash_log(count=5, days=30, dump=None):
    rows = crash.read_events(400, days * 86400)
    if rows is None and not dump:
        return {'available': False, 'history': crash.history().get('crashes', [])[-count:]}
    rows = rows or []
    path, d, problem = None, None, None
    if dump:
        path = fs.resolve(dump, kinds={'.dmp', '.hdmp', '.mdmp'})[1]
    elif rows:
        path = crash.newest_dump()
    if path:
        try:
            d = crash.from_dump(path)
        except (OSError, ValueError) as e:
            problem = f'{path.name} 读不了：{type(e).__name__} {e}'
    parts = crash.components(rows)
    return {'found': len(rows), 'signatures': crash.summary(rows), 'events': [{k: v for k, v in r.items() if v and k != 'created'} for r in rows[:count]],
            'conclusions': crash.verdict(rows, d), 'last_dump': d, 'dump_problem': problem, 'components': parts,
            'components_note': 'TwinCAT 各个文件的文件版本号各自编号，本来就不相同，不能凭号码不同判断不匹配；同一次安装的文件编译日期应当接近，差几个月以上才可疑',
            'seen_by_service': crash.history().get('crashes', [])[-count:],
            'next': '按 docs/XAE崩溃处理.md 处理；双击 xae_crash_check.bat 可以逐步试出是哪一步崩溃' if rows else '没有崩溃记录：XAE 可能是被正常关闭的'}
