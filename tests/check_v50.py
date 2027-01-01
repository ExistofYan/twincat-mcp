"""Selftest part 23: PLC variables written online, mistakes of visualization pages repaired in one go, fewer requests, a short tool list.
Own questions U01-. TCMCP_SELFTEST=check_v50 [TCMCP_IOQ=U03]. XAE and the PLC are simulated: everything here is MOCK."""
import json, os, re, shutil, struct
import common as c
from check_v45 import Rig
from check_v48 import own
from fake_machine import On
from lib import ads, fs, offline, quickfix, visu
from tools import control, monitor

Q = []


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


class Session:
    """start.bat with CONTROL typed (or not), and a PLC that runs."""
    def __init__(self, k, yes=True):
        self.k, self.yes = k, yes

    def __enter__(self):
        self.k.fresh(4)
        self.was = control.LOOK_AGAIN_S
        control.LOOK_AGAIN_S = 0.01
        c.settings()['offline_mode'], c.RUN_SESSION, c.CONTROL = True, self.yes, self.yes
        self.k.t.POPUPS.clear()
        self.k.t.ANSWER['yes'] = True
        self.on = On()
        return self.on.__enter__()

    def __exit__(self, *a):
        control.LOOK_AGAIN_S = self.was
        c.CONFIRM_HOOK = self.k.t_hook if hasattr(self.k, 't_hook') else c.CONFIRM_HOOK
        c.settings()['offline_mode'], c.RUN_SESSION, c.CONTROL = False, False, False
        return self.on.__exit__(*a)


def w(**kw):
    return [{'symbol': k.replace('__', '.'), 'value': v} for k, v in kw.items()]


def written(m):
    return [x for x in m.calls if x[0] in ('write', 'ec_write')]


# ------------------------------------------------------------------ writing variables
@q('U01', '输入过 CONTROL：一次写多个变量，弹窗一次列出旧值和新值，写后回读')
def _(r, k):
    with Session(k) as m:
        x = k.call('ads_write', writes=w(MAIN__nCount=7, MAIN__fSpeed=3.25, MAIN__sName='测试', MAIN__tDelay='T#2s', MAIN__arr=[9, 8, 7, 6, 5]))
        text = k.t.POPUPS[0][1]
        back = {i['symbol']: i['value'] for i in k.call('ads_read', symbols=['MAIN.nCount', 'MAIN.fSpeed', 'MAIN.sName', 'MAIN.tDelay', 'MAIN.arr'])['results']}
    return len(k.t.POPUPS) == 1 and x['written'] == 5 and all(i['verified'] and i['kept'] for i in x['results']) and '42  →  7' in text and 'T#1s500ms  →  T#2s' in text \
        and back == {'MAIN.nCount': 7, 'MAIN.fSpeed': 3.25, 'MAIN.sName': '测试', 'MAIN.tDelay': 2000, 'MAIN.arr': [9, 8, 7, 6, 5]} and x['results'][0]['old'] == 42


@q('U02', '没有输入 CONTROL：看不到、调不了，什么也不写，并说明怎么开')
def _(r, k):
    with Session(k, False) as m:
        x = k.err('ads_write', writes=w(MAIN__nCount=7))
        return x['code'] == 'OFFLINE_MODE' and 'CONTROL' in x['hint'] and 'ads_write' not in c.visible() and not written(m) and not k.t.POPUPS


@q('U03', '点“否”不写；弹窗开着时程序换了也不写')
def _(r, k):
    with Session(k) as m:
        k.t.ANSWER['yes'] = False
        a = k.err('ads_write', writes=w(MAIN__nCount=7))
        k.t.ANSWER['yes'] = True
        hook = c.CONFIRM_HOOK

        def later(*x):
            s = m.index['MAIN.NCOUNT']
            m.index['MAIN.NCOUNT'] = (s[0], s[1], s[2], 100, *s[4:])        # a download moved the variable
            return hook(*x)
        c.CONFIRM_HOOK = later
        try:
            b = k.err('ads_write', writes=w(MAIN__nCount=7))
        finally:
            c.CONFIRM_HOOK = hook
        return a['code'] == 'NOT_CONFIRMED' and b['code'] == 'PROGRAM_CHANGED' and not written(m)


