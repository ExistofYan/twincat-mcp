"""Has XAE crashed, or was it closed? Windows writes down every crash; this reads that record and remembers what happened here.

read_events() : crash records of TcXaeShell from the Windows event log, language independent (event XML)
wait(pid)     : the record of one process, a few seconds after it has gone
note / ok     : the history kept by this service (output/state/xae_health.json)
gentle()      : True after a recent crash: the next loads use as few automation calls as possible
"""
import json, os, re, subprocess, time
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
import common as c
from lib import diag, minidump

SOURCE = None            # tests: a function that returns the event XML
WAIT_S = 6
SHELL = re.compile(r'(?i)^tcxaeshell')
DAYS = 7
SLOW_H = 24                 # after a crash while opening, open the slow way for this long
OPENING = {'start', 'open', 'new_project'}
NS = '{http://schemas.microsoft.com/win/2004/08/events/event}'


# ------------------------------------------------------------------ Windows event log
def _raw(count, seconds=None):
    if SOURCE is not None:
        return SOURCE()
    if os.name != 'nt':
        return None
    prog = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'wevtutil.exe')
    age = f' and TimeCreated[timediff(@SystemTime) <= {int(seconds * 1000)}]' if seconds else ''
    q = ("*[System[(Provider[@Name='Application Error'] or Provider[@Name='.NET Runtime'] or Provider[@Name='Windows Error Reporting'] or "
         "Provider[@Name='Application Hang'])" + age + ']]')
    try:
        r = subprocess.run([prog, 'qe', 'Application', '/q:' + q, f'/c:{count}', '/rd:true', '/f:xml'], capture_output=True, timeout=30, creationflags=0x08000000)
    except Exception as e:
        raise c.ToolError('INTERNAL', '无法读取事件日志：' + type(e).__name__)
    return r.stdout.decode('mbcs', 'replace')


def _hex(s):
    try:
        return int(s, 16)
    except (TypeError, ValueError):
        return None


def _row(ev):
    sysd = ev.find(NS + 'System')
    who, eid = sysd.find(NS + 'Provider').get('Name'), int(sysd.find(NS + 'EventID').text)
    when = sysd.find(NS + 'TimeCreated').get('SystemTime') or ''
    d = [(x.text or '').strip() for x in ev.iter(NS + 'Data')]
    out = {'time': when[:19].replace('T', ' '), 'source': who}
    if who == 'Application Error' and eid == 1000 and len(d) >= 9:
        name, code, off = d[0], d[6], d[7]
        out.update(app=name, app_version=d[1], module=d[3], module_version=d[4], module_built=minidump.built(_hex(d[5]) or 0), code=code.lower().replace('0x', ''),
                   offset=off.lower().replace('0x', '')[-8:], pid=_hex(d[8]), created=_hex(d[9]) if len(d) > 9 else None, module_path=d[11] if len(d) > 11 else None)
    elif who == 'Windows Error Reporting' and len(d) >= 15 and d[2] in ('APPCRASH', 'BEX', 'BEX64', 'AppHangB1', 'CLR20r3'):
        p = d[5:15]
        bex = d[2].startswith('BEX')            # there the offset comes before the exception code
        out.update(app=p[0], app_version=p[1], module=p[3], module_version=p[4], module_built=minidump.built(_hex(p[5]) or 0), kind=d[2],
                   code=(p[7] if bex else p[6]).lower(), offset=(p[6] if bex else p[7]).lower()[-8:], pid=None)
        folder = next((x for x in d[15:] if 'ReportQueue' in x or 'ReportArchive' in x), None)
        if folder:
            out['report'] = folder
    elif who == '.NET Runtime' and any(re.search(r'(?i)tcxaeshell', x) for x in d):
        out.update(app='TcXaeShell.exe', module='.NET', text=' '.join(d)[:600], pid=None)
    elif who == 'Application Hang' and d:
        out.update(app=d[0], app_version=d[1] if len(d) > 1 else None, module='(没有响应)', pid=_hex(d[2]) if len(d) > 2 else None)
    else:
        return None
    if not SHELL.match(out.get('app') or ''):
        return None
    out['signature'] = signature(out)
    return out


