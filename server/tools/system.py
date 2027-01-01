"""Topics around the PLC code: NC axes, EtherCAT, TcCOM and licences, TwinSAFE (read only), Scope, libraries, ladder."""
import os, re
import xml.etree.ElementTree as ET
from pathlib import Path
import common as c
from lib import fs, plclibs, plcproj, scope, stsim, tcobj, tsx
from tools.engineering import _templates
from tools.projects import find_plcproj
from tools.workspace import _folder_ok, need_ws, touched

L = tcobj.local
SYSTEM = c.S('.sln 或 .tsproj 相对路径')
PLC = c.S('.plcproj（或 .sln/.tsproj）')


def _pick(rows, name, key='name'):
    if not name:
        return rows
    n = name.lower()
    hit = [r for r in rows if n in (r[key] or '').lower()]
    if not hit:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有找到：' + name, '现有：' + '、'.join(str(r[key]) for r in rows[:15]))
    return hit


# ------------------------------------------------------------------ MOTION
@c.tool('nc_read', '读取工程文件中的 NC 轴：类型、编码器与驱动器、已改动的参数（速度、加速度、软限位、跟随误差、标度、齿隙等）、与 I/O 和 PLC 的链接，并列出配置问题。只读，不改参数。',
        ('file',), params={'file': SYSTEM, 'axis': c.S('只看名称含此文字的轴', 80), 'limit': c.I('最多返回的轴数，默认 40', 1, 255)}, group='project')
def nc_read(file, axis=None, limit=40):
    cfg = tsx.Config(file)
    axs, tasks = tsx.axes(cfg), tsx.nc_tasks(cfg)
    find = tsx.axis_findings(axs, tasks)
    sel = _pick(axs, axis)
    names = {a['name'] for a in sel}
    out = {'file': cfg.rel, 'axis_count': len(axs), 'nc_tasks': tasks, 'axes': sel[:limit], 'truncated': len(sel) > limit,
           'findings': [f for f in find if f['axis'] is None or f['axis'] in names][:200],
           'note': 'set_values 只含工程文件中写明的值；没有列出的参数为 TwinCAT 默认值。运行中的实际值以控制器为准'}
    if cfg.missing:
        out['missing_files'] = cfg.missing[:20]
    if not axs:
        out['next'] = '工程中没有 NC 轴；新建用 nc_add_axis'
    return out


# ------------------------------------------------------------------ I/O
@c.tool('io_read', '读取 I/O 配置：设备、EtherCAT 从站（厂商、产品号、版本、启用的 PDO、DC 模式、启动参数数量、链接数量），并提示未链接、被禁用、重复写入等问题；带 box 时给出 PDO 条目和启动列表内容。只读。',
        ('file',), params={'file': SYSTEM, 'box': c.S('只看名称或路径含此文字的从站，并给出 PDO 条目', 120), 'limit': c.I('最多返回的从站数，默认 100', 1, 2000)}, group='project')
def io_read(file, box=None, limit=100):
    cfg = tsx.Config(file)
    devs, boxes = tsx.boxes(cfg, pdo=bool(box))
    find = []
    for d in devs:
        if d['disabled']:
            find.append({'level': 'info', 'item': d['name'], 'message': '设备已禁用'})
    seen = {}
    for b in boxes:
        if b['disabled']:
            find.append({'level': 'info', 'item': b['path'], 'message': '从站已禁用'})
        elif b.get('active_pdos') and b.get('links') == 0:
            find.append({'level': 'info', 'item': b['path'], 'message': '有过程数据，但没有任何变量链接'})
        for s in b.get('startup_list', ()):
            k = (b['path'], s.get('protocol'), s.get('index'), s.get('sub'), s.get('transition'))
            if k in seen and seen[k] != s.get('data'):
                find.append({'level': 'warning', 'item': b['path'], 'message': f'启动列表中 {s.get("index")}:{s.get("sub")} 被写入两次，值不同'})
            seen[k] = s.get('data')
    find = [{'level': 'error', 'item': k, 'message': '同一个输出有多个写入者：' + '；'.join(v) + '。只能由 NC 或 PLC 其中一个写'} for k, v in tsx.two_writers(cfg.links())] + find
    sel = _pick(boxes, box, 'path')
    if not box:
        for b in boxes:
            if 'startup_list' in b:
                b['startup_count'] = len(b.pop('startup_list'))
    out = {'file': cfg.rel, 'devices': devs, 'box_count': len(boxes), 'boxes': sel[:limit], 'truncated': len(sel) > limit, 'findings': find[:200]}
    if cfg.missing:
        out['missing_files'] = cfg.missing[:20]
    return out


def tc_root():
    """The 3.1 folder of the installed TwinCAT, or None."""
    for t in _templates():
        p = Path(t)
        for up in p.parents:
            if up.name == '3.1' and up.is_dir():
                return up
    return None


@c.tool('io_catalog', '在本机 TwinCAT 的 EtherCAT 设备描述（ESI）中查找设备：型号、产品号、版本、名称和所在文件。添加从站前用它确认型号和版本。',
        ('search',), params={'search': c.S('型号或名称片段，如 EL3064、AX5', 80), 'vendor': c.S('厂商名片段', 80), 'limit': c.I('默认 40', 1, 500)}, group='project')
