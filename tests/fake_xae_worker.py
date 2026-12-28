"""Stand-in for scripts/xae_worker.ps1 speaking the same line protocol. Selftest only."""
import sys, base64, json, os, time
from pathlib import Path

MARK = '@@TCX@@'
CUR = {}
state = {'started': False, 'solution': None, 'target': '5.1.2.3.1.1', 'built': None, 'log': [],
         'tree': {'TIPC': ['PLC1'], 'TIPC^PLC1': ['PLC1 Project'], 'TIPC^PLC1^PLC1 Project': ['References', 'POUs'], 'TINC': [], 'TIID': [], 'TIRT': ['PlcTask']}, 'task': {'Priority': '20', 'CycleTime': '100000'},
         'links': [], 'disabled': {}, 'context': {}, 'pv': ['', ''],
         'refs': {'Tc2_Standard': ['3.3.3.0', False], 'Tc2_System': ['3.4.26.0', False]}}
state['tree'].update({'TIAN': [], 'TIXC': [], 'TIRC': ['TcCOM Objects'], 'TIRC^TcCOM Objects': []})
import re as _re


def out(obj):
    sys.stdout.write(MARK + json.dumps(obj, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def fail(code, msg, hint=''):
    raise RuntimeError(json.dumps({'code': code, 'error': msg, 'hint': hint}))


# ---- running XAEs are kept in a file (FAKE_XAE_ROT), so that they outlive this process as real ones do
ROT = os.environ.get('FAKE_XAE_ROT', '')


def rot():
    try:
        return json.loads(Path(ROT).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []


def rot_save(rows):
    if ROT:
        Path(ROT).write_text(json.dumps(rows), encoding='utf-8')


def me(**change):
    rows = rot()
    row = next((r for r in rows if r['pid'] == state.get('pid')), None)
    if row and change:
        row.update(change)
        rot_save(rows)
    return row


def alive():
    if state['started'] and not me():
        state.update(started=False, solution=None)
        fail('XAE_NOT_STARTED', 'XAE 已被关闭或失去连接')


def status():
    h = {'worker_pid': os.getpid(), 'started': state['started'], 'owned': state.get('owned', True), 'progid': 'Fake.DTE',
         'pid': state.get('pid', 0) if state['started'] else 0}
    if state['started']:
        h.update(solution_open=bool(state['solution']), solution=state['solution'] or '')
        if state['solution']:
            h['project_loaded'] = not state.get('dead')
        if state['solution']:
            h.update(target=state['target'], twincat_started=True,
                     plcs=[{'name': 'PLC1', 'path': 'TIPC^PLC1', 'project_path': 'TIPC^PLC1^PLC1 Project'}])
    return h


# ---- the loaded project: like XAE it compiles what it has loaded, not what is on disk
def load_project():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
    from lib import stsim
    state['project'] = stsim.Project.from_folder(Path(state['solution']).parent)
    counter('opens')


def counter(name):
    if ROT:
        f = Path(ROT + '.' + name)
        f.write_text(str(int(f.read_text()) + 1 if f.exists() else 1))


# ---- what XAE writes when it saves: only after the test asked for it (op fake_persist)
def disk():
    return sorted(Path(state['solution']).parent.rglob('*.tsproj'))[0]


def keep():
    return {'links': [list(x) for x in state['links']], 'tree': state['tree'], 'task': state['task'], 'platform': state.get('platform')}


def write_disk():
    if os.environ.get('FAKE_XAE_PERSIST') and not state.get('persist'):
        state['persist'] = json.dumps(keep())
    if state.get('persist'):
        p = disk()
        text = _re.sub(r'<!--FAKE .*?-->', '', p.read_text(encoding='utf-8'), flags=_re.S)
        new = text + '<!--FAKE ' + base64.b64encode(json.dumps(keep()).encode()).decode() + '-->'
        if new != p.read_text(encoding='utf-8'):
            p.write_text(new, encoding='utf-8')


def read_disk():
    if state.get('persist'):
        m = _re.search(r'<!--FAKE (.*?)-->', disk().read_text(encoding='utf-8'), _re.S)
        d = json.loads(base64.b64decode(m[1])) if m else json.loads(state['persist'])
        state.update(d, links=[tuple(x) for x in d['links']])


def need_var(p):
    """A variable is checked when the test has described its group in the tree."""
    base = p.rsplit('^', 1)[0]
    if state.get('strict') and p.rsplit('^', 1)[-1] not in state['tree'].get(base, []):
        fail('XAE_FAILED', 'XAE 操作 link 失败：the variable does not exist')


def task_error():
    """The real compiler refuses a PLC task without a system task of the same priority and cycle."""
    root = Path(state['solution']).parent
    out = []
    for t in root.rglob('*.TcTTO'):
        s = t.read_text(encoding='utf-8-sig')
        cyc, pr = (int(_re.search(rf'<{k}>(\d+)<', s)[1]) for k in ('CycleTime', 'Priority'))
        for p in root.rglob('*.tsproj'):
            if t.parent.name + '.plcproj' in p.read_text(encoding='utf-8-sig') and not any(
                    f'Priority="{pr}"' in m and f'CycleTime="{cyc * 10}"' in m for m in _re.findall(r'<Task\b[^>]*>', p.read_text(encoding='utf-8-sig'))):
                out.append({'level': 'error', 'text': f'No Task below System->Tasks exists with Priority {pr} and CycleTime {cyc / 1000:g}ms', 'file': '', 'line': 0, 'project': 'PLC1'})
    return out


def errors(a=None):
    a = a or {}
    items = list(state.get('extra') or [])
    if state['solution']:
        for d in state['project'].compile():
            items.append({'level': 'error', 'text': d['code'] + ': ' + d['message'], 'file': str(d['file']), 'line': d['line'], 'project': 'PLC1'})
        items += task_error()
        for typ, member in state.get('absent') or []:          # what the installed library does not have, in the words of the real compiler
            for u in state['project'].units.values():
                if member and _re.search(rf'\.{member}\b', u.impl_text or ''):
                    items.append({'level': 'error', 'text': f"'{member}' is no component of '{typ.upper()}'", 'file': u.obj, 'line': 1, 'project': 'PLC1'})
                if not member and _re.search(rf':\s*{typ}\s*;', u.decl_text or ''):
                    items.append({'level': 'error', 'text': f"Unknown type: '{typ}'", 'file': u.obj, 'line': 1, 'project': 'PLC1'})
    items += state.get('stale') or []
    items.append({'level': 'warning', 'text': 'C0373: Dummy warning', 'file': '', 'line': 0, 'project': 'PLC1'})
    cnt = {k: sum(i['level'] == k for i in items) for k in ('error', 'warning', 'message')}
    hit = [i for i in items if (not a.get('level') or i['level'] == a['level']) and (a.get('text') or '').lower() in (i['text'] + '\n' + i['file']).lower()]
    hit.sort(key=lambda i: ('error', 'warning', 'message').index(i['level']))
    top = hit[:a.get('max') or 500]
    return {'total': len(items), 'counts': cnt, 'matched': len(hit), 'truncated': len(hit) > len(top), 'items': top}


EVENT = '''<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='Application Error'/><EventID Qualifiers='0'>1000</EventID>
<TimeCreated SystemTime='2026-12-28T01:30:00.000000000Z'/></System><EventData><Data>TcXaeShell.exe</Data><Data>15.0.0.0</Data><Data>5a000000</Data>
<Data>TwinCAT System Manager.dll</Data><Data>3.1.0.4394</Data><Data>6aba6281</Data><Data>c0000005</Data><Data>{offset}</Data><Data>{pid:x}</Data><Data>{born:x}</Data>
<Data>C:\\x\\TcXaeShell.exe</Data><Data>C:\\TwinCAT\\3.1\\x\\TwinCAT System Manager.dll</Data><Data>id</Data></EventData></Event>'''


def crash(name, a):
    """XAE ends in the middle of an operation. The plan is a file: {ops, times, mode, normal_only, record}."""
    f = Path(ROT + '.crash') if ROT else None
    plan = json.loads(f.read_text()) if f and f.exists() else None
    if not plan or name not in plan['ops'] or plan.get('normal_only') and a.get('plain') or plan['times'] < 1:
        return
    plan['times'] -= 1
    f.write_text(json.dumps(plan))
    if name == 'new_project':
        os.makedirs(a['dir'])                # XAE has already made the folder
    pid = state['pid']
    if plan.get('record', True):
        with open(ROT + '.events', 'a', encoding='utf-8') as e:
            e.write(EVENT.format(offset='00bce808' if plan['times'] % 2 else '00b1d5f3', pid=pid, born=pid * 10))
    if plan.get('mode') == 'reporting':     # the process is still listed while Windows writes the dump; the call never returns
        me(reporting=True)
        time.sleep(60)
    rot_save([r for r in rot() if r['pid'] != pid])
    state.update(started=False, solution=None)
    if plan.get('mode') == 'rpc':           # as reported: XAE_FAILED with the RPC error of the lost server
        fail('XAE_FAILED', f'XAE 操作 {name} 失败：远程过程调用失败。 (异常来自 HRESULT:0x800706BE)')
    fail('XAE_DIED', 'XAE 进程已退出')


def op(name, a):
    fault = os.environ.get('FAKE_XAE_FAULT', '')
    flag = Path(ROT + '.fault') if ROT else None
    if flag and flag.exists():
        fault = flag.read_text()
    crash(name, a)
    if fault == 'busy' and name in ('build', 'open', 'sync_text'):
        flag.unlink()
        fail('XAE_BUSY', 'XAE 正忙或有对话框打开', '到离线机处理对话框后重试')
    if fault == 'crash' and name in ('build', 'open'):     # XAE is gone and the call into it never returns
        flag.unlink()
        rot_save([r for r in rot() if r['pid'] != state.get('pid')])
        time.sleep(60)
    if fault == 'slow' and name in ('build', 'open'):
        flag.unlink()
        time.sleep(6)
    if fault == 'die' and name == 'build':
        flag.unlink()
        counter('builds')
        os._exit(3)                      # work was done, the answer is lost
    if name not in ('ping', 'instances', 'start', 'quit', 'sleep'):
        alive()
    need = name not in ('ping', 'status', 'start', 'quit', 'sleep', 'instances')
    if need and not state['started']:
        fail('XAE_NOT_STARTED', 'XAE 尚未启动', '先调用 xae_start')
    if name == 'ping':
        return {'pong': True}
    if name == 'status':
        h = status()
        if a.get('detail'):
            h.update(silent_mode={'policy': os.environ.get('TCMCP_SILENT'), 'problem': None}, target_platform=state.get('platform') or 'TwinCAT RT (x64)')
        return h
    if name == 'fake_setup':                  # {tree: {path: [children]}, strict, persist, extra}
        state['tree'].update(a.pop('tree', {}))
        state.update(a)
        if a.get('persist'):
            state['persist'] = json.dumps(keep())
        return {}
    if name == 'start':
        if a.get('mode') == 'attach':
            row = next((r for r in rot() if r['pid'] == a.get('pid')), None)
            if not row:
                fail('XAE_NOT_RUNNING', '没有可复用的 XAE')
            state.update(started=True, owned=bool(a.get('owned')), pid=row['pid'], solution=row['solution'] or None)
            if state['solution']:
                load_project()
        elif not state['started']:
            rows = rot()
            pid = max([r['pid'] for r in rows] + [9000]) + 1
            rows.append({'pid': pid, 'created': pid * 10, 'solution': '', 'readable': True, 'unsaved': 0, 'state': 'visible'})
            rot_save(rows)
            counter('launches')
            state.update(started=True, owned=True, pid=pid)
        h = status()
        h['attached'] = a.get('mode') == 'attach'
        return h
    if name == 'instances':
        return {'instances': [{k: r.get(k) for k in ('pid', 'solution', 'unsaved', 'readable')} for r in rot() if not r.get('unlisted')]}
    if name == 'docs':
        return {'unsaved': ['x'] * (me() or {}).get('unsaved', 0), 'autoload': True}
    if name == 'show':
        me(state='visible')
        return {'window_visible': True}
    if name == 'sleep':
        time.sleep(float(a.get('s', 3)))
        return {}
    if name == 'new_project':
        import shutil
        d = Path(a['dir'])
        if d.exists():
            fail('OBJECT_EXISTS', '目录已存在')
        shutil.copytree(os.environ['FAKE_XAE_SAMPLE'], d)
        sln = d / (a['name'] + '.sln')
        (d / 'DemoMachine.sln').rename(sln)
        state['solution'] = str(sln)
        me(solution=str(sln))
        load_project()
        h = status()
        h.update(created=str(sln), template=(a.get('templates') or [''])[0], plc_template='Standard PLC Template.plcproj')
        return h
    if name == 'open':
        if not os.path.isfile(a['path']):
            fail('FILE_NOT_FOUND', '找不到解决方案 ' + a['path'])
        broken = Path(ROT + '.broken') if ROT else None         # number of times the project does not load
        if broken and broken.exists():
            n = int(broken.read_text())
            broken.write_text(str(n - 1)) if n > 1 else broken.unlink()
            out({'id': CUR['id'], 'progress': '等待 TwinCAT 工程加载，已 10 秒'})
            state['solution'], state['dead'] = a['path'], True
            me(solution=a['path'])
            err = json.dumps({'code': 'PROJECT_LOAD_FAILED', 'error': 'XAE 的 TwinCAT 工程系统在加载时出错（等了 24 秒）', 'hint': '',
                              'detail': {'state': 'error', 'plain': bool(a.get('plain')), 'output': '未将对象引用设置到对象的实例。'}}, ensure_ascii=False)
            raise RuntimeError(err)
        row = me() or {}
        if row.get('unsaved'):
            fail('XAE_UNSAVED', 'XAE 中有未保存的文件')
        if state['solution'] == a['path'] and not a.get('reload') and not state.get('dead'):
            return dict(status(), reopened=False)
        state['solution'] = a['path']
        for v in state['tree'].values():                 # empty nodes were never saved
            v[:] = [k for k in v if k]
        me(solution=a['path'])
        state['dead'] = False
        load_project()
        read_disk()
        return dict(status(), reopened=True)
    if name in ('close',):
        state['solution'] = None
        me(solution='')
        return {'closed': True}
    if not state['solution'] and name not in ('quit',):
        fail('NO_SOLUTION', '尚未打开 TwinCAT 工程', '先调用 xae_open')
    if name == 'save':
        write_disk()
        return {'saved': True}
    if name == 'build':
        counter('builds')
        before = state.get('last') or {'items': []}
        if a.get('plcproj'):
            state['log'].append(('build_one', a['plcproj'], a['config']))
        if fault == 'skip':
            return {'total': 0, 'counts': {'error': 0, 'warning': 0, 'message': 0}, 'items': [], 'failed_projects': 0, 'before': before,
                    'output': '========== Build: 0 succeeded, 0 failed, 0 up-to-date, 1 skipped ==========\n'}
        if fault == 'stale':
            state['stale'] = [{'level': 'error', 'text': "C0046: Identifier 'nOld' not defined", 'file': '', 'line': 1, 'project': 'PLC1'}]
            before = {'items': state['stale']}
        r = errors()
        state['stale'] = []
        for g in state['project'].units.values() if state.get('project') else ():      # AXIS_REF variables appear in the process image after a build
            for v in g.vars if g.kind == 'GVL' else ():
                if v['type'][0] == 'name' and v['type'][2].upper() == 'AXIS_REF':
                    for side, member in (('Inputs', 'NcToPlc'), ('Outputs', 'PlcToNc')):
                        n = f'{g.obj}.{v["name"]}.{member}'
                        for part, kid in (('TIPC^PLC1', 'PLC1 Instance'), ('TIPC^PLC1^PLC1 Instance', 'PlcTask ' + side), (f'TIPC^PLC1^PLC1 Instance^PlcTask {side}', n)):
                            if kid not in state['tree'].setdefault(part, []):
                                state['tree'][part].append(kid)
        bad = 1 if r['counts']['error'] and fault != 'stale' else 0
        r.update(failed_projects=bad, before=before,
                 output=f'------ Build started ------\n========== 生成: 成功 {1 - bad} 个，失败 {bad} 个，最新 0 个，跳过 0 个 ==========\n')
        for k, v in (state.get('say') or {}).items():
            r[k] = v
        state['last'] = {'items': r['items']}
        return r
    if name == 'output':
        return {'panes': [{'name': 'TwinCAT', 'build': False, 'chars': 3, 'text': 'abc', 'problem': ''}, {'name': 'Build', 'build': True, 'chars': 1, 'text': state.get('out', 'Build started'), 'problem': ''}], 'typed': True, 'problem': ''}
    if name == 'sync_text':
        if (me() or {}).get('unsaved'):
            fail('XAE_UNSAVED', 'XAE 中有未保存的文件')
        if fault == 'nosync':
            fail('SYNC_UNAVAILABLE', 'XAE 未启用外部修改自动加载')
        counter('syncs')
        for it in a['items']:
            if not state['project'].set_text(it['path'].split('^')[3:], it['part'], it['text']):
                fail('OBJECT_NOT_FOUND', '树节点不存在：' + it['path'])
        return {'verified': True, 'items': []}
    if name == 'errors':
        return dict(errors(a), system_messages='Term 2: no physical device')
    if name == 'lookup':
        ok = lambda p: p in state['tree'] or p.rsplit('^', 1)[-1] in state['tree'].get(p.rsplit('^', 1)[0], [])
        return {'items': [{'path': p, 'found': bool(ok(p)), 'tree_path': p} for p in a['paths']], 'tasks': list(state['tree']['TIRT'])}
    if name == 'tree':
        p = a.get('path') or 'TIPC'
        if p not in state['tree'] and p.rsplit('^', 1)[-1] not in state['tree'].get(p.rsplit('^', 1)[0], []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + p)
        def node(path, depth):
            kids = state['tree'].get(path, [])
            if state.get('lazy') and path.endswith(' Instance'):          # as reported from a real XAE: 0 children, although each can be looked up
                kids = []
            h = {'name': path.split('^')[-1], 'path': path, 'child_count': len(kids)}
            if depth > 0 and kids:
                h['children'] = [node(path + '^' + k, depth - 1) for k in kids]
            return h
        return node(p, int(a.get('depth') or 0))
    if name == 'xml':
        p = a['path']
        if p == 'TIRT^PlcTask':
            t = state['task']
            x = f"<TreeItem><ItemName>PlcTask</ItemName><TaskDef><Priority>{t['Priority']}</Priority><CycleTime>{t['CycleTime']}</CycleTime><AmsPort>350</AmsPort></TaskDef></TreeItem>"
        elif p == 'TIRS':
            r = state.setdefault('rt', {'max': '4', 'iso': '1', 'aff': '#x000000000000000f'})
            x = (f'<TreeItem><RTimeSetDef><MaxCPUs NonWindowsCPUs="{r["iso"]}">{r["max"]}</MaxCPUs><Affinity>{r["aff"]}</Affinity>'
                 '<CPUs><CPU id="3"><LoadLimit>80</LoadLimit><BaseTime>10000</BaseTime><LatencyWarning>500</LatencyWarning></CPU></CPUs>'
                 '<TargetCPUInfo><RealTimeCPUs>1</RealTimeCPUs><CPUFrequency>2400</CPUFrequency><CpuConfigValidOnTarget>true</CpuConfigValidOnTarget></TargetCPUInfo>'
                 '</RTimeSetDef></TreeItem>')
        elif p == 'TIRR':
            state['polls'] = state.get('polls', 0) + 1         # the answer arrives a little later than the search
            x = ('<TreeItem><RoutePrj><TargetList><Target><Name>CX-12345</Name><NetId>5.9.9.9.1.1</NetId><IpAddr>192.168.1.80</IpAddr>'
                 '<Version>3.1.4024</Version></Target></TargetList></RoutePrj></TreeItem>') if state.get('searched') and state['polls'] > 2 else '<TreeItem><RoutePrj/></TreeItem>'
        elif p == 'TIID':
            x = ('<TreeItem><DeviceGrpDef><FoundDevices><Device><ItemName>Device 1 (EtherCAT)</ItemName><ItemSubType>111</ItemSubType>'
                 '<AddressInfo><Pnp><DeviceDesc>Intel(R) Ethernet</DeviceDesc></Pnp></AddressInfo></Device></FoundDevices></DeviceGrpDef></TreeItem>')
        elif p.startswith('TIRT^'):
            t = state.setdefault('tasks', {}).setdefault(p, {'Priority': '1', 'CycleTime': '10000', 'AutoStart': 'false'})
            x = '<TreeItem><ItemName>T</ItemName><ObjectId>#x02010030</ObjectId><TaskDef>' + ''.join(f'<{k}>{v}</{k}>' for k, v in t.items()) + '</TaskDef></TreeItem>'
        elif _re.match(r'TIID\^(MCP )?(PB|CAN)\b', p):
            x = '<TreeItem><BoxDef><FieldbusAddress>%s</FieldbusAddress></BoxDef><DeviceDef><Fcxxxx><NodeId>127</NodeId><Baudrate>%s</Baudrate></Fcxxxx></DeviceDef></TreeItem>' % (state.get('addr', '1'), state.get('baud', '500 k'))
        elif p.startswith('TIRC^TcCOM Objects^'):
            x = state.get('com') or ('<TreeItem><TcModuleInstance><Module><Parameters><Parameter HideParameter="false"><Name>k</Name></Parameter></Parameters>'
                                     '<DataAreas><DataArea><AreaNo AreaType="InputDst">0</AreaNo></DataArea></DataAreas></Module></TcModuleInstance></TreeItem>')
        else:
            x = '<TreeItem></TreeItem>'
        return {'path': p, 'length': len(x), 'xml': x, 'truncated': False}
    if name == 'create':
        par = a['parent']
        if par not in state['tree']:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + par)
        if a.get('subtype') == 4711:                     # what XAE does with a type it does not know: an empty node
            state['tree'][par].append('')
            fail('BAD_NODE', 'XAE 返回了没有名称的空节点：' + par)
        nm = a['name'] + (' SAF' if par == 'TINC' else '') + ('_Obj1 (StreamHelper)' if par == 'TIAN' and a.get('subtype') == 0 else '')
        kids, extra = state['tree'][par], {}
        if a.get('before'):
            if a['before'] not in kids:
                fail('OBJECT_NOT_FOUND', '父节点下没有 ' + a['before'] + '，没有新建')
            kids.insert(kids.index(a['before']) + (1 if a['before'] == 'Pinned' else 0), nm)      # Pinned: XAE sorts this kind itself
            extra = {'before': a['before'], 'placed': a['before'] != 'Pinned'}
        else:
            kids.append(nm)
        path = par + '^' + nm
        state['tree'][path] = ['Axes'] if par == 'TINC' else []
        if par == 'TINC':
            state['tree'][path + '^Axes'] = []
        if par == 'TIRT' and a.get('subtype') == 0:
            state['tree'][path] = ['Inputs', 'Outputs']
            state['tree'].update({path + '^Inputs': [], path + '^Outputs': []})
        state['log'].append(('create', path, a.get('subtype'), a.get('info')))
        return dict(extra, created=True, name=nm, path=path, parent=par)
    if name == 'delete':
        par, nm = a['path'].rsplit('^', 1)
        if nm not in state['tree'].get(par, []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        state['tree'][par].remove(nm)
        return {'deleted': a['path']}
    if name == 'rename':
        par, nm = a['path'].rsplit('^', 1)
        lst = state['tree'].get(par, [])
        if nm not in lst:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        lst[lst.index(nm)] = a['name']
        state['tree'][par + '^' + a['name']] = state['tree'].pop(a['path'], [])
        return {'renamed': a['path'], 'name': a['name'], 'path': par + '^' + a['name']}
    if name == 'consume':
        state['log'].append(('consume', a['path'], a['xml']))
        for k, key in (('FieldbusAddress', 'addr'), ('Baudrate', 'baud')):
            m = _re.search('<' + k + '>([^<]*)</', a['xml'])
            if m:
                state[key] = m.group(1)
        if a['path'].startswith('TIRC^TcCOM Objects^'):
            state['com'] = a['xml']
        if 'ImportDbcFile' in a['xml']:
            state['tree'].setdefault(a['path'], []).append('Node 1')
        if a['path'].startswith('TIRT^') and a['path'] != 'TIRT^PlcTask':
            t = state.setdefault('tasks', {}).setdefault(a['path'], {'Priority': '1', 'CycleTime': '10000', 'AutoStart': 'false'})
            for k in ('Priority', 'CycleTime', 'AutoStart', 'CpuAffinity'):
                m = _re.search('<' + k + '>([^<]*)</' + k + '>', a['xml'])
                if m:
                    t[k] = m.group(1)
        if a['path'] == 'TIRT^PlcTask':
            for k in ('Priority', 'CycleTime'):
                m = _re.search('<' + k + '>([^<]*)</' + k + '>', a['xml'])
                if m:
                    state['task'][k] = m.group(1)
        if a['path'] == 'TIRS':
            r = state.setdefault('rt', {'max': '4', 'iso': '1', 'aff': '#x000000000000000f'})
            m = _re.search(r'<MaxCPUs(?: NonWindowsCPUs="(\d+)")?>(\d+)<', a['xml'])
            if m:
                r['max'] = m.group(2)
                r['iso'] = m.group(1) or r['iso']
            m = _re.search(r'<Affinity>([^<]+)<', a['xml'])
            if m:
                r['aff'] = m.group(1)
        m = _re.search(r'<IoItem><PathName>([^<]*)</PathName>', a['xml'])
        if m and m.group(1).rsplit('^', 1)[-1].startswith('Drive'):                       # the axis is linked to the PDO of a drive, never to a terminal
            state['links'] = [l for l in state['links'] if not l[0].startswith((a['path'] + '^Drive^', a['path'] + '^Enc^'))]
            state['links'] += [(f'{a["path"]}^Drive^Inputs^In', m.group(1) + '^AT^Status Word'), (f'{a["path"]}^Drive^Outputs^Out', m.group(1) + '^MDT^Control Word'), (f'{a["path"]}^Enc^Inputs^In', m.group(1) + '^AT^Position')]
        if a['path'] == 'TIRR' and ('BroadcastSearch' in a['xml'] or '<Search>' in a['xml']):
            state['searched'], state['polls'] = True, 0
        if 'ScanBoxes' in a['xml']:
            state['tree'].setdefault(a['path'], []).extend(['Term 1 (EK1100)'])
        return {'consumed': True, 'path': a['path']}
    if name in ('link', 'unlink'):
        if name == 'link' and state.get('no_struct') and a['a'].endswith(('.NcToPlc', '.PlcToNc')):
            fail('XAE_FAILED', 'XAE 操作 link 失败：Value does not fall within the expected range')
        if name == 'link':
            need_var(a['a']); need_var(a['b'])
            state['links'].append((a['a'], a['b']))
        elif not a.get('b'):                             # only the variable itself; links of its elements stay
            state['links'] = [l for l in state['links'] if a['a'] not in l]
        else:
            state['links'] = [l for l in state['links'] if l != (a['a'], a['b'])]
        return {name + 'ed': True}
    if name == 'mapping':
        body = ''.join(f'<OwnerA Name="{x.rsplit("^", 1)[0]}"><OwnerB Name="{y.rsplit("^", 1)[0]}"><Link VarA="{x.rsplit("^", 1)[1]}" VarB="{y.rsplit("^", 1)[1]}"/></OwnerB></OwnerA>'
                       for x, y in state['links'])
        x = '<VarLinks>' + body + '</VarLinks>'
        return {'xml': x, 'length': len(x), 'truncated': False}
    if name == 'mapping_clear':
        state['links'] = []
        return {'cleared': True}
    if name == 'mapping_import' and state.get('no_import'):
        return {'imported': True}
    if name == 'mapping_import':
        import xml.etree.ElementTree as ET
        for oa in ET.fromstring(a['xml']):
            for ob in oa:
                for ln in ob:
                    x, y = oa.get('Name') + '^' + ln.get('VarA'), ob.get('Name') + '^' + ln.get('VarB')
                    known = all(p.rsplit('^', 1)[1] in state['tree'].get(p.rsplit('^', 1)[0], []) for p in (x, y))
                    if (known or not state.get('strict')) and (x, y) not in state['links']:
                        state['links'].append((x, y))
        if fault == 'mapping_loses':
            flag.unlink()
            state['links'].pop(0)
        return {'imported': True}
    if name in ('platform_get', 'platform_set'):
        old = state.get('platform') or 'TwinCAT RT (x64)'
        if name == 'platform_set' and fault != 'platform':
            state['platform'] = a['platform']
        return {'old': old, 'platform': state.get('platform') or old}
    if name == 'plcopen_export':
        open(a['file'], 'w').write('<project><pou name="MAIN"/></project>' if a.get('selection') == 'POUs.MAIN' else '<project/>')
        return {'exported': a['file']}
    if name == 'plcopen_import':
        state['log'].append(('plcopen_import', a.get('options'), a.get('selection'), a.get('folders')))
        if state.get('persist'):
            (Path(state['solution']).parent / 'Imported.TcDUT').write_text('<x/>')
        return {'imported': a['file']}
    if name == 'check_all':
        return errors()
    if name == 'static_analysis':
        fail('UNSUPPORTED', '静态分析不可用：no license', '需要 TE1200 静态分析许可证')
    if name in ('save_library', 'save_archive'):
        open(a['file'], 'w').write('x')
        return {'saved': a['file'], 'installed': bool(a.get('install'))}
    if name == 'export_child':
        par, nm = a['path'].rsplit('^', 1)
        if nm not in state['tree'].get(par, []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        open(a['file'], 'w').write('<TcSmItem/>')
        return {'exported': a['file'], 'item': a['path']}
    if name == 'import_child':
        if a['parent'] not in state['tree']:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['parent'])
        nm = a.get('name') or Path(a['file']).stem
        state['tree'][a['parent']].append(nm)
        state['tree'][a['parent'] + '^' + nm] = []
        return {'imported': a['file'], 'parent': a['parent'], 'name': nm, 'path': a['parent'] + '^' + nm}
    if name == 'scan_libraries':
        return {'text': 'Tc2_Standard|3.3.3.0|Beckhoff Automation GmbH\nTc2_MC2|3.3.52.0|Beckhoff Automation GmbH\nTc2_System|3.4.26.0|Beckhoff Automation GmbH\n' + ''.join(x + '\n' for x in state.get('libs', []))}
    if name == 'repositories':
        return {'repositories': [{'name': 'System', 'folder': 'C:\\TwinCAT\\Managed Libraries'}]}
    if name == 'library_install':
        state['log'].append((name, a['repository'], Path(a['file']).name, a['overwrite']))
        state.setdefault('libs', []).append(Path(a['file']).stem + '|1.0.0.0|Demo')
        return {'installed': a['file'], 'repository': a['repository']}
    if name == 'task_linked':
        done = [x[2] for x in state['log'] if isinstance(x, tuple) and x[0] == 'task_assign' and x[1] == a['ref_path']]
        return {'ref': a['ref_path'], 'task': done[-1] if done else state.get('bound', 'TIRT^PlcTask')}
    if name == 'own_file':
        own = state.setdefault('own', {})
        if a.get('set') is not None and a['path'] != 'TIRS':
            own[a['path']] = a['set']
        return {'path': a['path'], 'own_file': own.get(a['path'], False)}
    if name == 'clean':
        state['log'].append(('clean',))
        return {'cleaned': True}
    if name == 'task_assign':
        state['log'].append(('task_assign', a['ref_path'], a['task_path']))
        return {'assigned': a['ref_path'], 'task': a['task_path']}
    if name == 'disable':
        state['disabled'][a['path'], state['pv'][1] if a.get('per_variant') else ''] = a['disable']
        return {'path': a['path'], 'disabled': a['disable'], 'state': int(a['disable'])}
    if name == 'variant_get':
        return {'config': state['pv'][0], 'current': state['pv'][1]}
    if name == 'variant_set':
        for i, k in enumerate(('config', 'current')):
            if a.get(k) is not None:
                state['pv'][i] = a[k]
        return {'config': state['pv'][0], 'current': state['pv'][1]}
    if name == 'remote_manager':
        return {'version': '3.1.4024.53', 'versions': ['3.1.4024.53', '3.1.4024.79']}
    if name == 'scope_list':
        return {'scopes': state.get('scopes', [])}
    if name == 'scope_record':
        state['log'].append((name, a['item'], a['seconds']))
        if not state.get('scope_silent'):
            Path(a['file']).write_bytes(b'SVDX fake')
        return {'scope': a['item'], 'seconds': a['seconds'], 'file': a['file']}
    if name == 'claim':
        if a['index'] > 1:
            fail('OBJECT_NOT_FOUND', '可绑定的硬件只有 1 个')
        return {'path': a['path'], 'resources': 1, 'claimed': a['index']}
    if name == 'modules':
        return {'modules': [{'name': n, 'type': 'T', 'class_id': '{0}', 'object_id': 0x01010010 + i, 'parent_object_id': 0} for i, n in enumerate(state['tree']['TIRC^TcCOM Objects'])]}
    if name == 'module_context':
        state['context'][a['path'], a['context']] = a['task_object_id']
        return dict(a)
    if name in ('references', 'placeholder'):
        if name == 'placeholder':
            for n in [a['name']] if a['name'] else list(state['refs']):
                state['refs'][n] = [state['refs'][n][0] if a['freeze'] else a['version'], True]
        return {'references': [{'kind': 'placeholder', 'name': n, 'library': n, 'version': v, 'vendor': 'Beckhoff Automation GmbH', 'resolved': f} for n, (v, f) in state['refs'].items()]}
    if name == 'cpp_create':
        nm = a['name'] or Path(a['info']).stem
        state['tree'][a['parent']].append(nm)
        state['tree'][a['parent'] + '^' + nm] = []
        state['log'].append(('cpp_create', a['parent'], a['subtype'], a['info']))
        return {'created': True, 'name': nm, 'path': a['parent'] + '^' + nm, 'parent': a['parent']}
    if name == 'build_project':
        if a['project'] not in state['tree']['TIXC']:
            fail('OBJECT_NOT_FOUND', '解决方案中没有工程 ' + a['project'])
        state['log'].append(('build_project', a['project'], a['config']))
        bad = [dict(x) for x in state.get('extra') or [] if x.get('project') == a['project']]
        if bad:
            return {'total': len(bad), 'counts': {'error': len(bad), 'warning': 0, 'message': 0}, 'items': bad, 'failed_projects': 1,
                    'output': '========== Build: 0 succeeded, 1 failed, 0 up-to-date, 0 skipped ==========\n'}
        return {'total': 0, 'counts': {'error': 0, 'warning': 0, 'message': 0}, 'items': [], 'failed_projects': 0,
                'output': '========== Build: 1 succeeded, 0 failed, 0 up-to-date, 0 skipped ==========\n'}
    if name == 'fake_log':
        return {'log': [list(x) for x in state['log'] if isinstance(x, tuple)], 'disabled': [[*k, v] for k, v in state['disabled'].items()],
                'context': [[*k, v] for k, v in state['context'].items()]}
    if name == 'helpers':
        return {'interop': None, 'compiled': {}, 'errors': {}}
    if name == 'target_set':
        state['target'] = a['netid']
        return {'target': state['target']}
    if name == 'activate':
        state['log'].append('activate')
        return {'activated': True, 'restarted': True, 'target': state['target'], 'warnings': []}
    if name == 'login':
        state['log'].append('login')
        return {'login': True, 'start': a.get('start'), 'plc': a['project_path']}
    if name == 'logout':
        return {'logout': True, 'plc': a['project_path']}
    if name == 'quit':
        closed = False
        if a.get('close_xae') and (state.get('owned') or a.get('owned')) and not (me() or {}).get('sticky'):
            rot_save([r for r in rot() if r['pid'] != state.get('pid')])
            closed = True
        return {'quit': True, 'xae_closed': closed}
    fail('UNKNOWN_OP', '未知操作 ' + name)


print('fake worker ready', flush=True)
for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    CUR.update(id=req['id'])
    try:
        out({'id': req['id'], 'ok': True, 'data': op(req['op'], req.get('args') or {})})
    except RuntimeError as e:
        out(dict(json.loads(str(e)), id=req['id'], ok=False))
    if req['op'] == 'quit':
        break