def signature(r):
    return ' '.join(str(x) for x in (r.get('module'), r.get('module_version'), r.get('code'), '+' + r['offset'] if r.get('offset') else None) if x)


def read_events(count=300, seconds=None):
    """Newest first. None when there is no event log here."""
    text = _raw(count, seconds)
    if text is None:
        return None
    out = []
    for m in re.finditer(r'<Event[ >].*?</Event>', text, re.S):
        try:
            r = _row(ET.fromstring(m[0]))
        except (ET.ParseError, AttributeError, ValueError):
            continue
        if r:
            out.append(r)
    return out


def find(pid, seconds=900, created=None):
    """The crash record of one process, or None. A process number is used again some time; its start time is not."""
    try:
        rows = read_events(100, seconds)
    except c.ToolError:
        return None
    return next((r for r in rows or [] if pid and r.get('pid') == pid and r['module'] != '(没有响应)' and (not created or not r.get('created') or r['created'] == created)), None)


def wait(pid, created=None):
    """The process has just gone. Windows needs a moment to write the record."""
    end = time.monotonic() + WAIT_S
    while True:
        r = find(pid, created=created)
        if r or time.monotonic() >= end or (SOURCE is None and os.name != 'nt'):
            return r
        time.sleep(0.5)


# ------------------------------------------------------------------ what happened here
def _file():
    d = c.output_dir() / 'state'
    d.mkdir(exist_ok=True)
    return d / 'xae_health.json'