def io_catalog(search, vendor=None, limit=40):
    root = tc_root()
    d = root / 'Config' / 'Io' / 'EtherCAT' if root else None
    if not d or not d.is_dir():
        raise c.ToolError('FILE_NOT_FOUND', '本机没有 EtherCAT 设备描述文件夹（TwinCAT\\3.1\\Config\\Io\\EtherCAT）',
                          '需要装有 TwinCAT XAE 的电脑；第三方驱动器的 ESI 文件要从厂商取得后放入该文件夹')
    want, ven, rows, bad = search.lower(), (vendor or '').lower(), {}, []
    files = sorted(d.glob('*.xml'))
    key = (want, ven, str(d), len(files), max((f.stat().st_mtime_ns for f in files), default=0))
    if key in _FOUND:                                    # some of these files have 20 MB: read once
        rows, bad = _FOUND[key]
        files_left = []
    else:
        files_left = files
    for f in files_left:
        try:
            if ven and ven not in f.name.lower() and ven not in _vendor(f).lower():
                continue
            raw = f.read_bytes()
            if want.encode() not in raw.lower() and want.isascii():
                continue
            if b'<!ENTITY' in raw[:20000]:
                bad.append(f.name)
                continue
            for e in _devices(raw, want, f):
                t = next((x for x in e if L(x.tag) == 'Type'), None)
                names = [(x.get('LcId'), (x.text or '').strip()) for x in e if L(x.tag) == 'Name']
                if t is not None:
                    typ = (t.text or '').strip()
                    label = next((n for k, n in names if k == '1033'), names[0][1] if names else '')
                    if want in typ.lower() or want in label.lower():
                        r = rows.setdefault((typ, t.get('ProductCode'), f.name), {'type': typ, 'product': t.get('ProductCode'), 'name': label, 'revisions': [], 'file': f.name, 'vendor_id': _vendor_id(raw)})
                        if t.get('RevisionNo') and t.get('RevisionNo') not in r['revisions']:
                            r['revisions'].append(t.get('RevisionNo'))
        except (OSError, ET.ParseError):
            bad.append(f.name)
    if files_left:
        while len(_FOUND) > 200:
            _FOUND.pop(next(iter(_FOUND)))
        _FOUND[key] = rows, bad
    out = [dict(r, revisions=sorted(r['revisions'])[-6:]) for r in sorted(rows.values(), key=lambda r: (not r['type'].lower().startswith(want), r['type']))]
    return {'folder': str(d), 'files': len(files), 'matched': len(out), 'devices': out[:limit], **({'unreadable': bad[:20]} if bad else {})}


_FOUND = {}
_ENDS = re.compile(rb'<Device[\s>]|</Device>')


def _devices(raw, want, f):
    """The <Device> parts of a description file that hold the text. Only these are parsed: a file of 20 MB describes hundreds of terminals."""
    low, name = raw.lower(), want.encode()
    head = re.match(rb'\s*(?:\xef\xbb\xbf)?<\?xml[^>]*encoding=["\']([\w-]+)', raw)
    enc = head[1].decode() if head else 'utf-8'
    cut, start = [], None
    if want.isascii() and enc.lower() in ('utf-8', 'iso-8859-1', 'windows-1252', 'us-ascii') and b'<!--' not in raw:
        for m in _ENDS.finditer(raw):
            if m[0] == b'</Device>':
                if start is None:
                    cut = None
                    break
                cut.append((start, m.end()))
                start = None
            elif start is None:
                start = m.start()
            else:                                       # one inside another: not the usual form
                cut = None
                break
        try:
            if cut:
                return [ET.fromstring(raw[a:b].decode(enc)) for a, b in cut if low.find(name, a, b) >= 0]
        except (ET.ParseError, UnicodeDecodeError, LookupError):
            pass                                        # prefixes that are declared outside: read the whole file
    out = []
    for _, e in ET.iterparse(f):
        if L(e.tag) == 'Device':
            if any(L(x.tag) in ('Type', 'Name') for x in e):
                keep = ET.Element('Device')
                keep.extend([x for x in e if L(x.tag) in ('Type', 'Name')])
                out.append(keep)
    return out


def _vendor_id(raw):
    m = re.search(rb'<Vendor\b.*?<Id>\s*(#x)?([0-9A-Fa-f]+)\s*</Id>', raw[:20000], re.S)
    return int(m[2], 16 if m[1] else 10) if m else None


def _vendor(f):
    with open(f, 'rb') as h:
        m = re.search(rb'<Vendor.*?<Name[^>]*>(.*?)</Name>', h.read(20000), re.S)
    return re.sub(r'<!\[CDATA\[|\]\]>', '', m[1].decode('utf-8', 'replace')) if m else ''


# ------------------------------------------------------------------ SYSTEM: TcCOM, licences, variants, event classes
_LIC = {'C2F58FAE': 'TC1200 PLC'}


@c.tool('tc_system_read', '读取 SYSTEM 部分：TcCOM 模块（C++、Simulink 等）、手动选择的授权、I/O 中的授权端子（EL6070 等）、工程变体、事件类和 C++/Vision/Analytics 工程清单。只读。',
        ('file',), params={'file': SYSTEM, 'limit': c.I('每类最多条数，默认 100', 1, 2000)}, group='project')
