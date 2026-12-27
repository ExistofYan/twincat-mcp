"""Module O: fieldbus and device protocols. Frames, dictionaries and devices are synthetic."""
import struct
from bank import q, samples as sm

DEV = '真实设备的通信'


def frame(data, header=0xAA):
    b = bytes([header, len(data)]) + bytes(data)
    crc = 0xFFFF
    for v in b:
        crc ^= v
        for _ in range(8):
            crc = crc >> 1 ^ 0xA001 if crc & 1 else crc >> 1
    return b + struct.pack('<H', crc)


def _o(idx, name, typ, acc='rw', default='', pdo=0, sub=None, extra=''):
    return f'[{idx}{"sub" + sub if sub else ""}]\nParameterName={name}\nObjectType=0x7\nDataType=0x{typ:04X}\nAccessType={acc}\nDefaultValue={default}\nPDOMapping={pdo}\n{extra}'


def eds(vel_bits=0x20, vendor=False, name='SV-CO'):
    """A CiA402 drive on CANopen with TPDO1 = status + position, TPDO2 = velocity + torque, RPDO1 = control + target position."""
    rec = lambda i, name, rows: f'[{i}]\nParameterName={name}\nObjectType=0x9\nSubNumber={len(rows) + 1}\n' + _o(i, 'Count', 5, 'ro', len(rows), sub='0') + ''.join(_o(i, n, 7, 'rw', v, sub=str(k)) for k, (n, v) in enumerate(rows, 1))
    return ('[FileInfo]\nFileName=x.eds\n[DeviceInfo]\nVendorName=Demo\nVendorNumber=0x999\nProductName=' + name + '\nProductNumber=0x1234\nRevisionNumber=0x10000\nBaudRate_500=1\nBaudRate_1000=1\n'
            + _o('1000', 'Device type', 7, 'ro', '0x00020192') + _o('1017', 'Producer heartbeat time', 6, 'rw', '100')
            + _o('6040', 'Controlword', 6, 'rww', '0', 1) + _o('6041', 'Statusword', 6, 'ro', '', 1) + _o('6064', 'Position actual value', 4, 'ro', '', 1) + _o('606C', 'Velocity actual value', 4, 'ro', '', 1)
            + _o('6077', 'Torque actual value', 3, 'ro', '', 1) + _o('607A', 'Target position', 4, 'rww', '0', 1, extra='LowLimit=-1000000\nHighLimit=0x000F4240\n')
            + (_o('2100', 'Vendor gain', 6, 'rw', '5') if vendor else '')
            + rec('1400', 'RPDO1 communication', [('COB-ID', '$NODEID+0x200'), ('Type', '1')]) + rec('1600', 'RPDO1 mapping', [('1', '0x60400010'), ('2', '0x607A0020')])
            + rec('1800', 'TPDO1 communication', [('COB-ID', '$NODEID+0x180'), ('Type', '1')]) + rec('1A00', 'TPDO1 mapping', [('1', '0x60410010'), ('2', '0x60640020')])
            + rec('1801', 'TPDO2 communication', [('COB-ID', '$NODEID+0x280'), ('Type', '1')]) + rec('1A01', 'TPDO2 mapping', [('1', f'0x606C00{vel_bits:02X}'), ('2', '0x60770010')]))


def log(rows):
    return 'Time,ID,Data\n' + ''.join(f'{t:.4f},{i:X},{bytes(d).hex(" ").upper()}\n' for t, i, d in rows)


@q('O01', 'src', left='缩放和单位以设备手册为准')
def o01(x):
    a, b = x.file('n3.eds', eds()), x.file('n5.eds', eds(vendor=True))
    r3, r5 = x.call('eds_read', file=a, node=3), x.call('eds_read', file=b, node=5, search='21')
    o = {i['object']: i for i in r3['objects']}
    x.ok(o['6064']['type'] == 'DINT' and o['6077']['type'] == 'INT' and o['607A']['low'] == -1000000 and {p['cob_id'] for p in r3['pdos']} == {'0x203', '0x183', '0x283'}, '对象字典：索引、子索引、类型、上下限；COB-ID 按节点 3 计算')
    x.ok([p['cob_id'] for p in x.call('eds_read', file=a, node=5)['pdos']][0] == '0x205', '同一索引在不同节点各算各的')
    x.ok(any(i['object'].startswith('2100') for i in r5['objects']) and not x.call('eds_read', file=a, search='2100')['objects'], '厂商扩展：有的列出，没有的不猜')


