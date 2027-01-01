"""L3/L4 runtime diagnostics through ADS: real-time load, IO devices, EtherCAT, CoE, PLC application info.

ADS addresses follow Beckhoff's TcXaeMgmt / Tc2_Utilities / Tc2_EtherCAT behaviour (cross-checked with the
open-source TwinSharp library):
  R0_RTIME  port 200 : IG 1 / IO 6 CPU usage %, IO 2 latency (current, max, limit µs), IO 0xD CPU settings
  R0_IO     port 300 : IG 0x5000 IO 2 device count, IO 1 device ids; IG 0x5000+id IO 1 name, IO 5 NetId, IO 7 type
  EtherCAT master (its own NetId, port 0xFFFF): IG 6 slave count, IG 7 slave addresses, IG 9 slave states,
                       IG 0x11 identity, IG 0x45 master state; CoE: port = slave address, IG 0xF302, IO = index<<16 | sub
"""
import struct, time
import common as c
from lib import ads
from tools.monitor import client, PORT

RT_PORT, IO_PORT, EC_PORT = 200, 300, 0xFFFF
EC_STATES = {1: 'INIT', 2: 'PREOP', 3: 'BOOT', 4: 'SAFEOP', 8: 'OP'}
MASTER_BITS = {0x0001: '链路错误', 0x0002: 'I/O 锁定（链路错误后）', 0x0004: '冗余适配器链路错误', 0x0008: '缺少一帧',
               0x0010: '帧超时', 0x0020: '错误帧', 0x0040: 'WC 错误（看门狗计数）', 0x0080: 'DC 未同步', 0x0100: '驱动程序（miniport）未找到',
               0x0200: '复位所需', 0x0800: '工作计数器错误', 0x1000: '已分配网卡不存在'}
COE_TYPES = {'BOOL': '?', 'SINT': 'b', 'USINT': 'B', 'INT': 'h', 'UINT': 'H', 'DINT': 'i', 'UDINT': 'I', 'LINT': 'q', 'ULINT': 'Q',
             'REAL': 'f', 'LREAL': 'd'}
NETID = c.S('AMS NetId，如 5.1.2.3.2.1', 30, pattern=r'\d{1,3}(\.\d{1,3}){5}')


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ads.AdsError as e:
        raise ads.tool_error(e)


@c.tool('rt_status', '实时系统状态：TwinCAT CPU 负载（%）、实时延迟（当前/最大/报警限，µs）、Windows/实时核心数与亲和掩码、CPU 频率。',
        group='monitor')
def rt_status():
    b = client().b
    out = {}
    try:
        out['cpu_usage_percent'] = struct.unpack('<I', b.read(RT_PORT, 1, 6, 4)[:4])[0]
    except ads.AdsError as e:
        out['cpu_usage_error'] = ads.ERRORS.get(e.code, e.code)
    try:
        cur, mx, lim = struct.unpack('<III', b.read(RT_PORT, 1, 2, 24)[:12])
        out['latency_us'] = {'current': cur, 'maximum': mx, 'limit': lim}
        if lim and mx >= lim:
            out['warning'] = '最大延迟已达到报警限，检查核心隔离、BIOS 节能和驱动'
    except ads.AdsError as e:
        out['latency_error'] = ads.ERRORS.get(e.code, e.code)
    try:
        raw = b.read(RT_PORT, 1, 0xD, 64)
        win, nonwin, aff, rt, ctype, fam, freq = struct.unpack('<IIQIIII', raw[:32])
        out['cpu'] = {'windows_cores': win, 'isolated_cores': nonwin, 'affinity': f'#x{aff:016x}', 'rt_cores': rt,
                      'cpu_type': ctype, 'cpu_family': fam, 'cpu_mhz': freq}
    except ads.AdsError as e:
        out['cpu_error'] = ads.ERRORS.get(e.code, e.code)
    out['system'] = client().state(ads.PORT_SYSTEM)['state']
    return out


