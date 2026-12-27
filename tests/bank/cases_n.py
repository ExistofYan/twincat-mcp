"""Module N: ADS diagnostics, subscriptions and an outside client. The PLC is tests/fake_ads.py."""
import struct, threading, time
import common as c
import fake_ads
from lib import ads
from tools import monitor
from bank import q

LIVE = '真实控制器上的 ADS 通信'


class Plc(fake_ads.FakeBackend):
    """The stand-in with a program version, a failing connection and other symbols on demand."""

    def __init__(self):
        super().__init__()
        self.version, self.down, self.reads = 7, False, 0

    def _alive(self, port):
        if self.down and port != 10000:
            raise ads.AdsError(1861)
        super()._alive(port)

    def read(self, port, ig, io, n, netid=None):
        if ig == fake_ads.IG_SYM_VERSION:
            self._alive(port)
            return bytes([self.version])
        self.reads += 1
        return super().read(port, ig, io, n, netid)

    def symbols(self, rows):
        self.symblob = b''.join(fake_ads.sym_entry(*s) for s in rows)
        self.index = {s[0].upper(): s for s in rows}
        self.count = len(rows)


class Online:
    def __enter__(self):
        self.old, monitor.BACKEND = monitor.BACKEND, Plc()
        monitor.reset()
        return monitor.BACKEND

    def __exit__(self, *a):
        monitor.BACKEND = self.old
        monitor.reset()


def later(s, f):
    t = threading.Timer(s, f)
    t.start()
    return t


@q('N01', 'svc', left=LIVE)
def n01(x):
    with Online() as p:
        r = x.call('ads_status')
        x.ok(r['plc']['state'] == 'RUN' and r['target_netid'] and r['plc']['port'] == 851, '目标、端口、系统模式和 PLC 状态一次读出')
        a = x.call('ads_read', symbols=['MAIN.nNone'])['results'][0]
        x.ok(a['code'] == 'SYMBOL_NOT_FOUND', '符号不存在')
        s = x.call('ads_status', port=852)
        x.ok('852' in s['hint'], '端口错误或没有下载：指出端口')
        p.states[10000] = 15
        monitor.reset()
        x.ok('Config' in x.call('ads_status')['hint'], '运行时没有启动（Config）')
        p.states[10000] = 5
    lay = x.call('service_check')
    x.ok('ADS' in str(lay), '从 Python 到 ADS 逐层探测，指出第一层失败的位置')


@q('N02', 'svc', left=LIVE)
def n02(x):
    with Online():
        r = {i['symbol']: i for i in x.call('ads_read', symbols=['MAIN.stData', 'MAIN.arr', 'MAIN.eState', 'MAIN.fSpeed', 'MAIN.wsText', 'MAIN.nNone'])['results']}
        x.ok(r['MAIN.stData']['value']['fPosition'] == 100.25 and r['MAIN.arr']['value'] == [1, 2, 3, 4, 5] and r['MAIN.eState']['value'] == 10 and r['MAIN.wsText']['value'] == 'Hi', '结构体、数组、枚举、文字都按实际类型读出')
        x.ok(r['MAIN.stData']['size'] == 24 and r['MAIN.stData']['type'] == 'ST_AxisData', '带长度和类型')
        x.ok('value' not in r['MAIN.nNone'] and r['MAIN.nNone']['code'], '读取失败：给出原因，没有默认值')
        x.ok(x.call('ads_types', name='ST_AxisData')['members'][1]['offset'] == 8, '结构体布局可查')