@q('O02', 'data', left=DEV)
def o02(x):
    rows = [(0.0, 0x000, [1, 0])]
    for i in range(60):
        t = 0.1 * i + 0.01
        rows += [(t, 0x703, [5 if i else 0])] if i < 30 or i >= 45 else []
        rows += [(t + 0.001, 0x705, [5])]
    rows += [(2.95, 0x083, [0x10, 0x81, 0x11, 0, 0, 0, 0, 0]), (4.505, 0x083, [0] * 8)]
    r = x.call('bus_replay', file=x.file('nmt.csv', log(sorted(rows))), kind='canopen', heartbeat_ms=200)
    h = {n['node']: n for n in r['heartbeat']}
    x.ok(h[3]['lost'] and abs(h[3]['lost'][0]['after'] - 2.91) < 0.02 and not h[5]['lost'], '节点 3 的心跳中断：最后一次心跳和间隔；节点 5 正常')
    e = [i['event'] for i in r['events']]
    x.ok(any('16#8110' in i for i in e) and any('清除' in i for i in e), '紧急报文的原始码、含义和清除时刻')


@q('O03', 'data src sim', left=DEV)
def o03(x):
    f = x.file('n3.eds', eds())
    rows = [(i * 0.01, 0x183, struct.pack('<Hi', 0x0237, -1000 * i)) for i in range(20)] + [(i * 0.01 + 0.001, 0x283, struct.pack('<ih', -50, -7)) for i in range(20)]
    p = x.file('pdo.csv', log(sorted(rows)))
    r = x.call('bus_replay', file=p, kind='canopen', eds=[{'node': 3, 'file': f}], csv=True)
    v = {i['object']: i for i in r['values']}
    x.ok(v['6064:00']['last'] == -19000 and v['606C:00']['last'] == -50 and v['6077:00']['last'] == -7 and v['6041:00']['last'] == 0x237, '已知报文译码与参考值一致，负号正确')
    b = x.call('bus_replay', file=p, kind='canopen', eds=[{'node': 3, 'file': x.file('bad.eds', eds(vel_bits=0x10))}])
    x.ok(any('32 位' in i['problem'] for i in b['mapping_problems']) and any('长度' in i['problem'] for i in b['mapping_problems']) and '606C:00' not in {i['object'] for i in b['values']}, '位宽映射错：指出对象和报文长度不符，不给出错的数值')
    x.ok(x.call('signal_analyze', file=r['csv']['file'], analyses=[{'type': 'info'}])['rows'] == 40, '译出的数值存成 CSV')
    x.write("""
{attribute 'pack_mode' := '1'}
TYPE ST_Tpdo1 :
STRUCT
    nStatus : UINT; nPos : DINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_CanAxis
VAR_INPUT
    stIn : ST_Tpdo1; nDirCmd, nDirFb : INT := 1; fTarget : LREAL;
END_VAR
VAR_OUTPUT
    fPos : LREAL; nTarget : DINT; bRelease : BOOL; nSize : UDINT;
END_VAR
//--
nSize := SIZEOF(stIn); fPos := DINT_TO_LREAL(stIn.nPos) * INT_TO_LREAL(nDirFb) / 1000.0;
bRelease := nDirCmd = nDirFb AND nSize = 6;        // 指令和反馈方向不一致：不放行控制数据
nTarget := SEL(bRelease, 0, LREAL_TO_DINT(fTarget * 1000.0) * INT_TO_DINT(nDirCmd));
""")
    x.test([('结构 6 字节，和报文一致', [({'stIn.nPos': -19000, 'fTarget': 2.0}, 1, {'nSize': 6, 'fPos': -19.0, 'bRelease': True, 'nTarget': 2000})]), ('反馈方向反了：不放行', [({'nDirFb': -1, 'fTarget': 2.0}, 1, {'bRelease': False, 'nTarget': 0})])], fb='FB_CanAxis')


