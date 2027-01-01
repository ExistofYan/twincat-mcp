"""Selftest part 15: the run commands (activate, Config, Run, restart, run the PLC), as 40 questions in the user's words.
TCMCP_SELFTEST=check_v43 [TCMCP_RUNQ=R06,R21] python server/main.py selftest. The TwinCAT behind them is tests/fake_machine.py."""
import json, os
import common as c
import main as service
from check_v3 import Kit
from fake_machine import On, RUN, STOP, CONFIG
from lib import ads, fs, offline, xae_bridge
from tools import automation, bringup, monitor

ROWS = []
REAL = '真实 XAE 和运行时上还没有验证'
QUESTIONS = []


def q(id, text, left=REAL):
    def deco(f):
        QUESTIONS.append((id, text, left, f))
        return f
    return deco


class X:
    """One question: a fresh service at level 4 with a compiled copy of the demo project."""
    def __init__(self, k, id):
        self.k, self.id, self.proof = k, id, []
        k.fresh(4)
        c.CONTROL, c.RUN_SESSION = True, False
        c.settings()['offline_mode'] = False
        self.yes = k.t.ANSWER
        self.yes['yes'] = True
        self.pops = k.t.POPUPS
        self.pops.clear()
        self.call, self.err, self.raw = k.call, k.err, k.raw

    def ok(self, flag, title):
        self.k.ok(flag, f'{self.id} {title}')
        self.proof.append(title)

    def project(self, build=True):
        name = 'RUN_' + self.id
        self.ws = f'workspace/{name}'
        self.sln = self.ws + '/DemoMachine.sln'
        self.main = self.ws + '/DemoMachine/PLC1/POUs/MAIN.TcPOU'
        self.call('project_checkout', source='DemoMachine', name=name)
        self.call('xae_start')
        self.call('xae_open', solution=self.sln)
        if build:
            self.call('xae_build')
        self.pops.clear()

    def started(self, r, title='激活、重启、运行都做到，周期计数证明程序在执行'):
        self.ok(r['success'] and r['verdict'] == 'RUNNING' and r['system'] == 'RUN' and all(p['state'] == 'RUN' and p['executing'] for p in r['plcs']), title)


class Asked:
    """The console questions of the starter, answered in advance."""
    def __init__(self, *answers):
        self.a = list(answers)

    def __enter__(self):
        import builtins
        self.old = builtins.input, builtins.print
        builtins.input = lambda *_: self.a.pop(0)
        builtins.print = lambda *_, **k: None

    def __exit__(self, *a):
        import builtins
        builtins.input, builtins.print = self.old


def names(x):
    return {t['name'] for t in x.k.t.ask('tools/list')['result']['tools']} if hasattr(x.k.t, 'ask') else set(c.visible())


# ------------------------------------------------------------------ opening the commands
@q('R01', '默认方式启动服务，直接让 AI“激活并运行 PLC”，会怎样？', left='')
def r01(x):
    c.settings()['offline_mode'], c.CONTROL, c.LEVEL = True, False, 3
    with On() as m:
        r = x.err('plc_deploy')
        x.ok(r['code'] == 'OFFLINE_MODE' and 'start_control.bat' in r['hint'] and not m.calls and not x.pops, '不执行、不弹窗，并说明双击 start_control.bat 开启')
        x.ok('start_control.bat' in x.call('server_status')['how_to_enable_control'], 'server_status 也说明怎么开启')