@q('N03', 'svc', left=LIVE)
def n03(x):
    with Online() as p:
        up = lambda: struct.pack_into('<I', p.mem[0x4020], 0, struct.unpack_from('<I', p.mem[0x4020], 0)[0] + 1)
        ts = [later(0.3, up), later(0.6, up)]
        r = x.call('ads_watch', symbols=['MAIN.nCount', 'main.ncount', 'MAIN.bRun'], mode='change', interval_ms=20, seconds=1)
        x.ok(len(r['symbols']) == 2 and r['symbols'][0]['records'] == 3 and r['symbols'][1]['records'] == 1, '按变化：重复订阅只算一次，变了才记录')
        r = x.call('ads_watch', symbols=['MAIN.nCount'], mode='cyclic', interval_ms=100, seconds=1)
        x.ok(r['symbols'][0]['records'] == r['rounds'], '按周期：每次都记录')
        ts = [later(0.3, lambda: setattr(p, 'down', True)), later(0.7, lambda: setattr(p, 'down', False))]
        r = x.call('ads_watch', symbols=['MAIN.nCount'], mode='cyclic', interval_ms=50, seconds=1)
        ev = [e['event'] for e in r['events']]
        x.ok(ev == ['subscribed', 'disconnected', 'connected', 'subscribed', 'unsubscribed'], '断线标过期，恢复后重新订阅，退订后结束')
        w = monitor.Watch(monitor.client(), 851, ['MAIN.nCount'], 'cyclic', 0.05)
        w.poll(); w.stop()
        n = p.reads
        x.ok(w.poll() == [] and p.reads == n, '退订后没有新数据')
        w = monitor.Watch(monitor.client(), 851, ['MAIN.nCount'], 'change', 0.05)
        w.poll(); p.down = True; w.poll()
        x.ok(all(i['stale'] for i in w.items.values()), '断线期间数值标为过期')


@q('N04', 'svc', left='真实的在线变更')
def n04(x):
    with Online() as p:
        def change():
            rows = [list(s) for s in fake_ads.SYMS]
            rows[0][3] = 100                                   # MAIN.nCount moves to another address
            struct.pack_into('<I', p.mem[0x4020], 100, 777)
            p.symbols([tuple(r) for r in rows])
            p.version = 8
        t = later(0.3, change)
        r = x.call('ads_watch', symbols=['MAIN.nCount'], mode='change', interval_ms=20, seconds=1)
        v = [(g, val) for _, g, _, val in r['values']]
        x.ok(v == [(1, 42), (2, 777)] and [e['symbol_version'] for e in r['events'] if e['event'] == 'subscribed'] == [7, 8], '版本 7→8：按新地址重新订阅，旧地址的值没有混入')


@q('N05', 'svc sim', left=LIVE)
def n05(x):
    with Online():
        r = x.call('ads_read', symbols=['MAIN.nCount', 'MAIN.nNone', 'MAIN.bRun'])
        x.ok(r['failed'] == 1 and r['results'][2]['value'] is True, '一项失败不影响其他，逐个返回状态')
        x.ok(r['same_plc_cycle'] is False, '明确标出不是同一个 PLC 周期的快照')
    x.write("""
TYPE ST_Snap :
STRUCT
    nCycle : UDINT; fPos, fVelo : LREAL; nCheck : UDINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Snapshot
VAR_INPUT
    fPos, fVelo : LREAL; nTaken : UDINT;       // 客户端读完后写回读到的周期号
END_VAR
VAR_OUTPUT
    stSnap : ST_Snap;
END_VAR
VAR
    nCycle : UDINT;
END_VAR
//--
nCycle := nCycle + 1;
IF nTaken = stSnap.nCycle OR nCycle = 1 THEN
    stSnap.fPos := fPos; stSnap.fVelo := fVelo; stSnap.nCycle := nCycle; stSnap.nCheck := nCycle;
END_IF
""")
    x.test([('需要一致的一组值：PLC 复制成一个结构体，读完才换下一份', [({'fPos': 1.0, 'fVelo': 10.0}, 1, {'stSnap.nCycle': 1}), ({'fPos': 2.0, 'fVelo': 20.0}, 5, {'stSnap.fPos': 1.0, 'stSnap.fVelo': 10.0}), ({'nTaken': 1}, 1, {'stSnap.fPos': 2.0, 'stSnap.fVelo': 20.0, 'stSnap.nCycle': 7})])], fb='FB_Snapshot')