@q('O04', 'data sim', left=DEV)
def o04(x):
    rd = lambda i: [0x40, i & 255, i >> 8, 0, 0, 0, 0, 0]
    ans = lambda i, v: [0x43, i & 255, i >> 8, 0, *v.to_bytes(4, 'little')]
    rows = [(0.0, 0x603, rd(0x6064)), (0.002, 0x583, ans(0x6064, 1234)), (0.1, 0x603, rd(0x2100)), (0.102, 0x583, [0x80, 0x00, 0x21, 0, 0, 0, 2, 6]),
            (0.2, 0x603, rd(0x6077)), (1.5, 0x583, ans(0x6077, 5)), (2.0, 0x603, rd(0x606C)), (2.01, 0x583, ans(0x606C, 9)), (2.02, 0x583, ans(0x606C, 9))]
    s = x.call('bus_replay', file=x.file('sdo.csv', log(rows)), kind='canopen')['sdo']
    t = ' '.join(p['problem'] for p in s['problems'])
    x.ok(s['ok'] == 2 and s['abort'] == 1 and s['timeout'] == 1 and '16#06020000' in t and '迟到' in t, '正常、超时、中止（保留原始码）、迟到和重复的回答分别计数')
    x.write("""
FUNCTION_BLOCK FB_SdoClient
VAR_INPUT
    bExecute, bWrite, bIdempotent : BOOL; bAnswer : BOOL; nAnswerId : UDINT; nAbortCode : UDINT; bToggleError : BOOL; tMax : TIME := T#100MS;
END_VAR
VAR_OUTPUT
    nId, nAbort : UDINT; nTry : INT; bBusy, bDone, bError, bUnknown : BOOL; bSend : BOOL;
END_VAR
VAR
    r : R_TRIG; t : TON;
END_VAR
//--
r(CLK := bExecute); bSend := FALSE;
IF r.Q AND NOT bBusy THEN nId := nId + 1; nTry := 1; bBusy := TRUE; bDone := FALSE; bError := FALSE; bUnknown := FALSE; nAbort := 0; bSend := TRUE; END_IF
t(IN := bBusy AND NOT bSend, PT := tMax);
IF bBusy AND NOT bSend THEN
    IF nAbortCode <> 0 THEN nAbort := nAbortCode; bBusy := FALSE; bError := TRUE;
    ELSIF bToggleError THEN nAbort := 16#05030000; bBusy := FALSE; bError := TRUE;             // 分段的翻转位不对
    ELSIF bAnswer AND nAnswerId = nId THEN bBusy := FALSE; bDone := TRUE;                       // 旧编号的回答不理会
    ELSIF t.Q THEN
        t(IN := FALSE);
        IF (NOT bWrite OR bIdempotent) AND nTry < 3 THEN nTry := nTry + 1; bSend := TRUE;
        ELSE bBusy := FALSE; bError := TRUE; bUnknown := bWrite; END_IF                          // 写：结果未知，先读回再决定
    END_IF
END_IF
""")
    x.test([('读超时：重试 3 次', [({'bExecute': True}, 45, {'nTry': 3, 'bError': True, 'bUnknown': False})]), ('非幂等写超时：不重试，标结果未知', [({'bExecute': True, 'bWrite': True}, 20, {'nTry': 1, 'bUnknown': True})]),
            ('中止码原样保留', [({'bExecute': True}, 2, {}), ({'nAbortCode': 0x06090030}, 1, {'nAbort': 0x06090030, 'bError': True})]), ('重复的旧回答：忽略', [({'bExecute': True}, 2, {}), ({'bAnswer': True, 'nAnswerId': 1}, 1, {'bDone': True}), ({'bExecute': False}, 1, {}), ({'bExecute': True}, 2, {'nId': 2, 'bBusy': True, 'bDone': False})]),
            ('分段中断', [({'bExecute': True}, 2, {}), ({'bToggleError': True}, 1, {'nAbort': 0x05030000})])], fb='FB_SdoClient')