@q('R02', '用 start_control.bat 启动并输入 CONTROL，能用哪些命令？写变量也放开了吗？')
def r02(x):
    c.settings()['offline_mode'], c.CONTROL = True, False
    with Asked('CONTROL'):
        c.CONTROL = service.ask_control(True)
    c.LEVEL = 4
    see = set(c.visible())
    x.ok(c.RUN_TOOLS <= see and not {'coe_write', 'ethercat_set_state'} & see, '激活、部署、Run/Config、PLC 启停、写 PLC 变量等 8 个命令可用；写驱动器仍不可用')
    x.project()
    with On() as m:
        x.started(x.call('plc_deploy'))
        n = len(x.pops)
        x.ok(x.call('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 1}])['results'][0]['verified'] and len(x.pops) == n + 1, '写变量：弹窗确认一次后写入')
        x.ok(x.raw('coe_write', slave=1002, index=0x6060, value=9, type='SINT').get('code') == 'OFFLINE_MODE', '写驱动器参数被拒绝')
        x.ok(x.raw('xae_item_xml', path='TIID').get('code') == 'OFFLINE_MODE' and x.raw('tc_routes', action='search').get('code') == 'OFFLINE_MODE', '绕过 io_scan 的扫描、搜索网络仍被拒绝')
        try:
            offline.check_ads('写变量')
            bad = True
        except c.ToolError:
            bad = False
        x.ok(not bad, 'ADS 层只放开运行状态切换和弹窗里列出的变量，绕过工具直接写仍被拒绝')
    s = x.call('server_status')
    x.ok(s['plc_control'] and set(s['run_commands']) == c.RUN_TOOLS and '只对本机' in s['control_scope'], 'server_status 列出本次开放的命令')


@q('R03', 'start_control.bat 里没输入 CONTROL，或者输错了呢？', left='')
def r03(x):
    c.settings()['offline_mode'] = True
    for a in ('', 'control', '1'):
        with Asked(a):
            c.CONTROL = service.ask_control(True)
        x.ok(not c.CONTROL and not c.RUN_TOOLS & set(c.visible()), f'输入“{a}”：不开启')
    with Asked():
        c.CONTROL = service.ask_control()
    x.ok(not c.CONTROL, '普通启动方式不询问，也不开启')


@q('R04', 'AI 在另一台电脑上（局域网），能不能让这台电脑激活运行？', left='双机连接要在真实网络上试')
def r04(x):
    c.settings()['offline_mode'] = True
    seen, keep = {}, (service.Service, service.network.select, c.LAN, c.SHARE, service.atexit.register, service.automation.prestart)

    class Stop:
        def __init__(self, addr, peer): seen.update(addr=addr, peer=peer, control=c.CONTROL, run=c.RUN_SESSION, lan=c.LAN, level=c.LEVEL)
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def serve_forever(self): pass
    service.Service, service.network.select, service.atexit.register = Stop, lambda: ('10.0.0.1', '10.0.0.2', 8001), lambda *_: None
    old = c.settings()['xae']['prestart']
    c.settings()['xae']['prestart'] = False
    try:
        with Asked('2', 'CONTROL'):
            service.serve('control')
        x.ok(seen == dict(addr=('10.0.0.1', 8001), peer='10.0.0.2', control=True, run=True, lan=True, level=4), '选 2：局域网方式，只接受选定的那台电脑')
        with Asked('', 'CONTROL'):
            service.serve('control')
        x.ok(seen['addr'][0] == '127.0.0.1' and not seen['lan'], '回车：只有本机能连')
    finally:
        service.Service, service.network.select, c.LAN, c.SHARE, service.atexit.register = keep[:5]
        c.settings()['xae']['prestart'] = old


@q('R05', '单位规定不许开运行控制，怎么锁死？', left='')
def r05(x):
    c.settings()['offline_mode'], c.settings()['control_available'] = True, False
    try:
        with Asked():
            x.ok(service.ask_control(True) is False, 'control_available=false：start_control 也不开启，不询问')
    finally:
        c.settings()['control_available'] = True


# ------------------------------------------------------------------ activate, then the PLC runs
@q('R06', '激活配置，激活完 PLC 要自动运行起来。')
def r06(x):
    x.project()
    with On(running=False) as m:
        r = x.call('xae_activate')
        x.started(r)
        x.ok(len(x.pops) == 1 and '运行 PLC' in x.pops[0][1], '只弹一次窗，窗口写明会运行 PLC')
        x.ok([o[0] for o in m.ops] == ['activate'] and not [k for k in m.calls if k[1] == 851], '靠引导项目自启动，没有多余的登录和启动命令')


@q('R07', '刚改完代码，还没编译，直接“部署并运行”。')
def r07(x):
    x.project(build=False)
    x.call('plc_update_code', file=x.main, implementation='nCycles := nCycles + 2;')
    with On() as m:
        r = x.call('plc_deploy')
        x.started(r)
        x.ok(r['built'] and len(x.pops) == 1 and m.ops[0] == ('activate', True), '自动先编译再激活，弹窗仍只有一次')


@q('R08', '代码有错误，也让它激活运行。')
def r08(x):
    x.project(build=False)
    x.call('plc_update_code', file=x.main, implementation='nCycles := SYNTAX_ERROR;')
    with On() as m:
        r = x.err('plc_deploy')
        x.ok(r['code'] == 'BUILD_FAILED' and r['build']['items'] and not m.ops and not m.calls and not x.pops, '停在编译，返回错误列表；没有弹窗，没有动运行时')


@q('R09', '编译以后又改了一行，然后 xae_activate。')
def r09(x):
    x.project()
    x.call('plc_update_code', file=x.main, implementation='nCycles := nCycles + 3;')
    with On() as m:
        r = x.call('xae_activate')
        x.ok(r['success'] and not automation._build_info()['stale'], '先自动重新编译再激活，不会激活旧程序')
    x.call('plc_update_code', file=x.main, implementation='nCycles := SYNTAX_ERROR;')
    with On() as m:
        x.ok(x.err('xae_activate')['code'] == 'BUILD_FAILED' and not m.ops, '编译有错误就不激活')


@q('R10', '弹窗没人点，或者点了“否”。')
def r10(x):
    x.project()
    with On() as m:
        for a, code in ((None, 'CONFIRM_TIMEOUT'), (False, 'NOT_CONFIRMED')):
            x.yes['yes'] = a
            got = [x.err('plc_deploy')['code'], x.err('xae_activate')['code'], x.err('ads_system_mode', mode='restart')['code'], x.err('ads_plc_control', action='stop')['code'],
                   x.err('xae_plc_command', command='reset_origin')['code']]
            x.ok(set(got) == {code} and not m.ops and not m.calls and m.states[851] == RUN, f'{code}：五种命令都没有执行，PLC 照常运行')
        x.yes['yes'] = True


@q('R11', '引导项目生成失败了，激活后 PLC 还能运行吗？')
def r11(x):
    x.project()
    with On() as m:
        m.boot_warning, m.start = '引导项目 PLC1：access denied', {851: None}
        r = x.call('plc_deploy')
        x.started(r, '改为登录下载并启动，PLC 运行起来')
        x.ok(r['warnings'] == [m.boot_warning] and [o[0] for o in m.ops] == ['activate', 'login', 'logout'], '警告照实返回；下载后退出登录，工程可以继续编辑')


@q('R12', '激活后 PLC 停在 STOP，没有自动运行。')
def r12(x):
    x.project()
    with On() as m:
        real = m.restart
        m.restart = lambda: (m.start.update({851: STOP}), real())
        r = x.call('plc_deploy')
        x.started(r, '等过自启动时间后发启动命令，PLC 运行')
        x.ok(('control', 851, 5) in m.calls and any('启动' in s['step'] and s['result'] == 'RUN' for s in r['steps']), '步骤里写明是后来启动的')


@q('R13', 'PLC 启动比较慢，会不会误判成没运行？')
def r13(x):
    x.project()
    with On() as m:
        m.late_s, m.down_s = 0.04, 0.2
        r = x.call('plc_deploy')
        x.started(r)
        x.ok(('control', 851, 5) not in m.calls, '等到了自启动，没有误发启动命令')


@q('R14', '只下载，不要运行（start=false）。')
def r14(x):
    x.project()
    with On() as m:
        r = x.call('plc_deploy', start=False)
        x.ok(r['success'] and r['verdict'] == 'READY' and r['plcs'][0]['state'] == 'STOP' and '不自启动' in x.pops[0][1], '程序装好，PLC 保持停止；弹窗写明不自启动')
        x.ok(x.call('ads_plc_control', action='start')['executing'], '之后单独启动可以运行')


@q('R15', '不要改引导项目（boot_project=false），但要运行新程序。')
def r15(x):
    x.project()
    with On() as m:
        r = x.call('plc_deploy', boot_project=False)
        x.started(r)
        x.ok(('login', 'PLC1') in m.ops, '目标上存的是旧程序，所以登录下载新程序再启动，不把旧程序当成新的')


@q('R16', '连续部署两次。')
def r16(x):
    x.project()
    with On() as m:
        a, b = x.call('plc_deploy'), x.call('plc_deploy')
        x.started(b)
        x.ok(not b['built'] and len(x.pops) == 2 and a['verdict'] == b['verdict'], '第二次不重复编译，每次各确认一次，结果一致')


@q('R17', '工程里有两个 PLC，激活后都要运行。')
def r17(x):
    x.project()
    with On(ports=(851, 852)) as m:
        m.plcs = ['PLC1', 'PLC2']
        r = x.call('plc_deploy')
        x.started(r)
        x.ok([(p['plc'], p['port']) for p in r['plcs']] == [('PLC1', 851), ('PLC2', 852)], '两个端口分别复查')
        m.start[852] = None
        real = m.restart
        m.restart = lambda: (m.start.update({852: None}), real())
        m.login_error = c.ToolError('XAE_FAILED', 'login refused')
        r = x.call('xae_activate')
        x.ok(not r['success'] and [p['verdict'] for p in r['plcs']] == ['RUNNING', 'DOWNLOAD_FAILED'], '有一个没起来就不算成功，并指出是哪一个')


@q('R18', '两个 PLC，只关心 PLC2 有没有运行。')
def r18(x):
    x.project()
    with On(ports=(851, 852)) as m:
        m.plcs = ['PLC1', 'PLC2']
        r = x.call('plc_deploy', plc='plc2')
        x.ok(r['success'] and next(p for p in r['plcs'] if p['plc'] == 'PLC2')['verdict'] == 'RUNNING' and 'PLC2' in x.pops[0][1], '只对 PLC2 下结论，另一个列出状态')
        x.ok(x.err('plc_deploy', plc='PLC9')['code'] == 'OBJECT_NOT_FOUND', '名字写错：列出可用的 PLC')


@q('R19', '工程里只有 NC 和 IO，没有 PLC，也要激活。')
def r19(x):
    x.project()
    with On(ports=()) as m:
        m.plcs = []
        r = x.call('xae_activate')
        x.ok(r['success'] and r['verdict'] == 'SYSTEM_ONLY', '激活并进入 Run，说明没有 PLC 要运行')
        x.ok(x.err('plc_deploy')['code'] == 'NOT_A_PROJECT', 'plc_deploy 说明没有 PLC，指向 xae_activate')


@q('R20', '工程的目标是另一台控制器，也一起激活。')
def r20(x):
    x.project()
    c.settings()['offline_mode'], c.RUN_SESSION = True, True
    c.settings()['control']['allowed_targets'] = ['local', '9.9.9.9.1.1']
    try:
        with On() as m:
            automation.BRIDGE.call('target_set', {'netid': '9.9.9.9.1.1'})
            x.ok(x.err('plc_deploy')['code'] == 'TARGET_NOT_ALLOWED' and not m.ops and not x.pops, 'start_control 只允许本机，别的控制器被拒绝')
            m.target_netid = lambda: '9.9.9.9.1.1'
            x.ok(x.err('ads_system_mode', mode='config')['code'] == 'TARGET_NOT_ALLOWED' and not m.calls, 'ADS 指向别的设备时同样拒绝')
    finally:
        c.settings()['control']['allowed_targets'] = ['local']


# ------------------------------------------------------------------ it does not come up: say why
def blocked(x, text, code, words, title):
    x.project()
    with On() as m:
        m.blocked = text
        r = x.call('plc_deploy')
        x.ok(not r['success'] and r['activated'] and r['verdict'] == 'NOT_RUN' and r['cause']['code'] == code and all(w in r['next'] for w in words), title)
        x.ok(text in r['messages'] and r['cause']['message'] == text and not [k for k in m.calls if k[1] == 851], 'XAE 的原文一起返回；没有反复重试')
        return r


@q('R21', '激活后还是 Config，提示缺许可证。', left='许可证窗口的真实提示文字要在真机核对')
def r21(x):
    blocked(x, "License issue: 'TC1200' license is missing", 'LICENSE', ('7 Days Trial License', '由人输入'), '认出是许可证，说明在哪里生成；验证码由人输入，不代填')


@q('R22', '激活报 4115 system clock setup fails。')
def r22(x):
    blocked(x, 'AdsWarning: 4115 (0x1013, RTIME: system clock setup fails)', 'RT_CLOCK', ('win8settick.bat', '重启电脑'), '认出是实时时钟，给出处理办法')


@q('R23', '激活报 4132 / Hyper-V 冲突。')
def r23(x):
    blocked(x, 'AdsError: 4132 (0x1024, RTIME: Incompatible software detected)', 'RT_CONFLICT', ('VT-x', 'Hyper-V'), '认出是虚拟化冲突，交给管理员处理')


@q('R24', '程序里有除零，一运行就停。')
def r24(x):
    x.project()
    with On() as m:
        m.crash = True
        r = x.call('plc_deploy')
        x.ok(not r['success'] and r['verdict'] == 'PLC_CRASHED' and r['cause']['code'] == 'PLC_EXCEPTION' and 'st_test' in r['next'], '不说成功；指出程序异常和怎么查')
        x.ok(len([k for k in m.calls if k[1:] == (851, 5)]) <= 1, '不反复启动')


@q('R25', '激活时 XAE 停在对话框上，命令超时。')
def r25(x):
    x.project()
    with On() as m:
        m.activate_error = c.ToolError('TIMEOUT', 'XAE 操作 activate 超时')
        r = x.err('plc_deploy')
        x.ok(r['code'] == 'TIMEOUT' and '对话框' in r['hint'] and 'tc_run_state' in r['hint'], '说明去看对话框，再用 tc_run_state 看结果，不马上重复')
        m.activate_error = c.ToolError('XAE_FAILED', "ActivateConfiguration failed: license 'TC1200' missing")
        x.ok(x.err('plc_deploy')['cause']['code'] == 'LICENSE', '激活直接失败时也给出原因')


@q('R26', '激活命令发了，但 TwinCAT 其实没重启，旧程序还在跑。')
def r26(x):
    x.project()
    with On() as m:
        m.ignore = True
        r = x.call('plc_deploy')
        x.ok(not r['success'] and r['verdict'] == 'NOT_RESTARTED' and r['restarted'] is False, '由周期计数看出没有重启，不把旧程序说成新程序在运行')


@q('R27', 'PLC 显示 RUN，但程序停在断点，没有执行。')
def r27(x):
    x.project()
    with On() as m:
        m.frozen = True
        x.ok(x.call('plc_deploy')['verdict'] == 'NOT_EXECUTING', '部署：指出计数没有增加')
        s = x.call('tc_run_state')
        x.ok(not s['success'] and s['verdict'] == 'NOT_EXECUTING' and '断点' in s['next'], 'tc_run_state 也看得出')


@q('R28', '下载失败，但旧程序在运行，会不会误报成功？')
def r28(x):
    x.project()
    with On() as m:
        m.login_error = c.ToolError('XAE_FAILED', 'download refused')
        r = x.call('plc_deploy', boot_project=False)
        x.ok(not r['success'] and r['verdict'] == 'DOWNLOAD_FAILED' and r['plcs'][0]['state'] == 'RUN', 'PLC 是 RUN 也不算成功，因为跑的是旧程序')


@q('R29', '这台电脑读不到 ADS，激活后怎么判断？')
def r29(x):
    x.project()
    keep = monitor.client
    def none():
        raise c.ToolError('ADS_UNAVAILABLE', '找不到 TcAdsDll')
    with On() as m:
        bringup.client = none
        try:
            r = x.call('xae_activate')
        finally:
            bringup.client = keep
        x.ok(not r['success'] and r['activated'] and r['verdict'] == 'UNKNOWN' and 'RUN' in r['system'], '激活照做，但结论写“不能证明”，附上 XAE 报告的状态')


# ------------------------------------------------------------------ the TwinCAT icon and the PLC menu
@q('R30', '把 TwinCAT 切到 Config。')
def r30(x):
    with On() as m:
        r = x.call('ads_system_mode', mode='config')
        x.ok(r['state'] == 'CONFIG' and r['changed'] and m.states == {10000: CONFIG} and '停止所有实时任务' in x.pops[-1][1], '切到 Config，弹窗写明后果')
        n = len(x.pops)
        x.ok(x.call('ads_system_mode', mode='config')['changed'] is False and len(x.pops) == n, '已经是 Config：不重复、不弹窗')


@q('R31', '从 Config 切回 Run，PLC 也要跑起来。')
def r31(x):
    with On(running=False) as m:
        r = x.call('ads_system_mode', mode='run')
        x.started(r)
        x.ok(r['before'] == 'CONFIG' and r['state'] == 'RUN' and r['changed'], '返回切换前后的状态')
    with On(running=False) as m:
        m.start[851] = None
        r = x.call('ads_system_mode', mode='run')
        x.ok(not r['success'] and r['verdict'] == 'PLC_NOT_LOADED' and 'plc_deploy' in r['next'], '目标上没有程序：说明要部署')


@q('R32', 'TwinCAT 已经在 Run，要 Restart 一次。')
def r32(x):
    with On() as m:
        r = x.call('ads_system_mode', mode='restart')
        x.started(r)
        x.ok(('control', 10000, 2) in m.calls and r['restarted'], '真的重启了，并有证据')
        m.deaf_s = 0.08
        x.started(x.call('ads_system_mode', mode='restart'), '命令刚发出时还显示旧的 Run，不会被当成已经重启')


@q('R33', '已经在 Run，又说“切到 Run”。', left='')
def r33(x):
    with On() as m:
        r = x.call('ads_system_mode', mode='run')
        x.ok(not r['changed'] and 'restart' in r['next'] and not m.calls and not x.pops, '不动运行中的设备，说明要重启用哪个')


@q('R34', '重启以后 PLC 停着（没设自启动）。')
def r34(x):
    with On() as m:
        m.start[851] = STOP
        x.started(x.call('ads_system_mode', mode='restart'), '自动启动停着的 PLC')
        r = x.call('ads_system_mode', mode='restart', run_plc=False)
        x.ok(r['verdict'] == 'READY' and r['plcs'][0]['state'] == 'STOP' and '运行 PLC' not in x.pops[-1][1], 'run_plc=false：保持停止')


@q('R35', 'PLC 停止、启动、复位、重新启动。')
def r35(x):
    with On() as m:
        x.ok(x.call('ads_plc_control', action='stop')['state'] == 'STOP', '停止')
        x.ok(x.call('ads_plc_control', action='start')['executing'] is True, '启动，并复查在执行')
        x.ok(x.call('ads_plc_control', action='reset')['state'] == 'STOP', '复位后停止')
        r = x.call('ads_plc_control', action='restart')
        x.ok(r['state'] == 'RUN' and r['executing'] and [k[2] for k in m.calls[-2:]] == [2, 5], '重新启动 = 复位再启动')
        m.crash = True
        r = x.call('ads_plc_control', action='restart')
        x.ok(not r['changed'] and '又停下' in r['hint'], '启动后又停下：不说成功')


@q('R36', '冷复位和初始值复位有什么区别？执行一次。')
def r36(x):
    x.project()
    with On() as m:
        r = x.call('xae_plc_command', command='reset_cold')
        x.ok(r['done'] and r['state'] == 'STOP' and 'PERSISTENT 保留' in x.pops[-1][1], '冷复位：保持变量保留，PLC 停止')
        x.ok(x.call('xae_plc_command', command='start')['executing'], '从 XAE 启动')
        x.ok(x.call('xae_plc_command', command='stop')['state'] == 'STOP', '从 XAE 停止')
        r = x.call('xae_plc_command', command='reset_origin')
        x.ok(r['done'] and '不能恢复' in x.pops[-1][1] and 'plc_deploy' in r['next'], '初始值复位：弹窗写明保持变量丢失、程序被删除；之后要重新部署')


@q('R37', '只生成引导项目，设好开机自启动，先不重启。')
def r37(x):
    x.project()
    with On() as m:
        m.start[851] = None
        r = x.call('xae_plc_command', command='boot_project')
        x.ok(r['done'] and not m.calls and m.states[851] == RUN and 'restart' in r['note'], '没有重启，正在运行的程序不受影响')
        x.started(x.call('ads_system_mode', mode='restart'), '下次重启后自动运行')


@q('R38', 'TwinCAT 在 Config，直接“启动 PLC”。', left='')
def r38(x):
    with On(running=False) as m:
        r = x.err('ads_plc_control', action='start')
        x.ok(r['code'] == 'RUNTIME_UNREACHABLE' and '先切到 Run' in r['hint'] and not x.pops, '说明先切到 Run，不弹无用的窗')


@q('R39', '我不确定 PLC 现在有没有在跑，帮我看一下（不要动它）。')
def r39(x):
    c.settings()['offline_mode'], c.CONTROL, c.LEVEL = True, False, 3
    with On() as m:
        r = x.call('tc_run_state')
        x.ok(r['success'] and r['plcs'][0]['executing'] and r['plcs'][0]['exceed_counter'] == 0 and not m.calls, '默认方式也能查；只读')
        m.states = {10000: CONFIG}
        r = x.call('tc_run_state')
        x.ok(r['verdict'] == 'NOT_RUN' and 'Config' in r['next'] and 'start_control.bat' in r['how_to_enable_control'], 'Config：说明原因和怎么开启命令')
        m.states = {10000: RUN, 851: STOP, 852: RUN}
        r = x.call('tc_run_state')
        x.ok([(p['port'], p['verdict']) for p in r['plcs']] == [(851, 'PLC_STOPPED'), (852, 'RUNNING')], '没有打开工程时自动找出在用的端口')
        x.ok(x.call('tc_run_state', port=852)['success'], '可以只看一个端口')


@q('R40', '谁在什么时候激活、重启过，事后能查到吗？', left='')
def r40(x):
    x.project()
    log = lambda: [json.loads(l) for l in open(c.AUDIT_PATH, encoding='utf-8')]
    n = len(log())
    with On():
        x.call('plc_deploy')
        x.call('ads_system_mode', mode='config')
        x.yes['yes'] = False
        x.err('ads_system_mode', mode='run')
        x.yes['yes'] = True
    rows = [(r['tool'], r['result']['ok'], r['result']['code'] or r['result'].get('verdict')) for r in log()[n:]]
    x.ok(rows == [('plc_deploy', True, 'RUNNING'), ('ads_system_mode', True, None), ('ads_system_mode', False, 'NOT_CONFIRMED')], '执行的和被拒绝的都写进 output/audit.log')


def run(t, s):
    k = Kit(t, s)
    t.section('v4.3 运行命令：自出 40 题（模拟的 TwinCAT）')
    only = [i.strip() for i in os.environ.get('TCMCP_RUNQ', '').split(',') if i.strip()]
    before, level = json.dumps(c.settings()), (c.LEVEL, c.CONTROL)
    rows, bad = [], []
    try:
        for id, text, left, f in QUESTIONS:
            if only and id not in only:
                continue
            x = X(k, id)
            try:
                f(x)
                rows.append({'id': id, 'question': text, 'result': '通过', 'proof': x.proof, 'left': left})
            except Exception as e:
                bad.append(id)
                rows.append({'id': id, 'question': text, 'result': '失败', 'proof': x.proof, 'left': f'{type(e).__name__}: {str(e)[:600]}'})
                print('  FAILED', id, rows[-1]['left'])
    finally:
        c.settings().clear(); c.settings().update(json.loads(before))
        c.LEVEL, c.CONTROL = level
        c.RUN_SESSION = False
        t.ANSWER['yes'] = True
        k.fresh(4)
    if os.environ.get('TCMCP_RUNQ_OUT'):
        with open(os.environ['TCMCP_RUNQ_OUT'], 'w', encoding='utf-8') as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)
    t.check(not bad, f'{len(rows)} questions on the run commands' + (', failed: ' + ' '.join(bad) if bad else ''))
