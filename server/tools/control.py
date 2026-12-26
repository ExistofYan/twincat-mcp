"""L4: runtime control through ADS. Listed only when CONTROL was typed at start-up;
every call shows a Yes/No dialog on the offline machine and is written to output/audit.log."""
import time
import common as c
from lib import ads
from tools.monitor import client, PORT

WRITE = c.O({'symbol': c.S('符号名，如 MAIN.nSetpoint 或 GVL_IO.bLampRun', 200), 'value': c.ANY}, ('symbol', 'value'))


def _fmt(v):
    s = repr(v) if not isinstance(v, str) else '"' + v + '"'
    return s if len(s) <= 80 else s[:77] + '...'


@c.tool('ads_write', '【运行控制】写 PLC 变量（最多 16 个，一次弹窗确认）。先校验类型与范围并读出旧值，确认后写入并回读核对。结构体请写成员；枚举写整数；TIME 写毫秒或 T#1s。',
        ('writes',), params={'writes': c.A(WRITE, '写入列表', 16), 'port': PORT}, group='control', readonly=False, destructive=True)
def write(writes, port=851):
    cl = client()
    cfg = c.settings()['control']
    plan = []
    for w in writes:
        name = w['symbol']
        if not ads.matches(name, cfg['write_allow']) or ads.matches(name, cfg['write_deny']):
            raise c.ToolError('WRITE_NOT_ALLOWED', f'{name} 不在允许写入的范围', 'settings.json 的 control.write_allow / write_deny')
        e = cl.info(port, name)
        data = cl.encode_for(port, e, w['value'])
        old = cl.read_entry(port, e)
        plan.append((e, data, old, w['value']))
    plc = cl.state(port)
    lines = '\n'.join(f'  {e["name"]} : {e["type"]}   {_fmt(old)}  →  {_fmt(new)}' for e, _, old, new in plan)
    c.confirm('写 PLC 变量', f'将向 PLC（端口 {port}，状态 {plc["state"]}）写入 {len(plan)} 个变量：\n{lines}\n\n'
                           '写入立即生效，可能直接驱动输出或改变设备动作。')
    results = []
    for e, data, old, new in plan:
        cl.write_entry(port, e, data)
        back = cl.read_entry(port, e)
        expect = ads.decode(e['type'], e['adst'], e['size'], data, cl.types(port), cl.enc)
        results.append({'symbol': e['name'], 'type': e['type'], 'old': old, 'new': back, 'verified': back == expect,
                        **({} if back == expect else {'note': 'PLC 程序可能在本周期又改写了该变量'})})
    return {'port': port, 'written': len(results), 'results': results}


def _wait(port, want, seconds):
    cl = client()
    end = time.time() + seconds
    st = cl.state(port)
    while time.time() < end:
        st = cl.state(port)
        if st['state'] in want:
            return st, True
        time.sleep(0.5)
    return st, False


@c.tool('ads_plc_control', '【运行控制】启动、停止或复位 PLC（端口 851 等）。reset 为复位（非保持变量回到初值，之后 PLC 处于停止），离线机弹窗确认。',
        ('action',), params={'action': c.S('start / stop / reset', enum=('start', 'stop', 'reset')), 'port': PORT},
        group='control', readonly=False, destructive=True)
def plc_control(action, port=851):
    cl = client()
    action = action.lower()
    st = cl.state(port)
    if st['state'] == 'UNREACHABLE':
        raise c.ToolError('RUNTIME_UNREACHABLE', f'端口 {port} 没有 PLC 运行时', '用 ads_status 检查；可能需要先激活配置并下载程序')
    want = {'start': {'RUN'}, 'stop': {'STOP'}, 'reset': {'STOP', 'RUN'}}[action]
    if action != 'reset' and st['state'] in want:
        return {'port': port, 'state': st['state'], 'changed': False}
    text = {'start': '【启动】PLC，程序会立即开始执行并驱动输出。',
            'stop': '【停止】PLC，程序停止执行，设备动作中断。',
            'reset': '【复位】PLC：程序停止，非保持（非 RETAIN/PERSISTENT）变量回到初值。'}[action]
    c.confirm('PLC ' + {'start': '启动', 'stop': '停止', 'reset': '复位'}[action], f'将{text}\n端口 {port}，当前 {st["state"]}。')
    try:
        cl.b.write_control(port, {'start': 5, 'stop': 6, 'reset': 2}[action], 0)
    except ads.AdsError as e:
        raise ads.tool_error(e)
    if action == 'reset':
        time.sleep(1)
    st2, ok = _wait(port, want, 8)
    return {'port': port, 'before': st['state'], 'state': st2['state'], 'changed': ok or action == 'reset',
            **({} if ok else {'hint': '状态未在 8 秒内到达预期，到离线机查看 PLC 与 XAE'})}


@c.tool('ads_system_mode', '【运行控制】切换本机 TwinCAT 为 Run（重启运行时，按上次激活的配置运行）或 Config（停止全部实时任务）。离线机弹窗确认。',
        ('mode',), params={'mode': c.S('run 或 config', enum=('run', 'config'))}, group='control', readonly=False, destructive=True)
def system_mode(mode):
    cl = client()
    mode = mode.lower()
    st = cl.state(ads.PORT_SYSTEM)
    want = 'RUN' if mode == 'run' else 'CONFIG'
    if st['state'] == want:
        return {'state': st['state'], 'changed': False}
    c.confirm('切换到 ' + ('Run' if mode == 'run' else 'Config'),
              f'将把本机 TwinCAT 从 {st["state"]} 切换到【{"Run（重启运行时）" if mode == "run" else "Config（停止所有实时任务）"}】。\n'
              '所有 PLC、NC 轴和 IO 都会受影响。')
    try:
        cl.b.write_control(ads.PORT_SYSTEM, 2 if mode == 'run' else 16, 0)
    except ads.AdsError as e:
        raise ads.tool_error(e)
    st2, ok = _wait(ads.PORT_SYSTEM, {want}, 20)
    return {'before': st['state'], 'state': st2['state'], 'changed': ok,
            **({} if ok else {'hint': '20 秒内未完成切换；可能缺少许可证或配置无效，到离线机查看'})}