@q('O05', 'src sim', left=DEV)
def o05(x):
    a = x.call('esi_read', file=x.file('ec.xml', sm.esi()))
    b = x.call('eds_read', file=x.file('co.eds', eds()), node=3)
    ec = {o['object'] for o in a['drive']['objects']}
    co = {o['object'][:4] for o in b['objects']}
    x.ok({'6040', '6041', '6064', '607A'} <= ec & co, 'CiA402 对象相同')
    x.ok({p['pdo'] for p in b['pdos']} == {'RPDO1', 'TPDO1', 'TPDO2'} and len(a['tx_pdos']) == 1, 'PDO 配置不同，各自列出，不能照搬')
    x.write("""
INTERFACE I_JointBus
METHOD Status : UINT
METHOD Position : DINT
METHOD LinkOk : BOOL
FUNCTION_BLOCK FB_JointEc IMPLEMENTS I_JointBus
VAR_INPUT
    nStatusword : UINT; nPos : DINT; nState : UINT; bWcState : BOOL;
END_VAR
METHOD Status : UINT
//--
Status := nStatusword;
METHOD Position : DINT
//--
Position := nPos;
METHOD LinkOk : BOOL
//--
LinkOk := nState = 8 AND NOT bWcState;       // EtherCAT：OP 且过程数据有效
FUNCTION_BLOCK FB_JointCo IMPLEMENTS I_JointBus
VAR_INPUT
    nStatusword : UINT; nPos : DINT; nNmt : USINT; bHeartbeatLost : BOOL;
END_VAR
METHOD Status : UINT
//--
Status := nStatusword;
METHOD Position : DINT
//--
Position := nPos;
METHOD LinkOk : BOOL
//--
LinkOk := nNmt = 5 AND NOT bHeartbeatLost;   // CANopen：Operational 且心跳正常
PROGRAM PRG_Joint
VAR
    ec : FB_JointEc; co : FB_JointCo; ip : I_JointBus; nUse : INT; bReady : BOOL; nPos : DINT;
END_VAR
//--
IF nUse = 0 THEN ip := ec; ELSE ip := co; END_IF
bReady := ip.LinkOk() AND (ip.Status() AND 16#6F) = 16#27; nPos := ip.Position();
""")
    x.test([('同一段程序，两种总线', [({'ec.nState': 8, 'ec.nStatusword': 0x27, 'ec.nPos': 5}, 1, {'bReady': True, 'nPos': 5}), ({'nUse': 1, 'co.nStatusword': 0x27, 'co.nNmt': 4, 'co.nPos': 7}, 1, {'bReady': False, 'nPos': 7}), ({'co.nNmt': 5}, 1, {'bReady': True}), ({'co.bHeartbeatLost': True}, 1, {'bReady': False})])], program='PRG_Joint')


OTA = """
TYPE ST_FwInfo :
STRUCT
    nProduct, nHwRev, nVersion, nMinHw, nMaxHw, nSize, nCrc : UDINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_OtaCheck
VAR_INPUT
    stImage, stDevice : ST_FwInfo; bStandstill, bPowerOff, bLocalConfirm, bAllowOlder : BOOL;
END_VAR
VAR_OUTPUT
    bAllowed : BOOL; sWhy : STRING(40);
END_VAR
//--
IF stImage.nProduct <> stDevice.nProduct THEN sWhy := 'wrong product';
ELSIF stDevice.nHwRev < stImage.nMinHw OR stDevice.nHwRev > stImage.nMaxHw THEN sWhy := 'hardware not supported';
ELSIF stImage.nVersion < stDevice.nVersion AND NOT bAllowOlder THEN sWhy := 'older version';
ELSIF stImage.nSize = 0 OR stImage.nCrc = 0 THEN sWhy := 'image not described';
ELSIF NOT bStandstill OR NOT bPowerOff THEN sWhy := 'axis not safe';
ELSIF NOT bLocalConfirm THEN sWhy := 'no confirmation'; ELSE sWhy := ''; END_IF
bAllowed := sWhy = '';
"""


@q('O06', 'sim', left='真实产品的版本对照表', nxt='真实刷写由厂商工具和授权人员完成')
def o06(x):
    x.write(OTA)
    ok = {'stImage.nProduct': 1, 'stDevice.nProduct': 1, 'stImage.nMinHw': 2, 'stImage.nMaxHw': 4, 'stDevice.nHwRev': 3, 'stImage.nVersion': 105, 'stDevice.nVersion': 104, 'stImage.nSize': 1000, 'stImage.nCrc': 5, 'bStandstill': True, 'bPowerOff': True, 'bLocalConfirm': True}
    bad = lambda t, k, v, w: (t, [({**ok, k: v}, 1, {'bAllowed': False, 'sWhy': w})])
    x.test([('全部匹配', [(ok, 1, {'bAllowed': True})]), bad('产品不同', 'stImage.nProduct', 9, 'wrong product'), bad('硬件修订不支持', 'stDevice.nHwRev', 7, 'hardware not supported'), bad('旧版本', 'stImage.nVersion', 100, 'older version'), bad('没有断使能', 'bPowerOff', False, 'axis not safe'), bad('没有确认', 'bLocalConfirm', False, 'no confirmation')], fb='FB_OtaCheck')