def system_read(file, limit=100):
    cfg = tsx.Config(file)
    r = cfg.root
    out = {'file': cfg.rel, 'tccom_modules': [], 'licences': [], 'variants': [], 'event_classes': [], 'other_projects': []}
    prj = next((e for e in r if L(e.tag) == 'Project'), r)
    sysn = next((e for e in prj if L(e.tag) == 'System'), None)
    for m in (sysn.iter() if sysn is not None else ()):
        if L(m.tag) == 'Module' and (m.get('ClassName') or m.get('Id') or m.get('File')):
            nm = next(((x.text or '').strip() for x in m.iter() if L(x.tag) == 'InstanceName' and x.text), None) or tsx.text(m, 'Name') or m.get('File')
            out['tccom_modules'].append({'name': nm, 'class': m.get('ClassName') or next((tsx.text(x, 'Name') or None for x in m.iter() if L(x.tag) == 'TmcDesc'), None),
                                         'id': m.get('Id'), 'disabled': m.get('Disabled') == 'true',
                                         'parameters': [{'name': tsx.text(p, 'Name'), 'value': next(((x.text or '') for x in p if L(x.tag) in ('Value', 'EnumText', 'String', 'BitSize') and L(x.tag) != 'BitSize'), None)}
                                                        for p in m.iter() if L(p.tag) == 'ParameterValues' for p in p if L(p.tag) == 'Value'][:40]})
        elif L(m.tag) in ('ManualSelect', 'LicenseId') and (m.text or '').strip():
            g = m.text.strip().strip('{}').upper()
            if g not in [x['id'] for x in out['licences']]:
                out['licences'].append({'id': g, 'name': _LIC.get(g[:8])})
    for v in prj.iter():
        t = L(v.tag)
        if t == 'Variant':
            out['variants'].append(tsx.text(v, 'Name') or v.get('Name') or (v.text or '').strip())
        elif t == 'Project' and v.get('File') and v is not prj:
            f = v.get('File') or ''
            if not f.lower().endswith(('.plcproj', '.xti')):
                out['other_projects'].append({'name': tsx.text(v, 'Name') or v.get('Name'), 'file': f})
    seen = set()
    for e in r.iter():
        if L(e.tag) == 'DataType' and any(L(k.tag) == 'EventId' for k in e):
            out['event_classes'].append(_event_class(e))
            seen.add(out['event_classes'][-1]['name'])
    for e in r.iter():
        if L(e.tag) == 'EventClass':
            t = next((x for x in e if L(x.tag) == 'Type'), None)
            nm = (t.text or '').strip() if t is not None else ''
            if nm and nm not in seen:
                seen.add(nm)
                out['event_classes'].append({'name': nm, 'guid': t.get('GUID'), 'events': [], 'from_module': True})
    for k in ('tccom_modules', 'licences', 'variants', 'event_classes', 'other_projects'):
        if len(out[k]) > limit:
            out[k], out['truncated'] = out[k][:limit], True
    keys = [b for b in tsx.boxes(cfg, pdo=False)[1] if re.search(r'(?i)\bEL6070|C9900-L|licen[cs]e key', f'{b.get("type") or ""} {b["name"]}')]
    out['licence_hardware'] = [{k: b.get(k) for k in ('name', 'path', 'type', 'disabled')} for b in keys]
    if cfg.missing:
        out['missing_files'] = cfg.missing[:20]
    out['note'] = '授权状态（是否已激活、试用剩余天数）只有目标机知道；这里只列工程里手动勾选和模块声明的授权编号'
    return out


def _event_class(e):
    n = next((x for x in e if L(x.tag) == 'Name'), None)
    ev = []
    for k in e:
        if L(k.tag) == 'EventId':
            m = next((x for x in k if L(x.tag) == 'Name'), None)
            ev.append({'id': tsx.num(m.get('Id')) if m is not None else None, 'name': tsx.text(k, 'Name'), 'text': tsx.text(k, 'DisplayName'), 'severity': tsx.text(k, 'Severity')})
    return {'name': (n.text or '').strip() if n is not None else '', 'guid': n.get('GUID') if n is not None else None, 'text': tsx.text(e, 'DisplayName'), 'events': ev}


EVENT = c.O({'id': c.I('事件编号，类内唯一', 1, 2147483647), 'name': c.S('英文标识符', 63, pattern=r'[A-Za-z_]\w*'), 'text': c.S('显示文字，可含 {0}、{1} 参数', 500),
             'severity': c.S('等级，默认 Warning', enum=('Verbose', 'Info', 'Warning', 'Error', 'Critical'))}, ('id', 'name', 'text'))


@c.tool('tc_event_class', '在工作区工程的类型系统中新建或补充 EventLogger 事件类（报警和消息文字）。同编号的事件被更新，其余保留；remove 删除事件，delete=true 删除整个事件类（程序还在用时不删）。PLC 中用 TC_EVENTS.类名.事件名。',
        ('file', 'name'), params={'file': c.S('工作区中的 .sln 或 .tsproj'), 'name': c.S('事件类名', 63, pattern=r'[A-Za-z_]\w*'), 'text': c.S('事件类显示文字', 200),
                                            'events': c.A(EVENT, '要新建或更新的事件', 200), 'remove': c.A(c.I('事件编号', 0), '要删除的事件编号', 200), 'delete': c.B('删除整个事件类')}, group='workspace', readonly=False)