@q('U04', '只放开弹窗里列出的地址：绕过工具直接写变量、写别的地址、写驱动器，都被拒绝')
def _(r, k):
    with Session(k) as m:
        cl, no = monitor.client(), 0
        e = cl.info(851, 'MAIN.nCount')
        one = struct.pack('<III', e['ig'], e['io'], 4) + b'\1\0\0\0'
        hidden = struct.pack('<IIII', e['ig'], e['io'], 0, 4) + b'\1\0\0\0'
        tries = [lambda: m.write(851, e['ig'], e['io'], b'\1\0\0\0'), lambda: m.readwrite(851, 0xF081, 1, 4, one), lambda: m.readwrite(851, 0xF082, 1, 8, hidden),
                 lambda: m.readwrite(851, 0xF005, 1, 0, b'\1'), lambda: cl.write_many(851, [(e, b'\1\0\0\0')]), lambda: m.write(1002, 0xF302, 0x60600000, b'\x09', '5.1.2.3.2.1')]
        with offline.writing([(851, e['ig'], e['io'] + 4, 1)]):
            for f in tries:
                try:
                    f()
                except c.ToolError as x:
                    no += x.code == 'OFFLINE_MODE'
        drive = k.err('coe_write', slave=1002, index=0x6060, value=9, type='SINT')['code']
        return no == len(tries) and drive == 'OFFLINE_MODE' and not written(m)


@q('U05', '枚举可以写名称，弹窗和读数都带名称；写错名称时列出可用的')
def _(r, k):
    with Session(k) as m:
        tail = struct.pack('<H', 3) + b''.join(bytes([len(n)]) + n + b'\0' + struct.pack('<h', v) for n, v in ((b'Idle', 0), (b'Running', 10), (b'Fault', -1)))
        body = b'E_State\0INT\0\0' + bytes(16) + struct.pack('<H', 1) + bytes([4, 2]) + b'attr\0ab\0' + tail
        entry = struct.pack('<IIIIIIIIHHHHH', 42 + len(body), 1, 0, 0, 2, 0, 2, 0x2000 | 0x1000 | 0x80, 7, 3, 0, 0, 0) + body
        m.dtblob = entry
        c.settings()['offline_mode'] = True
        from fake_ads import TYPES
        keep, TYPES[1:] = TYPES[1:], []
        try:
            x = k.call('ads_write', writes=w(MAIN__eState='E_State.Fault'))['results'][0]
            text = k.t.POPUPS[-1][1]
            seen = k.call('ads_read', symbols=['MAIN.eState'])['results'][0]
            bad = [k.err('ads_write', writes=w(MAIN__eState=v)) for v in ('Runing', 3)]
        finally:
            TYPES[1:] = keep
    return x['new'] == -1 and x['name'] == 'Fault' and '10（Running）  →  -1（Fault）' in text and seen['value'] == -1 and seen['display'] == 'Fault' \
        and all(b['code'] == 'VALUE_INVALID' and 'Running=10' in b['hint'] for b in bad) and len(k.t.POPUPS) == 1