@q('O07', 'sim', left='真实设备的协议以厂商文档为准')
def o07(x):
    x.write("""
FUNCTION_BLOCK FB_FakeDevice
VAR_INPUT
    bFrame : BOOL; nBlock : UDINT; bResumable, bPowerLoss, bDrop : BOOL;
END_VAR
VAR_OUTPUT
    bAck : BOOL; nAckBlock, nStored, nDuplicate : UDINT;
END_VAR
//--
bAck := FALSE;
IF bPowerLoss THEN IF NOT bResumable THEN nStored := 0; END_IF
ELSIF bFrame AND NOT bDrop THEN
    IF nBlock = nStored + 1 THEN nStored := nBlock; ELSIF nBlock <= nStored THEN nDuplicate := nDuplicate + 1; END_IF
    bAck := TRUE; nAckBlock := nStored;
END_IF
FUNCTION_BLOCK FB_OtaTransfer
VAR_INPUT
    bStart, bAck, bLink, bCanResume : BOOL; nAckBlock, nDeviceStored, nBlocks : UDINT; tMax : TIME := T#50MS;
END_VAR
VAR_OUTPUT
    bFrame : BOOL; nBlock : UDINT; nProgress : UDINT; nResent : UDINT; bDone, bStopped : BOOL; sWhy : STRING(40);
END_VAR
VAR
    r : R_TRIG; bRun, bWait, bBroken : BOOL; t : TON; nTry : INT;
END_VAR
//--
r(CLK := bStart); bFrame := FALSE;
IF r.Q THEN bRun := TRUE; nBlock := 1; bWait := FALSE; bDone := FALSE; bStopped := FALSE; sWhy := ''; nTry := 0; END_IF
IF bRun AND NOT bLink THEN bBroken := TRUE; bWait := FALSE; t(IN := FALSE); RETURN; END_IF
IF bRun AND bBroken THEN
    bBroken := FALSE;
    IF bCanResume THEN nBlock := nDeviceStored + 1; ELSE bRun := FALSE; bStopped := TRUE; sWhy := 'cannot resume: start again'; END_IF
END_IF
IF bRun THEN
    IF bWait AND bAck AND nAckBlock >= nBlock THEN bWait := FALSE; nTry := 0; nProgress := nBlock * 100 / nBlocks; nBlock := nBlock + 1; IF nBlock > nBlocks THEN bRun := FALSE; bDone := TRUE; END_IF END_IF
    t(IN := bWait, PT := tMax);
    IF t.Q THEN bWait := FALSE; t(IN := FALSE); nTry := nTry + 1; nResent := nResent + 1; IF nTry > 3 THEN bRun := FALSE; bStopped := TRUE; sWhy := 'no answer'; END_IF END_IF
    IF bRun AND NOT bWait THEN bFrame := TRUE; bWait := TRUE; END_IF
END_IF
PROGRAM PRG_Ota
VAR
    d : FB_FakeDevice; o : FB_OtaTransfer; bStart : BOOL; bLoss, bDrop, bResumable : BOOL; bRepeat : BOOL;
END_VAR
//--
o(bStart := bStart, bAck := d.bAck, nAckBlock := d.nAckBlock, bLink := NOT bLoss, bCanResume := bResumable, nDeviceStored := d.nStored, nBlocks := 20);
d(bFrame := o.bFrame OR bRepeat AND NOT o.bDone, nBlock := o.nBlock, bResumable := bResumable, bPowerLoss := bLoss, bDrop := bDrop);
""")
    x.test([('正常传完', [({'bStart': True}, 30, {'o.bDone': True, 'o.nProgress': 100, 'd.nStored': 20})]),
            ('丢包：重发同一块', [({'bStart': True}, 5, {}), ({'bDrop': True}, 1, {}), ({'bDrop': False}, 40, {'o.bDone': True, 'd.nStored': 20, 'o.nResent': 1})]),
            ('重复帧：设备只存一次', [({'bStart': True, 'bRepeat': True}, 30, {'d.nStored': 20, 'o.bDone': True})]),
            ('断电，设备能续传：从已存的块接着传', [({'bStart': True, 'bResumable': True}, 8, {}), ({'bLoss': True}, 20, {'o.bDone': False}), ({'bLoss': False}, 30, {'o.bDone': True, 'd.nStored': 20})]),
            ('断电，设备不能续传：停止并说明', [({'bStart': True}, 8, {}), ({'bLoss': True}, 20, {}), ({'bLoss': False}, 30, {'o.bStopped': True, 'o.bDone': False, 'o.sWhy': 'cannot resume: start again'})]),
            ('一直没有回答：有限次后停止', [({'bStart': True}, 3, {}), ({'bDrop': True}, 60, {'o.bStopped': True, 'o.sWhy': 'no answer'})])], program='PRG_Ota')