def event_class(file, name, events=None, text=None, remove=None, delete=False):
    import uuid
    need_ws(file)
    events = events or []
    if not (events or remove or delete or text) or delete and (events or remove or text):
        raise c.ToolError('INVALID_ARGS', '给 events、remove 或 text；删除整个类只给 delete=true')
    from tools.analysis import _tsproj
    rel = _tsproj(file)
    need_ws(rel)
    src, _, info = fs.load(rel, meta=True)
    root = tcobj.tree(src)
    ids, names = [e['id'] for e in events], [e['name'].upper() for e in events]
    if len(set(ids)) != len(ids) or len(set(names)) != len(names):
        raise c.ToolError('INVALID_ARGS', '事件编号或名称重复')
    old = guid = None
    for e in root.iter():
        if L(e.tag) != 'DataType':
            continue
        n = next((x for x in e if L(x.tag) == 'Name'), None)
        if n is not None and (n.text or '').strip().upper() == name.upper():
            if not any(L(k.tag) == 'EventId' for k in e):
                raise c.ToolError('OBJECT_EXISTS', f'类型系统中已有名为 {name} 的其他类型')
            old = _event_class(e)
            guid, name = old['guid'], old['name']
    rows = {e['id']: e for e in (old['events'] if old else [])}
    if (remove or delete) and not old:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有事件类 ' + name, '用 tc_system_read 查看')
    if remove or delete:
        gone = [e for e in rows.values() if delete or e['id'] in remove]
        lost = sorted(set(remove or ()) - set(rows))
        if lost:
            raise c.ToolError('OBJECT_NOT_FOUND', f'{name} 里没有编号 {lost}', '', candidates=sorted(rows))
        used = _event_users(rel, name, None if delete else {e['name'] for e in gone})
        if used:
            raise c.ToolError('IN_USE', f'程序还在用 {name}：{used[0]}', '先改掉这些引用再删除', used_by=used[:20])
        if delete:
            if src.count(guid) > 1:
                raise c.ToolError('IN_USE', f'事件类 {name} 被工程其他位置按编号引用，请在 XAE 的 Type System 中删除')
            i = src.index(guid)
            i, j = src.rindex('<DataType>', 0, i), src.index('</DataType>', i) + len('</DataType>')
            new = src[:i].rstrip(' \t') + re.sub(r'^[ \t]*\r?\n', '', src[j:])
            new = re.sub(r'\n[ \t]*<DataTypes>\s*</DataTypes>', '', new)
            if any(L(e.tag) == 'DataType' and _event_class(e)['name'] == name for e in tcobj.tree(new).iter() if L(e.tag) == 'DataType' and any(L(k.tag) == 'EventId' for k in e)):
                raise c.ToolError('NOT_APPLIED', '没有删除：文件里有不止一处 ' + name)
            fs.save(rel, new, info)
            touched()
            return {'file': rel, 'deleted': name, 'events_removed': len(rows), 'next': 'xae_open → xae_build 确认'}
        for e in gone:
            rows.pop(e['id'])
        if not rows:
            raise c.ToolError('INVALID_ARGS', '这样会删光全部事件', '删除整个类用 delete=true')
    for e in events:
        rows[e['id']] = {**rows.get(e['id'], {}), **e, 'severity': e.get('severity') or rows.get(e['id'], {}).get('severity') or 'Warning'}
    clash = [e['name'] for e in rows.values() if sum(x['name'].upper() == e['name'].upper() for x in rows.values()) > 1]
    if clash:
        raise c.ToolError('INVALID_ARGS', '事件名与类中其他编号的事件重复：' + clash[0])
    cd = lambda t: '<![CDATA[' + t.replace(']]>', ']]]]><![CDATA[>') + ']]>'
    # a changed type gets a new id, as XAE does
    body = [f'\t\t<DataType>', f'\t\t\t<Name GUID="{{{str(uuid.uuid4()).upper()}}}">{name}</Name>', f'\t\t\t<DisplayName TxtId="">{cd(text or (old or {}).get("text") or name)}</DisplayName>']
    for k in sorted(rows):
        e = rows[k]
        body += ['\t\t\t<EventId>', f'\t\t\t\t<Name Id="{k}">{e["name"]}</Name>', f'\t\t\t\t<DisplayName TxtId="">{cd(e["text"])}</DisplayName>', f'\t\t\t\t<Severity>{e["severity"]}</Severity>', '\t\t\t</EventId>']
    block = '\n'.join(body + ['\t\t</DataType>'])
    if old:
        i = src.index(guid)
        i, j = src.rindex('<DataType>', 0, i), src.index('</DataType>', i) + len('</DataType>')
        new = src[:i] + block.lstrip() + src[j:]
        if guid in new:
            raise c.ToolError('IN_USE', f'事件类 {name} 被工程其他位置按编号引用，请在 XAE 的 Type System 中修改')
    elif '<DataTypes>' in src:
        i = src.index('<DataTypes>') + len('<DataTypes>')
        new = src[:i] + '\n' + block + src[i:]
    else:
        m = re.search(r'\n[ \t]*<Project\b', src)
        new = src[:m.start()] + '\n\t<DataTypes>\n' + block + '\n\t</DataTypes>' + src[m.start():]
    back = next(x for x in (_event_class(e) for e in tcobj.tree(new).iter() if L(e.tag) == 'DataType' and any(L(k.tag) == 'EventId' for k in e)) if x['name'] == name)
    fs.save(rel, new, info)
    touched()
    return {'file': rel, 'updated': bool(old), 'event_class': back,
            'next': f'plc_library 添加 Tc3_EventLogger；代码模板见 plc_snippet event_message，或 fbMsg.CreateEx(TC_EVENTS.{name}.{back["events"][0]["name"]}, 0)。尚未在真实 XAE 中打开验证，编译后确认'}


def _event_users(rel, name, events):
    """Places in the PLC code below this TwinCAT project that name the class, or one of these events of it."""
    from lib import st as sl
    pat, out = re.compile(r'(?i)(?<![\w.])(?:TC_EVENTS\s*\.\s*)?' + re.escape(name) + r'\s*\.\s*(\w+)'), []
    for p in fs.walk(fs.resolve(rel)[1].parent):
        if p.suffix.lower() in ('.tcpou', '.tcgvl', '.tcdut', '.tcitf', '.tcio') and not fs.linked(p):
            for m in re.finditer(r'<!\[CDATA\[(.*?)\]\]>', fs.text_of(p), re.S):
                for u in pat.finditer(sl.mask(m[1])):
                    if events is None or u[1].upper() in {e.upper() for e in events}:
                        out.append(f'{fs.rel_of(p)}：{u[0]}')
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------ SAFETY
@c.tool('safety_read', '列出 TwinSAFE 工程内容：安全组、网络、功能块、变量、别名设备（FSoE 地址、连接号、看门狗时间）和校验和。只读：不判断安全逻辑是否正确，也没有修改安全工程的工具。',
        ('file',), params={'file': c.S('.splcproj、.sln 或 .tsproj；后两者会列出其中的安全工程')}, group='project')
def safety_read(file):
    if file.lower().endswith('.splcproj'):
        found = [fs.resolve(file)[2]]
    else:
        cfg = tsx.Config(file)
        base = fs.resolve(cfg.rel)[1].parent
        found = [fs.rel_of(p) for p in sorted(base.rglob('*.splcproj'))[:20] if not fs.linked(p)]
    if not found:
        return {'projects': [], 'note': '工程中没有 TwinSAFE 工程'}
    return {'projects': [tsx.safety(f) for f in found], 'note': '安全参数和逻辑必须由有资质的人员在 TwinCAT Safety 编辑器中修改、校验和验收'}


