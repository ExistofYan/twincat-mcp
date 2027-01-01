"""L3: read-only ADS monitoring of the local TwinCAT runtime."""
import re, time, statistics, threading
import common as c
import network
from lib import ads

BACKEND = None          # tests inject a fake backend
_client = None
_lock = threading.Lock()
PORT = c.I('PLC 运行时 ADS 端口，默认 851（第二个 PLC 为 852…）', 800, 899)
SYMBOLS = c.A(c.S('符号名，如 MAIN.nCount、GVL_IO.bStart、MAIN.arr[2]、MAIN.fbAxis.bInPos', 200), '符号名列表', 32)


def client():
    global _client
    with _lock:
        if _client is None:
            _client = ads.Client(BACKEND if BACKEND is not None else ads.DllBackend())
        return _client


def forget():
    if _client is not None:
        _client.cache.clear()


def reset():
    global _client
    with _lock:
        _client = None


@c.tool('ads_status', '读取本机 TwinCAT 运行时状态：AMS NetId、系统 Run/Config、PLC 状态（RUN/STOP）、设备名与版本。',
        params={'port': PORT}, group='monitor')
def status(port=851):
    cl = client()
    out = {'local_netid': cl.local_netid(), 'pc_ipv4': network.addresses(), 'netid_note': network.NETID_NOTE}
    try:
        out['target_netid'] = cl.b.target_netid()
    except Exception:
        out['target_netid'] = out['local_netid']
    sysst = cl.state(ads.PORT_SYSTEM)
    out['system'] = dict(sysst, mode={'RUN': 'Run', 'CONFIG': 'Config'}.get(sysst['state'], sysst['state']),
                         **{'device': cl.device(ads.PORT_SYSTEM)})
    plc = cl.state(port)
    plc['port'] = port
    if plc['state'] != 'UNREACHABLE':
        plc['device'] = cl.device(port)
        v = cl.version(port)
        if v is not None:
            plc['symbol_version'] = v
    out['plc'] = plc
    if sysst['state'] == 'CONFIG':
        out['hint'] = 'TwinCAT 处于 Config 模式，PLC 不运行；需要时用 ads_system_mode(mode="run")，或用 plc_deploy 激活并运行'
    elif plc['state'] == 'UNREACHABLE':
        out['hint'] = f'端口 {port} 没有 PLC 运行时：可能未激活配置或未下载程序'
    elif plc['state'] == 'STOP':
        out['hint'] = 'PLC 已停止；需要时用 ads_plc_control(action="start")'
    return out


@c.tool('ads_symbols', '列出 PLC 符号表（变量名、类型、大小、注释）。filter 为子串或通配符（* ?），不区分大小写；也在结构体和功能块的成员里找，如 stAxis.fPos。给 project 时改为和源码对比：哪些全局变量、程序变量在线上看不到以及可能的原因（隐藏属性、程序没被调用、还没有下载），哪些类型不同，哪些线上有而源码里没有。只读。',
        params={'filter': c.S('如 MAIN. 或 GVL_*.b*', 120), 'port': PORT, 'limit': c.I('默认 200', 1, 2000),
                'offset': c.I('跳过前 N 条，用于翻页', 0, 1000000), 'project': c.S('要对比的 .plcproj（或 .sln/.tsproj）', 260)}, group='monitor')
def symbols(filter='', port=851, limit=200, offset=0, project=None):
    syms = client().symbols(port)
    if project:
        return _against_source(syms, port, project, filter, limit)
    if filter:
        if any(ch in filter for ch in '*?['):
            sel = [s for s in syms if ads.matches(s['name'], [filter])]
        else:
            f = filter.upper()
            sel = [s for s in syms if f in s['name'].upper()]
        if '.' in filter and not sel:
            sel = _members(syms, client().types(port), filter, set())
    else:
        sel = syms
    page = sel[offset:offset + limit]
    return {'port': port, 'total': len(syms), 'matched': len(sel), 'offset': offset,
            'symbols': [{'name': s['name'], 'type': s['type'], 'size': s['size'],
                         **({'comment': s['comment']} if s['comment'] else {})} for s in page],
            'truncated': offset + limit < len(sel)}


def _members(syms, types, filter, have, most=2000):
    """Members of structures and function blocks whose full name fits. The symbol table itself has only the outermost names."""
    wild = any(ch in filter for ch in '*?[')
    f, out, budget = filter.upper(), [], [200000]
    fits = (lambda n: ads.matches(n, [filter])) if wild else (lambda n: f in n.upper())
    head = re.split(r'[*?\[]', f)[0]

    def walk(name, type, depth):
        t = types.get(ads.norm(type))
        if not t or t['dims'] or depth > 6:
            return
        for s in t['subitems']:
            budget[0] -= 1
            if budget[0] < 0 or len(out) >= most:
                return
            full = f'{name}.{s["name"]}'
            if fits(full) and full.upper() not in have:
                have.add(full.upper())
                out.append({'name': full, 'type': s['type'], 'size': s['size'], 'comment': s.get('comment') or ''})
            walk(full, s['type'], depth + 1)
    for s in syms:
        up = s['name'].upper()
        if wild and head and not (up.startswith(head) or head.startswith(up)):
            continue
        walk(s['name'], s['type'], 0)
    return out