def history():
    try:
        h = json.loads(_file().read_text(encoding='utf-8'))
        return h if isinstance(h, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(h):
    f = _file()
    tmp = f.with_suffix('.tmp')
    tmp.write_text(json.dumps(h, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, f)


def note(op, found, gentle, solution=None):
    """Remember one crash."""
    h = history()
    h['crashes'] = (h.get('crashes') or [])[-49:] + [{'at': time.time(), 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'op': op, 'gentle': bool(gentle), 'solution': solution,
                                                      'signature': found['signature'] if found else None}]
    _keep(h)


def gave_up():
    h = history()
    h['given_up'] = h.get('given_up', 0) + 1
    _keep(h)


def ok():
    h = history()
    if h.get('given_up'):
        h['given_up'] = 0
        _keep(h)


def gentle():
    """Open the slow way? Only after XAE crashed under this service while opening, within the last day. It costs more than ten
    seconds each time, so a crash during other work, or an old one in the event log of Windows, is not a reason: if XAE does
    crash while opening, the automatic second try is slow anyway. A PC where the quick way fails again another time stays slow
    for DAYS, otherwise it would crash once a day."""
    at = [x['at'] for x in history().get('crashes') or [] if x.get('op') in OPENING and time.time() - x['at'] < DAYS * 86400]
    return bool(at) and (time.time() - at[-1] < SLOW_H * 3600 or at[-1] - at[0] > SLOW_H * 3600)


def in_new_project():
    """Crashes while making an empty project: its files cannot be the reason."""
    return sum(x['op'] == 'new_project' for x in history().get('crashes') or [])


def summary(rows):
    """Equal crashes counted, the most frequent first."""
    n = {}
    for r in rows:
        if r['source'] == 'Windows Error Reporting' and any(o['source'] == 'Application Error' and o['signature'] == r['signature'] for o in rows):
            continue                        # the same crash, reported a second time
        x = n.setdefault(r['signature'], {'signature': r['signature'], 'count': 0, 'last': r['time'], 'module_built': r.get('module_built')})
        x['count'] += 1
    return sorted(n.values(), key=lambda x: -x['count'])


# ------------------------------------------------------------------ files: do they belong together
def file_info(path):
    """Version and build date of an .exe or .dll, read from the file itself."""
    b = Path(path).read_bytes()
    pe = int.from_bytes(b[0x3C:0x40], 'little')
    stamp = int.from_bytes(b[pe + 8:pe + 12], 'little') if b[:2] == b'MZ' and b[pe:pe + 4] == b'PE\0\0' else 0
    i = b.find(b'\xbd\x04\xef\xfe')
    v = [int.from_bytes(b[i + k:i + k + 4], 'little') for k in (8, 12)] if i > 0 else None
    return {'file': Path(path).name, 'version': minidump._version(*v) if v else None, 'built': minidump.built(stamp), 'folder': str(Path(path).parent)}


def components(rows):
    """The TwinCAT files that matter for a crash, with version and build date."""
    want = {r['module_path'] for r in rows or [] if r.get('module_path') and re.search(r'(?i)twincat|beckhoff', r['module_path'])}
    base = Path(os.environ.get('TWINCAT3DIR') or os.path.join(os.environ.get('SystemDrive', 'C:') + os.sep, 'TwinCAT', '3.1'))
    want |= {str(base / 'System' / 'TCATSysSrv.exe'), str(base / 'System' / 'TcAmsServer.exe')}
    for d in {str(PureWindowsPath(p).parent) for p in want if p.lower().endswith('.dll')}:
        try:
            want |= {str(f) for f in Path(d).glob('T*.dll') if f.stat().st_size < 80_000_000}
        except OSError:
            pass
    out = []
    for p in sorted(want)[:60]:
        try:
            out.append(file_info(p))
        except OSError:
            continue
    return out


def newest_dump():
    root = Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'Microsoft' / 'Windows' / 'WER'
    local = Path(os.environ.get('LOCALAPPDATA', '')) / 'CrashDumps'
    out = []
    for pat, d in (('Report*/AppCrash_TcXaeShell*/*.*dmp', root), ('TcXaeShell*.dmp', local)):
        try:
            out += [(f.stat().st_mtime, f) for f in d.glob(pat)]
        except OSError:
            pass
    return max(out)[1] if out else None


SYSTEM = re.compile(r'(?i)\\windows\\|\\microsoft|beckhoff|twincat|\\common7\\')


def from_dump(path):
    """What a dump says: the place of the crash, what called it, and the modules that neither Windows nor Beckhoff put there."""
    d = minidump.read(path)
    return {'exception': d['exception'], 'stack': d['stack'], 'bits': d['bits'],
            'foreign_modules': [{k: m[k] for k in ('name', 'version', 'path')} for m in d['modules'] if not SYSTEM.search(m['path'])][:40],
            'twincat_modules': [{k: m[k] for k in ('name', 'version', 'built')} for m in d['modules'] if re.search(r'(?i)twincat|beckhoff', m['path']) and m['name'].lower().endswith('.dll')][:60]}


def verdict(rows, dump=None):
    """What the records say, in plain words. Only conclusions that follow from them."""
    out = []
    places = {(r['module'], r.get('offset')) for r in rows if r.get('offset')}
    mods = {p[0] for p in places}
    if len(places) > 1:
        out.append(f'崩溃点有 {len(places)} 个不同位置' + ('，分布在 ' + '、'.join(sorted(mods)) if len(mods) > 1 else '') +
                   '。固定坏了一个文件时通常每次停在同一处；位置会变更像是 XAE 内部状态先坏掉，之后在不同地方出错，所以只替换其中一个 DLL 多半没有用')
    e = (dump or {}).get('exception') or {}
    if e.get('null_pointer'):
        out.append(f'最近一次转储：在 {e["at"]} {e["access"]}地址 {e["target"]}，是空指针，说明当时要用的对象还没有建立或已经释放')
    if in_new_project():
        out.append('新建空工程时也崩溃过，可以排除工程文件损坏')
    if (dump or {}).get('foreign_modules'):
        out.append('XAE 进程里有不属于 Windows 和 Beckhoff 的模块，可能是输入法、安全软件或扩展：' + '、'.join(m['name'] for m in dump['foreign_modules'][:8]) + '。可以先临时退出它们再试')
    return out
