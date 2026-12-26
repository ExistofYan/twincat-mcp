"""L3: read-only ADS monitoring of the local TwinCAT runtime."""
import time, statistics, threading
import common as c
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


def reset():
    global _client
    with _lock:
        _client = None


@c.tool('ads_status', '读取本机 TwinCAT 运行时状态：AMS NetId、系统 Run/Config、PLC 状态（RUN/STOP）、设备名与版本。',
        params={'port': PORT}, group='monitor')
def status(port=851):
    cl = client()
    out = {'local_netid': cl.local_netid()}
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
        out['hint'] = 'TwinCAT 处于 Config 模式，PLC 不运行；需要时用 ads_system_mode(mode="run") 或 xae_activate'
    elif plc['state'] == 'UNREACHABLE':
        out['hint'] = f'端口 {port} 没有 PLC 运行时：可能未激活配置或未下载程序'
    elif plc['state'] == 'STOP':
        out['hint'] = 'PLC 已停止；需要时用 ads_plc_control(action="start")'
    return out


@c.tool('ads_symbols', '列出 PLC 符号表（变量名、类型、大小、注释）。filter 为子串或通配符（* ?），不区分大小写。',
        params={'filter': c.S('如 MAIN. 或 GVL_*.b*', 120), 'port': PORT, 'limit': c.I('默认 200', 1, 2000),
                'offset': c.I('跳过前 N 条，用于翻页', 0, 1000000)}, group='monitor')
def symbols(filter='', port=851, limit=200, offset=0):
    syms = client().symbols(port)
    if filter:
        if any(ch in filter for ch in '*?['):
            sel = [s for s in syms if ads.matches(s['name'], [filter])]
        else:
            f = filter.upper()
            sel = [s for s in syms if f in s['name'].upper()]
    else:
        sel = syms
    page = sel[offset:offset + limit]
    return {'port': port, 'total': len(syms), 'matched': len(sel), 'offset': offset,
            'symbols': [{'name': s['name'], 'type': s['type'], 'size': s['size'],
                         **({'comment': s['comment']} if s['comment'] else {})} for s in page],
            'truncated': offset + limit < len(sel)}


@c.tool('ads_types', '查看 PLC 数据类型的布局（结构体成员、偏移、大小、数组维度、枚举/别名的基类型）。',
        ('name',), params={'name': c.S('类型名，如 ST_AxisData、FB_Axis、E_State', 120), 'port': PORT}, group='monitor')
def types(name, port=851):
    t = client().types(port).get(ads.norm(name))
    if not t:
        raise c.ToolError('OBJECT_NOT_FOUND', '运行时中没有该数据类型：' + name, '类型名区分不大，但必须是已下载程序中使用到的类型')
    return {'name': t['name'], 'size': t['size'], 'base_type': t['type'] or None, 'comment': t['comment'] or None,
            'dims': [{'lower': lo, 'count': n} for lo, n in t['dims']],
            'members': [{'name': s['name'], 'type': s['type'], 'offset': s['offs'], 'size': s['size']} for s in t['subitems'][:500]]}


def _one(cl, port, name):
    try:
        e, v = cl.read(port, name)
        r = {'symbol': name, 'type': e['type'], 'size': e['size'], 'value': v}
        if ads.norm(e['type']) == 'TIME' and type(v) is int:
            r['display'] = ads.fmt_time(v)
        if isinstance(v, list) and len(v) >= ads.MAX_ELEMS:
            r['truncated'] = True
        return r
    except c.ToolError as ex:
        return {'symbol': name, **ex.payload()}


@c.tool('ads_read', '读取 PLC 变量当前值（最多 32 个）。支持基本类型、STRING、数组、结构体（按成员展开）、枚举（整数）。TIME 以毫秒整数返回并附 display。',
        ('symbols',), params={'symbols': SYMBOLS, 'port': PORT}, group='monitor')
def read(symbols, port=851):
    cl = client()
    res = [_one(cl, port, s) for s in symbols]
    return {'port': port, 'time': time.strftime('%H:%M:%S'), 'results': res,
            'failed': sum(1 for r in res if r.get('ok') is False)}


@c.tool('ads_sample', '按固定间隔采样 PLC 变量（最多 8 个、500 次、总时长 25 秒），返回时间序列与数值统计（最小/最大/平均/变化次数）。',
        ('symbols',), params={'symbols': c.A(SYMBOLS['items'], '符号名列表', 8), 'interval_ms': c.I('采样间隔，默认 100', 20, 5000),
                              'count': c.I('采样次数，默认 20', 2, 500), 'port': PORT}, group='monitor')
def sample(symbols, interval_ms=100, count=20, port=851):
    if interval_ms * (count - 1) > 25000:
        raise c.ToolError('INVALID_ARGS', '总时长超过 25 秒', '减小 count 或 interval_ms')
    cl = client()
    entries = [cl.info(port, s) for s in symbols]
    series = {e['name']: [] for e in entries}
    t0 = time.perf_counter()
    for i in range(count):
        target = t0 + i * interval_ms / 1000
        delay = target - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        ts = round((time.perf_counter() - t0) * 1000, 1)
        for e in entries:
            series[e['name']].append([ts, cl.read_entry(port, e)])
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
            'note': '采样经 ADS 轮询，间隔受网络与系统负载影响，不等同于 PLC 周期'}