def _against_source(syms, port, project, filter, limit):
    """What the source declares and what the running program publishes, with the first reason that explains a gap."""
    from lib import st
    from tools import analysis
    from tools.projects import find_plcproj
    pp = find_plcproj(project)
    _, _, objs, _ = analysis._objects(pp)
    called = {str(x).split('.')[-1].upper() for _, o in objs if o['tag'] == 'Task' for x in o['task']['calls']}
    code = {o['name'].upper(): (o.get('implementation') or {}).get('text') or '' for _, o in objs if o['tag'] == 'POU'}
    grown = True
    while grown:                                               # programs that a called program calls
        more = {n for n in code if n not in called and any(re.search(rf'(?<![\w.]){re.escape(n)}\s*\(', code[k], re.I) for k in called & set(code))}
        called |= more
        grown = bool(more)
    norm = lambda s: re.sub(r'\s+', '', s or '').upper()
    live = {s['name'].upper(): s for s in syms}
    owners = {n.split('.')[0] for n in live}
    missing, other, mine, checked = [], [], set(), 0
    for rel, o in objs:
        prog = o['tag'] == 'POU' and re.match(r'(?:\s|\(\*.*?\*\)|//[^\n]*\n|\{[^}]*\})*PROGRAM\b', o.get('declaration') or '', re.I | re.S)
        if o['tag'] != 'GVL' and not prog:
            continue
        dec, name = o.get('declaration') or '', o['name']
        mine.add(name.upper())
        all_hidden = re.search(r"\{attribute\s+'hide_all_locals'", dec, re.I) and prog
        for v in st.vars_of(dec):
            full = f'{name}.{v["name"]}'
            if filter and filter.strip('*').upper() not in full.upper():
                continue
            checked += 1
            hit = live.get(full.upper())
            if hit:
                if norm(hit['type']) != norm(v['type']) and not re.search(r'[A-Za-z_]\w*\s*[+*/-]|\.\.\s*[A-Za-z_]|\[\s*[A-Za-z_]', v['type']):
                    other.append({'symbol': full, 'source': v['type'], 'online': hit['type'], 'why': '线上是旧程序，还没有下载这次修改'})
                continue
            at = re.search(rf'(?m)^((?:[ \t]*\{{attribute[^\n]*\}}[ \t]*\n)+)[^\n]*\b{re.escape(v["name"])}\b', dec, re.I)
            why = ('有 hide 属性，不进入符号表' if at and re.search(r"attribute\s+'hide'", at[1], re.I) or all_hidden else
                   '临时变量不进入符号表' if 'TEMP' in (v.get('scope') or '').upper() else
                   '常量可能被编译器直接代入，不进入符号表' if 'CONSTANT' in (v.get('scope') or '').upper() or v.get('constant') else
                   f'程序 {name} 没有被任何任务调用，不会编译进去' if prog and name.upper() not in called else
                   f'线上没有 {name}：还没有下载，或连到了别的 PLC（端口 {port}）' if name.upper() not in owners else
                   '同一个对象的其他变量在线上：新变量还没有下载（重新编译后要下载或在线变更）')
            missing.append({'symbol': full, 'file': rel, 'why': why})
    extra = [s['name'] for s in syms if s['name'].split('.')[0].upper() in mine and '.' in s['name'] and not any(
        s['name'].upper() == f'{o["name"]}.{v["name"]}'.upper() for _, o in objs if o['name'].upper() == s['name'].split('.')[0].upper() for v in st.vars_of(o.get('declaration') or ''))]
    return {'port': port, 'project': pp, 'checked': checked, 'online_symbols': len(syms), 'result': 'SAME' if not (missing or other or extra) else 'DIFFERENT',
            'missing': missing[:limit], 'missing_count': len(missing), 'type_differs': other[:limit], 'only_online': extra[:limit],
            'note': '线上都有而上位机看不到时，问题在客户端：检查变量全名、端口、目标 NetId，并在程序下载后重新读取符号表（旧句柄会失效）'}


@c.tool('ads_types', '查看 PLC 数据类型的布局（结构体成员、偏移、大小、数组维度、枚举/别名的基类型）。',
        ('name',), params={'name': c.S('类型名，如 ST_AxisData、FB_Axis、E_State', 120), 'port': PORT}, group='monitor')