def _io_devices():
    b = client().b
    n = struct.unpack('<I', _call(b.read, IO_PORT, 0x5000, 2, 4)[:4])[0]
    ids = struct.unpack(f'<{n + 1}H', _call(b.read, IO_PORT, 0x5000, 1, (n + 1) * 2)[:(n + 1) * 2])[1:]
    out = []
    for i in ids:
        d = {'id': i}
        try:
            d['name'] = b.read(IO_PORT, 0x5000 + i, 1, 256).split(b'\0', 1)[0].decode('latin-1')
            d['type'] = struct.unpack('<H', b.read(IO_PORT, 0x5000 + i, 7, 2)[:2])[0]
            d['netid'] = ads.fmt_netid(b.read(IO_PORT, 0x5000 + i, 5, 6)[:6])
        except ads.AdsError as e:
            d['error'] = ads.ERRORS.get(e.code, e.code)
        out.append(d)
    return out


@c.tool('io_devices_online', '运行时中加载的 IO 设备（名称、类型、设备 AMS NetId）。EtherCAT 主站的 NetId 用于 ethercat_status / coe_read。',
        group='monitor')
def io_devices_online():
    if client().state(ads.PORT_SYSTEM)['state'] != 'RUN':
        raise c.ToolError('RUNTIME_UNREACHABLE', 'TwinCAT 不在 Run 模式，IO 未运行', 'ads_status 查看；Config 模式下用 tc_config 看工程中的 IO')
    return {'devices': _io_devices()}


def _master(netid):
    if netid:
        return netid
    state = client().state(ads.PORT_SYSTEM)['state']
    if state != 'RUN':
        raise c.ToolError('OBJECT_NOT_FOUND', f'TwinCAT 现在是 {state} 模式，EtherCAT 主站没有运行', '激活含 EtherCAT 主站的配置后再读；只看工程里的配置用 tc_config')
    none = c.ToolError('OBJECT_NOT_FOUND', '运行中的配置里没有 EtherCAT 主站（TwinCAT 是 RUN，和 PLC 是否运行无关）', '工程里有主站时看它是否被停用、改动是否已激活；没有时用 io_add(kind="ethercat_master") 或 io_scan 添加')
    try:
        devices = _io_devices()
    except c.ToolError as e:
        if e.code in ('ADS_TIMEOUT', 'TIMEOUT'):
            raise
        raise none
    for d in devices:
        nid = d.get('netid')
        if not nid or d.get('error'):
            continue
        try:
            client().b.read(EC_PORT, 6, 0, 4, netid=nid)
            return nid
        except ads.AdsError:
            continue
    raise none


@c.tool('ethercat_status', 'EtherCAT 在线诊断：主站状态位、从站数量、每个从站的地址、状态（OP/SAFEOP/PREOP/INIT）、错误标志、厂商号/产品号/版本。',
        params={'master_netid': NETID, 'limit': c.I('最多从站数，默认 128', 1, 512)}, group='monitor')
def ethercat_status(master_netid=None, limit=128):
    b = client().b
    m = _master(master_netid)
    n = struct.unpack('<I', _call(b.read, EC_PORT, 6, 0, 4, netid=m)[:4])[0]
    out = {'master_netid': m, 'slave_count': n}
    try:
        st = struct.unpack('<H', b.read(EC_PORT, 0x45, 0, 2, netid=m)[:2])[0]
        out['master_state'] = {'raw': st, 'flags': [t for bit, t in MASTER_BITS.items() if st & bit] or ['正常']}
    except ads.AdsError as e:
        out['master_state'] = {'error': ads.ERRORS.get(e.code, e.code)}
    k = min(n, limit)
    addrs = struct.unpack(f'<{k}H', _call(b.read, EC_PORT, 7, 0, n * 2, netid=m)[:k * 2]) if k else ()
    states = _call(b.read, EC_PORT, 9, 0, n * 2, netid=m) if k else b''
    slaves, bad = [], 0
    for i, addr in enumerate(addrs):
        s = states[i * 2] if len(states) > i * 2 else 0
        link = states[i * 2 + 1] if len(states) > i * 2 + 1 else 0
        row = {'address': addr, 'state': EC_STATES.get(s & 0x0F, hex(s & 0x0F))}
        flags = [t for bit, t in ((0x10, '错误'), (0x20, 'VPRS 无效'), (0x40, '初始化命令错误'), (0x80, '被禁用')) if s & bit]
        if link:
            flags.append(f'链路 0x{link:02x}')
        if flags:
            row['flags'] = flags
        if row['state'] != 'OP' or flags:
            bad += 1
        try:
            v, p, r, sn = struct.unpack('<IIII', b.read(EC_PORT, 0x11, addr, 16, netid=m)[:16])
            row['identity'] = {'vendor': f'0x{v:08x}', 'product': f'0x{p:08x}', 'revision': f'0x{r:08x}', 'serial': sn}
        except ads.AdsError:
            pass
        slaves.append(row)
    out['slaves'] = slaves
    out['not_op'] = bad
    out['truncated'] = n > k
    return out


