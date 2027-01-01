"""L4: bring TwinCAT into Run and prove that the PLC program is executing.

xae_activate, plc_deploy and ads_system_mode all end here, so they give the same answer: a verdict that rests on what
ADS reads back (system state, PLC state, a task cycle counter that moves), and on failure the reason and the next step.
"""
import re, time
import xml.etree.ElementTree as ET
from pathlib import Path
import common as c
from lib import ads, fs, hostcheck, offline
from tools import monitor
from tools.monitor import client, PORT

T = {'poll': 0.1, 'restart_grace': 8, 'system': 60, 'stuck': 10, 'autostart': 12, 'plc': 12, 'steady': 1.5, 'count': 1.5}      # seconds; the selftest makes them short

VERDICTS = {'RUNNING': 'TwinCAT 处于 Run，PLC 正在运行', 'SYSTEM_ONLY': 'TwinCAT 处于 Run，工程中没有要运行的 PLC', 'READY': 'TwinCAT 处于 Run，程序已就绪，按要求没有启动 PLC',
            'NOT_RESTARTED': 'TwinCAT 没有重启，还在运行旧配置', 'NOT_RUN': 'TwinCAT 没有进入 Run', 'PLC_NOT_LOADED': 'TwinCAT 已在 Run，但 PLC 端口上没有程序',
            'PLC_STOPPED': 'TwinCAT 已在 Run，但 PLC 没有启动', 'PLC_CRASHED': 'PLC 启动后又停下，程序执行出了异常', 'NOT_EXECUTING': 'PLC 显示 RUN，但任务周期计数没有增加', 'DOWNLOAD_FAILED': '程序没有下载成功，目标上可能还是旧程序',
            'UNKNOWN': '读不到运行时状态，不能证明 PLC 在运行'}

# What the messages of TwinCAT say about a system that does not reach Run: (code, pattern, reason, next step).
CAUSES = [
    ('LICENSE', r'licen[cs]e|许可证|授权', '缺少许可证或试用许可证已过期',
     '请在离线机 XAE 中打开 SYSTEM > License，点 7 Days Trial License，由人输入窗口里的验证码，再激活一次'),
    ('RT_CLOCK', r'\b4115\b|0x1013\b|system clock setup', '实时时钟设置失败（4115）',
     '请管理员以管理员身份运行 TwinCAT\\3.1\\System\\win8settick.bat 并重启电脑；仍不行就把 PLC 任务放到隔离核心（tc_realtime）'),
    ('RT_CONFLICT', r'\b4132\b|0x1024\b|incompatible software|\b4136\b|0x1028\b|\b4122\b|VT-?x|AMD-V|hyper-?v', '实时内核起不来：CPU 虚拟化没有打开，或被 Hyper-V 等软件占用',
     '请管理员在 BIOS 中确认 VT-x/AMD-V 已打开，并检查 Hyper-V、虚拟机软件；也可以改用隔离核心（tc_realtime）'),
    ('PLC_EXCEPTION', r'page fault|exception|division by zero|divide by zero|access violation|除以零|异常', 'PLC 程序执行出异常',
     '按报错的 POU 用 plc_check、st_test 检查除零、空指针、数组越界，修正后重新部署'),
    ('VERSION', r'version mismatch|not supported by|wrong version|版本不', '工程和运行时的版本不一致', '用 twincat_environment(project=…) 对比版本，安装或选用一致的版本'),
    ('IO', r'no physical device|adapter|link (is )?(down|missing)|EtherCAT.{0,60}(error|fail)|网卡|适配器', '工程里的 IO 设备在这台电脑上没有对应的硬件',
     '没有接硬件时先停用 IO 设备（xae_set_disabled），再编译、激活'),
]


def cause_of(text):
    for code, pat, why, nxt in CAUSES:
        m = re.search('(?i)' + pat, text or '')
        if m:
            line = next((l for l in text.splitlines() if m[0].lower() in l.lower()), m[0]).strip()
            return {'code': code, 'why': why, 'message': line[:300], 'next': nxt}
    return None


# ------------------------------------------------------------------ which PLC listens on which port
def plc_ports(solution, names=None):
    """{plc name: ADS port} from the project files; 851, 852, … in their order where the file does not say."""
    got = {}
    root = Path(solution).parent if solution else None
    if root and root.is_dir():
        for p in sorted(root.rglob('*.tsproj')) + sorted(root.rglob('_Config/PLC/*.xti')):
            if '_trash' in p.parts:
                continue
            try:
                tree = ET.fromstring(fs.text_of(p))
            except (ET.ParseError, OSError):
                continue
            for e in tree.iter():
                if e.tag.rsplit('}', 1)[-1] == 'Project' and e.get('PrjFilePath') and (e.get('AmsPort') or '').isdigit():
                    got.setdefault(e.get('Name') or Path(e.get('PrjFilePath').replace('\\', '/')).stem, int(e.get('AmsPort')))
    names = list(got) if names is None else names
    low = {k.lower(): v for k, v in got.items()}
    return {n: low.get(n.lower(), 851 + i) for i, n in enumerate(names)}


