"""L4: runtime control through ADS. Listed only when CONTROL was typed at start-up;
every call shows a Yes/No dialog on the offline machine and is written to output/audit.log."""
import re, time
import common as c
from lib import ads, offline
from tools.monitor import client, PORT

WRITE = c.O({'symbol': c.S('符号名，如 MAIN.nSetpoint 或 GVL_IO.bLampRun', 200), 'value': c.ANY}, ('symbol', 'value'))
MOST = 24                       # what still fits into one dialog on a small screen
LOOK_AGAIN_S = 0.1              # some PLC cycles later: does the program leave the value alone?
SAFETY = re.compile(r'(?i)twinsafe|fsoe|safety|err_?ack')
MARKS = [(re.compile(r'(?i)enable|power|brake|controlword|ctrlword|jog|move|velo|speed|torque|target|setp|home|homing|start|run|auto|reset|release|execute|cmd'), '可能让轴使能或动作'),
         (re.compile(r'(?i)limit|threshold|toleran|protect|watchdog|following|trip|gain|_k[pivd]\b|\b[a-z]?k[pivd]\b|max(?![a-z])|min(?![a-z])'), '像限值、保护或调节参数')]


def _fmt(v, t='', types=None):
    if ads.norm(t) == 'TIME' and type(v) is int:
        return ads.fmt_time(v)
    name = ads.enum_names(t, types).get(v) if type(v) is int else None
    s = repr(v) if not isinstance(v, str) else '"' + v + '"'
    return (s if len(s) <= 80 else s[:77] + '...') + (f'（{name}）' if name else '')


def _mark(e):
    if e['ig'] in (0xF030, 0xF031):
        return '直接就是输出点'
    if e['ig'] in (0xF020, 0xF021):
        return '输入点：下一个周期会被硬件的值盖掉'
    last = '.'.join(e['name'].split('.')[1:]) or e['name']
    return next((m for r, m in MARKS if r.search(last)), None)


def _same(a, b):
    return all(a[k] == b[k] for k in ('ig', 'io', 'size', 'type'))


@c.tool('ads_write', f'【运行控制】在线写 PLC 变量，立即生效，不用编译和下载；最多 {MOST} 个，一次弹窗确认，要改的值一次给全。先校验名称、类型、范围并读出旧值，写入后回读两次：verified = 写进去了，kept = 之后没有被程序改掉。结构体写成员；枚举写名称或整数；TIME 写毫秒或 T#1s。重启或下载后回到初值，要长期保留就用 plc_change 改初值。只写用户要求的变量。',
        ('writes',), params={'writes': c.A(WRITE, '写入列表', MOST), 'port': PORT}, group='control', readonly=False, destructive=True)