def _coe_fmt(typ, size):
    T = (typ or '').upper()
    if T in COE_TYPES:
        return COE_TYPES[T], struct.calcsize(COE_TYPES[T])
    if T in ('', 'RAW', 'BYTES'):
        return None, size or 4
    if T == 'STRING':
        return 'str', size or 64
    raise c.ToolError('INVALID_ARGS', 'type 取值：' + ' '.join(list(COE_TYPES) + ['STRING', 'RAW']))


COE = {'slave': c.I('从站 EtherCAT 地址（如 1001）', 1, 65535), 'index': c.I('对象索引，如 24672（0x6060）', 0, 0xFFFF),
       'subindex': c.I('子索引，默认 0', 0, 255), 'type': c.S('数据类型：SINT USINT INT UINT DINT UDINT REAL LREAL STRING RAW', 10),
       'size': c.I('RAW/STRING 时读取的字节数', 1, 1024), 'master_netid': NETID}


@c.tool('coe_read', '读取 EtherCAT 从站（驱动器/端子）的 CoE 对象，如 0x6060 运行模式、0x6061 实际模式、0x1018 身份、0x603F 错误码。index 用十进制（0x6060 = 24672）。',
        ('slave', 'index'), params=COE, group='monitor')
def coe_read(slave, index, subindex=0, type='RAW', size=None, master_netid=None):
    m = _master(master_netid)
    fmt, n = _coe_fmt(type, size)
    raw = _call(client().b.read, slave, 0xF302, (index << 16) | subindex, n, netid=m)
    out = {'slave': slave, 'object': f'0x{index:04X}:{subindex}', 'bytes': len(raw), 'hex': raw[:256].hex()}
    if fmt == 'str':
        out['value'] = raw.split(b'\0', 1)[0].decode('latin-1', 'replace')
    elif fmt:
        out['value'] = struct.unpack('<' + fmt, raw[:n])[0] if len(raw) >= n else None
    if index == 0x6060 or index == 0x6061:
        out['meaning'] = {1: 'PP 轮廓位置', 3: 'PV 轮廓速度', 4: 'PT 轮廓转矩', 6: 'HM 回零', 8: 'CSP 周期同步位置',
                          9: 'CSV 周期同步速度', 10: 'CST 周期同步转矩'}.get(out.get('value'), '其它/厂家自定义')
    return out


@c.tool('coe_write', '【运行控制】写 EtherCAT 从站 CoE 对象（如把 0x6060 设为 8 = CSP）。先读出旧值；离线机弹窗确认。驱动器重新上电后可能恢复，需要永久生效请写进 XAE 的启动参数（Startup）。',
        ('slave', 'index', 'value', 'type'), params=dict(COE, value=c.ANY), group='control', readonly=False, destructive=True)