# ------------------------------------------------------------------ reading
def _counter(cl, port):
    """(cycles since the start of the PLC, cycle time in s) or None."""
    try:
        found = cl.info_many(port, ['TwinCAT_SystemInfoVarList._TaskInfo[1].' + x for x in ('CycleCount', 'CycleTime')])
        n, cycle = cl.read_many(port, found)
        return n, cycle / 1e7
    except (c.ToolError, ads.AdsError, KeyError, TypeError):
        return None


def executing(cl, port):
    """True: the task counter moves. False: it stands still. None: there is no counter to read."""
    a = _counter(cl, port)
    if a is None:
        return None
    end = time.time() + max(T['count'], 3 * a[1])
    while time.time() < end:
        time.sleep(max(0.02, min(a[1] * 2, T['poll'])))
        b = _counter(cl, port)
        if b is None:
            return None
        if b[0] != a[0]:
            return True
    return False


def plc_row(cl, name, port, prove=True):
    row = {'plc': name, 'port': port, 'state': cl.state(port)['state']}
    if row['state'] == 'RUN' and prove:
        row['executing'] = executing(cl, port)
    return row


def ports_in_use(cl, given=None):
    """PLCs of the open solution; without one, the ports that answer (851 to 854), at least 851."""
    if given:
        return dict(given)
    from tools import automation
    try:
        st = automation.BRIDGE.call('status', timeout=automation.T_SHORT) if automation.BRIDGE.alive() else {}
    except c.ToolError:
        st = {}
    if st.get('solution_open') and st.get('plcs'):
        return plc_ports(st.get('solution'), [p['name'] for p in st['plcs']])
    found = {f'端口 {p}': p for p in range(851, 855) if cl.state(p)['state'] != 'UNREACHABLE'}
    return found or {'端口 851': 851}


def messages():
    """What XAE shows as errors now. Never fails: it only explains."""
    from tools import automation
    try:
        r = automation.BRIDGE.call('errors', {'max': 40}, timeout=automation.T_SHORT) if automation.BRIDGE.alive() else {}
    except c.ToolError as e:
        return e.error
    return '\n'.join([str(i.get('text') or '') for i in r.get('items') or [] if i.get('level') != 'message'] + [str(r.get('system_messages') or '')]).strip()


# ------------------------------------------------------------------ waiting
class Steps(list):
    def __init__(self):
        super().__init__()
        self.t = time.time()

    def add(self, what, result):
        now = time.time()
        self.append({'step': what, 'result': result, 'seconds': round(now - self.t, 1)})
        self.t = now
        c.log(f'{what}：{result}')


def before(cl):
    """Read before a restart; wait_run needs it to tell the old Run from the new one."""
    return {'state': cl.state(ads.PORT_SYSTEM)['state'], 'at': time.time()}


def wait_run(cl, was, watch=()):
    """Waits until the system is in Run again. Right after the command it still shows the old Run: that is not taken for the new one.
    -> (state, restarted): restarted is False when a PLC counts more cycles than fit into the time since the command."""
    t0, down, st, config = time.time(), was['state'] != 'RUN', 'UNREACHABLE', None
    while time.time() - t0 < T['system']:
        c.check_cancel()
        st = cl.state(ads.PORT_SYSTEM)['state']
        if st != 'RUN':
            down = True
        elif down or time.time() - t0 >= T['restart_grace']:
            break
        config = (config or time.time()) if st == 'CONFIG' else None
        if config and time.time() - config >= T['stuck']:         # the start has failed and TwinCAT is back in Config: with a known reason there is nothing to wait for
            if cause_of(messages()):
                break
            config = time.time()
        time.sleep(T['poll'])
    if st != 'RUN' or down:
        return st, True if st == 'RUN' else None
    for port in watch:
        n = _counter(cl, port)
        if n and n[1] > 0:
            return st, n[0] <= (time.time() - was['at']) / n[1] * 1.5 + 10
    return st, None


def wait_plc(cl, port, want, seconds):
    end, st = time.time() + seconds, cl.state(port)['state']
    while st not in want and time.time() < end:
        c.check_cancel()
        time.sleep(T['poll'])
        st = cl.state(port)['state']
    return st