@q('O08', 'sim', left='真实设备的重启时间和自检项目')
def o08(x):
    x.write("""
FUNCTION_BLOCK FB_AfterUpdate
VAR_INPUT
    bTransferred, bCrcOk, bOnline, bConfigSame, bSelfTestOk : BOOL; nVersion, nWanted : UDINT; tBoot : TIME := T#2S;
END_VAR
VAR_OUTPUT
    bStep1Sent, bStep2Verified, bStep3Version, bStep4Usable : BOOL; sWaitFor : STRING(30); bFault : BOOL;
END_VAR
VAR
    t : TON; bWasOff : BOOL;
END_VAR
//--
bStep1Sent := bTransferred;
bStep2Verified := bStep1Sent AND bCrcOk;
IF bStep2Verified AND NOT bOnline THEN bWasOff := TRUE; END_IF
t(IN := bStep2Verified AND NOT bOnline, PT := tBoot); IF t.Q THEN bFault := TRUE; END_IF
bStep3Version := bStep2Verified AND bWasOff AND bOnline AND nVersion = nWanted;
bStep4Usable := bStep3Version AND bConfigSame AND bSelfTestOk AND NOT bFault;
IF NOT bStep1Sent THEN sWaitFor := 'transfer'; ELSIF NOT bStep2Verified THEN sWaitFor := 'checksum'; ELSIF NOT bWasOff THEN sWaitFor := 'restart'; ELSIF NOT bOnline THEN sWaitFor := 'device online';
ELSIF NOT bStep3Version THEN sWaitFor := 'version'; ELSIF NOT bConfigSame THEN sWaitFor := 'configuration'; ELSIF NOT bSelfTestOk THEN sWaitFor := 'self test'; ELSE sWaitFor := ''; END_IF
""")
    x.test([('传完、校验、版本、恢复四步分开', [({'bTransferred': True, 'bOnline': True, 'nWanted': 105, 'nVersion': 104}, 1, {'bStep1Sent': True, 'bStep2Verified': False}), ({'bCrcOk': True}, 1, {'bStep2Verified': True, 'bStep3Version': False, 'sWaitFor': 'restart'}),
                                         ({'bOnline': False}, 50, {'sWaitFor': 'device online'}), ({'bOnline': True, 'nVersion': 105}, 1, {'bStep3Version': True, 'bStep4Usable': False, 'sWaitFor': 'configuration'}), ({'bConfigSame': True, 'bSelfTestOk': True}, 1, {'bStep4Usable': True})]),
            ('重启后还是旧版本', [({'bTransferred': True, 'bCrcOk': True, 'nWanted': 105, 'nVersion': 104}, 5, {}), ({'bOnline': True, 'bConfigSame': True, 'bSelfTestOk': True}, 1, {'bStep3Version': False, 'bStep4Usable': False, 'sWaitFor': 'version'})]),
            ('重启超时', [({'bTransferred': True, 'bCrcOk': True}, 210, {'bFault': True})])], fb='FB_AfterUpdate')