def write(writes, port=851):
    cl = client()
    _local(cl)
    cfg = c.settings()['control']
    names = [w['symbol'] for w in writes]
    twice = {n for n in names if [x.upper() for x in names].count(n.upper()) > 1}
    if twice:
        raise c.ToolError('INVALID_ARGS', '同一个变量给了两次：' + '、'.join(sorted(twice)), '每个变量只写一次')
    for name in names:
        if SAFETY.search(name):
            raise c.ToolError('SAFETY_READ_ONLY', f'{name} 看起来属于安全功能，不写', '安全功能和它的复位由有资质的工程师在现场操作')
        if not ads.matches(name, cfg['write_allow']) or ads.matches(name, cfg['write_deny']):
            raise c.ToolError('WRITE_NOT_ALLOWED', f'{name} 不在允许写入的范围', 'settings.json 的 control.write_allow / write_deny')
    cl.cache.pop((port, 'types'), None)                     # a number of an enumeration must come from the program that runs now
    entries = _all(cl.info_many(port, names))
    types = cl._types_for(port, entries)
    data = [cl.encode_for(port, e, w['value']) for e, w in zip(entries, writes)]
    old = _all(cl.read_many(port, entries))
    want = [ads.decode(e['type'], e['adst'], e['size'], d, types, cl.enc) for e, d in zip(entries, data)]
    plc, marks = cl.state(port), [_mark(e) for e in entries]
    lines = '\n'.join(f'  {"⚠ " if m else ""}{e["name"]} : {e["type"]}   {_fmt(o, e["type"], types)}  →  {_fmt(n, e["type"], types)}' + (f'   〔{m}〕' if m else '')
                      for e, o, n, m in zip(entries, old, want, marks))
    c.confirm('写 PLC 变量', f'将向 PLC（端口 {port}，状态 {plc["state"]}）写入 {len(entries)} 个变量：\n{lines}\n\n'
                           + ('带 ⚠ 的可能让设备动作或改变保护：先确认轴、抱闸和人员安全，再点“是”。\n' if any(marks) else '') + '写入立即生效，可能直接驱动输出或改变设备动作。')
    now = cl.info_many(port, names)                         # the dialog may have stood for minutes
    if any(isinstance(n, c.ToolError) or not _same(e, n) for e, n in zip(entries, now)):
        raise c.ToolError('PROGRAM_CHANGED', '等待确认时 PLC 程序变了（下载或在线变更），没有写入', '重新读取这些变量，再写一次')
    with offline.writing([(port, e['ig'], e['io'], len(d)) for e, d in zip(entries, data)]):
        problems = cl.write_many(port, list(zip(entries, data)))
    back = cl.read_many(port, entries)
    time.sleep(LOOK_AGAIN_S)
    later = cl.read_many(port, entries)
    results = []
    for e, o, n, m, p, b, l in zip(entries, old, want, marks, problems, back, later):
        r = {'symbol': e['name'], 'type': e['type'], 'old': o, 'new': None if isinstance(b, c.ToolError) else b, 'verified': b == n, 'kept': l == n}
        if name := ads.enum_names(e['type'], types).get(n) if type(n) is int else None:
            r['name'] = name
        if m:
            r['attention'] = m
        if p is not None:
            r.update(ok=False, code=p.code, error=p.error)
        elif not r['kept'] and not isinstance(l, c.ToolError):
            r.update(now=l, note='PLC 程序又改写了它。一次性的命令位这样是正常的；其他变量说明程序每个周期都在赋值，用 plc_xref 找到赋值处，改它的来源')
        results.append(r)
    done = [r for r in results if r.get('ok') is not False]
    if not done:
        raise c.ToolError(problems[0].code, '没有写入：' + problems[0].error, problems[0].hint, results=results)
    return {'port': port, 'plc': plc['state'], 'written': len(done), **({'failed': len(results) - len(done)} if len(done) < len(results) else {}), 'results': results,
            'note': '要恢复，就把 old 的值再写回去。PLC 复位、重启或下载后回到程序里的初值（掉电保持变量除外）'
                    + ('' if plc['state'] == 'RUN' else f'。PLC 现在是 {plc["state"]}，程序没有在执行')}


def _all(rows):
    for r in rows:
        if isinstance(r, c.ToolError):
            raise r
    return rows


def _local(cl):
    try:
        offline.only_local(cl.b.target_netid(), cl.local_netid())
    except ads.AdsError:
        pass


def _wait(port, want, seconds):
    cl = client()
    end = time.time() + seconds
    st = cl.state(port)
    while time.time() < end:
        st = cl.state(port)
        if st['state'] in want:
            return st, True
        time.sleep(0.1)
    return st, False


@c.tool('ads_plc_control', '【运行控制】启动、停止、复位或重新启动已经下载的 PLC（端口 851 等），不需要打开 XAE。reset 为复位（非保持变量回到初值，之后 PLC 处于停止），restart = 复位后再启动。启动后会复查程序是否真的在执行。离线机弹窗确认。',
        ('action',), params={'action': c.S('start / stop / reset / restart', enum=('start', 'stop', 'reset', 'restart')), 'port': PORT},
        group='control', readonly=False, destructive=True)