def start_one(cl, name, port, steps, login=None, fresh=False):
    """Gets one PLC into RUN. login: a function that downloads and starts through XAE, or None. fresh: the program on the target may be an old one."""
    st = cl.state(port)['state'] if fresh else wait_plc(cl, port, {'RUN', 'STOP', 'ERROR', 'EXCEPTION'}, T['autostart'])
    ran = st == 'RUN'
    if st == 'STOP' and not fresh:                   # loading and starting are two steps: give the autostart its time
        st = wait_plc(cl, port, {'RUN'}, T['autostart'] / 3)
        ran = st == 'RUN'
    if ran and not fresh:
        steps.add(f'{name} 自启动', 'RUN')
    elif login and (fresh or st == 'UNREACHABLE'):
        try:
            login(name)
            st = wait_plc(cl, port, {'RUN'}, T['plc'])
            steps.add(f'{name} 登录下载并启动', st)
        except c.ToolError as e:
            steps.add(f'{name} 登录下载并启动', f'{e.code}：{e.error}')
            return {'plc': name, 'port': port, 'state': cl.state(port)['state'], 'verdict': 'DOWNLOAD_FAILED', 'code': e.code, 'error': e.error, **({'dialogs': e.extra['dialogs']} if e.extra.get('dialogs') else {})}
        ran = st == 'RUN'
    if st == 'STOP':
        try:
            cl.b.write_control(port, 5, 0)
            st = wait_plc(cl, port, {'RUN'}, T['plc'])
        except ads.AdsError as e:
            st = cl.state(port)['state'] + f'（ADS {e.code}）'
        steps.add(f'{name} 启动', st)
        ran = st == 'RUN'
    row = {'plc': name, 'port': port}
    if ran:
        time.sleep(T['steady'])                      # a program with an exception falls out of RUN in its first cycles
        row.update(plc_row(cl, name, port))
        row['verdict'] = 'PLC_CRASHED' if row['state'] != 'RUN' else 'NOT_EXECUTING' if row['executing'] is False else 'RUNNING'
        steps.add(f'{name} 复查', row['state'] + {True: '，任务周期在计数', False: '，任务周期没有变化', None: ''}[row.get('executing')])
    else:
        row['state'] = cl.state(port)['state']
        row['verdict'] = 'PLC_NOT_LOADED' if row['state'] == 'UNREACHABLE' else 'PLC_CRASHED' if row['state'] in ('ERROR', 'EXCEPTION') else 'PLC_STOPPED'
    return row


ORDER = ['DOWNLOAD_FAILED', 'PLC_CRASHED', 'PLC_NOT_LOADED', 'PLC_STOPPED', 'NOT_EXECUTING', 'RUNNING']
NEXT = {'PLC_NOT_LOADED': '目标上没有这个 PLC 的程序：在 XAE 打开工程并编译后用 plc_deploy',
        'PLC_STOPPED': '用 ads_plc_control(action="start") 再试一次；仍停止就到离线机看 XAE 有没有对话框，或 PLC 是否停在断点',
        'PLC_CRASHED': '不要反复启动。用 st_test 查除零、空指针、数组越界，修正后重新 plc_deploy',
        'NOT_EXECUTING': '看任务是否挂了程序（plc_task_file）、PLC 是否停在断点；用 tc_run_state 复查',
        'DOWNLOAD_FAILED': '到离线机看 XAE 是否有没点的对话框，处理后再 plc_deploy',
        'NOT_RESTARTED': '到离线机看 XAE 是否有没点的对话框（许可证、是否重启），处理后再激活一次',
        'NOT_RUN': '到离线机看 XAE 错误列表的第一条；用 tc_run_state 复查', 'UNKNOWN': '到离线机看 TwinCAT 图标是否为绿色；用 twincat_environment 检查 ADS'}


def settle(was, ports, steps, start=True, login=None, fresh=False, wanted=None):
    """After the restart command. ports: {name: port}. -> the answer that every activating tool returns."""
    cl = client()
    state, restarted = wait_run(cl, was, ports.values())
    steps.add('等待 TwinCAT 进入 Run', state + ('（没有看到重启）' if restarted is False else ''))
    rows, verdict = [], None
    if state != 'RUN':
        verdict = 'NOT_RUN'
    elif restarted is False:
        verdict = 'NOT_RESTARTED'
    elif not ports:
        verdict = 'SYSTEM_ONLY'
    elif start:
        rows = [start_one(cl, n, p, steps, login, fresh) if not wanted or n in wanted else plc_row(cl, n, p) for n, p in ports.items()]
        verdict = next(v for v in ORDER if any(r.get('verdict') == v for r in rows))
    else:
        rows = []
        for n, p in ports.items():
            wait_plc(cl, p, {'RUN', 'STOP'}, T['autostart'])
            rows.append(plc_row(cl, n, p))
        verdict = 'PLC_NOT_LOADED' if any(r['state'] == 'UNREACHABLE' for r in rows) else 'READY'
        if verdict == 'READY' and any(r['state'] == 'RUN' for r in rows):
            verdict = 'RUNNING'                      # a program with a call to autostart of its own; say what is there
    return answer(verdict, rows, state, steps, restarted)