@q('N06', 'svc', left=LIVE + '；Qt/C++ 客户端要自己编译')
def n06(x):
    with Online():
        cl = monitor.client()
        ok = lambda s, v: ads.decode((e := cl.info(851, s))['type'], e['adst'], e['size'], cl.encode_for(851, e, v), cl.types(851), cl.enc) == v
        x.ok(ok('MAIN.bRun', True) and ok('MAIN.sName', '轴1 ok') and ok('MAIN.wsText', '中文ß') and ok('MAIN.fSpeed', -1.5e-3) and ok('MAIN.nCount', 0x01020304), 'BOOL、STRING、WSTRING、LREAL、UDINT 编码再解码一致，小端字节序')
        x.ok(cl.encode_for(851, cl.info(851, 'MAIN.nCount'), 0x01020304) == b'\x04\x03\x02\x01', '字节序与参考字节一致')
        try:
            cl.encode_for(851, cl.info(851, 'MAIN.sName'), 'x' * 40)
            bad = False
        except c.ToolError as e:
            bad = e.code == 'VALUE_INVALID'
        x.ok(bad, '超长文字：拒绝并说明，不悄悄截断')
        x.ok([m['offset'] for m in x.call('ads_types', name='ST_AxisData')['members']] == [0, 8, 16], '结构体对齐按运行时给出的偏移')