# ------------------------------------------------------------------ Scope
@c.tool('scope_read', '读取 Scope View 工程（.tcscopex）：图表、曲线对应的变量、数据类型、目标、采样时间和记录时长，并算出每条曲线的样本数和能分辨的最短事件。给 project 时逐条核对：变量是否还存在、类型是否一致、采样是否比任务周期快、有没有指向不同目标的曲线。只读。',
        ('file',), params={'file': c.S('.tcscopex 相对路径'), 'project': c.S('用来核对变量的 .plcproj（或 .sln/.tsproj）')}, group='project')
def scope_read(file, project=None):
    if not file.lower().endswith('.tcscopex'):
        raise c.ToolError('NOT_A_PROJECT', '需要 .tcscopex 文件')
    r = scope.read(fs.load(file)[0])
    sig = [dict(s, chart=ch['name']) for ch in r['charts'] for s in ch['signals']]
    if project:
        r['check'] = _scope_check(project, sig)
    cycle = r['check']['task_cycle_ms'] if project else None
    for s in sig:                                              # a channel that follows the task is sampled once per PLC cycle
        s['sample_ms'] = cycle if s.get('task_cycle') and cycle else s.get('sample_ms')
    ms = sorted({s['sample_ms'] for s in sig if s.get('sample_ms')})
    if ms:
        size = {x[0]: x[1] for x in scope.TYPES.values()}
        r['recording'] = {'sample_ms': ms, 'samples_per_channel': round(r['record_s'] * 1000 / ms[0]), 'shortest_visible_ms': 2 * ms[-1],
                          'buffer_mb': round(sum((8 + size.get(s.get('type'), 8)) * r['record_s'] * 1000 / s['sample_ms'] for s in sig if s.get('sample_ms')) / 1e6, 1),
                          'note': '短于 shortest_visible_ms 的脉冲可能整个漏掉；变化快于采样频率一半的信号会显示成假的低频。勾选按任务周期采样的曲线以任务为准。buffer_mb 按每个样本加 8 字节时间估算', **({} if cycle or not any(s.get('task_cycle') for s in sig) else {'follows_task': '有曲线按任务周期采样：给 project 才能按实际任务周期计算'})}
    return {'file': fs.resolve(file)[2], **r}


def _scope_check(project, sig):
    from tools.visu import Ctx, _Scope
    x = Ctx(project, False)
    chk, rows = _Scope(x.model(), []), []
    from tools import analysis
    cycle = min((t['cycle_ms'] for t in analysis.project_tree(x.pp)['tasks'] if t.get('cycle_ms')), default=None)
    bad = lambda s, m: rows.append({'chart': s['chart'], 'channel': s['name'], 'symbol': s.get('symbol'), 'problem': m})
    for s in sig:
        if not s.get('symbol'):
            bad(s, '没有连接到任何变量')
            continue
        if ':' in s['symbol']:
            continue
        level, msg, t = chk.check(s['symbol'], False)
        typ = t[1] if t and t[0] == 'b' else 'INT' if t and t[0] == 'enum' else None
        if level:
            bad(s, msg)
        elif typ in scope.TYPES and s.get('type') and scope.TYPES[typ][0] != s['type']:
            bad(s, f'曲线按 {s["type"]} 读取，程序中是 {typ}：数值会是错的')
        elif typ and typ not in scope.TYPES:
            bad(s, f'{typ} 不能画曲线')
        if cycle and s.get('sample_ms') and s['sample_ms'] < cycle:
            bad(s, f'要求每 {s["sample_ms"]:g} ms 采样，任务周期是 {cycle:g} ms：' + ('实际按任务周期采样' if s.get('task_cycle') else '会采到重复值，看起来像台阶'))
    targets = sorted({f'{s.get("netid")}:{s.get("port")}' for s in sig if s.get('netid')})
    if len(targets) > 1:
        rows.append({'chart': None, 'channel': None, 'symbol': None, 'problem': '曲线指向不同的目标，时间轴不一定对得上：' + '、'.join(targets)})
    twice = {}
    for s in sig:
        twice.setdefault((s['chart'], s['name']), set()).add(s.get('symbol'))
    rows += [{'chart': k[0], 'channel': k[1], 'symbol': None, 'problem': '同名曲线来自不同变量，容易看错：' + '、'.join(sorted(map(str, v)))} for k, v in twice.items() if len(v) > 1]
    return {'result': 'OK' if not rows else 'PROBLEMS', 'signals': len(sig), 'targets': targets, 'task_cycle_ms': cycle, 'problems': rows, 'checked': '只核对了源码；目标是否可达、符号是否已下载要在线确认'}


SIGNAL = c.O({'symbol': c.S('PLC 变量全名，如 MAIN.nOutSpeed 或 GVL.fPos', 240), 'name': c.S('曲线名，默认取变量名', 80)}, ('symbol',))


def _signals(project, charts):
    """Checks the variables of the wanted curves against the PLC project."""
    from tools.visu import Ctx, _Scope
    need_ws(project)
    x = Ctx(project)
    need_ws(x.pp)
    chk = _Scope(x.model(), [])
    bad, spec = [], []
    for i, ch in enumerate(charts, 1):
        sig = []
        for s in ch['signals']:
            sym = s['symbol'].strip()
            if not re.fullmatch(r'[A-Za-z_]\w*(\.[A-Za-z_]\w*|\[[\d, ]+\])+\^?', sym):
                bad.append({'symbol': sym, 'problem': '需要完整变量名，如 MAIN.nSpeed'})
                continue
            level, msg, t = chk.check(sym, False)
            typ = t[1] if t and t[0] == 'b' else 'INT' if t and t[0] == 'enum' else None
            if level:
                bad.append({'symbol': sym, 'problem': msg})
            elif typ not in scope.TYPES:
                bad.append({'symbol': sym, 'problem': '无法确定类型' if t is None or t[0] == 'opaque' else f'{stsim.tname(t)} 不能画曲线，请选其中的数值成员'})
            else:
                sig.append({'symbol': sym, 'type': typ, 'name': s.get('name') or sym.split('.', 1)[-1]})
        spec.append({'name': ch.get('name') or f'Chart {i}', 'signals': sig})
    if bad:
        raise c.ToolError('CHECK_FAILED', f'{len(bad)} 个变量不能用于曲线，没有写文件', '按 problems 修改后重试', problems=bad[:40])
    return x, spec