def answer(verdict, rows, state, steps, restarted=None):
    out = {'success': verdict in ('RUNNING', 'SYSTEM_ONLY', 'READY'), 'verdict': verdict, 'meaning': VERDICTS[verdict], 'system': state, 'plcs': rows, 'steps': list(steps)}
    if restarted is not None:
        out['restarted'] = restarted
    if verdict == 'RUNNING' and any(r.get('executing') is None for r in rows):
        out['proof'] = 'PLC 状态为 RUN；读不到任务周期计数，没有进一步证明'
    if not out['success']:
        text = messages()
        host = hostcheck.problems() if verdict in ('NOT_RUN', 'NOT_RESTARTED') else []
        if verdict == 'NOT_RUN' and steps and not cause_of(text):       # after a start that failed: what TwinCAT wrote into the Windows log meanwhile
            text = '\n'.join([text] + hostcheck.read(fresh=True, minutes=4).get('events', [])).strip()
        why = cause_of(text)
        if host and (not why or why['code'] in ('RT_CONFLICT', 'RT_CLOCK')):       # the state of the PC says more than the number of the error
            why = dict(host[0], **({'message': why['message']} if why else {}))
        if any(r.get('dialogs') for r in rows):
            out['next'] = '登录停在 XAE 的对话框上：请用户在离线机按 dialogs 里的内容选择，再用 tc_run_state 看结果，不要重新登录'
        elif why and (verdict in ('NOT_RUN', 'NOT_RESTARTED') or why['code'] in ('PLC_EXCEPTION', 'LICENSE')):
            out['cause'], out['next'] = why, why['next']
        else:
            out['next'] = NEXT[verdict]
        if text:
            out['messages'] = text[:1500]
        if host:
            out['this_pc'] = host
    out['evidence'] = 'ADS 读回' if monitor.BACKEND is None else 'MOCK'
    return out


def ads_ready():
    """The client, or None with the reason: without ADS an activation still works, but nothing can be proven."""
    try:
        cl = client()
        return cl, None
    except c.ToolError as e:
        return None, e


def need_run(cl, what):
    """XAE can only log in to a PLC runtime that is there: with TwinCAT in Config there is none, and the command would do nothing or wait."""
    state = cl.state(ads.PORT_SYSTEM)['state']
    if state != 'RUN':
        a = answer('NOT_RUN', [], state, [])
        raise c.ToolError('NOT_RUN', f'TwinCAT 现在是 {state}，没有进入 Run，所以不能{what}；没有发出命令' + (f'。原因：{a["cause"]["why"]}' if a.get('cause') else ''),
                          a['next'] if a.get('cause') else '先激活：用 plc_deploy 一次完成激活、进入 Run、下载和启动；激活不成功时看它返回的 cause', system=state,
                          **{k: a[k] for k in ('cause', 'this_pc', 'messages') if k in a})


# ------------------------------------------------------------------ L3
@c.tool('tc_run_state', '一次看清 TwinCAT 是否真的在运行（只读）：系统 Run/Config、每个 PLC 的端口和状态、任务周期是否在计数、超周期次数；没有运行时给出原因和下一步。激活、重启、启动之后用它复查。',
        params={'port': c.I('只看这个 PLC 端口；不给则看打开的工程里的全部 PLC，没有打开工程时看 851 到 854', 800, 899)}, group='monitor')