def types(name, port=851):
    t = client().types(port).get(ads.norm(name))
    if not t:
        raise c.ToolError('OBJECT_NOT_FOUND', '运行时中没有该数据类型：' + name, '类型名区分不大，但必须是已下载程序中使用到的类型')
    return {'name': t['name'], 'size': t['size'], 'base_type': t['type'] or None, 'comment': t['comment'] or None,
            'dims': [{'lower': lo, 'count': n} for lo, n in t['dims']],
            'members': [{'name': s['name'], 'type': s['type'], 'offset': s['offs'], 'size': s['size'], **({'comment': s['comment']} if s.get('comment') else {})} for s in t['subitems'][:500]]}


def values(cl, port, names):
    """One row for each name. All names are looked up in one request and read in another."""
    found = cl.info_many(port, names)
    for i, e in enumerate(found):
        if not isinstance(e, c.ToolError) and e['size'] > 1048576:
            found[i] = c.ToolError('FILE_TOO_LARGE', f'{names[i]} 大小 {e["size"]} 字节，过大', '读取其中的成员或元素')
    good = [e for e in found if not isinstance(e, c.ToolError)]
    got, types, out = iter(cl.read_many(port, good)), cl._types_for(port, good), []
    for name, e in zip(names, found):
        v = e if isinstance(e, c.ToolError) else next(got)
        if isinstance(v, c.ToolError):
            out.append({'symbol': name, **v.payload()})
            continue
        r = {'symbol': name, 'type': e['type'], 'size': e['size'], 'value': v}
        if ads.norm(e['type']) == 'TIME' and type(v) is int:
            r['display'] = ads.fmt_time(v)
        elif type(v) is int and v in (known := ads.enum_names(e['type'], types)):
            r['display'] = known[v]
        if isinstance(v, list) and len(v) >= ads.MAX_ELEMS:
            r['truncated'] = True
        out.append(r)
    return out


@c.tool('ads_read', '读取 PLC 变量当前值（最多 32 个）。支持基本类型、STRING、数组、结构体（按成员展开）、枚举（整数，display 是名称）。TIME 以毫秒整数返回并附 display。',
        ('symbols',), params={'symbols': SYMBOLS, 'port': PORT}, group='monitor')
def read(symbols, port=851):
    cl = client()
    res = values(cl, port, symbols)
    return {'port': port, 'time': time.strftime('%H:%M:%S'), 'results': res,
            'failed': sum(1 for r in res if r.get('ok') is False), **({'same_plc_cycle': False, 'note': '一次请求读完，但不保证来自同一个 PLC 周期；需要一致的一组值时，在 PLC 里先复制到一个结构体，再读这个结构体'} if len(res) > 1 else {})}


@c.tool('ads_sample', '按固定间隔采样 PLC 变量（最多 8 个、500 次、总时长 25 秒），返回时间序列与数值统计（最小/最大/平均/变化次数）。',
        ('symbols',), params={'symbols': c.A(SYMBOLS['items'], '符号名列表', 8), 'interval_ms': c.I('采样间隔，默认 100', 20, 5000),
                              'count': c.I('采样次数，默认 20', 2, 500), 'port': PORT}, group='monitor')