@c.tool('scope_create', '按 PLC 变量生成 Scope View 工程（.tcscopex），检查每个变量存在且能画曲线（数值或 BOOL）。只写文件，不启动记录、不连接控制器。',
        ('project', 'name', 'charts'),
        params={'project': c.S('工作区中的 .plcproj（或 .sln/.tsproj），用来核对变量'), 'name': c.S('文件名（不含扩展名）', 60, pattern=r'[\w\- ]+'),
                'charts': c.A(c.O({'name': c.S('图表名', 80), 'signals': c.A(SIGNAL, '曲线', 32)}, ('signals',)), '每个图表一组曲线', 12),
                'netid': c.S('目标 AMS NetId，默认本机 127.0.0.1.1.1', 40, pattern=r'\d{1,3}(\.\d{1,3}){5}'), 'port': c.I('PLC 端口，默认 851', 1, 65535),
                'sample_ms': {'type': 'number', 'description': '采样时间；不给时按任务周期采样'}, 'record_s': c.I('记录时长（秒），默认 600', 1, 86400),
                'overwrite': c.B('覆盖同名文件'), 'add_to_solution': c.B('同时加进方案，scope_record 才能录制它，默认 true')}, group='workspace', readonly=False)
def scope_create(project, name, charts, netid='127.0.0.1.1.1', port=851, sample_ms=None, record_s=600, overwrite=False, add_to_solution=True):
    x, spec = _signals(project, charts)
    if sample_ms is not None and not 0 < sample_ms <= 60000:
        raise c.ToolError('INVALID_ARGS', 'sample_ms 需要在 0 到 60000 之间')
    rel = f'workspace/{fs.split(x.pp)[1][0]}/Scope/{name}.tcscopex'
    _, path, _ = fs.resolve(rel, must_exist=False)
    if path.exists() and not overwrite:
        raise c.ToolError('OBJECT_EXISTS', '文件已存在：' + rel, '换名字，或 overwrite=true')
    text = scope.build(name, spec, netid, port, sample_ms, record_s)
    back = scope.read(text)
    fs.save(rel, '<?xml version="1.0" encoding="utf-8"?>\n' + text, {'encoding': 'utf-8', 'bom': False, 'newline': '\r\n'}, create=not path.exists())
    into = {}
    if add_to_solution:
        from tools import scopeio
        try:
            into = scopeio.register(rel)
        except c.ToolError as e:
            into = {'problem': e.error, 'hint': e.hint}
    return {'file': rel, 'charts': back['charts'], 'opened_in_scope': False, 'solution': {k: v for k, v in into.items() if k != 'file'} or None,
            'next': 'scope_record 录制（方案在 XAE 中打开时），或用 TwinCAT Scope View 打开此文件。记录需要在线的控制器。文件结构来自 3.1.4024 的样例，尚未在真实 Scope View 中打开验证'}


@c.tool('scope_edit', '修改工作区中已有的 Scope View 工程（.tcscopex）：往已有图表加曲线、增加图表、给图表改名；或当作模板换到另一个轴、另一个目标（replace、all_channels，用 save_as 另存）。其余曲线、颜色和设置不变；变量按 PLC 工程核对。只写文件，不启动记录、不连接控制器。', ('file',),
        params={'file': c.S('workspace/ 中的 .tcscopex'), 'project': c.S('加曲线时：用来核对变量的 .plcproj（或 .sln/.tsproj）'),
                'charts': c.A(c.O({'name': c.S('图表名：已有的就往里加曲线，没有的就新建', 80), 'signals': c.A(SIGNAL, '曲线', 32)}, ('name', 'signals')), '要加的曲线', 12),
                'rename': c.A(c.O({'name': c.S('原图表名', 80), 'new_name': c.S('新图表名', 80)}, ('name', 'new_name')), '图表改名', 12),
                'netid': c.S('新曲线的目标 AMS NetId，默认与文件中已有曲线相同', 40, pattern=r'\d{1,3}(\.\d{1,3}){5}'), 'port': c.I('新曲线的 PLC 端口，默认与文件中已有曲线相同', 1, 65535),
                'sample_ms': {'type': 'number', 'description': '新曲线的采样时间；不给时按任务周期采样'},
                'replace': c.A(c.O({'old': c.S('变量名中要换掉的部分，如 GVL_Axis.stAxis1', 240), 'new': c.S('换成什么，如 GVL_Axis.stAxis2', 240)}, ('old', 'new')), '把全部曲线换到别的变量（按完整的名字段替换），需要 project 来核对', 12),
                'all_channels': c.B('netid、port 也用于已有的全部曲线'), 'save_as': c.S('另存为这个文件名（不含扩展名，同一文件夹），原文件不变', 60, pattern=r'[\w\- ]+')}, group='workspace', readonly=False)