@q('O09', 'src sim', left=DEV, block='TF6250 授权')
def o09(x):
    s = x.call('plc_snippet', kind='modbus_tcp_client')
    x.write(s['declaration'] + '//--\n' + s['implementation'], libs=s['libraries'])
    x.ok(s.get('licence') and x.call('plc_check', file=x.plc)['counts']['error'] == 0, '读寄存器功能块已写入并通过检查，授权已注明')
    x.write("""
TYPE U_Real :
UNION
    n : DWORD; f : REAL;
END_UNION
END_TYPE
FUNCTION_BLOCK FB_RegConvert
VAR_INPUT
    aRegs : ARRAY[0..9] OF WORD; nManualAddr : UDINT := 40001; bWordSwap : BOOL; bValid : BOOL; nException : BYTE;
END_VAR
VAR_OUTPUT
    nProtocolAddr : UDINT; fReal : REAL; nInt : INT; bOk : BOOL; sWhy : STRING(30);
END_VAR
VAR
    n : DWORD; u : U_Real;
END_VAR
//--
nProtocolAddr := SEL(nManualAddr >= 40001 AND nManualAddr <= 49999, nManualAddr, nManualAddr - 40001);    // 手册地址从 1 计，报文从 0 计
CASE nException OF 0: sWhy := ''; 1: sWhy := 'illegal function'; 2: sWhy := 'illegal address'; 3: sWhy := 'illegal value'; 4: sWhy := 'device failure'; ELSE sWhy := 'exception'; END_CASE
bOk := bValid AND nException = 0;
IF bOk THEN
    IF bWordSwap THEN n := SHL(WORD_TO_DWORD(aRegs[1]), 16) OR WORD_TO_DWORD(aRegs[0]); ELSE n := SHL(WORD_TO_DWORD(aRegs[0]), 16) OR WORD_TO_DWORD(aRegs[1]); END_IF
    u.n := n; fReal := u.f; nInt := WORD_TO_INT(aRegs[2]);
END_IF
""")
    x.test([('123.5 的两种字序', [({'aRegs[0]': 0x42F7, 'aRegs[1]': 0, 'aRegs[2]': 0xFFFE, 'bValid': True}, 1, {'fReal': 123.5, 'nInt': -2, 'nProtocolAddr': 0}), ({'aRegs[0]': 0, 'aRegs[1]': 0x42F7, 'bWordSwap': True}, 1, {'fReal': 123.5})]),
            ('非法地址：说明原因，不更新数值', [({'bValid': True, 'nException': 2, 'aRegs[0]': 0x42F7}, 1, {'bOk': False, 'fReal': 0.0, 'sWhy': 'illegal address'})]), ('超时：无效', [({'bValid': False}, 1, {'bOk': False})])], fb='FB_RegConvert')


@q('O10', 'sim', left=DEV)
def o10(x):
    s = x.call('plc_snippet', kind='byte_frame')
    x.write(s['declaration'] + '//--\n' + s['implementation'])
    put = lambda b: {'nIn': len(b), **{f'aIn[{i}]': v for i, v in enumerate(b)}}
    a, b = frame([1, 2, 3]), frame([9, 8])
    bad = bytearray(frame([5, 5, 5, 5])); bad[3] ^= 1
    x.test([('一帧', [(put(a), 1, {'bFrame': True, 'nData': 3, 'aData[2]': 3, 'nFrames': 1})]),
            ('半包：分两次收到', [(put(a[:4]), 1, {'bFrame': False}), ({'nIn': 0}, 3, {'bFrame': False}), (put(a[4:]), 1, {'bFrame': True, 'nData': 3})]),
            ('粘包：两帧一起到，逐周期取出', [(put(a + b), 1, {'bFrame': True, 'nData': 3}), ({'nIn': 0}, 1, {'bFrame': True, 'nData': 2, 'aData[0]': 9}), ({}, 1, {'bFrame': False, 'nFrames': 2})]),
            ('无效长度', [(put(bytes([0xAA, 200, 1]) + a), 1, {'bFrame': True, 'nFrames': 1, 'nSkipped': 3})]),
            ('坏帧之后重新同步', [(put(bytes(bad) + a), 1, {'bFrame': True, 'nCrcErrors': 1, 'nData': 3, 'aData[0]': 1})])], fb='FB_ByteFrame')
    x.ok(x.call('plc_snippet', kind='serial_line')['implementation'], 'EL60xx 的收发模板可用')