@q('N07', 'svc sim', left=LIVE)
def n07(x):
    asked = []
    old = c.CONFIRM_HOOK
    with Online() as p:
        x.k.fresh(4)
        x.ok(x.raw('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 1}]).get('_isError'), '默认不提供写变量：要在本机启动时打开')
        c.LEVEL, c.CONTROL = 4, True
        saved, mode = dict(c.settings()['control']), c.settings()['offline_mode']
        try:
            c.settings()['offline_mode'] = False        # the write goes to the stand-in of this test only
            c.settings()['control'].update(write_allow=['MAIN.nCount', 'MAIN.sName'], write_deny=[])
            c.CONFIRM_HOOK = lambda *a: asked.append(a) or True
            e = x.err('ads_write', writes=[{'symbol': 'MAIN.fSpeed', 'value': 1.0}])
            f = x.err('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 'text'}])
            x.ok(e['code'] == 'WRITE_NOT_ALLOWED' and f['code'] == 'VALUE_INVALID' and not asked and not any(k[0] == 'write' for k in p.calls), '越权变量、错误类型：弹窗之前就拒绝，没有写入')
            r = x.call('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 5}])
            x.ok(len(asked) == 1 and r['results'][0]['verified'], '本机确认后才写替身，并回读核对')
            c.CONFIRM_HOOK = lambda *a: False
            x.ok(x.err('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 9}])['code'] == 'NOT_CONFIRMED', '不确认就不写')
        finally:
            c.settings()['control'].update(saved)
            c.settings()['offline_mode'] = mode
            c.CONFIRM_HOOK = old
            c.LEVEL, c.CONTROL = 3, False
    x.write("""
TYPE E_Cmd : (NoCmd, Jog, GoHome); END_TYPE
FUNCTION_BLOCK FB_Gate
VAR_INPUT
    nSeq : UDINT; nCmd : INT; bReady : BOOL; bFinished : BOOL;
END_VAR
VAR_OUTPUT
    nReceived, nDone : UDINT; nReject : UDINT; sReason : STRING(30); bStart : BOOL;
END_VAR
VAR
    nLast : UDINT; bRun : BOOL;
END_VAR
//--
bStart := FALSE;
IF nSeq <> nReceived THEN
    nReceived := nSeq;                               // 收到：只是回执
    IF nSeq <= nLast THEN sReason := 'old sequence'; nReject := nReject + 1;
    ELSIF nCmd < 1 OR nCmd > 2 THEN sReason := 'unknown command'; nReject := nReject + 1;
    ELSIF NOT bReady THEN sReason := 'not ready'; nReject := nReject + 1;
    ELSE sReason := ''; nLast := nSeq; bStart := TRUE; bRun := TRUE; END_IF
END_IF
IF bRun AND bFinished THEN bRun := FALSE; nDone := nLast; END_IF     // 完成：另一个数
""")
    x.test([('回执和动作结果分开', [({'nSeq': 1, 'nCmd': 1, 'bReady': True}, 1, {'nReceived': 1, 'bStart': True, 'nDone': 0}), ({}, 5, {'bStart': False}), ({'bFinished': True}, 1, {'nDone': 1})]),
            ('重复、旧序号、未知命令都拒绝', [({'nSeq': 5, 'nCmd': 1, 'bReady': True}, 1, {}), ({'nSeq': 4}, 1, {'bStart': False, 'sReason': 'old sequence'}), ({'nSeq': 6, 'nCmd': 9}, 1, {'bStart': False, 'nReject': 2})])], fb='FB_Gate')


@q('N08', 'src sim', left=LIVE)
def n08(x):
    x.write("""
FUNCTION_BLOCK FB_LinkPolicy
VAR_INPUT
    nHeart : UDINT; bAuto, bManual : BOOL; bTakeOver : BOOL; tLost : TIME := T#500MS;
END_VAR
VAR_OUTPUT
    bAlive, bStopManual, bAutoGoesOn, bHmiInControl : BOOL; nDataAge : UDINT;
END_VAR
VAR
    t : TON; nOld : UDINT; r : R_TRIG; bLost : BOOL;
END_VAR
//--
t(IN := nHeart = nOld, PT := tLost); nDataAge := TIME_TO_UDINT(t.ET);
IF nHeart <> nOld THEN t(IN := FALSE); nDataAge := 0; END_IF
nOld := nHeart; bAlive := NOT t.Q; r(CLK := bTakeOver);
IF NOT bAlive THEN bLost := TRUE; bHmiInControl := FALSE; END_IF
IF bAlive AND r.Q THEN bLost := FALSE; bHmiInControl := TRUE; END_IF      // 重连后要重新申请控制权
bStopManual := bManual AND NOT bHmiInControl;      // 手动：断线就停
bAutoGoesOn := bAuto;                              // 自动：PLC 自己跑完，监控标为过期
""")
    beat = lambda n0, n: [({'nHeart': n0 + i}, 10, {}) for i in range(n)]
    x.test([('手动断线：停；重连不自动恢复控制权', [({'nHeart': 1, 'bManual': True, 'bTakeOver': True}, 1, {'bHmiInControl': True, 'bStopManual': False}), ({}, 60, {'bAlive': False, 'bStopManual': True, 'nDataAge': 500}), ({'nHeart': 2}, 1, {'bAlive': True, 'bHmiInControl': False}), ({'nHeart': 3, 'bTakeOver': False}, 1, {}), ({'nHeart': 4, 'bTakeOver': True}, 1, {'bHmiInControl': True})]),
            ('自动断线：继续流程', [({'nHeart': 1, 'bAuto': True}, 1, {}), ({}, 100, {'bAlive': False, 'bAutoGoesOn': True})])], fb='FB_LinkPolicy')


@q('N09', 'svc sim', left='真实控制器上的负载')
def n09(x):
    with Online() as p:
        r = x.call('ads_watch', symbols=['MAIN.nCount'], mode='cyclic', interval_ms=10, seconds=1)
        x.ok(r['rounds'] <= 101 and r['symbols'][0]['records'] <= 101, '服务端限频：最短 10 ms 一轮，不会堆积')
        e = x.raw('ads_watch', symbols=[f'MAIN.a{i}' for i in range(17)])
        x.ok(e.get('_isError'), '一次最多 16 个变量')
    x.write("""
FUNCTION_BLOCK FB_CommandQueue
VAR_INPUT
    bPut : BOOL; nKey, nValue : INT; nPerCycle : INT := 1; bWorkerBusy : BOOL;
END_VAR
VAR_OUTPUT
    nDepth, nMaxDepth, nDropped, nMerged, nDone : INT; nLastValue : INT;
END_VAR
VAR
    aKey, aValue : ARRAY[0..7] OF INT; i, k : INT; bFound : BOOL;
END_VAR
//--
IF bPut THEN
    bFound := FALSE;
    FOR i := 0 TO nDepth - 1 DO IF aKey[i] = nKey THEN aValue[i] := nValue; bFound := TRUE; nMerged := nMerged + 1; END_IF END_FOR
    IF NOT bFound THEN
        IF nDepth < 8 THEN aKey[nDepth] := nKey; aValue[nDepth] := nValue; nDepth := nDepth + 1; nMaxDepth := MAX(nMaxDepth, nDepth); ELSE nDropped := nDropped + 1; END_IF
    END_IF
END_IF
FOR k := 1 TO nPerCycle DO
    IF nDepth > 0 AND NOT bWorkerBusy THEN
        nLastValue := aValue[0]; nDone := nDone + 1;
        FOR i := 1 TO nDepth - 1 DO aKey[i - 1] := aKey[i]; aValue[i - 1] := aValue[i]; END_FOR
        nDepth := nDepth - 1;
    END_IF
END_FOR
""")
    x.test([('同一个量连续写：合并成最新值', [({'bWorkerBusy': True, 'bPut': True, 'nKey': 1, 'nValue': i}, 1, {}) for i in range(1, 21)] + [({'bPut': False, 'bWorkerBusy': False}, 1, {'nLastValue': 20, 'nMerged': 19, 'nMaxDepth': 1, 'nDone': 1})]),
            ('不同的量太多：丢弃并计数，任务不等待', [({'bWorkerBusy': True, 'bPut': True, 'nKey': i}, 1, {}) for i in range(1, 13)] + [({'bPut': False}, 1, {'nMaxDepth': 8, 'nDropped': 4})])], fb='FB_CommandQueue')


@q('N10', 'svc src', left=LIVE)
def n10(x):
    x.write("""
GVL GVL_IO
VAR_GLOBAL
    bLampRun : BOOL;
    bNewLamp : BOOL;
    {attribute 'hide'}
    bSecret : BOOL;
END_VAR
GVL GVL_New
VAR_GLOBAL
    fValue : LREAL;
END_VAR
PROGRAM PRG_Unused
VAR
    n : INT;
END_VAR
//--
n := n + 1;
""")
    with Online() as p:
        r = x.call('ads_symbols', project=x.plc)
        w = {m['symbol']: m['why'] for m in r['missing']}
        x.ok('hide' in w['GVL_IO.bSecret'], '没有导出（hide 属性）')
        x.ok('还没有下载' in w['GVL_IO.bNewLamp'] and '还没有下载' in w['GVL_New.fValue'], '没有下载：新变量和新变量表')
        x.ok('没有被任何任务调用' in w['PRG_Unused.n'], '程序没被调用，没有编译进去')
        x.ok('GVL_IO.bLampRun' not in w and '客户端' in r['note'], '线上已有：问题在客户端路径或旧句柄')
        rows = [s if s[0] != 'GVL_IO.bLampRun' else ('GVL_IO.bLampRun', 'BYTE', 0xF030, 0, 1, 17) for s in fake_ads.SYMS]
        p.symbols(rows); p.version = 9; monitor.reset()
        x.ok(x.call('ads_symbols', project=x.plc, filter='GVL_IO')['type_differs'][0]['online'] == 'BYTE', '类型不同：线上是旧程序')