def scope_edit(file, project=None, charts=None, rename=None, netid=None, port=None, sample_ms=None, replace=None, all_channels=False, save_as=None):
    need_ws(file)
    if not (charts or rename or replace or all_channels) or (charts or replace) and not project or all_channels and not (netid or port):
        raise c.ToolError('INVALID_ARGS', '至少给 charts、rename、replace 或 all_channels；charts 和 replace 需要 project，all_channels 需要 netid 或 port')
    if sample_ms is not None and not 0 < sample_ms <= 60000:
        raise c.ToolError('INVALID_ARGS', 'sample_ms 需要在 0 到 60000 之间')
    if not file.lower().endswith('.tcscopex'):
        raise c.ToolError('INVALID_ARGS', '需要 .tcscopex 文件')
    text, _, info = fs.load(file, meta=True)
    out = file if not save_as else file.rsplit('/', 1)[0] + f'/{save_as}.tcscopex'
    if save_as and fs.resolve(out, must_exist=False)[1].exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在：' + out, '换一个 save_as')
    moved = {}
    if replace or all_channels:
        text, moved = scope.retarget(text, [(r['old'], r['new']) for r in replace or ()], netid if all_channels else None, port if all_channels else None)
        if replace and not moved:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有曲线用到 ' + '、'.join(r['old'] for r in replace), '用 scope_read 查看变量名')
        if replace:
            sig = [dict(s, chart=ch['name']) for ch in scope.read(text)['charts'] for s in ch['signals']]
            bad = [r for r in _scope_check(project, sig)['problems'] if r['symbol'] in moved.values()]
            if any('采样' not in r['problem'] for r in bad):
                raise c.ToolError('CHECK_FAILED', f'{len(bad)} 条曲线换过去后不成立，没有写文件', '按 problems 修改后重试', problems=bad[:40])
    first = next((x for ch in scope.read(text)['charts'] for x in ch['signals'] if x.get('netid')), {})
    spec = _signals(project, charts)[1] if charts else []
    new, added = scope.extend(text, spec, [(r['name'], r['new_name']) for r in rename or ()], netid or first.get('netid') or '127.0.0.1.1.1', port or int(first.get('port') or 851), sample_ms)
    back = scope.read(new)
    rel, digest = fs.save(out, new, info, **({'create': True} if save_as else {}))
    return {'file': rel, 'sha256': digest, 'added': added, **({'moved': moved, 'unchanged': sorted({s['symbol'] for ch in back['charts'] for s in ch['signals'] if s.get('symbol')} - set(moved.values()))} if replace else {}), 'renamed': [f'{r["name"]} → {r["new_name"]}' for r in rename or ()], 'charts': back['charts'], 'opened_in_scope': False,
            'next': '用 TwinCAT Scope View 打开核对；尚未在真实 Scope View 中验证'}


# ------------------------------------------------------------------ PLC project properties
_PROPS = {'company': 'Company', 'title': 'Title', 'version': 'ProjectVersion', 'author': 'Author', 'description': 'Description', 'default_namespace': 'DefaultNamespace',
          'released': 'Released', 'compiler_defines': 'CompilerDefines', 'generate_tpy': 'GenerateTpy'}


@c.tool('plc_project_settings', 'PLC 工程属性：不带其他参数时读取；给出参数时修改工作区工程的公司、标题、版本、作者、说明、命名空间、发布标志、编译定义和 TPY 生成。',
        ('project',), params={'project': PLC, 'company': c.S('公司', 120, min_len=0), 'title': c.S('标题（做成库时必填）', 120, min_len=0),
                              'version': c.S('版本，如 1.2.0.0', 30, pattern=r'\d+(\.\d+){1,3}'), 'author': c.S('作者', 120, min_len=0), 'description': c.S('说明', 1000, min_len=0),
                              'default_namespace': c.S('库命名空间', 63, pattern=r'[A-Za-z_]\w*'), 'released': c.B('已发布：XAE 之后修改时会提醒'),
                              'compiler_defines': c.A(c.S("编译定义名，可带值，如 SIM 或 STATION := '2'", 120, pattern=r"[A-Za-z_]\w*(\s*:=\s*'[^',<>&\"]*')?"), '编译定义列表，整体替换', 40, 0), 'generate_tpy': c.B('生成 TPY 文件')},
        group='workspace', readonly=False)
def project_settings(project, **kw):
    pp = find_plcproj(project)
    text, _, info = fs.load(pp, meta=True)
    root = tcobj.tree(text)
    group = next((g for g in root if L(g.tag) == 'PropertyGroup'), None)
    if group is None:
        raise c.ToolError('NOT_A_PROJECT', '没有 PropertyGroup')
    now = {k: next(((e.text or '') for e in group if L(e.tag) == t), None) for k, t in _PROPS.items()}
    show = lambda d: {k: [x.strip() for x in (v or '').split(',') if x.strip()] if k == 'compiler_defines' else v == 'true' or v == 'True' if k in ('released', 'generate_tpy') else v
                      for k, v in d.items()}
    if not kw:
        return {'plcproj': pp, 'name': tsx.text(group, 'Name'), 'program_version': tsx.text(group, 'ProgramVersion'), 'settings': show(now)}
    need_ws(pp)
    new = with_properties(text, kw)
    tcobj.tree(new)
    fs.save(pp, new, info)
    touched()
    return {'plcproj': pp, 'changed': sorted(kw), 'settings': show({k: next(((e.text or '') for g in [next(g for g in tcobj.tree(new) if L(g.tag) == 'PropertyGroup')] for e in g if L(e.tag) == t), None)
                                                                  for k, t in _PROPS.items()}), 'next': '编译验证'}


def with_properties(text, kw):
    """The text of a .plcproj with some of _PROPS changed."""
    from xml.sax.saxutils import escape
    new = text
    for k, v in kw.items():
        t = _PROPS[k]
        val = ', '.join(v) if isinstance(v, list) else ('true' if v else 'false') if isinstance(v, bool) else escape(v)
        i, j = new.index('<PropertyGroup>'), new.index('</PropertyGroup>')
        head, seg, tail = new[:i], new[i:j], new[j:]
        line = f'<{t}>{val}</{t}>'
        seg2, n = re.subn(rf'<{t}>.*?</{t}>|<{t}\s*/>', lambda m: line, seg, count=1, flags=re.S)
        if not n:
            seg2 = seg.rstrip(' ') + '    ' + line + '\n  '
        new = head + seg2 + tail
    return new


# ------------------------------------------------------------------ graphical languages
@c.tool('plc_graphic_read', '把梯形图（LD）和功能块图（FBD）转成等价的文字表达式，便于阅读、审查和改写成 ST。顺序功能图（SFC）转成步骤、动作、转换条件、分支和跳转，连续功能图（CFC）转成调用和赋值语句。只读，不能修改图形代码。',
        ('file',), params={'file': c.S('.TcPOU 相对路径'), 'member': c.S('只看某个方法或动作', 80)}, group='project')