def run_state(port=None):
    cl = client()
    state = cl.state(ads.PORT_SYSTEM)['state']
    ports = ports_in_use(cl, {f'端口 {port}': port} if port else None)
    rows = [plc_row(cl, n, p) for n, p in ports.items()] if state == 'RUN' else [{'plc': n, 'port': p, 'state': 'UNREACHABLE'} for n, p in ports.items()]
    for r in rows:
        s = r['state']
        r['verdict'] = {'UNREACHABLE': 'PLC_NOT_LOADED', 'ERROR': 'PLC_CRASHED', 'EXCEPTION': 'PLC_CRASHED'}.get(s) or ('PLC_STOPPED' if s != 'RUN' else 'NOT_EXECUTING' if r['executing'] is False else 'RUNNING')
        if s == 'RUN':
            for k, sym in (('exceed_counter', 'ExceedCounter'),):
                try:
                    r[k] = cl.read(r['port'], 'TwinCAT_SystemInfoVarList._TaskInfo[1].' + sym)[1]
                except (c.ToolError, ads.AdsError):
                    pass
    verdict = 'NOT_RUN' if state != 'RUN' else next(v for v in ORDER if any(r['verdict'] == v for r in rows))
    out = answer(verdict, rows, state, [])
    out.pop('steps')
    if state == 'CONFIG':
        out['next'] = out['next'] if out.get('cause') else '在 Config 模式：用 ads_system_mode(mode="run") 切到 Run，或用 plc_deploy 激活并运行'
    if not out['success'] and not c.CONTROL:
        out['how_to_enable_control'] = offline.HOW
    return out


# ------------------------------------------------------------------ L4: the PLC menu of XAE
COMMANDS = {'start': ('启动', '【启动】PLC，程序会立即开始执行并驱动输出。', {'RUN'}),
            'stop': ('停止', '【停止】PLC，程序停止执行，设备动作中断。', {'STOP'}),
            'reset_cold': ('冷复位', '【冷复位】PLC：程序停止，普通变量回到初值，RETAIN 和 PERSISTENT 保留。', {'STOP'}),
            'reset_origin': ('初始值复位', '【初始值复位】PLC：RETAIN、PERSISTENT 也回到初值，控制器上的程序被删除。保存的配方、零点、计数会丢失，不能恢复。', {'STOP', 'UNREACHABLE'}),
            'boot_project': ('生成引导项目', '生成引导项目并设为自启动：以后每次 TwinCAT 进入 Run，这个 PLC 会自动运行。现在不重启。', None)}


@c.tool('xae_plc_command', '【运行控制】XAE 的 PLC 菜单命令：start 启动、stop 停止、reset_cold 冷复位（RETAIN/PERSISTENT 保留）、reset_origin 初始值复位（保持变量丢失，控制器上的程序被删除）、boot_project 生成引导项目并自启动。没有登录时先登录并下载当前程序，所以要求 0 错误编译。只启动、停止已经下载的程序用 ads_plc_control，不需要打开 XAE。离线机弹窗确认。',
        ('command',), params={'command': c.S('命令', enum=tuple(COMMANDS)), 'plc': c.S('PLC 名称（多个 PLC 时必填）', 63)}, group='control', readonly=False, destructive=True)
def plc_command(command, plc=None):
    from tools import automation
    st = automation._gate()
    p = automation._plc_path(plc)
    port = plc_ports(st.get('solution'), [x['name'] for x in st['plcs']])[p['name']]
    title, text, want = COMMANDS[command]
    cl, problem = ads_ready()
    if cl and command != 'boot_project':
        need_run(cl, title + ' PLC')
    was = cl.state(port)['state'] if cl else None
    c.confirm('PLC ' + title, f'PLC【{p["name"]}】（目标 {st.get("target")}，端口 {port}，当前 {was or "未知"}）\n将{text}'
              + ('' if command == 'boot_project' else '\n如果还没有登录，会先登录并下载当前程序。'))
    r = automation.BRIDGE.call('plc_command', {'path': p['path'], 'project_path': p['project_path'], 'command': command}, timeout=automation.T_DEPLOY)
    out = {'plc': p['name'], 'port': port, 'command': command, 'before': was, 'logged_in_first': bool(r.get('logged_in_first'))}
    if command == 'boot_project':
        return dict(out, done=True, note='下次 TwinCAT 进入 Run 时生效：ads_system_mode(mode="restart")')
    if not cl:
        return dict(out, done=None, state=None, verdict='UNKNOWN', next=NEXT['UNKNOWN'], problem=problem.error)
    out['state'] = wait_plc(cl, port, want, T['plc'])
    out['done'] = out['state'] in want
    if command == 'start' and out['done']:
        time.sleep(T['steady'])
        row = plc_row(cl, p['name'], port)
        out.update(state=row['state'], executing=row.get('executing'), done=row['state'] == 'RUN' and row.get('executing') is not False)
        if row['state'] != 'RUN':
            out['next'] = NEXT['PLC_CRASHED']
    if not out['done'] and 'next' not in out:
        out['next'] = NEXT['PLC_STOPPED'] if command == 'start' else '状态没有按预期改变，到离线机看 XAE 是否有对话框'
    if command == 'reset_origin' and out['done']:
        out['next'] = '控制器上已经没有程序，要再运行用 plc_deploy'
    return out