@q('O11', 'src sim', left='真实 OPC UA 服务器', block='TF6100 授权')
def o11(x):
    s = x.call('plc_snippet', kind='opcua_tags')
    x.call('plc_change', project=x.plc or x.project(), changes=[{'op': 'write', 'kind': 'GVL', 'name': 'GVL_OpcUa', 'declaration': s['declaration']}], build=False)
    r = x.call('plc_symbols', project=x.plc, filter='opcua')
    x.ok('fTemperature' in str(r) and 'nInternal' not in str(r) and 'TF6100' in s['licence'], '发布的变量和读写权限按属性列出，未发布的不出现')
    x.write("""
FUNCTION_BLOCK FB_UaWriteGate
VAR_INPUT
    bWriteRequest, bUserAllowed, bSessionOk, bGoodQuality : BOOL; nSourceTime, nNow : UDINT; fValue : LREAL;
END_VAR
VAR_OUTPUT
    fSetpoint : LREAL; sWhy : STRING(30); bFresh : BOOL; bResubscribe : BOOL;
END_VAR
VAR
    r, s : R_TRIG;
END_VAR
//--
r(CLK := bWriteRequest); s(CLK := bSessionOk); bResubscribe := s.Q;
bFresh := bSessionOk AND bGoodQuality AND nNow - nSourceTime < 1000;
IF r.Q THEN IF NOT bUserAllowed THEN sWhy := 'no access'; ELSIF NOT bSessionOk THEN sWhy := 'no session'; ELSE fSetpoint := fValue; sWhy := ''; END_IF END_IF
""")
    x.test([('访问控制失效：拒绝写', [({'bWriteRequest': True, 'bSessionOk': True, 'fValue': 5.0}, 1, {'fSetpoint': 0.0, 'sWhy': 'no access'})]), ('质量和时间', [({'bSessionOk': True, 'bGoodQuality': True, 'nSourceTime': 100, 'nNow': 500}, 1, {'bFresh': True, 'bResubscribe': True}), ({'nNow': 2000}, 1, {'bFresh': False}), ({'bSessionOk': False}, 1, {}), ({'bSessionOk': True}, 1, {'bResubscribe': True})])], fb='FB_UaWriteGate')


@q('O12', 'src sim', left='真实网关', block='TF6310 或 TF6701 授权')
def o12(x):
    s = x.call('plc_snippet', kind='store_forward')
    x.write(s['declaration'] + '//--\n' + s['implementation'])
    x.write("""
FUNCTION_BLOCK FB_FakeServer
VAR_INPUT
    bSend, bBackfill, bLoseAck : BOOL; nSeq : UDINT; fValue : LREAL;
END_VAR
VAR_OUTPUT
    bAck : BOOL; nAckSeq, nLast, nStored, nDuplicate, nHistory : UDINT; fLive : LREAL;
END_VAR
//--
bAck := FALSE;
IF bSend THEN
    IF nSeq > nLast THEN nLast := nSeq; nStored := nStored + 1; IF bBackfill THEN nHistory := nHistory + 1; ELSE fLive := fValue; END_IF ELSE nDuplicate := nDuplicate + 1; END_IF
    bAck := NOT bLoseAck; nAckSeq := nSeq;
END_IF
PROGRAM PRG_Gw
VAR
    f : FB_StoreForward; g : FB_FakeServer; bOnline, bLose : BOOL; n : UDINT; nMax : UDINT := 5;
END_VAR
//--
n := n + 1;
f(bOnline := bOnline, bPut := n MOD 4 = 0 AND n / 4 <= nMax, fValue := UDINT_TO_LREAL(n / 4), nTime := n, bAck := g.bAck, nAckSeq := g.nAckSeq, tRetry := T#50MS);
g(bSend := f.bSend, bBackfill := f.bBackfill, nSeq := f.nSeq, fValue := f.fOut, bLoseAck := bLose);
""")
    x.test([('在线：实时数据逐条送到', [({'bOnline': True}, 40, {'g.nStored': 5, 'g.nHistory': 0, 'g.fLive': 5.0, 'f.nWaiting': 0})]),
            ('断线后补传：标为历史，不当实时值', [({}, 40, {'f.nWaiting': 5, 'g.nStored': 0}), ({'bOnline': True}, 40, {'g.nStored': 5, 'g.nHistory': 5, 'g.fLive': 0.0, 'f.nWaiting': 0})]),
            ('确认丢了：重发，对方按序号去重', [({'bOnline': True, 'bLose': True, 'nMax': 1}, 14, {'g.nStored': 1, 'g.nDuplicate': 1}), ({'bLose': False}, 10, {'f.nWaiting': 0, 'g.nStored': 1})]),
            ('缓存满：丢最旧的并计数', [({'nMax': 210}, 860, {'f.nWaiting': 200, 'f.nLost': 10})])], program='PRG_Gw')
    x.ok(x.call('plc_snippet', kind='mqtt_client')['implementation'] and x.call('plc_snippet', kind='tcp_client')['implementation'], 'MQTT 和 TCP 的收发模板可用')