def graphic_read(file, member=None):
    if not file.lower().endswith('.tcpou'):
        raise c.ToolError('INVALID_ARGS', '需要 .TcPOU 文件')
    parts = tsx.networks(fs.load(file)[0])
    if member:
        parts = [p for p in parts if p[0].lower().endswith('.' + member.lower())]
    out = [{'object': a, 'language': b, **({'networks': n} if isinstance(n, list) else {'chart': n} if n else {'note': f'{b} 图形代码不能转成文字，请在 XAE 中查看'})} for a, b, n in parts]
    return {'file': fs.resolve(file)[2], 'graphical_parts': out, 'note': '文字是按图形含义推出的，用于阅读；改写成 ST 后要重新编译和测试' if out else '这个对象没有图形语言代码，用 plc_read 读取'}


# ------------------------------------------------------------------ libraries
_KIND = {'6f9dac99': '功能块/函数', '2db5746d': '类型', '6654496c': '接口', 'ffbfa93a': '全局变量/常量', 'f18bec89': '可视化', 'f8a58466': '方法', '5a3b8626': '属性',
         '792f2eb6': None, '28747452': None, 'f89f7675': '方法', '8ac092e5': '动作'}


@c.tool('plc_library_search', '查找某个功能块、函数或类型在哪个 PLC 库中（如 FB_SocketConnect、MC_GearIn）。先查本机 TwinCAT 已安装的库，再查内置的 3.1.4024 库目录；带 library 时列出该库内容。on_this_pc 分别说明：已安装、未安装、已安装但没有内容索引。',
        params={'name': c.S('名称或片段；* 为通配符', 80), 'library': c.S('库名，如 Tc2_MC2', 80), 'limit': c.I('默认 60', 1, 1000)}, group='project')
def library_search(name=None, library=None, limit=60):
    import fnmatch
    if not name and not library:
        raise c.ToolError('INVALID_ARGS', '至少给出 name 或 library')
    pat = (name or '*').lower()
    exact = pat
    pat = pat if '*' in pat else f'*{pat}*'
    rows, source = [], 'installed'
    disk = plclibs.installed()
    for base in plclibs.repositories():
        for f in sorted(base.glob('*/*/*/browsercache')):
            lib, ver = f.parent.parent.name, f.parent.name
            if library and lib.lower() != library.lower():
                continue
            try:
                t = f.read_text(encoding='utf-8-sig')
                if not library and pat.strip('*').split('*')[0] not in t.lower():
                    continue
                tree = tcobj.tree(t)
            except (OSError, ValueError, ET.ParseError, c.ToolError):
                continue

            def walk(e, owner, internal):
                for n in e:
                    nm, k = n.get('Name') or '', _KIND.get((n.get('TypeGUID') or '')[1:9])
                    if k and (not internal) and fnmatch.fnmatch(nm.lower(), pat):
                        rows.append({'name': (owner + '.' if owner else '') + nm, 'kind': k, 'library': lib, 'version': ver, 'comment': (n.get('Comment') or '').strip()[:160] or None})
                    walk(n, (nm if k else owner), internal or 'internal' in nm.lower() and not k)
            walk(tree, '', False)
    if not rows:
        source = 'bundled_index'
        idx = json_index()
        for lib, v in idx.items():
            if library and lib.lower() != library.lower():
                continue
            for k, lab in (('pou', '功能块/函数'), ('type', '类型'), ('itf', '接口'), ('visu', '可视化')):
                rows += [{'name': n, 'kind': lab, 'library': lib, 'version': v['version'], 'comment': None} for n in v.get(k, ()) if fnmatch.fnmatch(n.lower(), pat)]
    rows.sort(key=lambda r: (r['name'].lower() != exact, r['name'].split('.')[0].startswith('_'), '.' in r['name'], len(r['name']), r['library'].upper() not in stsim.FIRST, not r['library'].upper().startswith(('TC2_', 'TC3_')), 'CNC' in r['library'].upper(), r['library']))
    out = {'source': source, 'matched': len(rows), 'items': rows[:limit]}
    # "Not installed" and "installed, but its contents are not indexed" are different answers.
    names = list(dict.fromkeys([library] if library else [r['library'] for r in rows[:limit]]))[:20]
    out['on_this_pc'] = {}
    for n in names:
        mine = [d for d in disk or [] if d['name'].lower() == n.lower()]
        if disk is None:
            out['on_this_pc'][n] = {'state': 'unknown', 'reason': '没有找到本机的库文件夹'}
        elif not mine:
            out['on_this_pc'][n] = {'state': 'not_installed'}
        else:
            idx_ = any((d['dir'] / 'browsercache').is_file() for d in mine)
            out['on_this_pc'][n] = {'state': 'installed', 'versions': [d['version'] for d in mine], 'indexed': idx_}
    if source == 'bundled_index':
        out['note'] = '名称来自内置的 3.1.4024 库目录，不是从本机的库读到的；本机是否安装看 on_this_pc'
        if any(v.get('state') == 'installed' and not v['indexed'] for v in out['on_this_pc'].values()):
            out['note'] += '。已安装但没有内容索引的库，用 plc_library_types 核对真实成员'
    if not rows:
        known = out['on_this_pc'].get(library or '', {}).get('state')
        out['next'] = {'installed': '库已安装，但它的内容没有索引，这里查不到不表示不存在；用 plc_library_types 让编译器核对', 'not_installed': '本机没有安装这个库：先用 plc_library_install 安装',
                       'unknown': '没有找到本机的库文件夹，不能判断是否已安装'}.get(known, '本机索引和内置目录中都没有这个名称：检查拼写，或该库需要另外安装（如 TF 功能包、TcUnit）；要确定时用 plc_library_types')
    return out


def json_index():
    import json
    return json.loads((Path(__file__).resolve().parent.parent / 'data' / 'plc_libs.json').read_text(encoding='utf-8'))