def coe_write(slave, index, value, type, subindex=0, size=None, master_netid=None):
    m = _master(master_netid)
    fmt, n = _coe_fmt(type, size)
    if fmt in (None, 'str'):
        raise c.ToolError('INVALID_ARGS', '写入需要具体的数值类型（如 SINT、UINT、DINT）')
    data = ads.encode(type, 0, n, value, {})
    old = coe_read(slave, index, subindex, type, size, m).get('value')
    c.confirm('写 CoE 参数', f'将写 EtherCAT 从站 {slave} 的对象 0x{index:04X}:{subindex}（{type}）：{old} → {value}\n'
                          '会立即改变驱动器/端子的行为。')
    _call(client().b.write, slave, 0xF302, (index << 16) | subindex, data, netid=m)
    now = coe_read(slave, index, subindex, type, size, m).get('value')
    return {'slave': slave, 'object': f'0x{index:04X}:{subindex}', 'old': old, 'new': now, 'verified': now == value}


@c.tool('ethercat_set_state', '【运行控制】请求 EtherCAT 从站切换状态（INIT/PREOP/SAFEOP/OP），用于故障后恢复。离线机弹窗确认。',
        ('slave', 'state'), params={'slave': COE['slave'], 'state': c.S('目标状态', enum=('INIT', 'PREOP', 'SAFEOP', 'OP')),
                                    'master_netid': NETID}, group='control', readonly=False, destructive=True)
def ethercat_set_state(slave, state, master_netid=None):
    m = _master(master_netid)
    code = {v: k for k, v in EC_STATES.items()}[state.upper()]
    c.confirm('EtherCAT 状态切换', f'将请求从站 {slave} 切换到 {state.upper()}。\n非 OP 状态下该从站的输出不再更新。')
    _call(client().b.write, EC_PORT, 9, slave, struct.pack('<H', code), netid=m)
    time.sleep(1)
    after = ethercat_status(m)
    row = next((s for s in after['slaves'] if s['address'] == slave), None)
    return {'slave': slave, 'requested': state.upper(), 'now': row and row['state'], 'flags': row and row.get('flags')}


APP = ['ProjectName', 'AppTimestamp', 'OnlineChangeCnt', 'BootDataLoaded', 'OldBootData', 'LoggedIn', 'TaskCnt',
       'LicensesPending', 'BSODOccured', 'PersistentStatus']
TASK = ['TaskName', 'CycleTime', 'Priority', 'LastExecTime', 'CycleCount', 'CycleTimeExceeded', 'ExceedCounter', 'RTViolation']


@c.tool('ads_plc_info', 'PLC 应用与任务信息（来自 TwinCAT_SystemInfoVarList）：工程名、编译/下载时间、在线修改次数、引导数据、各任务周期、上次执行时间、是否超周期、超周期计数。',
        params={'port': PORT}, group='monitor')
def plc_info(port=851):
    cl = client()

    def get(prefix, names):
        found = cl.info_many(port, [prefix + k for k in names])
        for e in found:
            if isinstance(e, c.ToolError) and e.code == 'RUNTIME_UNREACHABLE':
                raise e
        have = [(k, e) for k, e in zip(names, found) if not isinstance(e, c.ToolError)]
        return {k: v for (k, _), v in zip(have, cl.read_many(port, [e for _, e in have])) if not isinstance(v, c.ToolError)}
    app = get('TwinCAT_SystemInfoVarList._AppInfo.', APP)
    if not app:
        raise c.ToolError('SYMBOL_NOT_FOUND', '读不到 TwinCAT_SystemInfoVarList', '确认 PLC 已下载并运行；端口是否正确')
    tasks = []
    for i in range(1, min(int(app.get('TaskCnt') or 1), 8) + 1):
        t = get(f'TwinCAT_SystemInfoVarList._TaskInfo[{i}].', TASK)
        if t:
            for k in ('CycleTime', 'LastExecTime'):
                if type(t.get(k)) is int:
                    t[k + '_us'] = t.pop(k) / 10
            if t.get('CycleTime_us') and t.get('LastExecTime_us') is not None:
                t['load_percent'] = round(100 * t['LastExecTime_us'] / t['CycleTime_us'], 1)
            tasks.append(t)
    return {'port': port, 'application': app, 'tasks': tasks,
            'note': 'CycleTime/LastExecTime 原始单位 100 ns，已换算为 µs；ExceedCounter > 0 说明发生过超周期'}