def sample(symbols, interval_ms=100, count=20, port=851):
    if interval_ms * (count - 1) > 25000:
        raise c.ToolError('INVALID_ARGS', '总时长超过 25 秒', '减小 count 或 interval_ms')
    cl = client()
    ver = cl.version(port)
    entries = cl.info_many(port, symbols)
    for e in entries:
        if isinstance(e, c.ToolError):
            raise e
    series = {e['name']: [] for e in entries}
    t0 = time.perf_counter()
    for i in range(count):
        target = t0 + i * interval_ms / 1000
        delay = target - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        ts = round((time.perf_counter() - t0) * 1000, 1)
        for e, v in zip(entries, cl.read_many(port, entries)):
            if isinstance(v, c.ToolError):
                raise v
            series[e['name']].append([ts, v])
    out = []
    for e in entries:
        pts = series[e['name']]
        vals = [v for _, v in pts]
        item = {'symbol': e['name'], 'type': e['type'], 'first': vals[0], 'last': vals[-1],
                'changes': sum(1 for a, b in zip(vals, vals[1:]) if a != b)}
        nums = [float(v) for v in vals if type(v) in (int, float, bool)]
        if len(nums) == len(vals):
            item.update(min=min(nums), max=max(nums), mean=round(statistics.fmean(nums), 6))
        item['points'] = pts if len(pts) * len(entries) <= 2000 else pts[::max(1, len(pts) * len(entries) // 2000)]
        out.append(item)
    return {'port': port, 'interval_ms': interval_ms, 'count': count,
            'duration_ms': round((time.perf_counter() - t0) * 1000), 'series': out,
            **({} if cl.version(port) == ver else {'program_changed': True, 'warning': '采样期间 PLC 程序变了（下载或在线变更），变量地址可能已移动，这组数据作废，请重新采样'}),
            'note': '采样经 ADS 轮询，间隔受网络与系统负载影响，不等同于 PLC 周期'}


class Watch:
    """Values of symbols over time, read only. A change of the PLC program gives new addresses: they are looked up again before the next value is taken."""

    def __init__(self, cl, port, symbols, mode, cycle_s):
        self.cl, self.port, self.mode, self.cycle = cl, port, mode, cycle_s
        self.items = {}                        # a symbol asked for twice is one subscription
        for s in symbols:
            self.items.setdefault(ads.norm(s), {'symbol': s, 'entry': None, 'last': None, 'have': False, 'stale': True, 'problem': None, 'n': 0})
        self.version, self.generation, self.events, self.online, self.active = None, 0, [], None, True
        self.t0 = time.perf_counter()

    def now(self):
        return round((time.perf_counter() - self.t0) * 1000, 1)

    def event(self, kind, **kw):
        self.events.append(dict({'ms': self.now(), 'event': kind}, **kw))

    def lost(self, why):
        if self.online is not False:
            self.event('disconnected', reason=why)
        self.online = False
        for it in self.items.values():
            it['stale'] = True

    def poll(self):
        """One round. Returns the new values as [(symbol, value)]."""
        if not self.active:
            return []
        ver = self.cl.version(self.port)
        if ver is None:
            self.lost('PLC 运行时没有应答')
            return []
        if self.online is False:
            self.event('connected')
        if ver != self.version or not self.online:
            self.version, self.generation = ver, self.generation + 1
            for it, e in zip(self.items.values(), self.cl.info_many(self.port, [i['symbol'] for i in self.items.values()])):
                bad = isinstance(e, c.ToolError)
                it.update(entry=None if bad else e, problem=e.error if bad else None, stale=True, have=False)
            self.event('subscribed', symbol_version=ver, generation=self.generation, symbols=sum(i['entry'] is not None for i in self.items.values()))
        self.online = True
        got = []
        ask = [it for it in self.items.values() if it['entry'] is not None]
        for it, v in zip(ask, self.cl.read_many(self.port, [i['entry'] for i in ask])):
            if isinstance(v, c.ToolError):
                it['problem'], it['stale'] = v.error, True
            else:
                got.append((it, v))
        # values read while the program was being exchanged belong to neither version
        if self.cl.version(self.port) != ver:
            self.event('discarded', values=len(got), reason='读取过程中程序版本变了')
            return []
        new = []
        for it, v in got:
            if self.mode == 'cyclic' or not it['have'] or v != it['last']:
                new.append((it['symbol'], v))
                it['n'] += 1
            it.update(last=v, have=True, stale=False, problem=None)
        return new

    def stop(self):
        self.active = False
        self.event('unsubscribed')


@c.tool('ads_watch', '订阅式监视 PLC 变量（最多 16 个、30 秒）：mode="change" 只在值变化时记录，mode="cyclic" 每个周期都记录。同一变量重复给出只算一次；程序下载或在线变更使符号版本变化时，丢弃旧地址读到的值并重新订阅；断线时把数值标为过期，恢复后自动继续。只读；用轮询实现，短于间隔的变化看不到。',
        ('symbols',), params={'symbols': c.A(SYMBOLS['items'], '符号名列表', 16), 'mode': c.S('默认 change', 10, ('change', 'cyclic')), 'interval_ms': c.I('轮询间隔，默认 50', 10, 5000), 'seconds': c.I('监视多久，默认 5', 1, 30), 'port': PORT}, group='monitor')
def watch(symbols, mode='change', interval_ms=50, seconds=5, port=851):
    w = Watch(client(), port, symbols, mode.lower(), interval_ms / 1000)
    rows, i, left_out = [], 0, 0
    while True:
        at = i * interval_ms / 1000
        if at > seconds:
            break
        time.sleep(max(0, w.t0 + at - time.perf_counter()))
        for s, v in w.poll():
            if len(rows) < 3000:
                rows.append([w.now(), w.generation, s, v])
            else:
                left_out += 1
        i += 1
    w.stop()
    return {'port': port, 'mode': w.mode, 'interval_ms': interval_ms, 'rounds': i, 'columns': ['ms', 'generation', 'symbol', 'value'], 'values': rows, **({'not_listed': left_out} if left_out else {}),
            'symbols': [{'symbol': it['symbol'], 'records': it['n'], 'last': it['last'], 'stale': it['stale'], **({'problem': it['problem']} if it['problem'] else {})} for it in w.items.values()],
            'events': w.events, 'note': 'generation 是第几次订阅；程序版本变化后加 1，旧的一代不再产生数据'}