def plc_control(action, port=851):
    from tools import bringup as bu
    cl = client()
    _local(cl)
    action = action.lower()
    st = cl.state(port)
    if st['state'] == 'UNREACHABLE':
        raise c.ToolError('RUNTIME_UNREACHABLE', f'端口 {port} 没有 PLC 运行时', '用 tc_run_state 检查；TwinCAT 在 Config 时先切到 Run，没有下载程序时用 plc_deploy')
    want = {'start': {'RUN'}, 'stop': {'STOP'}, 'reset': {'STOP', 'RUN'}, 'restart': {'RUN'}}[action]
    if action in ('start', 'stop') and st['state'] in want:
        return {'port': port, 'state': st['state'], 'changed': False}
    title = {'start': '启动', 'stop': '停止', 'reset': '复位', 'restart': '重新启动'}[action]
    text = {'start': '【启动】PLC，程序会立即开始执行并驱动输出。',
            'stop': '【停止】PLC，程序停止执行，设备动作中断。',
            'reset': '【复位】PLC：程序停止，非保持（非 RETAIN/PERSISTENT）变量回到初值。',
            'restart': '【复位并重新启动】PLC：程序停止，非保持变量回到初值，然后立即重新执行并驱动输出。'}[action]
    c.confirm('PLC ' + title, f'将{text}\n端口 {port}，当前 {st["state"]}。')
    try:
        if action in ('reset', 'restart'):
            cl.b.write_control(port, 2, 0)
            time.sleep(min(1, bu.T['steady']))
            st2, ok = _wait(port, {'STOP', 'RUN'}, 8)
        if action != 'reset' and (action != 'restart' or st2['state'] != 'RUN'):
            cl.b.write_control(port, 6 if action == 'stop' else 5, 0)
    except ads.AdsError as e:
        raise ads.tool_error(e)
    st2, ok = _wait(port, want, 8)
    out = {'port': port, 'before': st['state'], 'state': st2['state'], 'changed': ok or action == 'reset'}
    if ok and action in ('start', 'restart'):
        time.sleep(bu.T['steady'])
        row = bu.plc_row(cl, None, port)
        out.update(state=row['state'], executing=row.get('executing'))
        if row['state'] != 'RUN':
            out.update(changed=False, hint='PLC 启动后又停下，' + bu.NEXT['PLC_CRASHED'])
        elif row['executing'] is False:
            out['hint'] = bu.NEXT['NOT_EXECUTING']
    if not ok:
        out['hint'] = '状态未在 8 秒内到达预期，到离线机查看 PLC 与 XAE'
    return out


@c.tool('ads_system_mode', '【运行控制】TwinCAT 图标上的命令：config 切到 Config（停止全部实时任务）；run 从 Config 切到 Run；restart 重启到 Run（已经在 Run 时也重启，加载上次激活的配置）。进入 Run 后默认把已下载但停着的 PLC 启动起来并复查。离线机弹窗确认。改过工程要用 plc_deploy，本命令不会下载新程序。',
        ('mode',), params={'mode': c.S('run、restart 或 config', enum=('run', 'restart', 'config')), 'run_plc': c.B('进入 Run 后启动停着的 PLC，默认 true')}, group='control', readonly=False, destructive=True)
def system_mode(mode, run_plc=True):
    from tools import bringup as bu
    cl = client()
    _local(cl)
    mode = mode.lower()
    st = cl.state(ads.PORT_SYSTEM)
    want = 'CONFIG' if mode == 'config' else 'RUN'
    if st['state'] == want and mode != 'restart':
        return {'state': st['state'], 'changed': False, **({'next': '已经在 Run；要重新加载配置用 mode="restart"，看 PLC 是否在执行用 tc_run_state'} if mode == 'run' else {})}
    ports = bu.ports_in_use(cl) if mode != 'config' else {}
    c.confirm({'run': '切换到 Run', 'config': '切换到 Config', 'restart': '重启 TwinCAT'}[mode],
              f'将把本机 TwinCAT 从 {st["state"]} ' + {'run': '切换到【Run】', 'config': '切换到【Config】（停止所有实时任务）', 'restart': '【重启到 Run】，加载上次激活的配置'}[mode] +
              ('，然后【运行 PLC】。\n' if mode != 'config' and run_plc else '。\n') + '所有 PLC、NC 轴和 IO 都会受影响。')
    was, steps = bu.before(cl), bu.Steps()
    try:
        cl.b.write_control(ads.PORT_SYSTEM, 16 if mode == 'config' else 2, 0)
    except ads.AdsError as e:
        raise ads.tool_error(e)
    if mode == 'config':
        st2, ok = _wait(ads.PORT_SYSTEM, {want}, bu.T['system'])
        return {'before': st['state'], 'state': st2['state'], 'changed': ok, **({} if ok else {'hint': '没有切换到 Config，到离线机查看 TwinCAT 图标和 XAE 是否有对话框'})}
    r = bu.settle(was, ports, steps, run_plc)
    return dict({'before': st['state'], 'state': r['system'], 'changed': r['system'] == 'RUN' and r.get('restarted') is not False}, **r)