@q('U06', '名字像使能、速度、限值或输出点的，弹窗里标 ⚠；安全功能的变量不写')
def _(r, k):
    with Session(k) as m:
        x = k.call('ads_write', writes=w(MAIN__fSpeed=1.0, GVL_IO__bLampRun=True, MAIN__nCount=1))
        text = k.t.POPUPS[0][1]
        n = len(written(m))
        bad = [k.err('ads_write', writes=w(**{s: True}))['code'] for s in ('GVL_TwinSAFE__bRun', 'MAIN__bErrAck', 'GVL_Safety__bReset')]
        twice = k.err('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 1}, {'symbol': 'main.ncount', 'value': 2}])['code']
    marks = [i.get('attention') for i in x['results']]
    return text.count('⚠ MAIN.fSpeed') == 1 and '⚠ GVL_IO.bLampRun' in text and '⚠ MAIN.nCount' not in text and marks[0] and '输出' in marks[1] and not marks[2] \
        and bad == ['SAFETY_READ_ONLY'] * 3 and twice == 'INVALID_ARGS' and len(written(m)) == n


@q('U07', '写进去又被程序改掉：说清楚，不说成功')
def _(r, k):
    with Session(k) as m:
        real, control.time.sleep = control.time.sleep, lambda s: m.mem[0x4020].__setitem__(slice(0, 4), struct.pack('<I', 42))
        try:
            x = k.call('ads_write', writes=w(MAIN__nCount=7))['results'][0]
        finally:
            control.time.sleep = real
    return x['verified'] and not x['kept'] and x['now'] == 42 and 'plc_xref' in x['note']


@q('U08', '其中一个写不进去：其余照写，分别说明；全都写不进去就报错')
def _(r, k):
    with Session(k) as m:
        m.refuse = {8: 1796}
        x = k.call('ads_write', writes=w(MAIN__nCount=7, MAIN__fSpeed=1.5))
        m.refuse = {8: 1796, 0: 1796}
        y = k.err('ads_write', writes=w(MAIN__nCount=8, MAIN__fSpeed=1.5))
    a, b = x['results']
    return x['written'] == 1 and x['failed'] == 1 and a['verified'] and b['ok'] is False and not b['verified'] and '不允许' in b['error'] and y['code'] == 'ADS_ERROR'


@q('U09', '目标不是本机：不写')
def _(r, k):
    with Session(k) as m:
        m.target_netid = lambda: '5.9.9.9.1.1'
        return k.err('ads_write', writes=w(MAIN__nCount=7))['code'] == 'TARGET_NOT_ALLOWED' and not written(m) and not k.t.POPUPS


# ------------------------------------------------------------------ fewer requests
@q('U10', '读 10 个变量用 2 个请求，采样每次 1 个请求；不支持合并请求的目标逐个读，结果相同')
def _(r, k):
    names = ['MAIN.nCount', 'MAIN.bRun', 'MAIN.fSpeed', 'MAIN.sName', 'MAIN.tDelay', 'MAIN.wsText', 'MAIN.arr[2]', 'MAIN.stData.fPosition', 'GVL_IO.bLampRun', 'MAIN.nothing']
    out = []
    for old in (False, True):
        with Session(k) as m:
            m.old, m.requests = old, 0
            a = k.call('ads_read', symbols=names)
            n1, m.requests = m.requests, 0
            s = k.call('ads_sample', symbols=names[:8], interval_ms=20, count=10)
            out.append((a['results'], a['failed'], [(i['symbol'], i['last']) for i in s['series']], n1, m.requests))
    new, old = out
    print(f'  读 10 个变量：{old[3]} → {new[3]} 个请求；8 个变量采样 10 次：{old[4]} → {new[4]} 个请求')
    return new[:3] == old[:3] and new[1] == 1 and new[0][9]['code'] == 'SYMBOL_NOT_FOUND' and new[3] <= 3 and new[4] <= 14


@q('U11', '监视中程序更换、断线、找不到的变量，用合并请求时结论不变')
def _(r, k):
    with Session(k) as m:
        t = monitor.Watch(monitor.client(), 851, ['MAIN.nCount', 'MAIN.nothing', 'MAIN.fSpeed'], 'change', 0.05)
        a = t.poll()
        m.mem[0x4020][0:4] = struct.pack('<I', 43)
        b = t.poll()
        state, m.states = m.states, {10000: 15}
        t.poll()
        gone = t.items['MAIN.NCOUNT']['stale']
        m.states = state
        d = t.poll()
    return dict(a) == {'MAIN.nCount': 42, 'MAIN.fSpeed': 12.5} and b == [('MAIN.nCount', 43)] and gone and len(d) == 2 and t.items['MAIN.NOTHING']['problem'] and [e['event'] for e in t.events] == ['subscribed', 'disconnected', 'connected', 'subscribed']


# ------------------------------------------------------------------ pages
TITLES = ['输入转矩变化率(千分比每秒)', '输入超时阈值, 单位PLC周期 (10ms/周期, 100=1s)', '输入目标速度(rpm), CSV/CSP模式生效', '输入目标转矩(千分比), 仅CST模式生效', '输入目标位置(圈)',
          '输入模式: 8=CSP 9=CSV 10=CST', '输入最大速度(rpm), 从站607F限幅兼CSP速度上限', '输入对象字典SubIndex (0~255)',
          '输入对象字典Index, 十进制 (607A=24698, 6041=24641, 6060=24672)', '输入加速度(rpm/s)', '输入减速度(rpm/s)', '输入从站节点号 (1~127)']


def page_with(k, sln, titles, name='Visualization'):
    """A page as another tool or a person left it: the titles stand in the file just as given."""
    els = [{'type': 'Rectangle', 'x': 10, 'y': 10 + 40 * i, 'width': 120, 'height': 30, 'text': '%d', 'text_variable': 'MAIN.nCycles',
            'actions': [{'action': 'write', 'input': 'Numpad', 'title': f'T.TITLE{i}'}]} for i in range(len(titles))]
    pp = sln
    f = k.call('visu_write', project=pp, name=name, elements=els)['file']
    text, _, info = fs.load(f, meta=True)
    for i, t in enumerate(titles):
        text = text.replace(visu.quoted(f"T.TITLE{i}") + '<', visu.quoted(t) + '<')
    fs.save(f, text, info)
    return f


def tips(k, sln, name='Visualization'):
    return [e.get('tooltip') for e in k.call('visu_read', project=sln, name=name)['elements']]


@q('U12', '画面 12 个输入框的说明写在对话框标题里（无效的表达式配置）：检查能指出来，一次调用全部移到 tooltip，标题留空，其余不变')
def _(r, k):
    d, x = own(r, k)
    sln = x['solution']
    f = page_with(k, sln, TITLES)
    was = fs.load(f)[0]
    bad = lambda: [i for i in k.call('visu_check', project=sln, name='Visualization')['issues'] if '无效的表达式配置' in i['message']]
    seen = bad()
    a = k.call('plc_autofix', project=sln, engine='offline')
    now = fs.load(f)[0]
    row, = [i for i in a['common_fixes'] if i['rule'] == 'visu_title']
    ids = {i['id']: i['text'] for i in k.call('plc_textlist', project=sln, action='read', name='GlobalTextList')['rows']}
    # everything but the titles and the two tooltip members is as it was
    bare = lambda t: re.sub(r'<v n="InputBoxDialogTitle">"[^<]*"</v>', '', re.sub(r'<o>\s*<v n="Id">(571893170|3438453433)L</v>\s*<v n="Value">[^<]*</v>\s*</o>\s*', '', t)).split()
    b = k.call('plc_autofix', project=sln, engine='offline')
    return len(seen) == 12 and row['count'] == 12 and tips(k, sln) == TITLES and set(re.findall(r'"InputBoxDialogTitle">"([^<]*)"', now)) == {''} and bare(now) == bare(was) \
        and set(TITLES) <= set(ids.values()) and not bad() and 'common_fixes' not in b and f in a['changed_files'] and str(d) in str(fs.resolve(f)[1])


@q('U13', '标题是变量或函数时不动；加过引号的说明也移走；原来的 tooltip 保留；新画面从一开始就写对')
def _(r, k):
    d, x = own(r, k)
    sln = x['solution']
    f = page_with(k, sln, ['MAIN.sTitle', "CONCAT('a', 'b')", 'Speed', "'速度 (rpm)'", "it's 5 $"])
    text, _, info = fs.load(f, meta=True)
    k.call('visu_edit', project=sln, name='Visualization', update=[{'id': k.call('visu_read', project=sln, name='Visualization')['elements'][2]['id'], 'tooltip': '原来的'}])
    a = k.call('plc_autofix', project=sln, engine='offline')
    row, = [i for i in a['common_fixes'] if i['rule'] == 'visu_title']
    k.call('visu_write', project=sln, name='Visu_New', elements=[
        {'type': 'Rectangle', 'text': '%d', 'text_variable': 'MAIN.nCycles', 'actions': [{'action': 'write', 'title': '输入目标位置(圈)'}]},
        {'type': 'Rectangle', 'text': '%d', 'text_variable': 'MAIN.nCycles', 'tooltip': '自己的说明', 'actions': [{'action': 'write', 'title': 'MAIN.sTitle'}]}])
    g = fs.load(f.replace('Visualization', 'Visu_New'))[0]
    return row['count'] == 3 and tips(k, sln) == [None, None, '原来的；Speed', '速度 (rpm)', "it's 5 $"] and tips(k, sln, 'Visu_New') == ['输入目标位置(圈)', '自己的说明'] \
        and re.findall(r'"InputBoxDialogTitle">"([^<]*)"', fs.load(f)[0]) == ['MAIN.sTitle', "CONCAT('a', 'b')", '', '', ''] and re.findall(r'"InputBoxDialogTitle">"([^<]*)"', g) == ['', 'MAIN.sTitle']


@q('U14', '代码里的全角标点、看不见的字符、弯引号一次改成半角；注释、字符串和属性不动')
def _(r, k):
    src = "nA ：= 1； // 注释；保留\nsB := '中文，（保留）；'；\n(* 全角（ *) IF（nA ＞ 0）THEN\u00a0sC := ‘ok，’; END_IF\n{attribute '；'}\u200b"
    out, found = quickfix.code(src)
    want = "nA := 1; // 注释；保留\nsB := '中文，（保留）；';\n(* 全角（ *) IF(nA > 0)THEN sC := 'ok，'; END_IF\n{attribute '；'}"
    d, x = own(r, k)
    f = next(p for p in d.rglob('MAIN.TcPOU'))
    raw = f.read_bytes()
    old = b'nCycles := nCycles + 1;'
    if old not in raw:
        return print(raw[-600:])
    f.write_bytes(raw.replace(old, 'nCycles ：= nCycles ＋ 1；'.encode()))
    a = k.call('plc_autofix', project=x['solution'], engine='offline')
    return out == want and len(found) == 11 or print(out, found) if out != want else f.read_bytes() == raw and a['common_fixes'][0]['rule'] == 'full_width' and a['common_fixes'][0]['count'] == 3


@q('U15', '在 XAE 之外复制的对象编号重复：后一个换新编号，前一个不动')
def _(r, k):
    a = '<POU Name="A" Id="{11111111-1111-1111-1111-111111111111}"><Method Name="M" Id="{22222222-2222-2222-2222-222222222222}">'
    new = quickfix.fresh_ids([('A', a), ('B', a.replace('"A"', '"B"')), ('C', a.replace('1111', '3333').replace('2222', '4444'))], lambda: '{NEW}')
    return list(new) == ['B'] and new['B'].count('{NEW}') == 2


# ------------------------------------------------------------------ the tool list
def ask(k, method, **p):
    return k.t.roundtrip(k.s, dict(jsonrpc='2.0', id=1, method=method, params=p))[1]['result']


@q('U16', '默认只列常用工具：清单小一半以上；没列出的照样能查、能用')
def _(r, k):
    k.fresh(3)
    size = {}
    for mode in ('full', 'short'):
        c.settings()['tool_list'] = mode
        rows = ask(k, 'tools/list')['tools']
        size[mode] = len(rows), len(json.dumps(rows, ensure_ascii=False))
    try:
        names = {t['name'] for t in rows}
        more = next(t for t in rows if t['name'] == 'twincat_call')['description']
        hidden = set(c.visible()) - names
        x = k.call('twincat_call', calls=[{'tool': 'mc_reference', 'arguments': {'name': 'MC_Power'}}, {'tool': 'server_status'}])
        direct = k.call('visu_types')
        found = k.call('twincat_describe', name='motion_calc')
    finally:
        c.settings()['tool_list'] = 'full'
    print(f'  工具清单：{size["full"][0]} 个 {size["full"][1]} 字 → {size["short"][0]} 个 {size["short"][1]} 字')
    return size['short'][1] * 2 < size['full'][1] and all(n in more.split() or n in more for n in hidden) and not c.OFTEN_USED - set(c.TOOLS) and x['failed'] == 0 and x['results'][1]['result']['version'] == c.VERSION and direct and found['name'] == 'motion_calc'


@q('U17', 'twincat_call：参数写错带回格式；改动失败就停；运行命令、套娃、级别不够都不行，权限和单独调用一样')
def _(r, k):
    with Session(k) as m:
        x = k.call('twincat_call', calls=[{'tool': 'server_status'}, {'tool': 'plc_read', 'arguments': {'fille': 1}}, {'tool': 'ads_write', 'arguments': {'writes': w(MAIN__nCount=7)}}, {'tool': 'server_status'}])
        a, b, d, e = x['results']
        y = k.err('twincat_call', calls=[{'tool': 'twincat_call', 'arguments': {'calls': []}}])
        z = k.call('twincat_call', calls=[{'tool': 'coe_write', 'arguments': {}}, {'tool': 'server_status'}])
        none = not written(m) and not k.t.POPUPS
    k.fresh(0)
    low = k.err('twincat_call', calls=[{'tool': 'xae_build'}])
    k.fresh(3)
    return a['ok'] and b['result']['code'] == 'INVALID_ARGS' and 'file' in b['result']['parameters']['properties'] and d['result']['code'] == 'CALL_DIRECTLY' and e.get('skipped') and none \
        and y['results'][0]['result']['code'] == 'CALL_DIRECTLY' and z['results'][0]['result']['code'] == 'OFFLINE_MODE' and z['results'][1].get('skipped') and low['results'][0]['result']['code'] == 'TOOL_NOT_FOUND'


def run(t, s):
    from check_v3 import Kit
    k = Kit(t, s)
    t.section(f'v5.0 在线写变量、画面通病一次改好、请求合并、短工具清单：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
    try:
        for no, title, fn in Q:
            if only and no not in only:
                continue
            try:
                good = fn(r, k)
            except Exception as e:
                if os.environ.get('DBG'):
                    raise
                good, title = False, f'{title}：{type(e).__name__} {str(e)[:900]}'
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.settings()['offline_mode'], c.settings()['tool_list'] = False, 'full'
        c.RUN_SESSION = c.CONTROL = False
        for n in list(fs.links()):
            k.fresh(3)
            k.call('project_attach', detach='workspace/' + n)
        k.fresh(3)
